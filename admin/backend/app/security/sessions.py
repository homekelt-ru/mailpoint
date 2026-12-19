"""Server-side sessions in Redis and session cookie handling."""
from __future__ import annotations

import json
import logging
import secrets
import time
from typing import Any

import redis
from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.responses import Response

from app.config import get_settings
from app.security.csrf import csrf_token_for_sid

logger = logging.getLogger(__name__)

SESSION_COOKIE = "mp_session"
CSRF_COOKIE = "mp_csrf"
SESSION_KEY_PREFIX = "session:"
SESSION_INDEX_PREFIX = "admin_sessions:"
# A session that is waiting for its second factor is short-lived.
TWOFA_PENDING_TTL_SECONDS = 5 * 60

# Single shared redis client; replaceable in tests via ``set_redis_client``.
_client: redis.Redis | None = None


class SessionData(BaseModel):
    """Payload stored in Redis under ``session:<sid>``."""

    admin_id: int
    role: str
    twofa_pending: bool = False
    # Epoch deadline of a pending 2FA step (``twofa_pending`` sessions only).
    twofa_pending_until: float | None = None


def get_redis() -> redis.Redis:
    """Return the lazily created Redis client."""
    global _client
    if _client is None:
        _client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _client


def set_redis_client(client: Any) -> None:
    """Install a custom Redis client (used by the test-suite)."""
    global _client
    _client = client


def _key(sid: str) -> str:
    return SESSION_KEY_PREFIX + sid


def _index_key(admin_id: int) -> str:
    return SESSION_INDEX_PREFIX + str(admin_id)


def twofa_pending_expired(data: SessionData) -> bool:
    """True when a pending 2FA session has passed its short deadline."""
    if not data.twofa_pending:
        return False
    return data.twofa_pending_until is None or data.twofa_pending_until < time.time()


def create_session(admin_id: int, role: str, twofa_pending: bool = False) -> tuple[str, SessionData]:
    """Create a new session, returns ``(sid, SessionData)``.

    A session that still waits for its second factor only lives for
    ``TWOFA_PENDING_TTL_SECONDS``.
    """
    sid = secrets.token_urlsafe(32)
    data = SessionData(admin_id=admin_id, role=role, twofa_pending=twofa_pending)
    if twofa_pending:
        data.twofa_pending_until = time.time() + TWOFA_PENDING_TTL_SECONDS
    save_session(sid, data)
    return sid, data


def save_session(sid: str, data: SessionData) -> None:
    """Persist session data and track the sid in the per-admin session index."""
    ttl = get_settings().session_ttl_seconds
    if data.twofa_pending and data.twofa_pending_until is not None:
        ttl = max(1, min(ttl, int(data.twofa_pending_until - time.time())))
    client = get_redis()
    client.setex(_key(sid), ttl, data.model_dump_json())
    # Keep the revocation index in sync with the session TTL.
    index = _index_key(data.admin_id)
    client.sadd(index, sid)
    client.expire(index, get_settings().session_ttl_seconds)


def get_session(sid: str | None) -> SessionData | None:
    """Load session data by sid; ``None`` when absent or unreadable."""
    if not sid:
        return None
    raw = get_redis().get(_key(sid))
    if not raw:
        return None
    try:
        return SessionData.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        logger.warning("Unreadable session payload dropped (sid prefix=%s..)", sid[:6])
        destroy_session(sid)
        return None


def destroy_session(sid: str | None) -> None:
    """Remove a session from Redis (and from the per-admin session index)."""
    if not sid:
        return
    client = get_redis()
    raw = client.get(_key(sid))
    if raw:
        try:
            admin_id = json.loads(raw).get("admin_id")
        except ValueError:
            admin_id = None
        if isinstance(admin_id, int):
            client.srem(_index_key(admin_id), sid)
    client.delete(_key(sid))


def destroy_admin_sessions(admin_id: int, keep_sid: str | None = None) -> int:
    """Revoke every session of an admin; returns the number of removed sessions.

    ``keep_sid`` may be used to preserve the session of the current request
    (self-service password change), it is revoked too when omitted.
    """
    client = get_redis()
    index = _index_key(admin_id)
    revoked = 0
    for sid in client.smembers(index):
        if keep_sid is not None and sid == keep_sid:
            continue
        client.delete(_key(sid))
        client.srem(index, sid)
        revoked += 1
    return revoked


def sid_from_request(request: Request) -> str | None:
    """Extract the session id from the request cookie."""
    return request.cookies.get(SESSION_COOKIE) or None


def load_session(request: Request) -> SessionData | None:
    """Load the session referenced by the request cookie."""
    return get_session(sid_from_request(request))


def update_request_session(request: Request, data: SessionData) -> None:
    """Persist modified session data for the session of this request."""
    sid = sid_from_request(request)
    if sid:
        save_session(sid, data)


def set_auth_cookies(response: Response, sid: str) -> None:
    """Attach the session (HttpOnly) and CSRF (readable) cookies."""
    settings = get_settings()
    # Миграция со старой версии: удаляем cookies с Path=/ до установки новых.
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", samesite="lax", secure=True)
    response.set_cookie(
        SESSION_COOKIE,
        sid,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=True,
        path="/admin",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token_for_sid(sid),
        max_age=settings.session_ttl_seconds,
        httponly=False,
        samesite="lax",
        secure=True,
        path="/admin",
    )


def clear_auth_cookies(response: Response) -> None:
    """Remove both auth cookies (including legacy Path=/ variants)."""
    for path in ("/admin", "/"):
        response.delete_cookie(SESSION_COOKIE, path=path, samesite="lax", secure=True)
        response.delete_cookie(CSRF_COOKIE, path=path, samesite="lax", secure=True)
