"""Virtual domain management and per-domain DNS verification."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.db import get_db
from app.models import Alias, DkimKey, Domain, Mailbox
from app.security.sessions import SessionData
from app.schemas import DNSResponse, DomainCreate, DomainOut, DomainTlsStatus, DomainUpdate, OkResponse
from app.services import audit
from app.services.dkim import (
    DKIMError,
    refresh_selectors_map,
    remove_key_files,
    txt_record_for_public_key,
)
from app.services.dns import check_domain_dns
from app.services.acme_names import AcmeNamesError, sync_acme_names
from app.services.opsbridge import OpsBridgeError, get_ops_bridge
from app.services.tls import build_domain_tls_status

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/domains", tags=["domains"])

MAX_MAILBOXES_CEILING = 100_000
MAX_ALIASES_CEILING = 100_000


def _sync_acme_names(db: Session) -> None:
    """Best-effort: the certificate name list must follow domain changes."""
    try:
        sync_acme_names(db)
    except AcmeNamesError as exc:
        logger.warning("Cannot sync acme names: %s", exc)


def domain_or_404(db: Session, domain_id: int) -> Domain:
    """Load a domain or raise 404."""
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    return domain


def domain_counts(db: Session, domain_id: int) -> tuple[int, int]:
    """Return ``(mailboxes_count, aliases_count)`` for a domain."""
    mailboxes = db.scalar(
        select(func.count()).select_from(Mailbox).where(Mailbox.domain_id == domain_id)
    ) or 0
    aliases = db.scalar(
        select(func.count()).select_from(Alias).where(Alias.domain_id == domain_id)
    ) or 0
    return int(mailboxes), int(aliases)


def _to_out(domain: Domain, mailboxes_count: int = 0, aliases_count: int = 0) -> DomainOut:
    return DomainOut(
        id=domain.id,
        name=domain.name,
        mx_host=domain.mx_host,
        client_host=domain.client_host,
        description=domain.description,
        is_active=bool(domain.is_active),
        quota_bytes=domain.quota_bytes,
        max_mailboxes=domain.max_mailboxes,
        max_aliases=domain.max_aliases,
        mailboxes_count=mailboxes_count,
        aliases_count=aliases_count,
        created_at=domain.created_at,
    )


def _active_dkim(db: Session, domain_id: int) -> DkimKey | None:
    return db.scalar(
        select(DkimKey)
        .where(DkimKey.domain_id == domain_id, DkimKey.is_active.is_(True))
        .order_by(DkimKey.id.desc())
    )


@router.get("", response_model=list[DomainOut])
def list_domains(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> list[DomainOut]:
    """List all virtual domains with mailbox/alias counters."""
    mailboxes_count = (
        select(func.count()).where(Mailbox.domain_id == Domain.id).scalar_subquery()
    )
    aliases_count = (
        select(func.count()).where(Alias.domain_id == Domain.id).scalar_subquery()
    )
    stmt = select(
        Domain,
        mailboxes_count.label("mailboxes_count"),
        aliases_count.label("aliases_count"),
    ).order_by(Domain.name)
    return [
        _to_out(row[0], int(row[1] or 0), int(row[2] or 0))
        for row in db.execute(stmt).all()
    ]


@router.post("", response_model=DomainOut)
def create_domain(
    payload: DomainCreate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> DomainOut:
    """Create a virtual domain."""
    if payload.max_mailboxes > MAX_MAILBOXES_CEILING or payload.max_aliases > MAX_ALIASES_CEILING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Limit value is too large",
        )
    existing = db.scalar(select(Domain).where(Domain.name == payload.name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Domain already exists",
        )
    domain = Domain(**payload.model_dump())
    db.add(domain)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_CREATE,
        admin_id=session.admin_id,
        entity="domain",
        entity_id=domain.id,
        details={"name": domain.name},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    db.refresh(domain)
    _sync_acme_names(db)
    return _to_out(domain)


@router.patch("/{domain_id}", response_model=DomainOut)
def update_domain(
    domain_id: int,
    payload: DomainUpdate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> DomainOut:
    """Update domain settings (the domain name itself is immutable)."""
    domain = domain_or_404(db, domain_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] != domain.name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Domain name cannot be changed",
        )
    data.pop("name", None)
    changed = {key: value for key, value in data.items() if getattr(domain, key) != value}
    for key, value in changed.items():
        setattr(domain, key, value)
    if changed:
        audit.record(
            db,
            action=audit.ACTION_UPDATE,
            admin_id=session.admin_id,
            entity="domain",
            entity_id=domain.id,
            details={"name": domain.name, "fields": sorted(changed)},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
    db.commit()
    db.refresh(domain)
    if "is_active" in changed or "client_host" in changed:
        _sync_acme_names(db)
    mailboxes, aliases = domain_counts(db, domain.id)
    return _to_out(domain, mailboxes, aliases)


@router.delete("/{domain_id}", response_model=OkResponse)
def delete_domain(
    domain_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete a domain together with its mailboxes, aliases and DKIM keys."""
    domain = domain_or_404(db, domain_id)
    name = domain.name
    remove_key_files(name)
    db.delete(domain)
    entry = audit.record(
        db,
        action=audit.ACTION_DELETE,
        admin_id=session.admin_id,
        entity="domain",
        entity_id=domain_id,
        details={"name": name},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()

    # Best-effort purge of the whole mail tree (covers the cascaded mailboxes)
    # and regeneration of the rspamd selector map; the deletion is never rolled
    # back when the bridge is unavailable.
    try:
        get_ops_bridge().purge_domain(name)
        entry.details = {**(entry.details or {}), "purge": "ok"}
    except OpsBridgeError as exc:
        logger.warning("Mail tree purge failed for %s: %s", name, exc)
        entry.details = {**(entry.details or {}), "purge": "failed"}
    db.commit()
    try:
        refresh_selectors_map(db)  # после commit: свежий снимок БД под локом
    except DKIMError as exc:  # pragma: no cover - only on unwritable key dir
        logger.warning("Cannot refresh selectors.map: %s", exc)
    _sync_acme_names(db)
    return OkResponse()


@router.get("/{domain_id}/dns", response_model=DNSResponse)
def domain_dns(
    domain_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> DNSResponse:
    """Verify the DNS records required for mail of this domain."""
    domain = domain_or_404(db, domain_id)
    key = _active_dkim(db, domain.id)
    selector = key.selector if key is not None else None
    txt_record = txt_record_for_public_key(key.public_key) if key is not None else None
    return check_domain_dns(domain.name, selector, txt_record, mx_host=domain.mx_host, client_host=domain.client_host)


@router.get("/{domain_id}/tls", response_model=DomainTlsStatus)
def domain_tls(
    domain_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> DomainTlsStatus:
    """TLS certificate status as it relates to this domain."""
    domain = domain_or_404(db, domain_id)
    return build_domain_tls_status(domain.name, domain.client_host)
