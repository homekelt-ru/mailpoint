"""Maintain the TLS certificate name list for the acme container.

MailPoint is multi-domain: every active domain gets its own mail host
``mail.<domain>`` (recommended MX target).  The acme container reads this
name list from a shared volume and issues one SAN certificate covering
``MAIL_HOSTNAME`` plus all of those hosts — so adding a domain in the panel
is enough, no manual ``ACME_EXTRA_DOMAINS`` editing is needed.
"""
from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Domain
from app.schemas import is_valid_domain

logger = logging.getLogger(__name__)


class AcmeNamesError(RuntimeError):
    """Raised when the name list cannot be published."""


@contextlib.contextmanager
def _names_lock(path: Path) -> Iterator[None]:
    """Serialize publications between requests: a slow request holding an old
    DB snapshot must not overwrite a newer list."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path.parent / ".domains.lock", os.O_WRONLY | os.O_CREAT, 0o640)
    except OSError as exc:
        raise AcmeNamesError(f"cannot lock acme names {path}: {exc}") from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def cert_names_for(db: Session) -> list[str]:
    """Skip malformed legacy values without blocking the other SANs."""
    hosts = set()
    for domain, custom in db.execute(
        select(Domain.name, Domain.client_host).where(Domain.is_active.is_(True))
    ):
        host = custom or f"mail.{domain}"
        if not is_valid_domain(host) or host.split(".")[-1].isdigit():
            logger.error("Skipping invalid certificate hostname %r", host)
            continue
        hosts.add(host.lower())
    return sorted(hosts)


def sync_acme_names(db: Session) -> Path:
    """Publish the name list atomically (lock + fresh read + unique tmp)."""
    path = get_settings().acme_names_file
    tmp: Path | None = None
    try:
        with _names_lock(path):
            # Новая транзакция ПОД локом: снимок REPEATABLE READ, открытый
            # db.refresh() до блокировки, мог бы перезаписать более свежий
            # список, опубликованный параллельным запросом. Всё к этому моменту
            # закоммичено, rollback ничего не теряет.
            db.rollback()
            names = cert_names_for(db)
            content = "".join(f"{name}\n" for name in names)
            fd, tmp_name = tempfile.mkstemp(prefix=".domains.", dir=path.parent)
            tmp = Path(tmp_name)
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write(content)
            os.chmod(tmp, 0o644)  # acme runs as root and only reads the list
            os.replace(tmp, path)
    except OSError as exc:
        logger.exception("Cannot publish acme names to %s", path)
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise AcmeNamesError(f"cannot publish acme names {path}: {exc}") from exc
    logger.info("ACME names published: %s", ", ".join(names) or "(empty)")
    return path
