"""Authentication endpoints: login, TOTP second factor, password management."""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_admin, require_session
from app.db import get_db
from app.models import Admin
from app.security import passwords, totp
from app.security.ratelimit import hit_rate_limit
from app.security.sessions import (
    SessionData,
    clear_auth_cookies,
    create_session,
    destroy_admin_sessions,
    destroy_session,
    get_redis,
    set_auth_cookies,
    sid_from_request,
    update_request_session,
)
from app.schemas import (
    LoginRequest,
    LoginResponse,
    MeResponse,
    OkResponse,
    PasswordChangeRequest,
    TwoFARequest,
    TwoFASetupRequest,
    TwoFASetupResponse,
)
from app.services import audit
from app.utils import utcnow_naive

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

LOGIN_IP_LIMIT = 10
LOGIN_EMAIL_LIMIT = 5
LOCK_THRESHOLD = 5
LOCK_MINUTES = 15
TOTP_ATTEMPT_LIMIT = 5
# Generated-but-unconfirmed TOTP secrets live only in Redis (short TTL) so a
# running 2FA setup cannot replace the secret still used at login.
TWOFA_SETUP_KEY_PREFIX = "twofa_setup:"
TWOFA_SETUP_TTL_SECONDS = 15 * 60


def _pending_secret_key(admin_id: int) -> str:
    return TWOFA_SETUP_KEY_PREFIX + str(admin_id)


def _enforce_totp_limits(admin: Admin) -> None:
    """Brute-force protection for TOTP codes: 5 attempts/min and account lock."""
    if not hit_rate_limit("twofa", str(admin.id), TOTP_ATTEMPT_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many two-factor attempts",
        )
    if admin.locked_until is not None and admin.locked_until > utcnow_naive():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is temporarily locked",
        )


