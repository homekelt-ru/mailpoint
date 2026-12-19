"""DNS record verification via DNS-over-HTTPS (https://dns.google/resolve)."""
from __future__ import annotations

import ipaddress
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

from app.config import get_settings
from app.schemas import DNSRecord, DNSResponse

logger = logging.getLogger(__name__)

DOH_URL = "https://dns.google/resolve"
DOH_TIMEOUT = 5.0

TYPE_NUMBERS = {"A": 1, "PTR": 12, "MX": 15, "TXT": 16, "AAAA": 28, "CNAME": 5}


class DnsLookupError(RuntimeError):
    """Raised when the DNS-over-HTTPS lookup cannot be performed."""


def resolve(name: str, rdtype: str) -> list[str]:
    """Resolve a record type through dns.google, return answer data strings."""
    params = {"name": name, "type": rdtype}
    try:
        with httpx.Client(timeout=DOH_TIMEOUT) as client:
            response = client.get(DOH_URL, params=params)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise DnsLookupError(f"DNS lookup failed for {name} {rdtype}") from exc

    answers = payload.get("Answer") or []
    expected_type = TYPE_NUMBERS.get(rdtype)
    values: list[str] = []
    for answer in answers:
        if not isinstance(answer, dict):
            continue
        if expected_type is not None and answer.get("type") not in (None, expected_type):
            continue
        data = answer.get("data")
        if data is not None:
            values.append(str(data))
    return values


def _clean_txt(raw: str) -> str:
    """Unwrap the quoting dns.google uses for TXT chunks."""
    return raw.replace('" "', "").replace('"', "").strip()


def _mx_target(raw: str) -> str:
    """``"10 mail.example.com."`` -> ``mail.example.com``."""
    parts = raw.strip().split()
    return (parts[-1] if parts else "").rstrip(".").lower()


def _host(value: str) -> str:
    return value.rstrip(".").lower()


def _check_mx(host: str, expected: str, extra_ok: tuple[str, ...] = ()) -> DNSRecord:
    value = f"10 {expected}"
    try:
        answers = resolve(host, "MX")
    except DnsLookupError:
        return DNSRecord(type="MX", host=host, value=value, ok=None, actual=None)
    targets = {_mx_target(item) for item in answers}
    accepted = {_host(expected)} | {_host(name) for name in extra_ok if name}
    ok = bool(targets & accepted)
    return DNSRecord(type="MX", host=host, value=value, ok=ok, actual="; ".join(answers) or None)


def _check_spf(host: str, mail_ip: str | None) -> DNSRecord:
    raw = (mail_ip or "").strip()
    try:
        addr = ipaddress.ip_address(raw)
        # Адрес с зоной (fe80::1%eth0) в SPF недопустим — не подсказываем его.
        if getattr(addr, "scope_id", None):
            raise ValueError("scoped address")
        ip_token = f"ip{4 if addr.version == 4 else 6}:{addr.compressed}"
    except ValueError:
        # Пустой или невалидный IP: не подсказываем копируемое, но валидное
        # значение — плейсхолдер без кнопки копирования.
        ip_token = "ip4:<your-server-ip>"
    value = f"v=spf1 mx {ip_token} -all"
    try:
        answers = [_clean_txt(item) for item in resolve(host, "TXT")]
    except DnsLookupError:
        return DNSRecord(type="TXT", host=host, value=value, ok=None, actual=None)
    ok = any(item.lower().startswith("v=spf1") for item in answers)
    return DNSRecord(type="TXT", host=host, value=value, ok=ok, actual="; ".join(answers) or None)


def _check_dkim(host: str, txt_record: str | None) -> DNSRecord:
    value = txt_record or "v=DKIM1; k=rsa; p=<generate a DKIM key first>"
    if not txt_record:
        # No active key to compare with: nothing to verify yet.
        return DNSRecord(type="TXT", host=host, value=value, ok=None, actual=None)
    try:
        answers = [_clean_txt(item) for item in resolve(host, "TXT")]
    except DnsLookupError:
        return DNSRecord(type="TXT", host=host, value=value, ok=None, actual=None)
    expected_p = _tag_value(txt_record, "p")
    ok = False
    for item in answers:
        tags = _tags(item)
        if tags.get("v", "").lower() != "dkim1":
            continue
        # Tag names are case-insensitive, the base64 p= value is not.
        if expected_p and tags.get("p", "") == expected_p:
            ok = True
            break
    return DNSRecord(type="TXT", host=host, value=value, ok=ok, actual="; ".join(answers) or None)


