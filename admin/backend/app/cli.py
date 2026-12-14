"""MailPoint admin CLI: ``python -m app.cli <command>``.

Commands:
  create-admin      --email X --password Y [--role superadmin|admin|viewer]
  dkim-generate     --domain D [--selector S] [--bits 2048]
  mailbox-password  --email E --password P
"""
from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session_factory
from app.models import Admin, DkimKey, Domain, Mailbox
from app.security.passwords import hash_admin_password, hash_mailbox_password
from app.services import audit
from app.services.dkim import (
    DKIMError,
    generate_keypair,
    refresh_selectors_map,
    txt_record_for_public_key,
    write_key_file,
)
from app.services.acme_names import AcmeNamesError, sync_acme_names
from app.utils import utcnow_naive

logger = logging.getLogger("mailpoint.cli")

USER_AGENT = "mailpoint-cli"


def _setup_logging() -> None:
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def cmd_create_admin(db: Session, args: argparse.Namespace) -> int:
    """Create a panel administrator or reset its password/role (idempotent)."""
    email = args.email.strip().lower()
    password_hash = hash_admin_password(args.password)
    admin = db.scalar(select(Admin).where(Admin.email == email))
    if admin is None:
        admin = Admin(email=email, password_hash=password_hash, role=args.role)
        db.add(admin)
        db.flush()
        audit.record(
            db,
            action=audit.ACTION_CREATE,
            entity="admin",
            entity_id=admin.id,
            details={"email": email, "role": args.role, "source": "cli"},
            user_agent=USER_AGENT,
        )
        db.commit()
        print(f"created: {email} (role={admin.role}, id={admin.id})")
    else:
        admin.password_hash = password_hash
        admin.role = args.role
        admin.is_active = True
        admin.failed_logins = 0
        admin.locked_until = None
        audit.record(
            db,
            action=audit.ACTION_UPDATE,
            entity="admin",
            entity_id=admin.id,
            details={"email": email, "role": args.role, "source": "cli", "fields": ["password", "role"]},
            user_agent=USER_AGENT,
        )
        db.commit()
        print(f"updated: {email} (role={admin.role}, id={admin.id})")
    return 0


def cmd_dkim_generate(db: Session, args: argparse.Namespace) -> int:
    """Generate a DKIM key pair for a domain, store it and print the TXT record."""
    settings = get_settings()
    domain_name = args.domain.strip().lower().rstrip(".")
    selector = (args.selector or settings.default_dkim_selector).strip().lower()
    bits = args.bits or settings.default_dkim_bits

    domain = db.scalar(select(Domain).where(Domain.name == domain_name))
    if domain is None:
        print(f"error: domain {domain_name} does not exist", file=sys.stderr)
        return 1

    try:
        private_pem, public_pem = generate_keypair(bits)
        write_key_file(domain.name, selector, private_pem)
    except DKIMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for other in db.scalars(
        select(DkimKey).where(DkimKey.domain_id == domain.id, DkimKey.is_active.is_(True))
    ).all():
        other.is_active = False

    key = DkimKey(
        domain_id=domain.id,
        selector=selector,
        algorithm="rsa",
        bits=bits,
        private_key=private_pem,
        public_key=public_pem,
        is_active=True,
    )
    db.add(key)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_DKIM_GENERATE,
        entity="dkim_key",
        entity_id=key.id,
        details={"domain": domain.name, "selector": selector, "bits": bits, "source": "cli"},
        user_agent=USER_AGENT,
    )
    db.commit()

    txt_record = txt_record_for_public_key(public_pem)
    print(f"generated: {domain.name} (selector={selector}, bits={bits}, id={key.id})")
    print(f"add this DNS record:\n{selector}._domainkey.{domain.name}  TXT  \"{txt_record}\"")
    print(txt_record)

    try:
        refresh_selectors_map(db)
    except Exception as exc:  # noqa: BLE001
        # Ключ сохранён, но карту rspamd опубликовать не удалось — сигнализируем
        # ненулевым кодом, чтобы вызывающая сторона не приняла частичный успех.
        print(
            f"error: key stored, but selectors.map was NOT published: {exc}\n"
            "fix the cause, then run: python -m app.cli dkim-map-refresh\n"
            "(do NOT re-run dkim-generate — it would create a NEW key and "
            "the TXT record printed above would stop matching)",
            file=sys.stderr,
        )
        return 1
    return 0


