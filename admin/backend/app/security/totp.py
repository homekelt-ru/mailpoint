"""TOTP (two-factor authentication) helpers based on pyotp."""
from __future__ import annotations

import pyotp

ISSUER_NAME = "MailPoint"


def generate_secret() -> str:
    """Generate a new base32 TOTP secret."""
    return pyotp.random_base32()


def build_otpauth_url(email: str, secret: str) -> str:
    """Build the otpauth:// provisioning URI for authenticator apps."""
    return pyotp.totp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER_NAME)


def verify_code(secret: str, code: str) -> bool:
    """Verify a TOTP code (one step of clock drift tolerance)."""
    if not secret or not code:
        return False
    try:
        return bool(pyotp.TOTP(secret).verify(code.strip(), valid_window=1))
    except Exception:
        return False
