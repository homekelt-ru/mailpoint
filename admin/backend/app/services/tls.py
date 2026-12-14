"""TLS certificate status: inspect the certificate nginx/postfix/dovecot serve.

The certificate lives in the shared ``certs`` volume (``mail.crt``/``mail.key``)
maintained by the ``acme`` container.  This module only reads it and reports
what clients see: who issued it, until when and whether it covers the mail
hostname.
"""
from __future__ import annotations

import json
import logging
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

from app.config import get_settings
from app.schemas import AcmeStatus, DomainTlsStatus, TlsStatus
from app.services.dns import DnsLookupError, resolve

logger = logging.getLogger(__name__)

# Marker file written by acme-entrypoint.sh when a Let's Encrypt cert is installed.
ACME_MARKER_NAME = ".acme_issued"
# Warn this many days before certificate expiry (Let's Encrypt renews at 30).
EXPIRY_WARN_DAYS = 30


def _issuer_type(cert: x509.Certificate) -> str:
    """Classify the issuer: the ACME client sets a marker for Let's Encrypt."""
    if cert.subject == cert.issuer:
        return "selfsigned"
    orgs = cert.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    if any("let's encrypt" in (attr.value or "").lower() for attr in orgs):
        return "letsencrypt"
    return "other"


def _san_entries(cert: x509.Certificate) -> list[str]:
    """DNS names and IP addresses of the Subject Alternative Name extension."""
    try:
        ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    except x509.ExtensionNotFound:
        return []
    names: list[str] = list(ext.value.get_values_for_type(x509.DNSName))
    names.extend(f"IP:{addr}" for addr in ext.value.get_values_for_type(x509.IPAddress))
    return names


def _wildcard_covers(wildcard: str, host: str) -> bool:
    """``*.example.com`` covers exactly one label (``a.example.com``), not the
    apex and not deeper names (``a.b.example.com``)."""
    if not wildcard.startswith("*."):
        return False
    suffix = wildcard[1:]  # ".example.com"
    return host.endswith(suffix) and host.count(".") == wildcard.count(".")


def _covers_hostname(sans: list[str], hostname: str) -> bool:
    """Exact or single-label wildcard match of ``hostname`` against SANs."""
    host = hostname.lower().rstrip(".")
    for name in sans:
        entry = name.lower().rstrip(".")
        if entry == host or _wildcard_covers(entry, host):
            return True
    return False


def _format_name(name: x509.Name) -> str:
    return name.rfc4514_string() or "-"


def probe_services(hostname: str, expected: bytes) -> dict[str, bool | None]:
    """Compare exact DER, including self-signed certificates, on fixed internal endpoints."""
    def matches(target: tuple[str, int]) -> bool | None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        try:
            with socket.create_connection(target, timeout=2) as raw:
                with context.wrap_socket(raw, server_hostname=hostname) as conn:
                    return conn.getpeercert(binary_form=True) == expected
        except OSError:
            return None

    endpoints = {"HTTPS": ("nginx", 443), "IMAPS": ("dovecot", 993), "SMTPS": ("postfix", 465)}
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(endpoints, pool.map(matches, endpoints.values())))


def build_tls_status() -> TlsStatus:
    """Read the live certificate and summarize it for the admin panel."""
    settings = get_settings()
    hostname = settings.mail_hostname
    cert_path = settings.tls_cert_file
    marker = cert_path.parent / ACME_MARKER_NAME

    try:
        pem = cert_path.read_bytes()
    except OSError as exc:
        logger.warning("Cannot read TLS certificate %s: %s", cert_path, exc)
        return TlsStatus(
            available=False,
            mode=settings.tls_mode,
            issuer_type="unknown",
            acme_managed=marker.is_file(),
            hostname=hostname,
            warnings=[f"Сертификат не найден ({cert_path}): {exc}"],
        )

    try:
        cert = x509.load_pem_x509_certificate(pem)
    except ValueError as exc:
        logger.warning("Cannot parse TLS certificate %s: %s", cert_path, exc)
        return TlsStatus(
            available=False,
            mode=settings.tls_mode,
            issuer_type="unknown",
            acme_managed=marker.is_file(),
            hostname=hostname,
            warnings=[f"Не удалось разобрать сертификат: {exc}"],
        )

    not_before = cert.not_valid_before_utc
    not_after = cert.not_valid_after_utc
    now = datetime.now(timezone.utc)
    days_left = (not_after - now).days
    sans = _san_entries(cert)
    issuer_type = _issuer_type(cert)
    hostname_covered = _covers_hostname(sans, hostname)

    warnings: list[str] = []
    served = probe_services(hostname, cert.public_bytes(Encoding.DER)) if settings.tls_probe_services else {}
    for service, matches in served.items():
        if matches is False:
            warnings.append(f"{service}: сервис отдаёт другой сертификат.")
        elif matches is None:
            warnings.append(f"{service}: не удалось проверить сертификат сервиса.")
    if not_before > now:
        warnings.append(
            f"Срок действия сертификата ещё не начался (с {not_before.date().isoformat()})."
        )
    if days_left < 0:
        warnings.append("Сертификат истёк — выпустите новый.")
    elif days_left <= EXPIRY_WARN_DAYS:
        warnings.append(f"Сертификат истекает через {days_left} дн.")
    if not hostname_covered:
        warnings.append(f"Сертификат не покрывает имя сервера {hostname}.")
    if issuer_type == "selfsigned":
        warnings.append(
            "Самоподписанный сертификат — не подтверждён публичным удостоверяющим центром."
        )

    return TlsStatus(
        available=True,
        mode=settings.tls_mode,
        issuer_type=issuer_type,
        acme_managed=marker.is_file(),
        subject=_format_name(cert.subject),
        issuer=_format_name(cert.issuer),
        not_before=not_before,
        not_after=not_after,
        days_left=days_left,
        sans=sans,
        hostname=hostname,
        hostname_covered=hostname_covered,
        served=served,
        warnings=warnings,
    )