def cmd_dkim_map_refresh(db: Session, args: argparse.Namespace) -> int:
    """Republish rspamd's selectors.map without generating any key."""
    _ = args
    try:
        path = refresh_selectors_map(db)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot publish selectors.map: {exc}", file=sys.stderr)
        return 1
    print(f"selectors.map published: {path}")
    return 0


def cmd_acme_sync(db: Session, args: argparse.Namespace) -> int:
    """Republish the TLS certificate name list without touching domains."""
    _ = args
    try:
        path = sync_acme_names(db)
    except AcmeNamesError as exc:
        print(f"error: cannot publish acme names: {exc}", file=sys.stderr)
        return 1
    print(f"acme names published: {path}")
    return 0


def cmd_mailbox_password(db: Session, args: argparse.Namespace) -> int:
    """Set a new password for an existing mailbox."""
    email = args.email.strip().lower()
    mailbox = db.scalar(select(Mailbox).where(Mailbox.email == email))
    if mailbox is None:
        print(f"error: mailbox {email} does not exist", file=sys.stderr)
        return 1
    mailbox.password = hash_mailbox_password(args.password)
    mailbox.updated_at = utcnow_naive()
    audit.record(
        db,
        action=audit.ACTION_MAILBOX_PASSWORD,
        entity="mailbox",
        entity_id=mailbox.id,
        details={"email": email, "source": "cli"},
        user_agent=USER_AGENT,
    )
    db.commit()
    print(f"password updated: {mailbox.email}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="MailPoint admin panel command line tools",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_admin = subparsers.add_parser(
        "create-admin",
        help="create a panel administrator or reset password/role (idempotent)",
    )
    p_admin.add_argument("--email", required=True, help="administrator email")
    p_admin.add_argument("--password", required=True, help="administrator password")
    p_admin.add_argument(
        "--role",
        choices=["superadmin", "admin", "viewer"],
        default="superadmin",
        help="role (default: superadmin)",
    )
    p_admin.set_defaults(func=cmd_create_admin)

    p_dkim = subparsers.add_parser(
        "dkim-generate",
        help="generate a DKIM key pair for a domain and print the DNS TXT record",
    )
    p_dkim.add_argument("--domain", required=True, help="domain name")
    p_dkim.add_argument("--selector", default=None, help="DKIM selector")
    p_dkim.add_argument("--bits", type=int, default=None, choices=[1024, 2048, 4096], help="key size")
    p_dkim.set_defaults(func=cmd_dkim_generate)

    p_pass = subparsers.add_parser(
        "mailbox-password",
        help="set a new password for a mailbox",
    )
    p_pass.add_argument("--email", required=True, help="mailbox email")
    p_pass.add_argument("--password", required=True, help="new password")
    p_pass.set_defaults(func=cmd_mailbox_password)

    p_map = subparsers.add_parser(
        "dkim-map-refresh",
        help="republish rspamd selectors.map (no key generation)",
    )
    p_map.set_defaults(func=cmd_dkim_map_refresh)

    p_sync = subparsers.add_parser(
        "acme-sync",
        help="republish the TLS certificate name list (no domain changes)",
    )
    p_sync.set_defaults(func=cmd_acme_sync)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    _setup_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    db = get_session_factory()()
    try:
        return int(args.func(db, args))
    except Exception:
        logger.exception("CLI command failed")
        print("error: command failed, see logs above", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
