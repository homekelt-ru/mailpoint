"""Security helpers: password hashing (argon2id for admins, bcrypt for mailboxes)."""
from __future__ import annotations

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

# Mailbox password prefix understood by Dovecot ({BLF-CRYPT} = bcrypt).
DOVECOT_BCRYPT_PREFIX = "{BLF-CRYPT}"

_admin_hasher = PasswordHasher(
    type=Type.ID,          # argon2id
    time_cost=3,
    memory_cost=65536,     # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

BCRYPT_ROUNDS = 12


def hash_admin_password(password: str) -> str:
    """Hash a panel administrator password with argon2id."""
    return _admin_hasher.hash(password)


def verify_admin_password(password_hash: str, password: str) -> bool:
    """Verify an administrator password against an argon2id hash."""
    try:
        return _admin_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
        return False


def hash_mailbox_password(password: str) -> str:
    """Hash a mailbox password for Dovecot: ``{BLF-CRYPT}$2y$...``.

    ``bcrypt`` emits the ``$2b$`` prefix; Dovecot expects ``$2y$`` (same
    algorithm and cost, only the version marker differs), so it is rewritten.
    """
    raw = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS))
    return DOVECOT_BCRYPT_PREFIX + raw.decode("ascii").replace("$2b$", "$2y$", 1)


def verify_mailbox_password(stored: str, password: str) -> bool:
    """Verify a mailbox password against a stored ``{BLF-CRYPT}$2y$...`` hash."""
    value = stored.strip()
    if value.upper().startswith(DOVECOT_BCRYPT_PREFIX.upper()):
        value = value[len(DOVECOT_BCRYPT_PREFIX):]
    value = value.strip()
    if value.startswith("$2y$"):
        # python-bcrypt only understands the $2b$ marker for the same algorithm.
        value = "$2b$" + value[len("$2y$"):]
    try:
        return bcrypt.checkpw(password.encode("utf-8"), value.encode("ascii"))
    except ValueError:
        return False
