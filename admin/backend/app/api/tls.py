"""Inspect TLS and schedule an idempotent SAN reconciliation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.config import get_settings
from app.db import get_db
from app.schemas import OkResponse, TlsStatus
from app.security.ratelimit import hit_rate_limit
from app.services import audit
from app.services.acme_names import AcmeNamesError, sync_acme_names
from app.security.sessions import SessionData
from app.services.tls import build_tls_status

router = APIRouter(prefix="/tls", tags=["tls"])


@router.get("/status", response_model=TlsStatus)
def tls_status(
    session: SessionData = Depends(require_session()),
) -> TlsStatus:
    """Summarize the certificate served by nginx/postfix/dovecot."""
    return build_tls_status()


@router.post("/reconcile", response_model=OkResponse, status_code=202)
def request_certificate_check(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    if get_settings().tls_mode != "acme":
        raise HTTPException(409, "Автоматический выпуск Let's Encrypt отключён.")
    if not hit_rate_limit("tls-check", "shared", limit=2, window=60):
        raise HTTPException(429, "Проверка уже запрошена. Повторите через минуту.")
    try:
        # Atomic replacement also signals the ACME worker for unchanged names.
        sync_acme_names(db)
    except AcmeNamesError as exc:
        raise HTTPException(503, "Не удалось передать запрос сервису ACME.") from exc
    audit.record(db, action="tls_check", entity="tls", admin_id=session.admin_id,
                 ip=ctx.ip, user_agent=ctx.user_agent)
    db.commit()
    return OkResponse()
