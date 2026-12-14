"""DKIM key generation and on-disk storage for rspamd."""
from __future__ import annotations

import base64
import contextlib
import fcntl
import logging
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Iterable

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DkimKey, Domain

logger = logging.getLogger(__name__)

KEY_FILE_MODE = 0o640
# rspamd runs as uid/gid 11333 and must be able to read the selector map.
RSPAMD_UID = 11333
RSPAMD_GID = 11333
SELECTORS_MAP_NAME = "selectors.map"
SELECTORS_MAP_MODE = 0o644
SELECTOR_MAX_LEN = 64
_ROTATION_SUFFIX_RE = re.compile(r"-r\d+$")


class DKIMError(RuntimeError):
    """Raised when a DKIM key cannot be generated or stored."""


def generate_keypair(bits: int) -> tuple[str, str]:
    """Generate an RSA key pair, return ``(private_pem, public_pem)``."""
    if bits not in (1024, 2048, 4096):
        raise DKIMError(f"unsupported key size: {bits}")
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return private_pem, public_pem


def txt_record_for_public_key(public_pem: str) -> str:
    """Build the DNS TXT record body for a PEM public key."""
    try:
        public_key = serialization.load_pem_public_key(public_pem.encode("ascii"))
    except Exception as exc:  # pragma: no cover - defensive
        raise DKIMError("cannot parse stored public key") from exc
    der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return "v=DKIM1; k=rsa; p=" + base64.b64encode(der).decode("ascii")


def key_file_path(domain_name: str, selector: str) -> Path:
    """Path of the private key file for a domain/selector pair."""
    return Path(get_settings().dkim_key_dir) / f"{domain_name}.{selector}.key"


def write_key_file(domain_name: str, selector: str, private_pem: str) -> Path:
    """Write the private key PEM to ``${DKIM_KEY_DIR}/<domain>.<selector>.key``."""
    path = key_file_path(domain_name, selector)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, KEY_FILE_MODE)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(private_pem)
        os.chmod(path, KEY_FILE_MODE)  # os.open mode is masked by umask
    except OSError as exc:
        logger.exception("Cannot write DKIM key file %s", path)
        raise DKIMError(f"cannot write DKIM key file {path}: {exc}") from exc
    return path


def remove_key_files(domain_name: str) -> None:
    """Best-effort removal of all key files of a domain (on domain delete)."""
    directory = Path(get_settings().dkim_key_dir)
    for path in directory.glob(f"{domain_name}.*.key") if directory.exists() else []:
        try:
            path.unlink()
        except OSError:
            logger.warning("Cannot remove DKIM key file %s", path)


def selectors_map_path() -> Path:
    """Path of rspamd's ``selector_map`` file (domain -> active selector)."""
    return Path(get_settings().dkim_key_dir) / SELECTORS_MAP_NAME


@contextlib.contextmanager
def _map_lock() -> Iterator[None]:
    """Serialize map publications between processes (CLI and the API).

    Two writers (e.g. a CLI key generation racing a panel rotation) must not
    interleave their read-of-DB / write-of-file sequences, or a stale map could
    be published.
    """
    path = selectors_map_path()
    lock_path = path.parent / f"{SELECTORS_MAP_NAME}.lock"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT, 0o640)
    except OSError as exc:
        logger.exception("Cannot open DKIM selectors map lock %s", lock_path)
        raise DKIMError(f"cannot lock DKIM selectors map {lock_path}: {exc}") from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _write_map_unlocked(pairs: Iterable[tuple[str, str]]) -> Path:
    """Publish the map atomically (unique tmp + rename). Caller holds the lock."""
    mapping: dict[str, str] = {}
    for domain, selector in sorted(pairs):
        mapping.setdefault(domain, selector)
    content = "".join(f"{domain} {selector}\n" for domain, selector in sorted(mapping.items()))

    path = selectors_map_path()
    tmp: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{SELECTORS_MAP_NAME}.", dir=path.parent)
        tmp = Path(tmp_name)
        with os.fdopen(tmp_fd, "w", encoding="ascii") as handle:
            handle.write(content)
        os.chmod(tmp, SELECTORS_MAP_MODE)  # mkstemp creates 0o600
        try:
            os.chown(tmp, RSPAMD_UID, RSPAMD_GID)
        except OSError:
            # Not running with enough privileges (e.g. the test-suite).
            logger.debug("Cannot chown %s to rspamd (11333)", tmp)
        os.replace(tmp, path)
    except OSError as exc:
        logger.exception("Cannot write DKIM selectors map %s", path)
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise DKIMError(f"cannot write DKIM selectors map {path}: {exc}") from exc
    return path


def write_selectors_map(pairs: Iterable[tuple[str, str]]) -> Path:
    """Atomically write the rspamd multimap ``<domain> <selector>`` (one line
    per domain, active keys only).

    The temporary file is unique per writer and renamed into place so rspamd
    never observes a partial map.
    """
    with _map_lock():
        return _write_map_unlocked(pairs)


def refresh_selectors_map(db: Session) -> Path:
    """Regenerate ``selectors.map`` from the active keys of all domains.

    The DB read and the file publication run under one lock so a concurrent
    writer cannot publish an older snapshot after us.
    """
    with _map_lock():
        rows = db.execute(
            select(Domain.name, DkimKey.selector)
            .join(DkimKey, DkimKey.domain_id == Domain.id)
            .where(DkimKey.is_active.is_(True))
            .order_by(Domain.name, DkimKey.id.desc())
        ).all()
        return _write_map_unlocked([(row[0], row[1]) for row in rows])


def next_rotation_selector(selector: str, taken: Iterable[str]) -> str:
    """Derive the selector for a rotated key: ``base-r2``, ``base-r3``, ..."""
    used = set(taken)
    base = _ROTATION_SUFFIX_RE.sub("", selector) or selector
    n = 2
    while True:
        suffix = f"-r{n}"
        trimmed = base[: SELECTOR_MAX_LEN - len(suffix)].rstrip("-")
        candidate = f"{trimmed}{suffix}"
        if candidate not in used:
            return candidate
        n += 1
