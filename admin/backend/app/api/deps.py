"""Shared FastAPI dependencies (session/role checks, request metadata)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Admin
from app.security.sessions import (
    SessionData,
    destroy_session,
    load_session,
    sid_from_request,
    twofa_pending_expired,
)


@dataclass(frozen=True)
class AuditContext:
    """Request metadata recorded in the audit log."""

    ip: str
    user_agent: str


def audit_context(request: Request) -> AuditContext:
    """Extract client IP (honouring X-Forwarded-For) and user agent."""
    return AuditContext(
        ip=client_ip(request),
        user_agent=user_agent(request),
    )


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.client.host if request.client else "")[:45]


def user_agent(request: Request) -> str:
    return (request.headers.get("user-agent", ""))[:255]


def _authenticate(
    request: Request,
    db: Session,
    *,
    allow_pending: bool = False,
) -> tuple[SessionData, Admin]:
    """Validate the request session against the ``admin`` table.

    A session only counts when the account still exists, is still active and
    still has the role the session was opened with; that way deactivation or a
    role change takes effect immediately and not only after the session TTL.
    """
    session = load_session(request)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    if session.twofa_pending:
        if twofa_pending_expired(session):
            destroy_session(sid_from_request(request))
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Two-factor verification expired",
            )
        if not allow_pending:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="2FA required",
            )
    admin = db.get(Admin, session.admin_id)
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )
    if admin.role != session.role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )
    return session, admin


def require_session(*, allow_pending: bool = False) -> Callable[..., SessionData]:
    """Dependency factory: return the current session or raise 401/403."""

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
    ) -> SessionData:
        session, _admin = _authenticate(request, db, allow_pending=allow_pending)
        return session

    return dependency


def require_superadmin() -> Callable[..., SessionData]:
    """Dependency factory: superadmin role required."""

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
    ) -> SessionData:
        session, _admin = _authenticate(request, db)
        if session.role != "superadmin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return session

    return dependency


def require_editor() -> Callable[..., SessionData]:
    """Dependency factory: admin or superadmin (not viewer)."""

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
    ) -> SessionData:
        session, _admin = _authenticate(request, db)
        if session.role == "viewer":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return session

    return dependency


def require_admin(*, allow_pending: bool = False) -> Callable[..., Admin]:
    """Dependency factory: return the authenticated admin row (panel database)."""

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
    ) -> Admin:
        _session, admin = _authenticate(request, db, allow_pending=allow_pending)
        return admin

    return dependency
