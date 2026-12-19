"""Review fixes: 2FA enforcement, session revocation, purge, DKIM, DNS, queue."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Admin, AuditLog, Mailbox
from app.schemas import QueueItem
from app.services import dns as dns_mod
from app.services.opsbridge import OpsBridgeError
from tests.helpers import (
    API,
    FakeRedis,
    clear_totp_limits,
    csrf_headers,
    login,
    make_admin,
    make_client,
    make_domain,
    make_mailbox,
)

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    """Tests below mutate the environment (MAIL_IP, DKIM_KEY_DIR, ...)."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ── Helpers ────────────────────────────────────────────────────────────
def _enable_2fa(client: TestClient, email: str, password: str = PASSWORD) -> str:
    """Log in, switch 2FA on and log out again; returns the TOTP secret."""
    login(client, email, password)
    headers = csrf_headers(client)
    secret = client.post(f"{API}/auth/twofa/setup", headers=headers).json()["secret"]
    enabled = client.post(
        f"{API}/auth/twofa/enable",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert enabled.status_code == 200, enabled.text
    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    return secret


def _login_pending(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    """Login that requires the second factor; returns CSRF headers."""
    result = login(client, email, password)
    assert result == {"twofa_required": True}
    return csrf_headers(client)


def _purge_audit_details(db: Session, entity: str) -> list[dict[str, object] | None]:
    db.expire_all()
    return [
        row.details
        for row in db.scalars(
            select(AuditLog).where(AuditLog.action == "delete", AuditLog.entity == entity)
        ).all()
    ]


class _RecordingBridge:
    """Ops-bridge stand-in that records purge calls."""

    def __init__(self, failing: bool = False) -> None:
        self.calls: list[tuple[str, str]] = []
        self.failing = failing

    def purge_mailbox(self, email: str) -> dict[str, object]:
        self.calls.append(("mailbox", email))
        if self.failing:
            raise OpsBridgeError("ops-bridge is unavailable")
        return {"ok": True, "moved": f"/var/mail/vhosts/{email}"}

    def purge_domain(self, domain: str) -> dict[str, object]:
        self.calls.append(("domain", domain))
        if self.failing:
            raise OpsBridgeError("ops-bridge is unavailable")
        return {"ok": True, "moved": f"/var/mail/vhosts/{domain}"}


# ── 1. Pending 2FA sessions are locked out ────────────────────────────
def test_pending_twofa_session_cannot_use_api(client: TestClient, db: Session) -> None:
    make_admin(db, email="root@example.com", password=PASSWORD, role="superadmin")
    secret = _enable_2fa(client, "root@example.com")
    headers = _login_pending(client, "root@example.com")

    # /auth/me only tells that the second factor is required.
    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200
    assert me.json() == {"twofa_required": True}

    # Reads of sensitive endpoints are refused.
    for path in (f"{API}/admins", f"{API}/domains", f"{API}/mailboxes", f"{API}/stats/overview"):
        response = client.get(path)
        assert response.status_code == 403
        assert response.json() == {"detail": "2FA required"}

    # Writes are refused too, even for a pending superadmin.
    created = client.post(
        f"{API}/admins",
        json={"email": "evil@example.com", "password": "password123", "role": "admin"},
        headers=headers,
    )
    assert created.status_code == 403
    assert created.json() == {"detail": "2FA required"}

    # The second factor unlocks the session.
    confirmed = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert confirmed.status_code == 200
    assert client.get(f"{API}/admins").status_code == 200


def test_pending_twofa_session_expires(
    client: TestClient,
    db: Session,
    fake_redis: FakeRedis,
) -> None:
    email = "expire@example.com"
    make_admin(db, email=email, password=PASSWORD)
    secret = _enable_2fa(client, email)
    _login_pending(client, email)

    # Move the pending deadline into the past (5-minute TTL elapsed).
    for key, raw in list(fake_redis.store.items()):
        if not key.startswith("session:"):
            continue
        data = json.loads(raw)
        if data.get("twofa_pending"):
            data["twofa_pending_until"] = time.time() - 1
            fake_redis.store[key] = json.dumps(data)

    expired = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(secret).now()},
        headers=csrf_headers(client),
    )
    assert expired.status_code == 401
    # The expired session is dropped entirely.
    assert client.get(f"{API}/auth/me").status_code == 401


