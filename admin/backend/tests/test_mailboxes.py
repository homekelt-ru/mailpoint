"""Mailbox and alias CRUD through the API (SQLite-backed)."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alias, Mailbox, Quota
from app.security.passwords import verify_mailbox_password
from tests.helpers import API, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"


def _setup(client: TestClient, db: Session) -> dict[str, object]:
    make_admin(db, email="ops@example.com", password=PASSWORD, role="admin")
    login(client, "ops@example.com", PASSWORD)
    created = client.post(
        f"{API}/domains",
        json={"name": "example.com", "description": "main", "quota_bytes": 1000000},
        headers=csrf_headers(client),
    )
    assert created.status_code == 200, created.text
    return created.json()


def test_mailbox_crud(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)

    created = client.post(
        f"{API}/mailboxes",
        json={
            "domain_id": domain["id"],
            "local_part": "alice",
            "password": "mail-secret-1",
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["email"] == "alice@example.com"
    assert body["quota_bytes"] == 1000000  # default from the domain
    assert body["quota_used_bytes"] == 0
    assert body["quota_used_messages"] == 0
    assert "password" not in body

    # Duplicate address is rejected.
    duplicate = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "alice", "password": "mail-secret-1"},
        headers=headers,
    )
    assert duplicate.status_code == 409

    # Local part is validated.
    invalid = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "-bad-", "password": "mail-secret-1"},
        headers=headers,
    )
    assert invalid.status_code == 422

    # Listing includes usage counters.
    listing = client.get(f"{API}/mailboxes", params={"domain_id": domain["id"]})
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["total"] == 1
    assert payload["items"][0]["email"] == "alice@example.com"

    # Quota usage written by Dovecot is surfaced.
    db.add(Quota(username="alice@example.com", bytes=1234, messages=3))
    db.commit()
    listing = client.get(f"{API}/mailboxes", params={"q": "alice"})
    assert listing.json()["items"][0]["quota_used_bytes"] == 1234
    assert listing.json()["items"][0]["quota_used_messages"] == 3

    # Update settings.
    patched = client.patch(
        f"{API}/mailboxes/{body['id']}",
        json={"is_active": False, "send_only": True, "quota_bytes": 5000},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False
    assert patched.json()["send_only"] is True
    assert patched.json()["quota_bytes"] == 5000

    # Address cannot be changed.
    rename = client.patch(
        f"{API}/mailboxes/{body['id']}",
        json={"local_part": "other"},
        headers=headers,
    )
    assert rename.status_code == 400

    # Password is stored in Dovecot bcrypt format.
    password = client.post(
        f"{API}/mailboxes/{body['id']}/password",
        json={"password": "brand-new-pass"},
        headers=headers,
    )
    assert password.status_code == 200
    db.expire_all()
    mailbox = db.scalar(select(Mailbox).where(Mailbox.email == "alice@example.com"))
    assert mailbox is not None
    assert mailbox.password.startswith("{BLF-CRYPT}$2y$")
    assert verify_mailbox_password(mailbox.password, "brand-new-pass")
    assert not verify_mailbox_password(mailbox.password, "mail-secret-1")

    # Delete removes the mailbox and its quota row.
    deleted = client.delete(f"{API}/mailboxes/{body['id']}", headers=headers)
    assert deleted.status_code == 200
    db.expire_all()
    assert db.scalar(select(Mailbox).where(Mailbox.email == "alice@example.com")) is None
    assert db.get(Quota, "alice@example.com") is None


def test_mailbox_connection_profile(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)
    created = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "alice", "password": "mail-secret-1"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    mailbox_id = created.json()["id"]

    profile = client.get(f"{API}/mailboxes/{mailbox_id}/connection")
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice@example.com"
    assert body["imap_host"] == "mail.example.com"
    assert body["imap_port"] == 993
    assert body["pop3_port"] == 995
    assert body["smtp_port"] == 465
    assert body["smtp_starttls_port"] == 587
    assert body["webmail_url"] == "https://mail.example.com/"

    # A domain-specific client_host is used when set.
    patched = client.patch(
        f"{API}/domains/{domain['id']}",
        json={"client_host": "vmail.example.com"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    body = client.get(f"{API}/mailboxes/{mailbox_id}/connection").json()
    assert body["imap_host"] == "vmail.example.com"
    assert body["smtp_host"] == "vmail.example.com"

    assert client.get(f"{API}/mailboxes/999999/connection").status_code == 404


def test_mailbox_limit_per_domain(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)
    patched = client.patch(
        f"{API}/domains/{domain['id']}",
        json={"max_mailboxes": 1},
        headers=headers,
    )
    assert patched.status_code == 200

    first = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "first", "password": "mail-secret-1"},
        headers=headers,
    )
    assert first.status_code == 200
    second = client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "second", "password": "mail-secret-1"},
        headers=headers,
    )
    assert second.status_code == 409
    assert second.json() == {"detail": "Mailbox limit for the domain is reached"}


def test_alias_crud(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)

    created = client.post(
        f"{API}/aliases",
        json={
            "domain_id": domain["id"],
            "source": "sales@example.com",
            "destination": "alice@example.com",
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    alias_id = created.json()["id"]

    duplicate = client.post(
        f"{API}/aliases",
        json={
            "domain_id": domain["id"],
            "source": "sales@example.com",
            "destination": "alice@example.com",
        },
        headers=headers,
    )
    assert duplicate.status_code == 409

    invalid = client.post(
        f"{API}/aliases",
        json={"domain_id": domain["id"], "source": "not an address", "destination": "x@y.example"},
        headers=headers,
    )
    assert invalid.status_code == 422

    foreign = client.post(
        f"{API}/aliases",
        json={"domain_id": domain["id"], "source": "sales@other.example", "destination": "alice@example.com"},
        headers=headers,
    )
    assert foreign.status_code == 400

    # Catch-all form @domain is allowed.
    catchall = client.post(
        f"{API}/aliases",
        json={"domain_id": domain["id"], "source": "@example.com", "destination": "alice@example.com"},
        headers=headers,
    )
    assert catchall.status_code == 200

    listing = client.get(f"{API}/aliases", params={"domain_id": domain["id"]})
    assert listing.status_code == 200
    assert listing.json()["total"] == 2

    patched = client.patch(
        f"{API}/aliases/{alias_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False

    deleted = client.delete(f"{API}/aliases/{alias_id}", headers=headers)
    assert deleted.status_code == 200
    db.expire_all()
    assert db.scalar(select(Alias).where(Alias.source == "sales@example.com")) is None


def test_domain_delete_cascades(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)
    client.post(
        f"{API}/mailboxes",
        json={"domain_id": domain["id"], "local_part": "bob", "password": "mail-secret-1"},
        headers=headers,
    )
    client.post(
        f"{API}/aliases",
        json={
            "domain_id": domain["id"],
            "source": "info@example.com",
            "destination": "bob@example.com",
        },
        headers=headers,
    )

    deleted = client.delete(f"{API}/domains/{domain['id']}", headers=headers)
    assert deleted.status_code == 200

    db.expire_all()
    assert db.scalars(select(Mailbox).where(Mailbox.domain_id == domain["id"])).all() == []
    assert db.scalars(select(Alias).where(Alias.domain_id == domain["id"])).all() == []

    listing = client.get(f"{API}/domains")
    assert listing.json() == []


def test_domain_name_is_immutable(client: TestClient, db: Session) -> None:
    domain = _setup(client, db)
    headers = csrf_headers(client)
    response = client.patch(
        f"{API}/domains/{domain['id']}",
        json={"name": "renamed.example"},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Domain name cannot be changed"}
    # Sending the unchanged name is accepted.
    same = client.patch(
        f"{API}/domains/{domain['id']}",
        json={"name": "example.com"},
        headers=headers,
    )
    assert same.status_code == 200
