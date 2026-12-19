"""Audit log writing."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog

# Canonical action names.
ACTION_CREATE = "create"
ACTION_UPDATE = "update"
ACTION_DELETE = "delete"
ACTION_LOGIN = "login"
ACTION_LOGIN_FAILED = "login_failed"
ACTION_LOGOUT = "logout"
ACTION_PASSWORD = "password"
ACTION_MAILBOX_PASSWORD = "mailbox_password"
ACTION_2FA_SETUP = "2fa_setup"
ACTION_2FA_ENABLE = "2fa_enable"
ACTION_SESSION_REVOKE = "session_revoke"
ACTION_QUEUE_FLUSH = "queue_flush"
ACTION_QUEUE_DELETE = "queue_delete"
ACTION_DKIM_GENERATE = "dkim_generate"
ACTION_DKIM_ROTATE = "dkim_rotate"
ACTION_DKIM_ACTIVATE = "dkim_activate"


def record(
    db: Session,
    *,
    action: str,
    admin_id: int | None = None,
    entity: str = "",
    entity_id: int | None = None,
    details: dict[str, Any] | None = None,
    ip: str = "",
    user_agent: str = "",
) -> AuditLog:
    """Add an audit entry to the current transaction (caller commits)."""
    entry = AuditLog(
        admin_id=admin_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=details,
        ip=(ip or "")[:45],
        user_agent=(user_agent or "")[:255],
    )
    db.add(entry)
    return entry
