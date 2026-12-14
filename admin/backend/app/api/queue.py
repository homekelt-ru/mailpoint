"""Postfix mail queue management through the ops-bridge."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.db import get_db
from app.schemas import OkResponse, QueueItem, QueueResponse
from app.security.sessions import SessionData
from app.services import audit
from app.services.opsbridge import OpsBridgeError, get_ops_bridge

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/queue", tags=["queue"])


@router.get("", response_model=QueueResponse)
def list_queue(
    session: SessionData = Depends(require_session()),
) -> QueueResponse:
    """List messages waiting in the Postfix queue."""
    try:
        items = get_ops_bridge().list_queue()
    except OpsBridgeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    queue_items = [QueueItem.model_validate(item) for item in items]
    return QueueResponse(items=queue_items, total=len(queue_items))


@router.post("/flush", response_model=OkResponse)
def flush_queue(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Force delivery of all queued messages."""
    try:
        get_ops_bridge().flush_queue()
    except OpsBridgeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    audit.record(
        db,
        action=audit.ACTION_QUEUE_FLUSH,
        admin_id=session.admin_id,
        entity="queue",
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()


@router.delete("/{item_id}", response_model=OkResponse)
def delete_queue_item(
    item_id: str,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete one message from the queue."""
    try:
        get_ops_bridge().delete_item(item_id)
    except OpsBridgeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    audit.record(
        db,
        action=audit.ACTION_QUEUE_DELETE,
        admin_id=session.admin_id,
        entity="queue",
        details={"item_id": item_id},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()
