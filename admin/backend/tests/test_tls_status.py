"""Tests for the TLS certificate status endpoint (``/admin/api/tls/status``)."""
from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.dns import DnsLookupError
from tests.helpers import API, clear_login_limits, login, make_admin, make_domain

HOSTNAME = "mail.example.com"


# ── certificate fixtures ─────────────────────────────────────────────────


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _write_self_signed(
    path: Path,
    cn: str,
    days: int = 90,
    sans: list[str] | None = None,
    starts_in_days: int = 0,
) -> None:
    key = _key()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(timezone.utc)
    not_before = now + timedelta(days=starts_in_days) if starts_in_days else now - timedelta(days=1)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(now + timedelta(days=days))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(s) for s in (sans or [cn])]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _write_ca_signed(
    path: Path,
    cn: str,
    days: int = 90,
    ca_org: str = "Let's Encrypt",
    sans: list[str] | None = None,
) -> None:
    """Issue a leaf certificate from a fake CA (subject != issuer)."""
    ca_key = _key()
    ca_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "Fake CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, ca_org),
        ]
    )
    now = datetime.now(timezone.utc)
    leaf_key = _key()
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(s) for s in (sans or [cn])]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))


@pytest.fixture()
def tls_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[Path, None, None]:
    cert_file = tmp_path / "mail.crt"
    monkeypatch.setenv("TLS_CERT_FILE", str(cert_file))
    monkeypatch.setenv("MAIL_HOSTNAME", HOSTNAME)
    get_settings.cache_clear()
    yield cert_file
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """TLS-статус домена не должен ходить в сеть из юнит-тестов."""

    def _fail(name: str, rdtype: str) -> list[str]:
        _ = (name, rdtype)
        raise DnsLookupError("DNS disabled in tests")

    monkeypatch.setattr("app.services.tls.resolve", _fail)


@pytest.fixture()
def authed(client: TestClient, db: Session) -> TestClient:
    make_admin(db, email="admin@example.com")
    clear_login_limits()
    login(client, "admin@example.com", "correct horse battery")
    return client


# ── tests ───────────────────────────────────────────────────────────────


def test_requires_authentication(client: TestClient, tls_env: Path) -> None:
    response = client.get(f"{API}/tls/status")
    assert response.status_code in (401, 403)


def test_missing_certificate(authed: TestClient, tls_env: Path) -> None:
    body = authed.get(f"{API}/tls/status").json()
    assert body["available"] is False
    assert body["warnings"]


def test_self_signed_certificate(authed: TestClient, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME)
    body = authed.get(f"{API}/tls/status").json()
    assert body["available"] is True
    assert body["issuer_type"] == "selfsigned"
    assert body["hostname_covered"] is True
    assert body["hostname"] == HOSTNAME
    assert body["days_left"] > 80
    assert any("Самоподписанный" in w for w in body["warnings"])


def test_letsencrypt_certificate_without_warnings(authed: TestClient, tls_env: Path) -> None:
    _write_ca_signed(tls_env, HOSTNAME, days=80)
    body = authed.get(f"{API}/tls/status").json()
    assert body["issuer_type"] == "letsencrypt"
    assert body["hostname_covered"] is True
    assert body["warnings"] == []


def test_hostname_not_covered(authed: TestClient, tls_env: Path) -> None:
    _write_ca_signed(tls_env, "other.example.org", sans=["other.example.org"], days=80)
    body = authed.get(f"{API}/tls/status").json()
    assert body["hostname_covered"] is False
    assert any("не покрывает" in w for w in body["warnings"])


def test_expiring_certificate(authed: TestClient, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME, days=10)
    body = authed.get(f"{API}/tls/status").json()
    assert body["days_left"] <= 10
    assert any("истекает" in w for w in body["warnings"])


def test_acme_marker_reported(authed: TestClient, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME)
    assert authed.get(f"{API}/tls/status").json()["acme_managed"] is False
    (tls_env.parent / ".acme_issued").touch()
    assert authed.get(f"{API}/tls/status").json()["acme_managed"] is True


def test_unreadable_certificate(authed: TestClient, tls_env: Path) -> None:
    tls_env.write_text("не сертификат")
    body = authed.get(f"{API}/tls/status").json()
    assert body["available"] is False
    assert body["warnings"]


# ── domain-scoped status (вкладка «TLS» домена) ──────────────────────────


