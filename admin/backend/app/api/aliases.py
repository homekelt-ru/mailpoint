"""Alias management (forwardings, catch-alls)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.db import get_db
from app.models import Alias, Domain
from app.schemas import AliasCreate, AliasListResponse, AliasOut, AliasUpdate, OkResponse
from app.security.sessions import SessionData
from app.services import audit

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/aliases", tags=["aliases"])

MAX_ALIASES_CEILING = 100_000


def _to_out(alias: Alias) -> AliasOut:
    return AliasOut(
        id=alias.id,
        domain_id=alias.domain_id,
        source=alias.source,
        destination=alias.destination,
        is_active=bool(alias.is_active),
        created_at=alias.created_at,
    )


def _alias_or_404(db: Session, alias_id: int) -> Alias:
    alias = db.get(Alias, alias_id)
    if alias is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alias not found")
    return alias


def _domain_or_404(db: Session, domain_id: int) -> Domain:
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    return domain


def _validate_source_domain(source: str, domain: Domain) -> None:
    expected = domain.name.lower()
    if source.startswith("@"):
        valid = source == f"@{expected}"
    else:
        local, sep, source_domain = source.rpartition("@")
        valid = bool(sep and local and source_domain == expected)
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alias source must belong to the selected domain",
        )


@router.get("", response_model=AliasListResponse)
def list_aliases(
    domain_id: int | None = Query(default=None, ge=1),
    q: str = Query(default="", max_length=255),
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> AliasListResponse:
    """List aliases, optionally filtered by domain and substring."""
    conditions = []
    if domain_id is not None:
        conditions.append(Alias.domain_id == domain_id)
    needle = q.strip().lower()
    if needle:
        pattern = f"%{needle}%"
        conditions.append(or_(Alias.source.ilike(pattern), Alias.destination.ilike(pattern)))

    total = db.scalar(select(func.count()).select_from(Alias).where(*conditions)) or 0
    rows = db.scalars(select(Alias).where(*conditions).order_by(Alias.source, Alias.id)).all()
    return AliasListResponse(items=[_to_out(item) for item in rows], total=int(total))


@router.post("", response_model=AliasOut)
def create_alias(
    payload: AliasCreate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> AliasOut:
    """Create an alias: source (email or ``@domain``) -> destination."""
    domain = _domain_or_404(db, payload.domain_id)
    _validate_source_domain(payload.source, domain)
    if domain.max_aliases > 0:
        used = db.scalar(
            select(func.count()).select_from(Alias).where(Alias.domain_id == domain.id)
        ) or 0
        if int(used) >= domain.max_aliases:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Alias limit for the domain is reached",
            )

    existing = db.scalar(
        select(Alias).where(
            Alias.source == payload.source,
            Alias.destination == payload.destination,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Alias already exists",
        )

    alias = Alias(
        domain_id=domain.id,
        source=payload.source,
        destination=payload.destination,
        is_active=payload.is_active,
    )
    db.add(alias)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_CREATE,
        admin_id=session.admin_id,
        entity="alias",
        entity_id=alias.id,
        details={"source": alias.source, "destination": alias.destination},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    db.refresh(alias)
    return _to_out(alias)


@router.patch("/{alias_id}", response_model=AliasOut)
def update_alias(
    alias_id: int,
    payload: AliasUpdate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> AliasOut:
    """Update an alias (the source address is immutable)."""
    alias = _alias_or_404(db, alias_id)
    data = payload.model_dump(exclude_unset=True)
    if "source" in data and data["source"] != alias.source:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alias source cannot be changed",
        )
    data.pop("source", None)

    if "destination" in data and data["destination"] != alias.destination:
        clash = db.scalar(
            select(Alias).where(
                Alias.source == alias.source,
                Alias.destination == data["destination"],
                Alias.id != alias.id,
            )
        )
        if clash is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Alias already exists",
            )

    changed = {key: value for key, value in data.items() if getattr(alias, key) != value}
    for key, value in changed.items():
        setattr(alias, key, value)
    if changed:
        audit.record(
            db,
            action=audit.ACTION_UPDATE,
            admin_id=session.admin_id,
            entity="alias",
            entity_id=alias.id,
            details={"source": alias.source, "fields": sorted(changed)},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
    db.commit()
    db.refresh(alias)
    return _to_out(alias)


@router.delete("/{alias_id}", response_model=OkResponse)
def delete_alias(
    alias_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete an alias."""
    alias = _alias_or_404(db, alias_id)
    details = {"source": alias.source, "destination": alias.destination}
    db.delete(alias)
    audit.record(
        db,
        action=audit.ACTION_DELETE,
        admin_id=session.admin_id,
        entity="alias",
        entity_id=alias_id,
        details=details,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()
