"""Mailbox (virtual mailbox) management."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.config import get_settings
from app.db import get_db
from app.models import Domain, Mailbox, Quota
from app.schemas import (
    MailboxConnection,
    MailboxCreate,
    MailboxListResponse,
    MailboxOut,
    MailboxPasswordRequest,
    MailboxUpdate,
    OkResponse,
)
from app.security.passwords import hash_mailbox_password
from app.security.sessions import SessionData
from app.services import audit
from app.services.opsbridge import OpsBridgeError, get_ops_bridge
from app.utils import utcnow_naive

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mailboxes", tags=["mailboxes"])


def _to_out(mailbox: Mailbox, used_bytes: int = 0, used_messages: int = 0) -> MailboxOut:
    return MailboxOut(
        id=mailbox.id,
        domain_id=mailbox.domain_id,
        local_part=mailbox.local_part,
        email=mailbox.email,
        quota_bytes=mailbox.quota_bytes,
        is_active=bool(mailbox.is_active),
        send_only=bool(mailbox.send_only),
        created_at=mailbox.created_at,
        updated_at=mailbox.updated_at,
        last_login_at=mailbox.last_login_at,
        quota_used_bytes=used_bytes,
        quota_used_messages=used_messages,
    )


def _mailbox_or_404(db: Session, mailbox_id: int) -> Mailbox:
    mailbox = db.get(Mailbox, mailbox_id)
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")
    return mailbox


def _domain_or_404(db: Session, domain_id: int) -> Domain:
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    return domain


@router.get("", response_model=MailboxListResponse)
def list_mailboxes(
    domain_id: int | None = Query(default=None, ge=1),
    q: str = Query(default="", max_length=255),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> MailboxListResponse:
    """List mailboxes with current quota usage."""
    conditions = []
    if domain_id is not None:
        conditions.append(Mailbox.domain_id == domain_id)
    needle = q.strip().lower()
    if needle:
        conditions.append(Mailbox.email.ilike(f"%{needle}%"))

    total = db.scalar(
        select(func.count()).select_from(Mailbox).where(*conditions)
    ) or 0
    stmt = (
        select(Mailbox, Quota.bytes, Quota.messages)
        .join(Quota, Quota.username == Mailbox.email, isouter=True)
        .where(*conditions)
        .order_by(Mailbox.email)
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(stmt).all()
    items = [
        _to_out(row[0], int(row[1] or 0), int(row[2] or 0))
        for row in rows
    ]
    return MailboxListResponse(items=items, total=int(total))


@router.get("/{mailbox_id}/connection", response_model=MailboxConnection)
def mailbox_connection(
    mailbox_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> MailboxConnection:
    """Return ready-to-use IMAP/POP3/SMTP settings for this mailbox."""
    mailbox = _mailbox_or_404(db, mailbox_id)
    domain = _domain_or_404(db, mailbox.domain_id)
    settings = get_settings()
    host = domain.client_host or settings.mail_hostname
    return MailboxConnection(
        email=mailbox.email,
        username=mailbox.email,
        imap_host=host,
        pop3_host=host,
        smtp_host=host,
        webmail_url=f"https://{settings.mail_hostname}/",
    )


@router.post("", response_model=MailboxOut)
def create_mailbox(
    payload: MailboxCreate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> MailboxOut:
    """Create a mailbox: ``<local_part>@<domain>``."""
    domain = _domain_or_404(db, payload.domain_id)
    if domain.max_mailboxes > 0:
        used = db.scalar(
            select(func.count()).select_from(Mailbox).where(Mailbox.domain_id == domain.id)
        ) or 0
        if int(used) >= domain.max_mailboxes:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mailbox limit for the domain is reached",
            )

    email = f"{payload.local_part}@{domain.name}"
    existing = db.scalar(select(Mailbox).where(Mailbox.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mailbox already exists",
        )

    mailbox = Mailbox(
        domain_id=domain.id,
        local_part=payload.local_part,
        email=email,
        password=hash_mailbox_password(payload.password),
        quota_bytes=payload.quota_bytes if payload.quota_bytes is not None else domain.quota_bytes,
        is_active=payload.is_active,
        send_only=payload.send_only,
    )
    db.add(mailbox)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_CREATE,
        admin_id=session.admin_id,
        entity="mailbox",
        entity_id=mailbox.id,
        details={"email": mailbox.email},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    db.refresh(mailbox)
    return _to_out(mailbox)


@router.patch("/{mailbox_id}", response_model=MailboxOut)
def update_mailbox(
    mailbox_id: int,
    payload: MailboxUpdate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> MailboxOut:
    """Update mailbox settings (address and password are handled separately)."""
    mailbox = _mailbox_or_404(db, mailbox_id)
    data = payload.model_dump(exclude_unset=True)

    if "local_part" in data and data["local_part"] != mailbox.local_part:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mailbox address cannot be changed",
        )
    if "email" in data and data["email"] != mailbox.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mailbox address cannot be changed",
        )
    data.pop("local_part", None)
    data.pop("email", None)

    changed = {key: value for key, value in data.items() if getattr(mailbox, key) != value}
    for key, value in changed.items():
        setattr(mailbox, key, value)
    if changed:
        audit.record(
            db,
            action=audit.ACTION_UPDATE,
            admin_id=session.admin_id,
            entity="mailbox",
            entity_id=mailbox.id,
            details={"email": mailbox.email, "fields": sorted(changed)},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
    db.commit()
    db.refresh(mailbox)
    quota = db.get(Quota, mailbox.email)
    return _to_out(
        mailbox,
        int(quota.bytes) if quota else 0,
        int(quota.messages) if quota else 0,
    )


@router.post("/{mailbox_id}/password", response_model=OkResponse)
def set_mailbox_password(
    mailbox_id: int,
    payload: MailboxPasswordRequest,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Set a new password for a mailbox."""
    mailbox = _mailbox_or_404(db, mailbox_id)
    mailbox.password = hash_mailbox_password(payload.password)
    mailbox.updated_at = utcnow_naive()
    audit.record(
        db,
        action=audit.ACTION_MAILBOX_PASSWORD,
        admin_id=session.admin_id,
        entity="mailbox",
        entity_id=mailbox.id,
        details={"email": mailbox.email},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()


@router.delete("/{mailbox_id}", response_model=OkResponse)
def delete_mailbox(
    mailbox_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete a mailbox and its quota row, then purge its Maildir (best effort)."""
    mailbox = _mailbox_or_404(db, mailbox_id)
    email = mailbox.email
    quota = db.get(Quota, email)
    if quota is not None:
        db.delete(quota)
    db.delete(mailbox)
    entry = audit.record(
        db,
        action=audit.ACTION_DELETE,
        admin_id=session.admin_id,
        entity="mailbox",
        entity_id=mailbox_id,
        details={"email": email},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()

    # Best-effort Maildir purge through the ops-bridge; a bridge failure never
    # rolls back the deletion but is recorded in the audit trail.
    try:
        get_ops_bridge().purge_mailbox(email)
        entry.details = {**(entry.details or {}), "purge": "ok"}
    except OpsBridgeError as exc:
        logger.warning("Maildir purge failed for %s: %s", email, exc)
        entry.details = {**(entry.details or {}), "purge": "failed"}
    db.commit()
    return OkResponse()
