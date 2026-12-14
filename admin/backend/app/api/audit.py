"""Audit log reading."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_session
from app.db import get_db
from app.models import Admin, AuditLog
from app.schemas import AuditEntry, AuditResponse
from app.security.sessions import SessionData

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditResponse)
def list_audit(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> AuditResponse:
    """List audit log entries (newest first)."""
    total = int(db.scalar(select(func.count()).select_from(AuditLog)) or 0)
    stmt = (
        select(AuditLog, Admin.email)
        .join(Admin, Admin.id == AuditLog.admin_id, isouter=True)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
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
    return AuditResponse(items=items, total=total)