def _domain_sans(sans: list[str], domain: str) -> list[str]:
    """SAN entries that relate to ``domain`` itself or its subtree.

    A name under the domain (``mail.example.com`` for ``example.com``) always
    relates; a parent wildcard relates only if it actually covers the domain
    on a single label level (``*.example.com`` covers ``a.example.com`` but
    neither the apex nor ``a.b.example.com``).
    """
    dom = domain.lower().rstrip(".")
    matched: list[str] = []
    for name in sans:
        entry = name.lower().rstrip(".")
        if entry.startswith("IP:"):
            continue
        if entry.startswith("*."):
            if _wildcard_covers(entry, dom):
                matched.append(name)
        elif entry == dom or entry.endswith(f".{dom}"):
            matched.append(name)
    return matched


def _resolves(name: str) -> bool | None:
    """Does ``name`` have a public A/AAAA record? ``None`` — lookup failed."""
    try:
        return bool(resolve(name, "A") or resolve(name, "AAAA"))
    except DnsLookupError:
        return None


def automation_status() -> AcmeStatus | None:
    settings = get_settings()
    if settings.tls_mode != "acme":
        return None
    now = datetime.now(timezone.utc)
    try:
        published = settings.acme_names_file.stat()
        state = json.loads((settings.tls_cert_file.parent / "acme-status.json").read_text())
        status = AcmeStatus.model_validate(state)
        if state.get("version") != str(published.st_mtime_ns):
            status.phase = "queued"
            status.message = "Изменения переданы сервису ACME."
            status.pending = []
            status.at = datetime.fromtimestamp(published.st_mtime, timezone.utc)
        limit = 900 if status.phase in {"checking", "issuing", "queued"} else 46800
        if (now - status.at).total_seconds() > limit:
            status.phase = "error"
            status.message = "Нет свежего ответа от сервиса ACME."
        return status
    except (OSError, ValueError, TypeError):
        return AcmeStatus(at=now, phase="unknown", message="Сервис ACME ещё не передал статус.")


def build_domain_tls_status(domain_name: str, client_host: str | None = None) -> DomainTlsStatus:
    """TLS status plus how the certificate relates to ``domain_name``.

    A domain's mail clients connect either to the shared ``MAIL_HOSTNAME``
    (HELO identity) or to the per-domain host ``mail.<domain>`` (recommended
    MX target) — the certificate should cover the names actually used.
    """
    base = build_tls_status()
    dom = domain_name.strip().lower().rstrip(".")
    mail_host = client_host or f"mail.{dom}"
    mail_host_covered = _covers_hostname(base.sans, mail_host)
    matching = _domain_sans(base.sans, dom)
    # wildcard вида *.example.com покрывает mail.example.com — показываем его,
    # даже если для самого домена он не «подходит» по уровню.
    for entry in base.sans:
        if entry not in matching and _covers_hostname([entry], mail_host):
            matching.append(entry)
    warnings = list(base.warnings)
    if mail_host != base.hostname and not mail_host_covered:
        warnings.append(f"Сертификат не покрывает имя {mail_host} (почтовый хост домена).")
    automation = automation_status()
    if automation and mail_host in automation.pending:
        warnings.append(f"Проверьте A/AAAA для {mail_host}: хост должен указывать на этот сервер.")
    elif not automation and (base.issuer_type != "letsencrypt" or not mail_host_covered):
        # Практическая подсказка: что мешает (или не мешает) покрытию Let's Encrypt.
        ready = _resolves(mail_host)
        if ready is False:
            warnings.append(f"A-запись {mail_host} не найдена — Let's Encrypt для этого имени невозможен.")
        elif ready is True:
            if base.issuer_type == "letsencrypt":
                warnings.append(
                    f"DNS {mail_host} готов — имя попадёт в сертификат автоматически "
                    "при следующем выпуске."
                )
            else:
                warnings.append(f"DNS {mail_host} готов — Let's Encrypt можно выпустить (TLS_MODE=acme).")
    payload = base.model_dump()
    payload.update(
        automation=automation,
        domain=dom,
        mail_host=mail_host,
        mail_host_covered=mail_host_covered,
        matching_sans=matching,
        warnings=warnings,
    )
    return DomainTlsStatus(**payload)
