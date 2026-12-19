"""DKIM key generation and log tail reading."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import dkim as dkim_api
from app.config import get_settings
from app.models import DkimKey
from tests.helpers import API, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"


def _use_dir(monkeypatch, env_name: str, path: Path) -> None:
    monkeypatch.setenv(env_name, str(path))
    get_settings.cache_clear()


def _login(client: TestClient, db: Session) -> None:
    make_admin(db, email="dkim@example.com", password=PASSWORD, role="admin")
    login(client, "dkim@example.com", PASSWORD)


def test_dkim_generate_and_rotate(
    client: TestClient,
    db: Session,
    monkeypatch,
    tmp_path: Path,
) -> None:
    _use_dir(monkeypatch, "DKIM_KEY_DIR", tmp_path)
    _login(client, db)
    headers = csrf_headers(client)

    domain = client.post(
        f"{API}/domains",
        json={"name": "example.com"},
        headers=headers,
    ).json()

    created = client.post(
        f"{API}/domains/{domain['id']}/dkim",
        json={"selector": "mailpoint2026", "bits": 1024},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    key = created.json()
    assert key["selector"] == "mailpoint2026"
    assert key["txt_record"].startswith("v=DKIM1; k=rsa; p=")

    key_file = tmp_path / "example.com.mailpoint2026.key"
    assert key_file.is_file()
    content = key_file.read_text()
    assert "BEGIN PRIVATE KEY" in content
    assert oct(key_file.stat().st_mode & 0o777) == "0o640"

    listing = client.get(f"{API}/domains/{domain['id']}/dkim")
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    rotated = client.post(f"{API}/dkim/{key['id']}/rotate", headers=headers)
    assert rotated.status_code == 200
    rotated_key = rotated.json()
    # Rotation prepares an inactive key with a fresh selector; the old key
    # keeps signing until the new TXT record is published and activated.
    assert rotated_key["id"] != key["id"]
    assert rotated_key["selector"] == "mailpoint2026-r2"
    assert rotated_key["is_active"] is False
    assert rotated_key["rotated_at"] is None
    assert rotated_key["txt_record"] != key["txt_record"]
    assert (tmp_path / "example.com.mailpoint2026-r2.key").is_file()

    db.expire_all()
    rows = {row.selector: row for row in db.scalars(select(DkimKey)).all()}
    assert set(rows) == {"mailpoint2026", "mailpoint2026-r2"}
    assert rows["mailpoint2026"].is_active is True
    assert rows["mailpoint2026"].rotated_at is not None
    assert rows["mailpoint2026-r2"].is_active is False

    selectors_map = tmp_path / "selectors.map"
    assert selectors_map.is_file()
    assert selectors_map.read_text() == "example.com mailpoint2026\n"

    # Activation is refused until DNS contains the new TXT record.
    monkeypatch.setattr(dkim_api, "dkim_txt_published", lambda *_: False)
    not_ready = client.post(f"{API}/dkim/{rotated_key['id']}/activate", headers=headers)
    assert not_ready.status_code == 409

    monkeypatch.setattr(dkim_api, "dkim_txt_published", lambda *_: True)
    activated = client.post(f"{API}/dkim/{rotated_key['id']}/activate", headers=headers)
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True

    db.expire_all()
    rows = {row.selector: row for row in db.scalars(select(DkimKey)).all()}
    assert rows["mailpoint2026"].is_active is False
    assert rows["mailpoint2026-r2"].is_active is True
    assert selectors_map.read_text() == "example.com mailpoint2026-r2\n"
    assert oct(selectors_map.stat().st_mode & 0o777) == "0o644"


def test_log_tail_and_filter(
    client: TestClient,
    db: Session,
    monkeypatch,
    tmp_path: Path,
) -> None:
    _use_dir(monkeypatch, "LOGS_DIR", tmp_path)
    _login(client, db)

    log_file = tmp_path / "mail.log"
    log_file.write_text(
        "Dec 11 10:00:01 mail postfix/smtpd[1]: connect from unknown\n"
        "Dec 11 10:00:02 mail postfix/smtpd[1]: 4A1B2C: client=host\n"
        "Dec 11 10:00:03 mail postfix/cleanup[2]: 4A1B2C: message-id=<a@b>\n"
    )

    everything = client.get(f"{API}/logs", params={"source": "postfix"})
    assert everything.status_code == 200
    body = everything.json()
    assert body["truncated"] is False
    assert len(body["lines"]) == 3
    assert body["lines"][0]["ts"] == "Dec 11 10:00:01"
    assert "connect from unknown" in body["lines"][0]["text"]

    filtered = client.get(f"{API}/logs", params={"source": "postfix", "q": "4A1B2C"})
    assert filtered.status_code == 200
    assert len(filtered.json()["lines"]) == 2

    limited = client.get(f"{API}/logs", params={"source": "postfix", "limit": 1})
    assert limited.json()["truncated"] is True
    assert len(limited.json()["lines"]) == 1

    missing = client.get(f"{API}/logs", params={"source": "dovecot"})
    assert missing.status_code == 200
    assert missing.json() == {"lines": [], "truncated": False}
