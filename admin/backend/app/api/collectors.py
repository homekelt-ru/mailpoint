"""External mailbox collectors (IMAP/POP3) configured by the panel."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_editor, require_session
from app.collector import request_run
from app.config import get_settings
from app.db import get_db
from app.models import Mailbox, MailCollector, MailCollectorSeen
from app.schemas import CollectorCreate, CollectorOut, CollectorUpdate, OkResponse
from app.security.secrets import encrypt_secret
from app.security.sessions import SessionData
from app.services import audit
from app.utils import utcnow_naive

router = APIRouter(prefix="/collectors", tags=["collectors"])

CREDENTIAL_FIELDS = {"protocol", "host", "port", "username"}
CONNECTION_FIELDS = CREDENTIAL_FIELDS | {"folder"}


def _out(collector: MailCollector, mailbox_email: str) -> CollectorOut:
    return CollectorOut(
        id=collector.id,
        mailbox_id=collector.mailbox_id,
        mailbox_email=mailbox_email,
        label=collector.label,
        protocol=collector.protocol,
        host=collector.host,
        port=collector.port,
        username=collector.username,
        folder=collector.folder,
        delete_after_fetch=bool(collector.delete_after_fetch),
        only_new=bool(collector.only_new),
        is_active=bool(collector.is_active),
        interval_minutes=collector.interval_minutes,
        next_run_at=collector.next_run_at,
        last_run_at=collector.last_run_at,
        last_status=collector.last_status,
        last_error=collector.last_error,
        last_messages=collector.last_messages,
        created_at=collector.created_at,
    )


def _collector_or_404(db: Session, collector_id: int) -> MailCollector:
    collector = db.get(MailCollector, collector_id)
    if collector is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сборщик не найден")
    return collector


def _mailbox_or_404(db: Session, mailbox_id: int) -> Mailbox:
    mailbox = db.get(Mailbox, mailbox_id)
    if mailbox is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Почтовый ящик не найден")
    return mailbox


@router.get("", response_model=list[CollectorOut])
def list_collectors(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> list[CollectorOut]:
    """All collectors with their local mailbox address."""
    rows = db.execute(
        select(MailCollector, Mailbox.email)
        .join(Mailbox, Mailbox.id == MailCollector.mailbox_id)
        .order_by(MailCollector.id)
    ).all()
    return [_out(collector, email) for collector, email in rows]


@router.post("", response_model=CollectorOut)
def create_collector(
    payload: CollectorCreate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_editor()),
    ctx: AuditContext = Depends(audit_context),
) -> CollectorOut:
    mailbox = _mailbox_or_404(db, payload.mailbox_id)
    if mailbox.send_only:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Ящик работает только на отправку и не может принимать собранные письма",
        )
    collector = MailCollector(
        mailbox_id=mailbox.id,
        label=payload.label,
        protocol=payload.protocol,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        password_enc=encrypt_secret(payload.password),
        folder=payload.folder,
        delete_after_fetch=payload.delete_after_fetch,
        only_new=payload.only_new,
        is_active=payload.is_active,
        interval_minutes=payload.interval_minutes,
        next_run_at=utcnow_naive() if payload.is_active else None,
    )
    db.add(collector)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Такой внешний ящик уже добавлен для этого пользователя.",
        ) from exc
    audit.record(
        db,
        action=audit.ACTION_CREATE,
        entity="mail_collector",
        entity_id=collector.id,
        admin_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        details={"mailbox": mailbox.email, "host": collector.host, "username": collector.username},
    )
    db.commit()
    return _out(collector, mailbox.email)


@router.patch("/{collector_id}", response_model=CollectorOut)
def update_collector(
    collector_id: int,
    payload: CollectorUpdate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_editor()),
    ctx: AuditContext = Depends(audit_context),
) -> CollectorOut:
    collector = _collector_or_404(db, collector_id)
    data = payload.model_dump(exclude_unset=True)
    password = data.pop("password", None)
    changed = {key: value for key, value in data.items() if getattr(collector, key) != value}
    if CREDENTIAL_FIELDS & changed.keys() and not password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "При смене сервера, порта, протокола или логина введите пароль заново.",
        )
    reset_cursor = bool(CONNECTION_FIELDS & changed.keys())
    for key, value in changed.items():
        setattr(collector, key, value)
    if password:
        collector.password_enc = encrypt_secret(password)
    if reset_cursor:
        collector.last_uid = 0
        collector.uid_validity = 0
        collector.initialized = False
        db.execute(delete(MailCollectorSeen).where(MailCollectorSeen.collector_id == collector.id))
    if collector.is_active and (reset_cursor or changed.get("is_active") is True or collector.next_run_at is None):
        collector.next_run_at = utcnow_naive()
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Такой внешний ящик уже добавлен для этого пользователя.",
        ) from exc
    audit.record(
        db,
        action=audit.ACTION_UPDATE,
        entity="mail_collector",
        entity_id=collector.id,
        admin_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        details={"fields": sorted(changed), "password_changed": bool(password)},
    )
    db.commit()
    mailbox = _mailbox_or_404(db, collector.mailbox_id)
    return _out(collector, mailbox.email)


@router.delete("/{collector_id}", response_model=OkResponse)
def delete_collector(
    collector_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_editor()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    collector = _collector_or_404(db, collector_id)
    audit.record(
        db,
        action=audit.ACTION_DELETE,
        entity="mail_collector",
        entity_id=collector.id,
        admin_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        details={"host": collector.host, "username": collector.username},
    )
    db.delete(collector)
    db.commit()
    return OkResponse()


@router.post("/{collector_id}/run", response_model=OkResponse)
def run_collector(
    collector_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_editor()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    collector = _collector_or_404(db, collector_id)
    if not collector.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, "Сборщик отключён")
    if not get_settings().collector_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Сборщик почты отключён")
    collector.next_run_at = utcnow_naive()
    collector.last_status = "running"
    collector.last_error = ""
    audit.record(
        db,
        action=audit.ACTION_UPDATE,
        entity="mail_collector",
        entity_id=collector.id,
        admin_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        details={"action": "run"},
    )
    db.commit()
    request_run(collector.id)
    return OkResponse()
