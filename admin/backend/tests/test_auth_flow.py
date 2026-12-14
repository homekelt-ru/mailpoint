"""Authentication flow: login, lockout, rate limits, TOTP 2FA, logout."""
from __future__ import annotations

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Admin, AuditLog
from tests.helpers import API, clear_login_limits, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"


def test_healthz_is_public(client: TestClient) -> None:
    response = client.get(f"{API}/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


def test_me_requires_authentication(client: TestClient) -> None:
    response = client.get(f"{API}/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_login_wrong_password(client: TestClient, db: Session) -> None:
    make_admin(db, email="wrong@example.com", password=PASSWORD)
    response = client.post(
        f"{API}/auth/login",
        json={"email": "wrong@example.com", "password": "not-the-password"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}


def test_login_unknown_account(client: TestClient) -> None:
    response = client.post(
        f"{API}/auth/login",
        json={"email": "ghost@example.com", "password": "whatever123"},
    )
    assert response.status_code == 401


def test_login_me_logout_flow(client: TestClient, db: Session) -> None:
    make_admin(db, email="flow@example.com", password=PASSWORD, role="superadmin")
    result = login(client, "flow@example.com", PASSWORD)
    assert result == {"twofa_required": False}

    assert client.cookies.get("mp_session"), "session cookie must be set"
    assert client.cookies.get("mp_csrf"), "csrf cookie must be set"

    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "flow@example.com"
    assert body["role"] == "superadmin"
    assert body["totp_enabled"] is False

    logout = client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    assert logout.status_code == 200

    after = client.get(f"{API}/auth/me")
    assert after.status_code == 401


def test_account_lock_after_five_failures(client: TestClient, db: Session) -> None:
    email = "locked@example.com"
    make_admin(db, email=email, password=PASSWORD)

    for attempt in range(5):
        clear_login_limits(email)
        response = client.post(
            f"{API}/auth/login",
            json={"email": email, "password": f"wrong-{attempt}"},
        )
        assert response.status_code == 401

    admin = db.scalar(select(Admin).where(Admin.email == email))
    assert admin is not None
    assert admin.failed_logins == 5
    assert admin.locked_until is not None

    clear_login_limits(email)
    response = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 403
    assert response.json() == {"detail": "Account is temporarily locked"}


def test_failed_logins_reset_on_success(client: TestClient, db: Session) -> None:
    email = "reset@example.com"
    make_admin(db, email=email, password=PASSWORD)

    clear_login_limits(email)
    client.post(f"{API}/auth/login", json={"email": email, "password": "wrong"})
    clear_login_limits(email)
    result = login(client, email, PASSWORD)
    assert result == {"twofa_required": False}

    admin = db.scalar(select(Admin).where(Admin.email == email))
    assert admin is not None
    assert admin.failed_logins == 0
    assert admin.locked_until is None


def test_rate_limit_per_ip(client: TestClient) -> None:
    for attempt in range(10):
        response = client.post(
            f"{API}/auth/login",
            json={"email": f"nobody{attempt}@example.com", "password": "whatever123"},
        )
        assert response.status_code == 401

    response = client.post(
        f"{API}/auth/login",
        json={"email": "nobody10@example.com", "password": "whatever123"},
    )
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many login attempts"}


def test_login_is_audited(client: TestClient, db: Session) -> None:
    make_admin(db, email="audited@example.com", password=PASSWORD)
    login(client, "audited@example.com", PASSWORD)
    db.expire_all()
    actions = [row.action for row in db.scalars(select(AuditLog)).all()]
    assert "login" in actions


def test_twofa_flow(client: TestClient, db: Session) -> None:
    email = "twofa@example.com"
    make_admin(db, email=email, password=PASSWORD)
    login(client, email, PASSWORD)
    headers = csrf_headers(client)

    setup = client.post(f"{API}/auth/twofa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_url"].startswith("otpauth://totp/")

    totp = pyotp.TOTP(secret)

    # Wrong code does not enable 2FA.
    bad = client.post(f"{API}/auth/twofa/enable", json={"code": "000000"}, headers=headers)
    assert bad.status_code == 401

    good = client.post(f"{API}/auth/twofa/enable", json={"code": totp.now()}, headers=headers)
    assert good.status_code == 200

    me = client.get(f"{API}/auth/me").json()
    assert me["totp_enabled"] is True

    # New login must now wait for the second factor.
    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    result = login(client, email, PASSWORD)
    assert result == {"twofa_required": True}

    # Protected endpoints are blocked until the code is confirmed.
    blocked = client.get(f"{API}/domains")
    assert blocked.status_code == 403

    pending_headers = csrf_headers(client)
    wrong = client.post(f"{API}/auth/twofa", json={"code": "111111"}, headers=pending_headers)
    assert wrong.status_code == 401

    confirmed = client.post(
        f"{API}/auth/twofa", json={"code": totp.now()}, headers=pending_headers
    )
    assert confirmed.status_code == 200

    allowed = client.get(f"{API}/domains")
    assert allowed.status_code == 200


def test_password_change(client: TestClient, db: Session) -> None:
    email = "changepw@example.com"
    admin = make_admin(db, email=email, password=PASSWORD)
    old_hash = admin.password_hash
    login(client, email, PASSWORD)

    wrong = client.post(
        f"{API}/auth/password",
        json={"old_password": "nope", "new_password": "new password 123"},
        headers=csrf_headers(client),
    )
    assert wrong.status_code == 400

    ok = client.post(
        f"{API}/auth/password",
        json={"old_password": PASSWORD, "new_password": "new password 123"},
        headers=csrf_headers(client),
    )
    assert ok.status_code == 200

    db.expire_all()
    updated = db.scalar(select(Admin).where(Admin.email == email))
    assert updated is not None
    assert updated.password_hash != old_hash

    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    result = login(client, email, "new password 123")
    assert result == {"twofa_required": False}
