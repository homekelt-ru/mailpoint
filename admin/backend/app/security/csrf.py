"""Double-submit CSRF protection, bound to the session id.

The CSRF token is an HMAC of the session id keyed with ``SESSION_SECRET``:
it is unpredictable without the secret, verifiable server-side without extra
storage and stable for the lifetime of the session.
"""
from __future__ import annotations

import base64
import hashlib
import hmac

from app.config import get_settings

CSRF_HEADER = "X-CSRF-Token"


def _key_bytes() -> bytes:
    secret = get_settings().session_secret
    if not secret:
        raise RuntimeError("SESSION_SECRET не настроен")
    return secret.encode("utf-8")


def csrf_token_for_sid(sid: str) -> str:
    """Derive the CSRF token for a session id."""
    digest = hmac.new(_key_bytes(), sid.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def verify_csrf(sid: str | None, cookie_token: str | None, header_token: str | None) -> bool:
    """Check the double-submit pair (cookie + header) against the session.

    All three values must be present and equal, compared in constant time.
    """
    if not sid or not cookie_token or not header_token:
        return False
    expected = csrf_token_for_sid(sid)
    return bool(
        hmac.compare_digest(cookie_token, header_token)
        and hmac.compare_digest(header_token, expected)
    )