# ── 2. Sessions are revoked on account changes ────────────────────────
def test_deactivation_revokes_target_sessions(client: TestClient, db: Session) -> None:
    make_admin(db, email="root@example.com", password=PASSWORD, role="superadmin")
    target = make_admin(db, email="target@example.com", password=PASSWORD)
    other = make_client()
    login(other, "target@example.com", PASSWORD)
    assert other.get(f"{API}/auth/me").status_code == 200

    login(client, "root@example.com", PASSWORD)
    patched = client.patch(
        f"{API}/admins/{target.id}",
        json={"is_active": False},
        headers=csrf_headers(client),
    )
    assert patched.status_code == 200
    assert other.get(f"{API}/auth/me").status_code == 401


def test_password_change_revokes_target_sessions(client: TestClient, db: Session) -> None:
    make_admin(db, email="root@example.com", password=PASSWORD, role="superadmin")
    target = make_admin(db, email="target@example.com", password=PASSWORD)
    other = make_client()
    login(other, "target@example.com", PASSWORD)

    login(client, "root@example.com", PASSWORD)
    patched = client.patch(
        f"{API}/admins/{target.id}",
        json={"password": "a brand new password"},
        headers=csrf_headers(client),
    )
    assert patched.status_code == 200
    assert other.get(f"{API}/auth/me").status_code == 401
    # The acting superadmin keeps its own session.
    assert client.get(f"{API}/auth/me").status_code == 200


def test_self_password_change_keeps_current_session_only(
    client: TestClient, db: Session
) -> None:
    make_admin(db, email="self@example.com", password=PASSWORD)
    other = make_client()
    login(other, "self@example.com", PASSWORD)

    login(client, "self@example.com", PASSWORD)
    changed = client.post(
        f"{API}/auth/password",
        json={"old_password": PASSWORD, "new_password": "another secret 42"},
        headers=csrf_headers(client),
    )
    assert changed.status_code == 200
    assert client.get(f"{API}/auth/me").status_code == 200
    assert other.get(f"{API}/auth/me").status_code == 401


def test_direct_db_deactivation_is_caught(client: TestClient, db: Session) -> None:
    admin = make_admin(db, email="offline@example.com", password=PASSWORD)
    login(client, "offline@example.com", PASSWORD)
    assert client.get(f"{API}/domains").status_code == 200

    admin.is_active = False
    db.commit()
    response = client.get(f"{API}/domains")
    assert response.status_code == 403
    assert response.json() == {"detail": "Account is disabled"}


def test_direct_db_role_change_is_caught(client: TestClient, db: Session) -> None:
    admin = make_admin(db, email="demoted@example.com", password=PASSWORD, role="admin")
    login(client, "demoted@example.com", PASSWORD)
    assert client.get(f"{API}/domains").status_code == 200

    admin.role = "viewer"
    db.commit()
    response = client.get(f"{API}/domains")
    assert response.status_code == 403
    assert response.json() == {"detail": "Insufficient permissions"}


# ── 3. TOTP brute-force protection ────────────────────────────────────
def test_totp_attempts_are_rate_limited_and_locked(client: TestClient, db: Session) -> None:
    email = "totp-lock@example.com"
    admin = make_admin(db, email=email, password=PASSWORD)
    secret = _enable_2fa(client, email)
    headers = _login_pending(client, email)
    clear_totp_limits(admin.id)

    for _attempt in range(5):
        response = client.post(
            f"{API}/auth/twofa", json={"code": "000000"}, headers=headers
        )
        assert response.status_code == 401

    # Five wrong codes lock the account like five wrong passwords.
    db.expire_all()
    locked = db.scalar(select(Admin).where(Admin.email == email))
    assert locked is not None
    assert locked.failed_logins >= 5
    assert locked.locked_until is not None

    # The sixth attempt within the minute hits the per-account rate limit.
    limited = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert limited.status_code == 429

    # With a fresh window the account lock itself rejects the code.
    clear_totp_limits(admin.id)
    blocked = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert blocked.status_code == 403
    assert blocked.json() == {"detail": "Account is temporarily locked"}


