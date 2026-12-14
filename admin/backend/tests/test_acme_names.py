"""Tests: the TLS certificate name list follows active domains (multi-domain)."""
from __future__ import annotations

import argparse
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import cli as cli_mod
from app.config import get_settings
from app.models import DkimKey
from app.services.acme_names import cert_names_for, sync_acme_names
from tests.helpers import API, clear_login_limits, csrf_headers, login, make_admin, make_domain


@pytest.fixture()
def names_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[Path, None, None]:
    target = tmp_path / "domains.txt"
    monkeypatch.setenv("ACME_NAMES_FILE", str(target))
    get_settings.cache_clear()
    yield target
    get_settings.cache_clear()


def test_sync_lists_mail_hosts_of_active_domains(db: Session, names_env: Path) -> None:
    make_domain(db, "b-example.com")
    make_domain(db, "a-example.com")
    inactive = make_domain(db, "off-example.com")
    inactive.is_active = False
    db.commit()

    sync_acme_names(db)
    assert names_env.read_text() == "mail.a-example.com\nmail.b-example.com\n"


def test_client_host_is_independent_of_mx_and_legacy_names(
    client: TestClient, db: Session, names_env: Path,
) -> None:
    make_admin(db)
    clear_login_limits()
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    make_domain(db, "badı.example")
    domain = make_domain(db, "active.example")
    url = f"{API}/domains/{domain.id}"
    assert client.patch(url, json={"client_host": "badı.example"}, headers=headers).status_code == 422
    data = {"client_host": "Vmail.Active.Example.", "mx_host": "gateway.other.example"}
    response = client.patch(url, json=data, headers=headers)
    assert response.status_code == 200
    assert names_env.read_text() == "vmail.active.example\n"
    response = client.patch(url, json={"client_host": None}, headers=headers)
    assert response.json()["mx_host"] == data["mx_host"]
    assert names_env.read_text() == "mail.active.example\n"


def test_admin_reconcile_queues_only_active_names(
    client: TestClient, db: Session, names_env: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from datetime import datetime, timezone

    monkeypatch.setenv("TLS_MODE", "acme")
    monkeypatch.setenv("TLS_CERT_FILE", str(names_env.parent / "mail.crt"))
    get_settings.cache_clear()
    make_admin(db)
    clear_login_limits()
    login(client, "admin@example.com", "correct horse battery")
    domain = make_domain(db, "active.example")
    inactive = make_domain(db, "disabled.example")
    inactive.is_active = False
    db.commit()
    endpoint = f"{API}/tls/reconcile"
    assert client.post(endpoint).status_code == 403
    headers = csrf_headers(client)
    assert client.post(endpoint, headers=headers).status_code == 202
    assert names_env.read_text() == "mail.active.example\n"
    state = dict(at=datetime.now(timezone.utc).isoformat(), phase="waiting", message="DNS",
                 pending=["mail.active.example"], version=str(names_env.stat().st_mtime_ns))
    (names_env.parent / "acme-status.json").write_text(json.dumps(state))
    url = f"{API}/domains/{domain.id}/tls"
    assert client.get(url).json()["automation"]["phase"] == "waiting"
    assert client.post(endpoint, headers=headers).status_code == 202
    assert client.get(url).json()["automation"]["phase"] == "queued"
    assert client.post(endpoint, headers=headers).status_code == 429


def test_cert_names_are_sorted_and_deduplicated(db: Session, names_env: Path) -> None:
    make_domain(db, "example.com")
    make_domain(db, "Example.COM")  # домен нормализуется в нижний регистр
    db.commit()
    assert cert_names_for(db) == ["mail.example.com"]


def test_custom_mx_verifies_gateway_without_changing_sans(
    client: TestClient, db: Session, names_env: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_admin(db)
    clear_login_limits()
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)
    created = client.post(f"{API}/domains", headers=headers, json={
        "name": "customer.org", "mx_host": "Gateway.Other.Net.",
    }).json()
    assert created["mx_host"] == "gateway.other.net"
    url = f"{API}/domains/{created['id']}"
    answers = ["20 GATEWAY.other.net."]
    monkeypatch.setattr("app.services.dns.resolve", lambda host, kind: answers if kind == "MX" else [])
    mx = client.get(url + "/dns").json()["records"][0]
    assert mx["ok"] and mx["value"] == "10 gateway.other.net"
    answers[:] = ["10 mail.customer.org."]
    assert client.get(url + "/dns").json()["records"][0]["ok"] is False
    assert client.patch(url, headers=headers, json={"mx_host": "10 bad.example"}).status_code == 422
    assert client.patch(url, headers=headers, json={"mx_host": None}).json()["mx_host"] is None
    assert client.get(url + "/dns").json()["records"][0]["ok"]
    assert names_env.read_text() == "mail.customer.org\n"


def test_api_domain_changes_update_names(client: TestClient, db: Session, names_env: Path) -> None:
    make_admin(db, email="admin@example.com")
    clear_login_limits()
    login(client, "admin@example.com", "correct horse battery")
    headers = csrf_headers(client)

    created = client.post(f"{API}/domains", json={"name": "new-example.com"}, headers=headers).json()
    assert created["id"]
    assert names_env.read_text() == "mail.new-example.com\n"

    client.delete(f"{API}/domains/{created['id']}", headers=headers)
    assert names_env.read_text() == ""

    # отключение домена тоже убирает имя из списка
    created = client.post(f"{API}/domains", json={"name": "off-example.com"}, headers=headers).json()
    assert names_env.read_text() == "mail.off-example.com\n"
    client.patch(
        f"{API}/domains/{created['id']}", json={"is_active": False}, headers=headers
    )
    assert names_env.read_text() == ""


def test_cli_commands_republish_without_side_effects(
    db: Session, names_env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """dkim-map-refresh / acme-sync публикуют списки без генерации ключей."""
    monkeypatch.setenv("DKIM_KEY_DIR", str(tmp_path))
    get_settings.cache_clear()
    domain = make_domain(db, "example.com")
    db.add(
        DkimKey(
            domain_id=domain.id,
            selector="mailpoint2026",
            algorithm="rsa",
            bits=1024,
            private_key="x",
            public_key="y",
            is_active=True,
        )
    )
    db.commit()

    args = argparse.Namespace()
    assert cli_mod.cmd_dkim_map_refresh(db, args) == 0
    assert cli_mod.cmd_acme_sync(db, args) == 0

    assert names_env.read_text() == "mail.example.com\n"
    assert (tmp_path / "selectors.map").read_text() == "example.com mailpoint2026\n"
    # ключ DKIM при этом НЕ создаётся
    assert list(tmp_path.glob("*.key")) == []
