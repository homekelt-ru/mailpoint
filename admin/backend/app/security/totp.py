"""TOTP (two-factor authentication) helpers based on pyotp."""
from __future__ import annotations

import hmac
from datetime import datetime, timezone

import pyotp

ISSUER_NAME = "MailPoint"


def generate_secret() -> str:
    """Generate a new base32 TOTP secret."""
    return pyotp.random_base32()


def build_otpauth_url(email: str, secret: str) -> str:
    """Build the otpauth:// provisioning URI for authenticator apps."""
    return pyotp.totp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER_NAME)


def verify_code_step(secret: str, code: str, valid_window: int = 1) -> int | None:
    """Verify a TOTP code and return the matched time step (or None).

    Returning the step lets the caller reject replay of a code that was
    already accepted during its 30-second window.
    """
    if not secret or not code:
        return None
    candidate = code.strip()
    if not candidate:
        return None
    try:
        totp_obj = pyotp.TOTP(secret)
        interval = int(totp_obj.interval or 30)
        current = int(datetime.now(timezone.utc).timestamp() // interval)
        for offset in range(-valid_window, valid_window + 1):
            step = current + offset
            if hmac.compare_digest(totp_obj.at(step * interval), candidate):
                return step
    except Exception:
        return None
    return None


def verify_code(secret: str, code: str) -> bool:
    """Verify a TOTP code (one step of clock drift tolerance)."""
    return verify_code_step(secret, code) is not None