# ── 3b. Viewer may run its own auth operations ────────────────────────
def test_viewer_can_use_own_auth_endpoints(client: TestClient, db: Session) -> None:
    email = "viewer@example.com"
    make_admin(db, email=email, password=PASSWORD, role="viewer")
    login(client, email, PASSWORD)
    headers = csrf_headers(client)

    # A viewer can set up and confirm 2FA and change their own password.
    setup = client.post(f"{API}/auth/twofa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    enable = client.post(
        f"{API}/auth/twofa/enable",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert enable.status_code == 200

    wrong_password = client.post(
        f"{API}/auth/password",
        json={"old_password": "nope", "new_password": "a new viewer pass"},
        headers=csrf_headers(client),
    )
    assert wrong_password.status_code == 400  # reached the handler, not the RBAC

    assert client.post(f"{API}/auth/logout", headers=csrf_headers(client)).status_code == 200

    # A pending viewer can confirm the second factor ...
    headers = _login_pending(client, email)
    confirmed = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(secret).now()},
        headers=headers,
    )
    assert confirmed.status_code == 200

    # ... but still cannot manage anything.
    denied = client.post(
        f"{API}/domains",
        json={"name": "viewer.example"},
        headers=csrf_headers(client),
    )
    assert denied.status_code == 403


def test_twofa_setup_requires_password_when_already_enabled(
    client: TestClient, db: Session
) -> None:
    email = "reconfigure@example.com"
    admin = make_admin(db, email=email, password=PASSWORD)
    old_secret = _enable_2fa(client, email)
    headers = _login_pending(client, email)
    confirmed = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(old_secret).now()},
        headers=headers,
    )
    assert confirmed.status_code == 200
    headers = csrf_headers(client)

    # Re-setup without/with a wrong password is refused.
    assert client.post(f"{API}/auth/twofa/setup", headers=headers).status_code == 403
    wrong = client.post(
        f"{API}/auth/twofa/setup", json={"password": "not my password"}, headers=headers
    )
    assert wrong.status_code == 403

    # The correct password stages a new secret.
    clear_totp_limits(admin.id)
    setup = client.post(
        f"{API}/auth/twofa/setup", json={"password": PASSWORD}, headers=headers
    )
    assert setup.status_code == 200
    new_secret = setup.json()["secret"]
    assert new_secret != old_secret

    # The old secret stays in effect until the new one is confirmed.
    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    headers = _login_pending(client, email)
    # A fresh time step is required: replaying the previous accepted code is rejected.
    confirmed = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(old_secret).at(time.time() + 30)},
        headers=headers,
    )
    assert confirmed.status_code == 200

    clear_totp_limits(admin.id)
    enable = client.post(
        f"{API}/auth/twofa/enable",
        json={"code": pyotp.TOTP(new_secret).now()},
        headers=csrf_headers(client),
    )
    assert enable.status_code == 200

    # Only now does the new secret log in.
    clear_totp_limits(admin.id)
    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    headers = _login_pending(client, email)
    final = client.post(
        f"{API}/auth/twofa",
        json={"code": pyotp.TOTP(new_secret).now()},
        headers=headers,
    )
    assert final.status_code == 200


# ── 4. Maildir purge on mailbox/domain deletion ───────────────────────
def test_mailbox_delete_purges_maildir(client: TestClient, db: Session, monkeypatch) -> None:
    bridge = _RecordingBridge()
    monkeypatch.setattr("app.api.mailboxes.get_ops_bridge", lambda: bridge)
    make_admin(db, email="ops@example.com", password=PASSWORD)
    domain = make_domain(db, "example.com")
    make_mailbox(db, domain.id, local_part="bob")
    login(client, "ops@example.com", PASSWORD)

    mailbox_id = client.get(f"{API}/mailboxes").json()["items"][0]["id"]
    deleted = client.delete(f"{API}/mailboxes/{mailbox_id}", headers=csrf_headers(client))
    assert deleted.status_code == 200
    assert bridge.calls == [("mailbox", "bob@example.com")]
    assert _purge_audit_details(db, "mailbox")[0]["purge"] == "ok"


def test_domain_delete_purges_mail_tree(client: TestClient, db: Session, monkeypatch) -> None:
    bridge = _RecordingBridge()
    monkeypatch.setattr("app.api.domains.get_ops_bridge", lambda: bridge)
    make_admin(db, email="ops@example.com", password=PASSWORD)
    domain = make_domain(db, "example.com")
    make_mailbox(db, domain.id, local_part="bob")
    login(client, "ops@example.com", PASSWORD)

    deleted = client.delete(f"{API}/domains/{domain.id}", headers=csrf_headers(client))
    assert deleted.status_code == 200
    # One domain purge covers the cascaded mailboxes.
    assert bridge.calls == [("domain", "example.com")]
    assert _purge_audit_details(db, "domain")[0]["purge"] == "ok"


