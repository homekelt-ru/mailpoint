"""Overview statistics aggregation."""
from __future__ import annotations

import logging
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Admin, Alias, AuditLog, Domain, Mailbox, Quota
from app.schemas import AuditEntry, MailDisk, RecentLogin, StatsOverview
from app.services.opsbridge import OpsBridgeError, get_ops_bridge
from app.services.rspamd import get_rspamd_stats

logger = logging.getLogger(__name__)

RECENT_LIMIT = 10


def _count(db: Session, model: type) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


def _queue_size() -> int:
    try:
        return len(get_ops_bridge().list_queue())
    except OpsBridgeError:
        logger.warning("Ops-bridge unavailable, reporting zero queue size")
        return 0


def _mail_disk() -> MailDisk | None:
    try:
        info = os.statvfs("/mail-storage")
    except OSError:
        return None
    return MailDisk(
        total_bytes=info.f_blocks * info.f_frsize,
        available_bytes=info.f_bavail * info.f_frsize,
        total_inodes=info.f_files,
        available_inodes=info.f_favail,
    )


def _storage_bytes(db: Session) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(Quota.bytes), 0))) or 0)


def _recent_logins(db: Session, limit: int = RECENT_LIMIT) -> list[RecentLogin]:
    stmt = (
        select(AuditLog, Admin.email)
        .join(Admin, Admin.id == AuditLog.admin_id, isouter=True)
        .where(AuditLog.action == "login")
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    return [
        RecentLogin(
            email=row[1] or "",
            at=row[0].created_at,
            ip=row[0].ip or "",
        )
        for row in db.execute(stmt).all()
    ]


def _recent_audit(db: Session, limit: int = RECENT_LIMIT) -> list[AuditEntry]:
    stmt = (
        select(AuditLog, Admin.email)
        .join(Admin, Admin.id == AuditLog.admin_id, isouter=True)
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    return [
        AuditEntry(
            id=row[0].id,
            admin_email=row[1],
            action=row[0].action,
            entity=row[0].entity or "",
            entity_id=row[0].entity_id,
            details=row[0].details,
            ip=row[0].ip or "",
            created_at=row[0].created_at,
        )
        for row in db.execute(stmt).all()
    ]


def build_overview(db: Session) -> StatsOverview:
    """Compose the dashboard overview."""
    return StatsOverview(
        domains=_count(db, Domain),
        mailboxes=_count(db, Mailbox),
        aliases=_count(db, Alias),
        queue_size=_queue_size(),
        rspamd=get_rspamd_stats(),
        storage_bytes=_storage_bytes(db),
        mail_disk=_mail_disk(),
        recent_logins=_recent_logins(db),
        recent_audit=_recent_audit(db),
    )
