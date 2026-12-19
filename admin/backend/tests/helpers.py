"""Test helpers: fake Redis and object/API construction shortcuts."""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models import Admin, Domain, Mailbox
from app.security.passwords import hash_admin_password, hash_mailbox_password
from app.security.ratelimit import reset_rate_limit

API = "/admin/api"


class FakeRedis:
    """Minimal in-memory stand-in for redis-py (the subset the app uses)."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        return self.store.get(key)

    def set(self, key: str, value: str, ex: int | None = None, **kwargs: object) -> bool:
        self.store[key] = value
        return True

    def setex(self, key: str, ttl: int, value: str) -> bool:
        self.store[key] = value
        return True

    def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if self.store.pop(key, None) is not None:
                removed += 1
            if self.sets.pop(key, None) is not None:
                removed += 1
        return removed

    def incr(self, key: str) -> int:
        value = int(self.store.get(key, "0")) + 1
        self.store[key] = str(value)
        return value

    def expire(self, key: str, ttl: int) -> bool:
        return True

    def exists(self, key: str) -> int:
        return 1 if key in self.store or key in self.sets else 0

    def sadd(self, key: str, *values: str) -> int:
        entries = self.sets.setdefault(key, set())
        added = 0
        for value in values:
            if value not in entries:
                entries.add(value)
                added += 1
        return added

    def srem(self, key: str, *values: str) -> int:
        entries = self.sets.get(key)
        if entries is None:
            return 0
        removed = 0
        for value in values:
            if value in entries:
                entries.discard(value)
                removed += 1
        if not entries:
            self.sets.pop(key, None)
        return removed

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def eval(self, script: str, numkeys: int, *args: str) -> int:
        # Emulation of the atomic TOTP compare-and-set Lua script.
        assert numkeys == 1 and len(args) >= 3
        key, step_raw, ttl_raw = args[0], args[1], args[2]
        with self._lock:
            last = int(self.store.get(key, "-1"))
            step = int(step_raw)
            if step <= last:
                return 0
            self.store[key] = str(step)
            return 1

    def flushall(self) -> None:
        self.store.clear()
        self.sets.clear()


def make_admin(
    db: Session,
    email: str = "admin@example.com",
    password: str = "correct horse battery",
    role: str = "admin",
) -> Admin:
    admin = Admin(email=email, password_hash=hash_admin_password(password), role=role)
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def make_domain(db: Session, name: str = "example.com") -> Domain:
    domain = Domain(name=name, description="", is_active=True)
    db.add(domain)
    db.commit()
    db.refresh(domain)
    return domain


def make_mailbox(
    db: Session,
    domain_id: int,
    local_part: str = "user",
    password: str = "mailpass123",
    email: str | None = None,
) -> Mailbox:
    mailbox = Mailbox(
        domain_id=domain_id,
        local_part=local_part,
        email=email or f"{local_part}@example.com",
        password=hash_mailbox_password(password),
    )
    db.add(mailbox)
    db.commit()
    db.refresh(mailbox)
    return mailbox


def login(client: TestClient, email: str, password: str) -> dict[str, object]:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("mp_csrf")
    assert token, "mp_csrf cookie must be set after login"
    return {"X-CSRF-Token": token}


def clear_login_limits(email: str = "admin@example.com", ip: str = "testclient") -> None:
    """Simulate a fresh rate-limit window (Redis counters expire after 60s)."""
    reset_rate_limit("login_email", f"{email}|{ip}")
    reset_rate_limit("login_email", email)
    reset_rate_limit("login_ip", ip)


def clear_totp_limits(admin_id: int) -> None:
    """Simulate a fresh TOTP rate-limit window for one account."""
    reset_rate_limit("twofa", str(admin_id))


def make_client() -> TestClient:
    """Second client with its own cookie jar (the DB override still applies)."""
    return TestClient(app, base_url="https://testserver")
