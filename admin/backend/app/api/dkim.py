"""DKIM key management (per domain) and key rotation."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session
from app.db import get_db
from app.models import DkimKey, Domain
from app.schemas import DkimCreateRequest, DkimKeyOut, OkResponse
from app.security.sessions import SessionData
from app.services import audit
from app.services.dkim import (
    DKIMError,
    generate_keypair,
    key_file_path,
    next_rotation_selector,
    refresh_selectors_map,
    txt_record_for_public_key,
    write_key_file,
)
from app.services.dns import dkim_txt_published
from app.utils import utcnow_naive

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dkim"])


def _key_out(key: DkimKey) -> DkimKeyOut:
    return DkimKeyOut(
        id=key.id,
        selector=key.selector,
        bits=key.bits,
        is_active=bool(key.is_active),
        created_at=key.created_at,
        rotated_at=key.rotated_at,
        txt_record=txt_record_for_public_key(key.public_key),
    )


def _domain_or_404(db: Session, domain_id: int) -> Domain:
    domain = db.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    return domain


def _refresh_selectors_map(db: Session) -> None:
    """Regenerate rspamd's selectors.map (best effort)."""
    try:
        refresh_selectors_map(db)
    except DKIMError as exc:  # pragma: no cover - only on unwritable key dir
        logger.warning("Cannot refresh selectors.map: %s", exc)


@router.get("/domains/{domain_id}/dkim", response_model=list[DkimKeyOut])
def list_dkim_keys(
    domain_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> list[DkimKeyOut]:
    """List DKIM keys of a domain together with the DNS TXT record body."""
    domain = _domain_or_404(db, domain_id)
    keys = db.scalars(
        select(DkimKey).where(DkimKey.domain_id == domain.id).order_by(DkimKey.id.desc())
    ).all()
    return [_key_out(key) for key in keys]


@router.post("/domains/{domain_id}/dkim", response_model=DkimKeyOut)
def create_dkim_key(
    domain_id: int,
    payload: DkimCreateRequest,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> DkimKeyOut:
    """Generate a DKIM key pair for a domain and store it for rspamd.

    For a domain without an active key the new key becomes active. If another
    key is already signing, the new key is prepared inactive and must be
    activated via ``/activate`` after its TXT record is published in DNS.
    """
    domain = db.scalar(select(Domain).where(Domain.id == domain_id).with_for_update())
    if domain is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    existing = db.scalar(
        select(DkimKey).where(
            DkimKey.domain_id == domain.id, DkimKey.selector == payload.selector
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="DKIM selector already exists for this domain",
        )
    try:
        private_pem, public_pem = generate_keypair(payload.bits)
    except DKIMError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    has_active = db.scalar(
        select(DkimKey.id).where(DkimKey.domain_id == domain.id, DkimKey.is_active.is_(True)).limit(1)
    ) is not None

    key = DkimKey(
        domain_id=domain.id,
        selector=payload.selector,
        algorithm="rsa",
        bits=payload.bits,
        private_key=private_pem,
        public_key=public_pem,
        is_active=not has_active,
    )
    db.add(key)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="DKIM selector already exists for this domain",
        ) from exc
    try:
        write_key_file(domain.name, payload.selector, private_pem)
    except DKIMError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    audit.record(
        db,
        action=audit.ACTION_DKIM_GENERATE,
        admin_id=session.admin_id,
        entity="dkim_key",
        entity_id=key.id,
        details={"domain": domain.name, "selector": key.selector, "bits": key.bits},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    _refresh_selectors_map(db)  # после commit: свежий снимок БД под локом
    db.refresh(key)
    return _key_out(key)


@router.post("/dkim/{key_id}/rotate", response_model=DkimKeyOut)
def rotate_dkim_key(
    key_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> DkimKeyOut:
    """Prepare a DKIM rotation: create a new key pair with a fresh selector.

    The new key starts inactive. The current key keeps signing until the
    administrator publishes the new TXT record and calls ``/activate``, so
    outgoing mail never gets signed with a selector that is not in DNS yet.
    """
    key = db.get(DkimKey, key_id)
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DKIM key not found")
    domain = db.scalar(
        select(Domain).where(Domain.id == key.domain_id).with_for_update()
    )
    if domain is None:  # pragma: no cover - FK guarantees the domain row
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")

    taken = set(
        db.scalars(select(DkimKey.selector).where(DkimKey.domain_id == domain.id)).all()
    )
    new_selector = next_rotation_selector(key.selector, taken)
    try:
        private_pem, public_pem = generate_keypair(key.bits)
    except DKIMError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    key.rotated_at = utcnow_naive()

    new_key = DkimKey(
        domain_id=domain.id,
        selector=new_selector,
        algorithm=key.algorithm,
        bits=key.bits,
        private_key=private_pem,
        public_key=public_pem,
        is_active=False,
    )
    db.add(new_key)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="DKIM selector already exists for this domain",
        ) from exc
    try:
        write_key_file(domain.name, new_selector, private_pem)
    except DKIMError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    audit.record(
        db,
        action=audit.ACTION_DKIM_ROTATE,
        admin_id=session.admin_id,
        entity="dkim_key",
        entity_id=new_key.id,
        details={
            "domain": domain.name,
            "selector": new_key.selector,
            "rotated_key_id": key.id,
            "old_selector": key.selector,
        },
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    _refresh_selectors_map(db)  # после commit: свежий снимок БД под локом
    db.refresh(new_key)
    return _key_out(new_key)


@router.post("/dkim/{key_id}/activate", response_model=DkimKeyOut)
def activate_dkim_key(
    key_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> DkimKeyOut:
    """Activate a prepared DKIM key after its TXT record is visible in DNS."""
    key = db.get(DkimKey, key_id)
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DKIM key not found")
    domain = db.scalar(
        select(Domain).where(Domain.id == key.domain_id).with_for_update()
    )
    if domain is None:  # pragma: no cover - FK guarantees the domain row
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found")
    if not key.is_active:
        txt_record = txt_record_for_public_key(key.public_key)
        if not dkim_txt_published(domain.name, key.selector, txt_record):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"TXT-запись {key.selector}._domainkey.{domain.name} ещё не опубликована "
                    "или не совпадает. Опубликуйте её и повторите активацию."
                ),
            )
        for other in db.scalars(
            select(DkimKey).where(DkimKey.domain_id == domain.id, DkimKey.is_active.is_(True))
        ).all():
            other.is_active = False
        key.is_active = True
        audit.record(
            db,
            action=audit.ACTION_DKIM_ACTIVATE,
            admin_id=session.admin_id,
            entity="dkim_key",
            entity_id=key.id,
            details={"domain": domain.name, "selector": key.selector},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
        _refresh_selectors_map(db)
    db.refresh(key)
    return _key_out(key)


@router.delete("/dkim/{key_id}", response_model=OkResponse)
def delete_dkim_key(
    key_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete a DKIM key and its private key file."""
    key = db.get(DkimKey, key_id)
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DKIM key not found")
    domain = db.get(Domain, key.domain_id)
    if domain is not None:
        try:
            key_file_path(domain.name, key.selector).unlink(missing_ok=True)
        except OSError:
            logger.warning("Cannot remove DKIM key file for %s", domain.name)
    selector = key.selector
    db.delete(key)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_DELETE,
        admin_id=session.admin_id,
        entity="dkim_key",
        entity_id=key_id,
        details={"selector": selector},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    _refresh_selectors_map(db)  # после commit: свежий снимок БД под локом
    return OkResponse()