def _register_failed_totp(db: Session, admin: Admin, ctx: AuditContext, reason: str) -> None:
    """Count a wrong TOTP code; lock the account like a password brute force."""
    admin.failed_logins = (admin.failed_logins or 0) + 1
    if admin.failed_logins >= LOCK_THRESHOLD:
        admin.locked_until = utcnow_naive() + timedelta(minutes=LOCK_MINUTES)
    audit.record(
        db,
        action=audit.ACTION_LOGIN_FAILED,
        admin_id=admin.id,
        entity="admin",
        entity_id=admin.id,
        details={"reason": reason},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    ctx: AuditContext = Depends(audit_context),
) -> LoginResponse:
    """Verify credentials and open a session (optionally pending 2FA)."""
    email = str(payload.email).lower()
    if not hit_rate_limit("login_ip", ctx.ip, LOGIN_IP_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts",
        )
    if not hit_rate_limit("login_email", email, LOGIN_EMAIL_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts",
        )

    admin = db.scalar(select(Admin).where(Admin.email == email))
    now = utcnow_naive()

    if admin is None or not admin.is_active:
        audit.record(
            db,
            action=audit.ACTION_LOGIN_FAILED,
            entity="admin",
            details={"email": email, "reason": "unknown or disabled account"},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if admin.locked_until is not None and admin.locked_until > now:
        audit.record(
            db,
            action=audit.ACTION_LOGIN_FAILED,
            admin_id=admin.id,
            entity="admin",
            entity_id=admin.id,
            details={"email": email, "reason": "account locked"},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is temporarily locked",
        )

    if not passwords.verify_admin_password(admin.password_hash, payload.password):
        admin.failed_logins = (admin.failed_logins or 0) + 1
        if admin.failed_logins >= LOCK_THRESHOLD:
            admin.locked_until = now + timedelta(minutes=LOCK_MINUTES)
        audit.record(
            db,
            action=audit.ACTION_LOGIN_FAILED,
            admin_id=admin.id,
            entity="admin",
            entity_id=admin.id,
            details={"email": email, "reason": "invalid password"},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    # Success: reset the failure counter and open the session.
    admin.failed_logins = 0
    admin.locked_until = None
    admin.last_login_at = now
    twofa_required = bool(admin.totp_enabled and admin.totp_secret)
    sid, _session = create_session(
        admin_id=admin.id,
        role=admin.role,
        twofa_pending=twofa_required,
    )
    set_auth_cookies(response, sid)
    audit.record(
        db,
        action=audit.ACTION_LOGIN,
        admin_id=admin.id,
        entity="admin",
        entity_id=admin.id,
        details={"email": email, "twofa_required": twofa_required},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return LoginResponse(twofa_required=twofa_required)


@router.post("/twofa", response_model=OkResponse)
def verify_twofa(
    payload: TwoFARequest,
    request: Request,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session(allow_pending=True)),
    admin: Admin = Depends(require_admin(allow_pending=True)),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Confirm the TOTP code for a login that requires a second factor."""
    if not session.twofa_pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Two-factor verification is not pending",
        )
    _enforce_totp_limits(admin)
    if not admin.totp_enabled or not admin.totp_secret:
        session.twofa_pending = False
        session.twofa_pending_until = None
        update_request_session(request, session)
        return OkResponse()
    if not totp.verify_code(admin.totp_secret, payload.code):
        _register_failed_totp(db, admin, ctx, "invalid 2fa code")
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid two-factor code",
        )
    admin.failed_logins = 0
    admin.locked_until = None
    session.twofa_pending = False
    session.twofa_pending_until = None
    update_request_session(request, session)
    db.commit()
    return OkResponse()


@router.post("/logout", response_model=OkResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session(allow_pending=True)),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Terminate the current session and clear auth cookies."""
    destroy_session(sid_from_request(request))
    clear_auth_cookies(response)
    audit.record(
        db,
        action=audit.ACTION_LOGOUT,
        admin_id=session.admin_id,
        entity="admin",
        entity_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()


@router.get("/me", response_model=None)
def me(
    session: SessionData = Depends(require_session(allow_pending=True)),
    admin: Admin = Depends(require_admin(allow_pending=True)),
) -> MeResponse | dict[str, bool]:
    """Return the identity of the authenticated administrator.

    A session that still waits for its second factor only learns that the
    second factor is required — no account data is exposed to it.
    """
    if session.twofa_pending:
        return {"twofa_required": True}
    return MeResponse(
        id=admin.id,
        email=admin.email,
        role=admin.role,  # type: ignore[arg-type]
        totp_enabled=bool(admin.totp_enabled),
    )


@router.post("/twofa/setup", response_model=TwoFASetupResponse)
def twofa_setup(
    payload: TwoFASetupRequest | None = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin()),
    ctx: AuditContext = Depends(audit_context),
) -> TwoFASetupResponse:
    """Generate a new TOTP secret (must be confirmed with /auth/twofa/enable).

    Re-running the setup while 2FA is already enabled requires confirmation
    with the current password.  The new secret is only staged and takes effect
    once it has been confirmed through ``/auth/twofa/enable``.
    """
    if admin.totp_enabled:
        confirmed = (
            payload is not None
            and payload.password
            and passwords.verify_admin_password(admin.password_hash, payload.password)
        )
        if not payload or not payload.password:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Password confirmation required",
            )
        if not confirmed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Password confirmation failed",
            )
    secret = totp.generate_secret()
    get_redis().setex(
        _pending_secret_key(admin.id), TWOFA_SETUP_TTL_SECONDS, secret
    )
    audit.record(
        db,
        action=audit.ACTION_2FA_SETUP,
        admin_id=admin.id,
        entity="admin",
        entity_id=admin.id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return TwoFASetupResponse(
        secret=secret,
        otpauth_url=totp.build_otpauth_url(admin.email, secret),
    )


@router.post("/twofa/enable", response_model=OkResponse)
def twofa_enable(
    payload: TwoFARequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
    admin: Admin = Depends(require_admin()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Confirm the TOTP secret with a code and switch 2FA on."""
    staged = get_redis().get(_pending_secret_key(admin.id))
    secret = staged or admin.totp_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Two-factor authentication is not set up",
        )
    _enforce_totp_limits(admin)
    if not totp.verify_code(secret, payload.code):
        _register_failed_totp(db, admin, ctx, "invalid 2fa code")
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid two-factor code",
        )
    if staged:
        admin.totp_secret = staged
        get_redis().delete(_pending_secret_key(admin.id))
    admin.totp_enabled = True
    admin.failed_logins = 0
    admin.locked_until = None

    # Rotate the session id (session fixation) and revoke every other session.
    destroy_admin_sessions(admin.id)
    new_sid, _data = create_session(admin_id=admin.id, role=admin.role)
    set_auth_cookies(response, new_sid)
    audit.record(
        db,
        action=audit.ACTION_2FA_ENABLE,
        admin_id=admin.id,
        entity="admin",
        entity_id=admin.id,
        details={"sessions_revoked": True, "sid_rotated": True},
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    return OkResponse()


@router.post("/password", response_model=OkResponse)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Change the password of the authenticated administrator."""
    if not passwords.verify_admin_password(admin.password_hash, payload.old_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if payload.new_password == payload.old_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current one",
        )
    admin.password_hash = passwords.hash_admin_password(payload.new_password)
    audit.record(
        db,
        action=audit.ACTION_PASSWORD,
        admin_id=admin.id,
        entity="admin",
        entity_id=admin.id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    db.commit()
    # Every other session of this account is revoked (the current one stays).
    revoked = destroy_admin_sessions(admin.id, keep_sid=sid_from_request(request))
    if revoked:
        audit.record(
            db,
            action=audit.ACTION_SESSION_REVOKE,
            admin_id=admin.id,
            entity="admin",
            entity_id=admin.id,
            details={"reason": "password", "revoked": revoked},
            ip=ctx.ip,
            user_agent=ctx.user_agent,
        )
        db.commit()
    return OkResponse()