def test_purge_failure_does_not_rollback_deletion(
    client: TestClient, db: Session, monkeypatch
) -> None:
    bridge = _RecordingBridge(failing=True)
    monkeypatch.setattr("app.api.mailboxes.get_ops_bridge", lambda: bridge)
    make_admin(db, email="ops@example.com", password=PASSWORD)
    domain = make_domain(db, "example.com")
    mailbox = make_mailbox(db, domain.id, local_part="bob")
    login(client, "ops@example.com", PASSWORD)

    deleted = client.delete(f"{API}/mailboxes/{mailbox.id}", headers=csrf_headers(client))
    assert deleted.status_code == 200
    db.expire_all()
    assert db.get(Mailbox, mailbox.id) is None  # the deletion is not rolled back
    assert _purge_audit_details(db, "mailbox")[0]["purge"] == "failed"


# ── 5. DKIM selector uniqueness and selectors.map ─────────────────────
def _use_dkim_dir(monkeypatch, path: Path) -> None:
    monkeypatch.setenv("DKIM_KEY_DIR", str(path))
    get_settings.cache_clear()


def test_dkim_selector_must_be_unique(
    client: TestClient, db: Session, monkeypatch, tmp_path: Path
) -> None:
    _use_dkim_dir(monkeypatch, tmp_path)
    make_admin(db, email="dkim@example.com", password=PASSWORD)
    login(client, "dkim@example.com", PASSWORD)
    headers = csrf_headers(client)
    domain = client.post(f"{API}/domains", json={"name": "example.com"}, headers=headers).json()

    first = client.post(
        f"{API}/domains/{domain['id']}/dkim",
        json={"selector": "mailpoint2026", "bits": 1024},
        headers=headers,
    )
    assert first.status_code == 200

    conflict = client.post(
        f"{API}/domains/{domain['id']}/dkim",
        json={"selector": "mailpoint2026", "bits": 1024},
        headers=headers,
    )
    assert conflict.status_code == 409


def test_selectors_map_lists_active_keys_only(
    client: TestClient, db: Session, monkeypatch, tmp_path: Path
) -> None:
    _use_dkim_dir(monkeypatch, tmp_path)
    make_admin(db, email="dkim@example.com", password=PASSWORD)
    login(client, "dkim@example.com", PASSWORD)
    headers = csrf_headers(client)

    for name in ("example.com", "example.org"):
        domain = client.post(f"{API}/domains", json={"name": name}, headers=headers).json()
        created = client.post(
            f"{API}/domains/{domain['id']}/dkim",
            json={"selector": f"{name.split('.')[0]}2026", "bits": 1024},
            headers=headers,
        )
        assert created.status_code == 200, created.text

    selectors_map = tmp_path / "selectors.map"
    assert selectors_map.is_file()
    # Multimap format: one "<domain> <selector>" line per domain, sorted.
    assert selectors_map.read_text() == (
        "example.com example2026\nexample.org example2026\n"
    )
    assert oct(selectors_map.stat().st_mode & 0o777) == "0o644"


# ── 6. DNS checks are case-invariant and domain-targeted ──────────────
def test_dkim_dns_check_is_case_insensitive(monkeypatch) -> None:
    def fake_resolve(name: str, rdtype: str) -> list[str]:
        _ = (name, rdtype)
        return ['"V=DKIM1; K=RSA; P=AbCdEf09"']

    monkeypatch.setattr(dns_mod, "resolve", fake_resolve)
    response = dns_mod.check_domain_dns(
        "example.org", "mailpoint2026", "v=DKIM1; k=rsa; p=AbCdEf09"
    )
    assert response.records[2].ok is True

    # The p= value itself is base64 and therefore case-sensitive.
    monkeypatch.setattr(
        dns_mod, "resolve", lambda name, rdtype: ['"V=DKIM1; K=RSA; P=abcdef09"']
    )
    response = dns_mod.check_domain_dns(
        "example.org", "mailpoint2026", "v=DKIM1; k=rsa; p=AbCdEf09"
    )
    assert response.records[2].ok is False


