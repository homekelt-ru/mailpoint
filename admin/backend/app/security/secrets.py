"""Symmetric encryption for credentials stored in the panel database."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class SecretError(RuntimeError):
    """The stored secret cannot be decrypted."""


def _fernet() -> Fernet:
    secret = get_settings().collector_secret or get_settings().session_secret
    if not secret:
        raise SecretError("Не настроен секрет шифрования (COLLECTOR_SECRET)")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise SecretError("Не удалось расшифровать пароль внешнего ящика") from exc