def test_domain_tls_status(authed: TestClient, db: Session, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME)
    domain = make_domain(db, name="customer.org")
    body = authed.get(f"{API}/domains/{domain.id}/tls").json()
    assert body["domain"] == "customer.org"
    assert body["hostname"] == HOSTNAME
    assert body["hostname_covered"] is True
    assert body["issuer_type"] == "selfsigned"
    # сертификат не содержит имён customer.org — клиенты ходят на общий хост
    assert body["matching_sans"] == []
    # почтовый хост домена (рекомендуемая цель MX) тоже не покрыт — есть предупреждение
    assert body["mail_host"] == "mail.customer.org"
    assert body["mail_host_covered"] is False
    assert any("mail.customer.org" in w for w in body["warnings"])


def test_domain_tls_matching_sans(authed: TestClient, db: Session, tls_env: Path) -> None:
    _write_self_signed(
        tls_env,
        HOSTNAME,
        sans=[HOSTNAME, "webmail.example.com", "*.customer.org", "other.org"],
    )
    domain = make_domain(db, name="example.com")
    body = authed.get(f"{API}/domains/{domain.id}/tls").json()
    assert body["matching_sans"] == ["mail.example.com", "webmail.example.com"]
    assert body["mail_host"] == "mail.example.com"
    assert body["mail_host_covered"] is True

    # wildcard покрывает ровно один уровень поддомена
    sub = make_domain(db, name="shop.customer.org")
    body = authed.get(f"{API}/domains/{sub.id}/tls").json()
    assert body["matching_sans"] == ["*.customer.org"]


def test_domain_tls_wildcard_covering_mail_host(authed: TestClient, db: Session, tls_env: Path) -> None:
    """Wildcard покрывает mail.<домен> — он попадает в matching_sans."""
    _write_self_signed(tls_env, HOSTNAME, sans=["*.example.com"])
    domain = make_domain(db, name="example.com")
    body = authed.get(f"{API}/domains/{domain.id}/tls").json()
    assert body["mail_host"] == "mail.example.com"
    assert body["mail_host_covered"] is True
    assert "*.example.com" in body["matching_sans"]


def test_domain_tls_wildcard_depth_limits(authed: TestClient, db: Session, tls_env: Path) -> None:
    """``*.customer.org`` покрывает mail.customer.org, но не глубокие поддомены."""
    _write_self_signed(tls_env, HOSTNAME, sans=["*.customer.org"])
    apex = make_domain(db, name="customer.org")
    body = authed.get(f"{API}/domains/{apex.id}/tls").json()
    # wildcard покрывает почтовый хост apex-домена — он показан в списке
    assert body["matching_sans"] == ["*.customer.org"]
    assert body["mail_host_covered"] is True

    deep = make_domain(db, name="a.b.customer.org")
    body = authed.get(f"{API}/domains/{deep.id}/tls").json()
    assert body["matching_sans"] == []
    assert body["mail_host_covered"] is False


def test_certificate_not_yet_valid(authed: TestClient, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME, days=90, starts_in_days=7)
    body = authed.get(f"{API}/tls/status").json()
    assert any("ещё не начался" in w for w in body["warnings"])


def test_dates_carry_timezone(authed: TestClient, tls_env: Path) -> None:
    _write_self_signed(tls_env, HOSTNAME)
    body = authed.get(f"{API}/tls/status").json()
    parsed = datetime.fromisoformat(body["not_after"])
    assert parsed.tzinfo is not None, "даты должны сериализоваться со смещением UTC"


def test_domain_tls_unknown_domain(authed: TestClient, tls_env: Path) -> None:
    response = authed.get(f"{API}/domains/999/tls")
    assert response.status_code == 404


def test_domain_tls_dns_readiness(
    authed: TestClient, db: Session, tls_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Подсказка про Let's Encrypt честно отражает состояние DNS домена."""
    _write_self_signed(tls_env, HOSTNAME)
    domain = make_domain(db, name="customer.org")

    monkeypatch.setattr("app.services.tls.resolve", lambda name, rdtype: ["192.0.2.1"])
    body = authed.get(f"{API}/domains/{domain.id}/tls").json()
    assert any("DNS mail.customer.org готов" in w for w in body["warnings"])

    monkeypatch.setattr("app.services.tls.resolve", lambda name, rdtype: [])
    body = authed.get(f"{API}/domains/{domain.id}/tls").json()
    assert any("A-запись mail.customer.org не найдена" in w for w in body["warnings"])
