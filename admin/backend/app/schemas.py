"""Pydantic v2 schemas for all API requests and responses (English JSON keys)."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

Role = Literal["superadmin", "admin", "viewer"]
LogSource = Literal["postfix", "dovecot", "rspamd"]

# ── Validation patterns ─────────────────────────────────────────────────
LOCAL_PART_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?$", re.IGNORECASE)
DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$",
    re.IGNORECASE,
)


def is_valid_local_part(value: str) -> bool:
    return bool(LOCAL_PART_RE.match(value))


def is_valid_domain(value: str) -> bool:
    return value.isascii() and bool(DOMAIN_RE.fullmatch(value))


def is_valid_alias_endpoint(value: str) -> bool:
    """Alias source/destination: a full email address or ``@domain`` (catch-all)."""
    if value.startswith("@"):
        return is_valid_domain(value[1:])
    return bool(EMAIL_RE.match(value))


class _OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Common ─────────────────────────────────────────────────────────────
class OkResponse(BaseModel):
    ok: bool = True


class DetailResponse(BaseModel):
    detail: str


# ── Auth ───────────────────────────────────────────────────────────────
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: EmailStr) -> str:
        return str(value).lower()


class LoginResponse(BaseModel):
    twofa_required: bool


class TwoFARequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)

    @field_validator("code")
    @classmethod
    def _digits(cls, value: str) -> str:
        code = value.strip()
        if not code.isdigit():
            raise ValueError("code must contain digits only")
        return code


class TwoFASetupRequest(BaseModel):
    """Optional password confirmation for a 2FA re-setup."""

    password: str = Field(default="", max_length=256)


class TwoFASetupResponse(BaseModel):
    secret: str
    otpauth_url: str


class MeResponse(BaseModel):
    id: int
    email: EmailStr
    role: Role
    totp_enabled: bool


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


# ── Domains ────────────────────────────────────────────────────────────
class DomainMx(BaseModel):
    mx_host: str | None = None
    client_host: str | None = None

    @field_validator("mx_host", "client_host")
    @classmethod
    def _mx_host(cls, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        host = value.strip().lower().removesuffix(".")
        if not value.isascii() or not is_valid_domain(host) or host.split(".")[-1].isdigit():
            raise ValueError("invalid hostname")
        return host


class DomainCreate(DomainMx):
    name: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=255)
    is_active: bool = True
    quota_bytes: int = Field(default=2147483648, ge=0)
    max_mailboxes: int = Field(default=0, ge=0)
    max_aliases: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        name = value.strip().lower().rstrip(".")
        if not value.isascii() or not is_valid_domain(name) or len(name) > 248:
            raise ValueError("invalid domain name")
        return name

    @field_validator("description")
    @classmethod
    def _desc(cls, value: str) -> str:
        return value.strip()


class DomainUpdate(DomainMx):
    name: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    quota_bytes: int | None = Field(default=None, ge=0)
    max_mailboxes: int | None = Field(default=None, ge=0)
    max_aliases: int | None = Field(default=None, ge=0)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        name = value.strip().lower().rstrip(".")
        if not value.isascii() or not is_valid_domain(name):
            raise ValueError("invalid domain name")
        return name


class DomainOut(_OrmModel):
    id: int
    name: str
    mx_host: str | None = None
    client_host: str | None = None
    description: str
    is_active: bool
    quota_bytes: int
    max_mailboxes: int
    max_aliases: int
    mailboxes_count: int = 0
    aliases_count: int = 0
    created_at: datetime | None = None


# ── DNS verification ───────────────────────────────────────────────────
class DNSRecord(BaseModel):
    type: str
    host: str
    value: str
    ok: bool | None = None
    actual: str | None = None


class DNSResponse(BaseModel):
    records: list[DNSRecord]
    verified_at: datetime


# ── DKIM ───────────────────────────────────────────────────────────────
class DkimKeyOut(_OrmModel):
    id: int
    selector: str
    bits: int
    is_active: bool
    created_at: datetime | None = None
    rotated_at: datetime | None = None
    txt_record: str = ""


class DkimCreateRequest(BaseModel):
    selector: str = Field(default="mailpoint2026", min_length=1, max_length=64)
    bits: int = Field(default=2048, ge=1024, le=4096)

    @field_validator("selector")
    @classmethod
    def _selector(cls, value: str) -> str:
        selector = value.strip().lower()
        if not re.match(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$", selector):
            raise ValueError("invalid DKIM selector")
        return selector

    @field_validator("bits")
    @classmethod
    def _bits(cls, value: int) -> int:
        if value not in (1024, 2048, 4096):
            raise ValueError("bits must be one of 1024, 2048, 4096")
        return value


# ── Mailboxes ──────────────────────────────────────────────────────────
class MailboxCreate(BaseModel):
    domain_id: int = Field(ge=1)
    local_part: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=256)
    quota_bytes: int | None = Field(default=None, ge=0)
    is_active: bool = True
    send_only: bool = False

    @field_validator("local_part")
    @classmethod
    def _local(cls, value: str) -> str:
        local_part = value.strip().lower()
        if not is_valid_local_part(local_part):
            raise ValueError("invalid mailbox local part")
        return local_part


class MailboxUpdate(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    local_part: str | None = Field(default=None, max_length=128)
    quota_bytes: int | None = Field(default=None, ge=0)
    is_active: bool | None = None
    send_only: bool | None = None


class MailboxPasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=256)


class MailboxOut(_OrmModel):
    id: int
    domain_id: int
    local_part: str
    email: str
    quota_bytes: int
    is_active: bool
    send_only: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
    last_login_at: datetime | None = None
    quota_used_bytes: int = 0
    quota_used_messages: int = 0


class MailboxListResponse(BaseModel):
    items: list[MailboxOut]
    total: int


class MailboxConnection(BaseModel):
    """Settings for configuring a desktop or mobile mail client."""

    email: str
    username: str
    imap_host: str
    imap_port: int = 993
    imap_security: str = "SSL/TLS"
    pop3_host: str
    pop3_port: int = 995
    pop3_security: str = "SSL/TLS"
    smtp_host: str
    smtp_port: int = 465
    smtp_security: str = "SSL/TLS"
    smtp_starttls_port: int = 587
    webmail_url: str


# ── Mail collectors (external IMAP/POP3 accounts) ──────────────────────
CollectorProtocol = Literal["imap", "pop3"]
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")


def _collector_host(value: str) -> str:
    host = value.strip().lower().removesuffix(".")
    if not host.isascii() or ".." in host or not _HOST_RE.fullmatch(host):
        raise ValueError("invalid hostname")
    return host


def _collector_text(value: str, *, field: str) -> str:
    text = value.strip()
    if any(char in text for char in "\r\n"):
        raise ValueError(f"{field} must be a single line")
    return text


class CollectorBase(BaseModel):
    label: str = Field(default="", max_length=255)
    protocol: CollectorProtocol = "imap"
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=993, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=255)
    folder: str = Field(default="INBOX", max_length=255)
    delete_after_fetch: bool = False
    only_new: bool = False
    is_active: bool = True
    interval_minutes: int = Field(default=15, ge=1, le=1440)

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return _collector_text(value, field="label")

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        return _collector_host(value)

    @field_validator("username", "folder")
    @classmethod
    def _line(cls, value: str) -> str:
        return _collector_text(value, field="value")

    @field_validator("folder")
    @classmethod
    def _folder(cls, value: str) -> str:
        if '"' in value or "\\" in value:
            raise ValueError("invalid folder")
        return value


class CollectorCreate(CollectorBase):
    mailbox_id: int = Field(ge=1)
    password: str = Field(min_length=1, max_length=512)


class CollectorUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=255)
    protocol: CollectorProtocol | None = None
    host: str | None = Field(default=None, min_length=1, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=512)
    folder: str | None = Field(default=None, max_length=255)
    delete_after_fetch: bool | None = None
    only_new: bool | None = None
    is_active: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=1440)

    @field_validator("label")
    @classmethod
    def _label(cls, value: str | None) -> str | None:
        return None if value is None else _collector_text(value, field="label")

    @field_validator("host")
    @classmethod
    def _host(cls, value: str | None) -> str | None:
        return None if value is None else _collector_host(value)

    @field_validator("username", "folder")
    @classmethod
    def _line(cls, value: str | None) -> str | None:
        return None if value is None else _collector_text(value, field="value")

    @field_validator("folder")
    @classmethod
    def _folder(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if '"' in value or "\\" in value:
            raise ValueError("invalid folder")
        return value


class CollectorOut(BaseModel):
    id: int
    mailbox_id: int
    mailbox_email: str
    label: str
    protocol: CollectorProtocol
    host: str
    port: int
    username: str
    folder: str
    delete_after_fetch: bool
    only_new: bool
    is_active: bool
    interval_minutes: int
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_status: str
    last_error: str = ""
    last_messages: int = 0
    created_at: datetime | None = None


# ── Aliases ────────────────────────────────────────────────────────────
class AliasCreate(BaseModel):
    domain_id: int = Field(ge=1)
    source: str = Field(min_length=1, max_length=255)
    destination: str = Field(min_length=1, max_length=255)
    is_active: bool = True

    @field_validator("source", "destination")
    @classmethod
    def _endpoint(cls, value: str) -> str:
        endpoint = value.strip().lower()
        if not is_valid_alias_endpoint(endpoint):
            raise ValueError("must be an email address or @domain")
        return endpoint


class AliasUpdate(BaseModel):
    source: str | None = Field(default=None, min_length=1, max_length=255)
    destination: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None

    @field_validator("source", "destination")
    @classmethod
    def _endpoint(cls, value: str | None) -> str | None:
        if value is None:
            return None
        endpoint = value.strip().lower()
        if not is_valid_alias_endpoint(endpoint):
            raise ValueError("must be an email address or @domain")
        return endpoint


class AliasOut(_OrmModel):
    id: int
    domain_id: int
    source: str
    destination: str
    is_active: bool
    created_at: datetime | None = None


class AliasListResponse(BaseModel):
    items: list[AliasOut]
    total: int


# ── Mail queue ─────────────────────────────────────────────────────────
class QueueItem(BaseModel):
    id: str
    sender: str = ""
    recipients: list[str] = Field(default_factory=list)
    size: int = 0
    arrival: str = ""
    status: str = ""
    error: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _map_size(cls, data: Any) -> Any:
        # The ops-bridge reports the message size as ``message_size``.
        if isinstance(data, dict) and data.get("message_size") is not None:
            data = {**data, "size": data["message_size"]}
        return data

    @field_validator("id", mode="before")
    @classmethod
    def _id(cls, value: Any) -> str:
        return "" if value is None else str(value)

    @field_validator("recipients", mode="before")
    @classmethod
    def _recipients(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return [str(item) for item in value]

    @field_validator("size", mode="before")
    @classmethod
    def _size(cls, value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @field_validator("arrival", "status", mode="before")
    @classmethod
    def _str(cls, value: Any) -> str:
        return "" if value is None else str(value)


class QueueResponse(BaseModel):
    items: list[QueueItem]
    total: int


# ── Logs ───────────────────────────────────────────────────────────────
class LogLine(BaseModel):
    ts: str = ""
    text: str


class LogsResponse(BaseModel):
    lines: list[LogLine]
    truncated: bool = False


# ── Stats ──────────────────────────────────────────────────────────────
class RspamdStats(BaseModel):
    drop_updated: datetime | None = None
    drop_count: int = 0
    drop_state: Literal["ok", "stale", "missing", "unknown"] = "unknown"
    scanned: int = 0
    spam: int = 0
    ham: int = 0


class RecentLogin(BaseModel):
    email: str
    at: datetime | None = None
    ip: str = ""


class MailDisk(BaseModel):
    total_bytes: int
    available_bytes: int
    total_inodes: int
    available_inodes: int


class StatsOverview(BaseModel):
    domains: int
    mailboxes: int
    aliases: int
    queue_size: int
    rspamd: RspamdStats = Field(default_factory=RspamdStats)
    storage_bytes: int = 0
    mail_disk: MailDisk | None = None
    recent_logins: list[RecentLogin] = Field(default_factory=list)
    recent_audit: list["AuditEntry"] = Field(default_factory=list)


# ── Admins ─────────────────────────────────────────────────────────────
class AdminCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)
    role: Role = "admin"

    @field_validator("email")
    @classmethod
    def _lower(cls, value: EmailStr) -> str:
        return str(value).lower()


class AdminUpdate(BaseModel):
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)
    role: Role | None = None
    is_active: bool | None = None

    @field_validator("email")
    @classmethod
    def _lower(cls, value: EmailStr | None) -> str | None:
        return None if value is None else str(value).lower()


class AdminOut(_OrmModel):
    id: int
    email: EmailStr
    role: Role
    is_active: bool
    totp_enabled: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None


# ── TLS ────────────────────────────────────────────────────────────────
class TlsStatus(BaseModel):
    """The TLS certificate currently served by nginx/postfix/dovecot."""

    available: bool = False
    mode: Literal["selfsigned", "acme"] = "selfsigned"
    issuer_type: Literal["letsencrypt", "selfsigned", "other", "unknown"] = "unknown"
    acme_managed: bool = False
    subject: str | None = None
    issuer: str | None = None
    not_before: datetime | None = None
    not_after: datetime | None = None
    days_left: int | None = None
    sans: list[str] = Field(default_factory=list)
    hostname: str = ""
    hostname_covered: bool = False
    served: dict[str, bool | None] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class AcmeEvent(BaseModel):
    at: datetime
    phase: str
    message: str


class AcmeStatus(AcmeEvent):
    pending: list[str] = Field(default_factory=list)
    history: list[AcmeEvent] = Field(default_factory=list)


class DomainTlsStatus(TlsStatus):
    """TLS status scoped to a mail domain (tab «TLS» of the domain)."""

    domain: str = ""
    mail_host: str = ""
    mail_host_covered: bool = False
    matching_sans: list[str] = Field(default_factory=list)
    automation: AcmeStatus | None = None


# ── Audit ──────────────────────────────────────────────────────────────
class AuditEntry(_OrmModel):
    id: int
    admin_email: EmailStr | None = None
    action: str
    entity: str = ""
    entity_id: int | None = None
    details: dict[str, Any] | None = None
    ip: str = ""
    created_at: datetime | None = None


class AuditResponse(BaseModel):
    items: list[AuditEntry]
    total: int


# Resolve forward references used above.
StatsOverview.model_rebuild()
