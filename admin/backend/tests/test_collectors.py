"""External mail collector CRUD through the admin API."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import collectors as collectors_api
from app.config import get_settings
from app.models import MailCollector, MailCollectorSeen
from app.security.secrets import decrypt_secret
from tests.helpers import API, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"
APP_PASSWORD = "yandex-app-password"


def _setup(client: TestClient, db: Session) -> int:
    make_admin(db, email="ops@example.com", password=PASSWORD, role="admin")
    login(client, "ops@example.com", PASSWORD)
    domain = client.post(
        f"{API}/domains",
        json={"name": "example.com", "description": "main"},
        headers=csrf_headers(client),
    ).json()
    mailbox = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "alice", "password": "mail-secret-1"},
        headers=csrf_headers(client),
    )
    assert mailbox.status_code == 200, mailbox.text
    return mailbox.json()["id"]


def _payload(mailbox_id: int) -> dict[str, object]:
    return {
        "mailbox_id": mailbox_id,
        "label": "Яндекс",
        "protocol": "imap",
        "host": "imap.yandex.ru",
        "port": 993,
        "username": "alice@yandex.ru",
        "password": APP_PASSWORD,
        "folder": "INBOX",
        "delete_after_fetch": False,
        "is_active": True,
        "interval_minutes": 15,
    }


def test_collector_crud(
    client: TestClient,
    db: Session,
    monkeypatch,
) -> None:
    monkeypatch.setattr(get_settings(), "collector_secret", "test-collector-secret")
    monkeypatch.setattr(get_settings(), "collector_enabled", True)
    requested: list[int] = []
    monkeypatch.setattr(collectors_api, "request_run", lambda collector_id: requested.append(collector_id))
    mailbox_id = _setup(client, db)
    headers = csrf_headers(client)

    created = client.post(f"{API}/collectors", json=_payload(mailbox_id), headers=headers)
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["mailbox_email"] == "alice@example.com"
    assert body["username"] == "alice@yandex.ru"
    assert body["last_status"] == "never"
    assert "password" not in body and "password_enc" not in body
    collector_id = body["id"]

    stored = db.get(MailCollector, collector_id)
    assert stored is not None
    assert stored.password_enc != APP_PASSWORD
    assert decrypt_secret(stored.password_enc) == APP_PASSWORD
    stored.last_uid = 42
    stored.uid_validity = 7
    db.add(MailCollectorSeen(collector_id=collector_id, uidl="uid-one"))
    db.commit()

    listing = client.get(f"{API}/collectors")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [collector_id]

    duplicate = client.post(f"{API}/collectors", json=_payload(mailbox_id), headers=headers)
    assert duplicate.status_code == 409

    old_enc = stored.password_enc
    patched = client.patch(
        f"{API}/collectors/{collector_id}",
        json={
            "label": "Yandex",
            "interval_minutes": 30,
            "protocol": "imap",
            "host": "imap.yandex.ru",
            "port": 993,
            "username": "alice@yandex.ru",
            "folder": "INBOX",
            "delete_after_fetch": False,
            "is_active": True,
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    db.expire_all()
    stored = db.get(MailCollector, collector_id)
    assert stored is not None
    assert stored.label == "Yandex"
    assert stored.interval_minutes == 30
    assert stored.password_enc == old_enc
    assert stored.last_uid == 42
    assert db.get(MailCollectorSeen, (collector_id, "uid-one")) is not None

    changed = client.patch(
        f"{API}/collectors/{collector_id}",
        json={"password": "new-app-password"},
        headers=headers,
    )
    assert changed.status_code == 200
    db.expire_all()
    stored = db.get(MailCollector, collector_id)
    assert stored is not None
    assert decrypt_secret(stored.password_enc) == "new-app-password"
    assert stored.last_uid == 42
    assert db.get(MailCollectorSeen, (collector_id, "uid-one")) is not None

    denied = client.patch(
        f"{API}/collectors/{collector_id}",
        json={"host": "imap2.yandex.ru"},
        headers=headers,
    )
    assert denied.status_code == 400
    moved = client.patch(
        f"{API}/collectors/{collector_id}",
        json={"host": "imap2.yandex.ru", "password": "new-app-password"},
        headers=headers,
    )
    assert moved.status_code == 200
    db.expire_all()
    stored = db.get(MailCollector, collector_id)
    assert stored is not None
    assert stored.last_uid == 0
    assert stored.uid_validity == 0
    assert db.get(MailCollectorSeen, (collector_id, "uid-one")) is None

    run = client.post(f"{API}/collectors/{collector_id}/run", headers=headers)
    assert run.status_code == 200
    assert requested == [collector_id]

    deleted = client.delete(f"{API}/collectors/{collector_id}", headers=headers)
    assert deleted.status_code == 200
    assert db.scalar(select(MailCollector).where(MailCollector.id == collector_id)) is None


def test_collector_validation(client: TestClient, db: Session, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "collector_secret", "test-collector-secret")
    mailbox_id = _setup(client, db)
    headers = csrf_headers(client)
    for field, value in [
        ("host", "imap yandex.ru"),
        ("port", 0),
        ("folder", 'INBOX"'),
    ]:
        payload = _payload(mailbox_id)
        payload[field] = value
        assert client.post(f"{API}/collectors", json=payload, headers=headers).status_code == 422
    payload = _payload(999999)
    assert client.post(f"{API}/collectors", json=payload, headers=headers).status_code == 404


def test_collector_viewer_can_read_but_not_change(
    client: TestClient,
    db: Session,
    monkeypatch,
) -> None:
    monkeypatch.setattr(get_settings(), "collector_secret", "test-collector-secret")
    mailbox_id = _setup(client, db)
    created = client.post(
        f"{API}/collectors",
        json=_payload(mailbox_id),
        headers=csrf_headers(client),
    )
    assert created.status_code == 200
    collector_id = created.json()["id"]

    make_admin(db, email="viewer@example.com", password=PASSWORD, role="viewer")
    login(client, "viewer@example.com", PASSWORD)
    headers = csrf_headers(client)
    assert client.get(f"{API}/collectors").status_code == 200
    assert client.post(f"{API}/collectors", json=_payload(mailbox_id), headers=headers).status_code == 403
    assert client.patch(
        f"{API}/collectors/{collector_id}",
        json={"is_active": False},
        headers=headers,
    ).status_code == 403
    assert client.delete(f"{API}/collectors/{collector_id}", headers=headers).status_code == 403
    assert client.post(f"{API}/collectors/{collector_id}/run", headers=headers).status_code == 403


def test_collector_run_disabled(client: TestClient, db: Session, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "collector_secret", "test-collector-secret")
    mailbox_id = _setup(client, db)
    created = client.post(
        f"{API}/collectors",
        json=_payload(mailbox_id),
        headers=csrf_headers(client),
    )
    assert created.status_code == 200
    monkeypatch.setattr(get_settings(), "collector_enabled", False)
    response = client.post(
        f"{API}/collectors/{created.json()['id']}/run",
        headers=csrf_headers(client),
    )
    assert response.status_code == 503
