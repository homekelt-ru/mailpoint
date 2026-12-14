from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.api import allowlist as allowlist_api
from app.services.fail2ban import Fail2banError
from tests.helpers import API, csrf_headers, login, make_admin

URL = f"{API}/allowlist"


def test_sender_maps(client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "dkim_key_dir", str(tmp_path))
    make_admin(db, role="superadmin")
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    for kind, raw, expected in [
        ("domain", "Sender.Example.", "sender.example"),
        ("ip", "2001:0db8::1", "2001:db8::1"),
        ("ip", "::ffff:192.0.2.1", "192.0.2.1"),
    ]:
        body = {"kind": kind, "value": raw}
        assert client.post(URL, json=body, headers=headers).status_code == 200
        assert client.post(URL, json=body, headers=headers).status_code == 409
        assert {"kind": kind, "value": expected} in client.get(URL).json()
        assert expected in (tmp_path / "allowlist" / f"{kind}.map").read_text().splitlines()
    for kind, raw in [("domain", "a.org\nb.com"), ("domain", "*.org"), ("ip", "0.0.0.0/0"),
                      ("ip", "fe80::1%lo"), ("domain", "192.0.2.1"), ("../", "bad")]:
        assert client.post(URL, json={"kind": kind, "value": raw}, headers=headers).status_code == 422
    assert client.delete(URL + "/ip/2001:db8::1", headers=headers).status_code == 200
    assert (tmp_path / "allowlist/ip.map").read_text() == "192.0.2.1\n"
    blocked = f"{API}/blocklist"
    assert client.get(blocked).json() == []
    assert client.post(blocked, json={"kind": "ip", "value": "::ffff:192.0.2.1"}, headers=headers).status_code == 409
    for kind, value in [("domain", "blocked.example"), ("ip", "2001:db8::1")]:
        body = {"kind": kind, "value": value}
        assert client.post(blocked, json=body, headers=headers).status_code == 200
        assert (tmp_path / "blocklist" / f"{kind}.map").read_text() == value + "\n"
        assert client.post(URL, json=body, headers=headers).status_code == 409
        assert client.delete(f"{blocked}/{kind}/{value}", headers=headers).status_code == 200
        assert client.get(blocked).json() == []


def test_only_superadmin_can_change_exceptions(client: TestClient, db: Session):
    make_admin(db, role="admin")
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    assert client.post(URL, json={"kind": "ip", "value": "192.0.2.1"}, headers=headers).status_code == 403
    assert client.delete(URL + "/domain/example.org", headers=headers).status_code == 403
    assert client.post(f"{API}/blocklist", json={"kind": "domain", "value": "example.org"}, headers=headers).status_code == 403
    assert client.post(f"{API}/fail2ban", json={"kind": "ip", "value": "192.0.2.1"}, headers=headers).status_code == 403


def test_fail2ban_independent_ips(client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "fail2ban_dir", tmp_path / "exceptions")
    monkeypatch.setattr(get_settings(), "dkim_key_dir", str(tmp_path))
    make_admin(db, role="superadmin")
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    url = f"{API}/fail2ban"
    for kind, raw in [("domain", "a.org"), ("ip", "192.0.2.0/24"), ("ip", "::1\n1.2.3.4")]:
        assert client.post(url, json={"kind": kind, "value": raw}, headers=headers).status_code == 422
    body = {"kind": "ip", "value": "2001:0db8::1"}
    for target in (f"{API}/blocklist", url):
        assert client.post(target, json=body, headers=headers).status_code == 200
    assert client.get(url).json() == [{"kind": "ip", "value": "2001:db8::1"}]
    assert client.delete(url + "/ip/2001:db8::1", headers=headers).status_code == 200
    assert (tmp_path / "exceptions/ip.map").read_text() == ""
    assert (tmp_path / "blocklist/ip.map").read_text() == "2001:db8::1\n"


def test_fail2ban_bans_and_unban(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_admin(db, role="superadmin")
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    bans = [
        {"ip": "192.0.2.10", "jails": ["smtp", "imap"], "until": "2026-12-14 08:30:16"},
        {"ip": "2001:db8::1", "jails": ["sshd"], "until": None},
    ]
    released: list[str] = []
    monkeypatch.setattr(allowlist_api, "list_bans", lambda: bans)
    monkeypatch.setattr(allowlist_api, "unban", lambda ip: (released.append(ip) or ["smtp", "imap"], []))

    listing = client.get(f"{API}/fail2ban/bans")
    assert listing.status_code == 200
    assert listing.json() == bans

    response = client.post(
        f"{API}/fail2ban/unban",
        json={"ip": "192.0.2.10"},
        headers=headers,
    )
    assert response.status_code == 200
    assert released == ["192.0.2.10"]

    invalid = client.post(
        f"{API}/fail2ban/unban",
        json={"ip": "192.0.2.0/24"},
        headers=headers,
    )
    assert invalid.status_code == 422
    assert released == ["192.0.2.10"]


def test_fail2ban_bans_viewer_and_unban_role(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(allowlist_api, "list_bans", lambda: [])
    make_admin(db, role="viewer")
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    assert client.get(f"{API}/fail2ban/bans").status_code == 200
    assert client.post(
        f"{API}/fail2ban/unban",
        json={"ip": "192.0.2.10"},
        headers=headers,
    ).status_code == 403


def test_fail2ban_unavailable(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_admin(db, role="superadmin")
    login(client, "admin@example.com", "correct horse battery")

    def unavailable() -> list[dict[str, str]]:
        raise Fail2banError("Fail2ban недоступен")

    monkeypatch.setattr(allowlist_api, "list_bans", unavailable)
    response = client.get(f"{API}/fail2ban/bans")
    assert response.status_code == 503
    assert response.json() == {"detail": "Fail2ban недоступен"}
