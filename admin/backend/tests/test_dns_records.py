"""Tests for per-domain DNS record expectations (MX/SPF/PTR)."""
from __future__ import annotations

import pytest

from app.config import get_settings
from app.services import dns as dns_mod


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MAIL_HOSTNAME", "mail.example.com")
    monkeypatch.setenv("MAIL_IP", "203.0.113.7")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _fake_resolve(monkeypatch: pytest.MonkeyPatch, answers: dict[str, list[str]]) -> None:
    def resolve(name: str, rdtype: str) -> list[str]:
        _ = name
        return answers.get(rdtype, [])

    monkeypatch.setattr(dns_mod, "resolve", resolve)


def test_mx_accepts_per_domain_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {"MX": ["0 mail.customer.org."]})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    mx = response.records[0]
    assert mx.ok is True
    assert mx.value == "10 mail.customer.org"


def test_mx_accepts_shared_mail_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {"MX": ["10 mail.example.com."]})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[0].ok is True


def test_mx_rejects_foreign_target(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {"MX": ["10 mail.other.net."]})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[0].ok is False


def test_spf_expected_contains_real_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[1].value == "v=spf1 mx ip4:203.0.113.7 -all"


def test_spf_expected_placeholder_without_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_IP", "")
    get_settings.cache_clear()
    _fake_resolve(monkeypatch, {})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert "<your-server-ip>" in response.records[1].value


def test_spf_expected_uses_ip6_for_ipv6(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_IP", "2001:db8::7")
    get_settings.cache_clear()
    _fake_resolve(monkeypatch, {})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[1].value == "v=spf1 mx ip6:2001:db8::7 -all"


def test_spf_placeholder_for_invalid_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_IP", "не-адрес")
    get_settings.cache_clear()
    _fake_resolve(monkeypatch, {})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert "<your-server-ip>" in response.records[1].value


def test_spf_placeholder_for_scoped_ipv6(monkeypatch: pytest.MonkeyPatch) -> None:
    """fe80::1%eth0 — адрес с зоной, в SPF механизм ip6: с ним недопустим."""
    monkeypatch.setenv("MAIL_IP", "fe80::1%eth0")
    get_settings.cache_clear()
    _fake_resolve(monkeypatch, {})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert "<your-server-ip>" in response.records[1].value


def test_ptr_accepts_per_domain_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {"PTR": ["mail.customer.org."]})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[4].ok is True


def test_ptr_prefers_helo_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_resolve(monkeypatch, {"PTR": ["mail.example.com."]})
    response = dns_mod.check_domain_dns("customer.org", None, None)
    assert response.records[4].ok is True
