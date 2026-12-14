"""Panel administrator management (superadmin only)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_superadmin
from app.db import get_db
from app.models import Admin
from app.schemas import AdminCreate, AdminOut, AdminUpdate, OkResponse
from app.security.passwords import hash_admin_password
from app.security.sessions import SessionData, destroy_admin_sessions, sid_from_request
from app.services import audit

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admins",
    tags=["admins"],
    dependencies=[Depends(require_superadmin())],
)


def _to_out(admin: Admin) -> AdminOut:
    return AdminOut(
        id=admin.id,
        email=admin.email,
        role=admin.role,  # type: ignore[arg-type]
        is_active=bool(admin.is_active),
        totp_enabled=bool(admin.totp_enabled),
        created_at=admin.created_at,
        last_login_at=admin.last_login_at,
    )


def _admin_or_404(db: Session, admin_id: int) -> Admin:
    admin = db.get(Admin, admin_id)
    if admin is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Administrator not found")
    return admin


@router.get("", response_model=list[AdminOut])
def list_admins(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_superadmin()),
) -> list[AdminOut]:
    """List panel administrators."""
    admins = db.scalars(select(Admin).order_by(Admin.email)).all()
    return [_to_out(admin) for admin in admins]


@router.post("", response_model=AdminOut)
def create_admin(
    payload: AdminCreate,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_superadmin()),
    ctx: AuditContext = Depends(audit_context),
) -> AdminOut:
    """Create a panel administrator."""
    email = str(payload.email).lower()
    existing = db.scalar(select(Admin).where(Admin.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Administrator already exists",
        )
    admin = Admin(
        email=email,
        password_hash=hash_admin_password(payload.password),
        role=payload.role,
    )
    db.add(admin)
    db.flush()
    audit.record(
        db,
        action=audit.ACTION_CREATE,
        admin_id=session.admin_id,
        entity="admin",
        entity_id=admin.id,
        details={"email": admin.email, "role": admin.role},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    db.refresh(admin)
    return _to_out(admin)


@router.patch("/{admin_id}", response_model=AdminOut)
def update_admin(
    admin_id: int,
    payload: AdminUpdate,
    request: Request,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_superadmin()),
    ctx: AuditContext = Depends(audit_context),
) -> AdminOut:
    """Update role, activity, email or password of an administrator."""
    admin = _admin_or_404(db, admin_id)
    data = payload.model_dump(exclude_unset=True)
    revocation_reasons: list[str] = []

    if "email" in data and data["email"] is not None:
        email = str(data["email"]).lower()
        clash = db.scalar(select(Admin).where(Admin.email == email, Admin.id != admin.id))
        if clash is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Administrator already exists",
            )
        admin.email = email

    if "password" in data and data["password"]:
        admin.password_hash = hash_admin_password(data["password"])
        # A password change must not keep a stale lock around.
        admin.failed_logins = 0
        admin.locked_until = None
        revocation_reasons.append("password")

    if "role" in data and data["role"] is not None:
        if admin.id == session.admin_id and data["role"] != "superadmin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change your own role",
            )
        if admin.role != data["role"]:
            revocation_reasons.append("role")
        admin.role = data["role"]

    if "is_active" in data and data["is_active"] is not None:
        if admin.id == session.admin_id and not data["is_active"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate your own account",
            )
        if bool(admin.is_active) != bool(data["is_active"]):
            revocation_reasons.append("is_active")
        admin.is_active = data["is_active"]

    audit.record(
        db,
        action=audit.ACTION_UPDATE,
        admin_id=session.admin_id,
        entity="admin",
        entity_id=admin.id,
        details={"email": admin.email, "fields": sorted(data)},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    db.refresh(admin)

    if revocation_reasons:
        # Credentials/permissions changed: every session of the target is
        # revoked (the actor's own session is kept on a self password change).
        keep_sid = sid_from_request(request) if admin.id == session.admin_id else None
        revoked = destroy_admin_sessions(admin.id, keep_sid=keep_sid)
        if revoked:
            audit.record(
                db,
                action=audit.ACTION_SESSION_REVOKE,
                admin_id=session.admin_id,
                entity="admin",
                entity_id=admin.id,
                details={"reason": revocation_reasons, "revoked": revoked},
                ip=ctx.ip,
                user_agent=ctx.user_agent,
            )
            db.commit()
    return _to_out(admin)


@router.delete("/{admin_id}", response_model=OkResponse)
def delete_admin(
    admin_id: int,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_superadmin()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Delete a panel administrator."""
    admin = _admin_or_404(db, admin_id)
    if admin.id == session.admin_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete your own account",
        )
    email = admin.email
    db.delete(admin)
    audit.record(
        db,
        action=audit.ACTION_DELETE,
        admin_id=session.admin_id,
        entity="admin",
        entity_id=admin_id,
        details={"email": email},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    revoked = destroy_admin_sessions(admin_id)
    if revoked:
        audit.record(
            db,
            action=audit.ACTION_SESSION_REVOKE,
            admin_id=session.admin_id,
            entity="admin",
            entity_id=admin_id,
            details={"reason": "deleted", "revoked": revoked},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
    return OkResponse()
