"""Application configuration (pydantic-settings, environment driven)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── Storage / infrastructure ───────────────────────────────────────
    database_url: str = "mysql+pymysql://mailpoint:mailpoint@mariadb:3306/mailpoint"
    redis_url: str = "redis://localhost:6379/1"

    # ── Security ───────────────────────────────────────────────────────
    session_secret: str = ""
    collector_secret: str = ""
    session_ttl_seconds: int = 8 * 60 * 60

    # ── Ops bridge (postfix container) ─────────────────────────────────
    ops_bridge_url: str = "http://postfix:9090"
    ops_bridge_token: str = ""

    # ── Rspamd ─────────────────────────────────────────────────────────
    rspamd_url: str = "http://rspamd:11334"
    rspamd_password: str = ""

    # ── Mail system identity ────────────────────────────────────────────
    mail_hostname: str = "mail.example.com"
    mail_domain: str = "example.com"
    mail_ip: str | None = None

    # ── Paths / modes ──────────────────────────────────────────────────
    logs_dir: str = "/var/log/mail"
    tls_mode: Literal["selfsigned", "acme"] = "selfsigned"
    tls_cert_file: Path = Path("/etc/ssl/mailpoint/mail.crt")
    tls_probe_services: bool = False
    acme_names_file: Path = Path("/acme-names/domains.txt")
    dkim_key_dir: str = "/var/lib/rspamd/dkim"
    fail2ban_dir: Path = Path("/exceptions")
    fail2ban_control: Path = Path("/run/mp-f2b/control.sock")

    # ── Misc ───────────────────────────────────────────────────────────
    log_level: str = "INFO"
    default_dkim_selector: str = "mailpoint2026"
    default_dkim_bits: int = 2048
    collector_enabled: bool = False
    lmtp_socket: Path | None = Path("/lmtp/lmtp")
    lmtp_host: str = "dovecot"
    lmtp_port: int = 24


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings object (cached)."""
    return Settings()