def test_dns_check_targets_the_tested_domain(monkeypatch) -> None:
    seen: list[tuple[str, str]] = []

    def fake_resolve(name: str, rdtype: str) -> list[str]:
        seen.append((name, rdtype))
        if rdtype == "MX":
            return ["10 mail.example.com."]
        return ['"v=spf1 mx -all"']

    monkeypatch.setattr(dns_mod, "resolve", fake_resolve)
    response = dns_mod.check_domain_dns("example.org", None, None)
    records = response.records

    assert records[0].type == "MX" and records[0].host == "example.org"
    assert records[0].ok is True
    assert records[1].host == "example.org" and records[1].ok is True
    assert ("example.org", "MX") in seen
    assert ("example.org", "TXT") in seen
    assert not any(name == "example.com" for name, _rtype in seen)


def test_ptr_check_uses_mail_ip(monkeypatch) -> None:
    seen: list[tuple[str, str]] = []

    def fake_resolve(name: str, rdtype: str) -> list[str]:
        seen.append((name, rdtype))
        return ["mail.example.com."]

    monkeypatch.setattr(dns_mod, "resolve", fake_resolve)

    # MAIL_IP empty -> the check is skipped, not failed.
    monkeypatch.setenv("MAIL_IP", "")
    get_settings.cache_clear()
    response = dns_mod.check_domain_dns("example.org", None, None)
    assert response.records[4].type == "PTR"
    assert response.records[4].ok is None
    assert not any(rdtype == "PTR" for _name, rdtype in seen)

    # MAIL_IP set -> the reverse in-addr.arpa name is looked up via DoH.
    monkeypatch.setenv("MAIL_IP", "203.0.113.7")
    get_settings.cache_clear()
    seen.clear()
    response = dns_mod.check_domain_dns("example.org", None, None)
    assert ("7.113.0.203.in-addr.arpa", "PTR") in seen
    assert response.records[4].ok is True


# ── 8. Queue size comes from message_size ──────────────────────────────
def test_queue_item_reads_message_size() -> None:
    item = QueueItem.model_validate(
        {"id": "A1B2C3D4", "message_size": "42", "sender": "a@example.com"}
    )
    assert item.size == 42
    plain = QueueItem.model_validate({"id": "A1B2C3D4", "size": 7})
    assert plain.size == 7


def test_totp_replay_and_password_cycle_do_not_bypass_lockout(
    client: TestClient, db: Session
) -> None:
    email = "totp-replay@example.com"
    admin = make_admin(db, email=email, password=PASSWORD)
    secret = _enable_2fa(client, email)
    headers = _login_pending(client, email)
    code = pyotp.TOTP(secret).now()
    confirmed = client.post(f"{API}/auth/twofa", json={"code": code}, headers=headers)
    assert confirmed.status_code == 200
    client.post(f"{API}/auth/logout", headers=csrf_headers(client))

    # The same accepted TOTP step cannot be replayed in a new login.
    headers = _login_pending(client, email)
    replay = client.post(f"{API}/auth/twofa", json={"code": code}, headers=headers)
    assert replay.status_code == 401

    # Three more wrong codes leave four failures; re-entering the password must
    # not reset the counter, so the next wrong code locks the account.
    for _ in range(3):
        clear_totp_limits(admin.id)
        wrong = client.post(f"{API}/auth/twofa", json={"code": "000000"}, headers=headers)
        assert wrong.status_code == 401
    db.expire_all()
    stored = db.scalar(select(Admin).where(Admin.email == email))
    assert stored is not None and stored.failed_logins == 4

    client.post(f"{API}/auth/logout", headers=csrf_headers(client))
    headers = _login_pending(client, email)
    db.expire_all()
    stored = db.scalar(select(Admin).where(Admin.email == email))
    assert stored is not None and stored.failed_logins == 4

    clear_totp_limits(admin.id)
    last_wrong = client.post(f"{API}/auth/twofa", json={"code": "000000"}, headers=headers)
    assert last_wrong.status_code == 401
    clear_totp_limits(admin.id)
    blocked = client.post(
        f"{API}/auth/twofa", json={"code": pyotp.TOTP(secret).now()}, headers=headers
    )
    assert blocked.status_code == 403