def _tags(txt: str) -> dict[str, str]:
    """Split a record body into tags (case-insensitive names, verbatim values)."""
    tags: dict[str, str] = {}
    for chunk in txt.split(";"):
        key, _, val = chunk.strip().partition("=")
        if key.strip():
            tags[key.strip().lower()] = val.strip().replace(" ", "")
    return tags


def _tag_value(txt: str, name: str) -> str:
    return _tags(txt).get(name.lower(), "")


def _check_dmarc(host: str) -> DNSRecord:
    value = "v=DMARC1; p=quarantine; rua=mailto:dmarc@" + host.split(".", 1)[-1]
    try:
        answers = [_clean_txt(item) for item in resolve(host, "TXT")]
    except DnsLookupError:
        return DNSRecord(type="TXT", host=host, value=value, ok=None, actual=None)
    lowered = [item.lower() for item in answers]
    ok = any("p=quarantine" in item or "p=reject" in item for item in lowered)
    return DNSRecord(type="TXT", host=host, value=value, ok=ok, actual="; ".join(answers) or None)


def _ptr_name(ip: str) -> str:
    """``1.2.3.4`` -> ``4.3.2.1.in-addr.arpa`` (IPv6 -> ``ip6.arpa``)."""
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv4Address):
        return ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
    return addr.reverse_pointer


def _check_ptr(ip: str | None, expected: str, extra_ok: tuple[str, ...] = ()) -> DNSRecord:
    host = (ip or "").strip()
    value = expected
    if not host:
        # MAIL_IP is not configured: the check is skipped, not failed.
        return DNSRecord(type="PTR", host=host, value=value, ok=None, actual=None)
    try:
        reverse = _ptr_name(host)
    except ValueError:
        return DNSRecord(type="PTR", host=host, value=value, ok=None, actual=None)
    try:
        answers = [_host(item) for item in resolve(reverse, "PTR")]
    except DnsLookupError:
        return DNSRecord(type="PTR", host=host, value=value, ok=None, actual=None)
    accepted = {_host(expected)} | {_host(name) for name in extra_ok if name}
    ok = any(target in accepted for target in answers)
    return DNSRecord(type="PTR", host=host, value=value, ok=ok, actual="; ".join(answers) or None)


def dkim_txt_published(domain_name: str, selector: str, txt_record: str) -> bool:
    """True when the DKIM TXT record for this selector is already in DNS."""
    host = f"{selector}._domainkey.{domain_name}"
    return _check_dkim(host, txt_record).ok is True


def check_domain_dns(
    domain_name: str,
    dkim_selector: str | None,
    dkim_txt_record: str | None,
    *,
    mx_host: str | None = None,
    client_host: str | None = None,
) -> DNSResponse:
    """Verify the DNS records required for mail of ``domain_name``.

    An explicit gateway overrides the defaults for MX only. Otherwise the
    per-domain host ``mail.<domain>``, the shared ``MAIL_HOSTNAME`` is also
    accepted (both point to this server).  SPF, DKIM and DMARC are checked on
    the domain under test as well; PTR is checked for ``MAIL_IP`` when it is
    configured and must name the HELO host (the per-domain host is accepted).
    """
    settings = get_settings()
    mail_host = client_host or f"mail.{domain_name}"
    dkim_host = f"{dkim_selector or settings.default_dkim_selector}._domainkey.{domain_name}"
    # Пять независимых DNS-запросов (каждый — HTTPS к dns.google): выполняем
    # параллельно, иначе открытие вкладки DNS занимает 1–2 секунды.
    checks = [
        lambda: _check_mx(
            domain_name,
            mx_host or mail_host,
            extra_ok=() if mx_host else (settings.mail_hostname,),
        ),
        lambda: _check_spf(domain_name, settings.mail_ip),
        lambda: _check_dkim(dkim_host, dkim_txt_record),
        lambda: _check_dmarc(f"_dmarc.{domain_name}"),
        lambda: _check_ptr(settings.mail_ip, settings.mail_hostname, extra_ok=(mail_host,)),
    ]
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        records = list(pool.map(lambda check: check(), checks))
    return DNSResponse(records=records, verified_at=datetime.now(timezone.utc))
