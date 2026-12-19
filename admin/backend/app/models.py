"""SQLAlchemy 2.0 models — exactly mirror the MariaDB `mailpoint` schema.

Column types use MySQL/MariaDB variants (UNSIGNED integers, TIMESTAMP) so the
generated DDL matches ``db/init/01-mailpoint.sh`` character for character, while
plain generic types are used on other engines (SQLite is used by the tests).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.utils import utcnow_naive

# Unsigned / exact column types for MariaDB, portable fallbacks elsewhere.
UInt = Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql")
UBigInt = BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql")
USmallInt = SmallInteger().with_variant(mysql.SMALLINT(unsigned=True), "mysql")
# BIGINT UNSIGNED auto-increment PK: the INTEGER base keeps autoincrement
# working on SQLite (tests); MariaDB sees BIGINT UNSIGNED AUTO_INCREMENT.
UBigId = Integer().with_variant(mysql.BIGINT(unsigned=True), "mysql")
Timestamp = DateTime().with_variant(mysql.TIMESTAMP(), "mysql")


class Base(DeclarativeBase):
    """Declarative base for all MailPoint models."""


class Domain(Base):
    __tablename__ = "domain"

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    mx_host: Mapped[str | None] = mapped_column(String(253), nullable=True)
    client_host: Mapped[str | None] = mapped_column(String(253), nullable=True)
    description: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=text("''")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    quota_bytes: Mapped[int] = mapped_column(
        UBigInt, nullable=False, default=2147483648, server_default=text("2147483648")
    )
    max_mailboxes: Mapped[int] = mapped_column(
        UInt, nullable=False, default=0, server_default=text("0")
    )
    max_aliases: Mapped[int] = mapped_column(
        UInt, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        Timestamp,
        default=utcnow_naive,
        server_default=func.current_timestamp(),
        server_onupdate=func.current_timestamp(),
        onupdate=utcnow_naive,
    )

    mailboxes: Mapped[list["Mailbox"]] = relationship(
        back_populates="domain",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    aliases: Mapped[list["Alias"]] = relationship(
        back_populates="domain",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    dkim_keys: Mapped[list["DkimKey"]] = relationship(
        back_populates="domain",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Domain id={self.id} name={self.name!r}>"


class Mailbox(Base):
    __tablename__ = "mailbox"

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(
        UInt,
        ForeignKey("domain.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    local_part: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    # Stored as '{BLF-CRYPT}$2y$...' (Dovecot bcrypt scheme).
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    quota_bytes: Mapped[int] = mapped_column(
        UBigInt, nullable=False, default=2147483648, server_default=text("2147483648")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    send_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        Timestamp,
        default=utcnow_naive,
        server_default=func.current_timestamp(),
        server_onupdate=func.current_timestamp(),
        onupdate=utcnow_naive,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)

    domain: Mapped["Domain"] = relationship(back_populates="mailboxes")
    collectors: Mapped[list["MailCollector"]] = relationship(
        back_populates="mailbox",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Mailbox id={self.id} email={self.email!r}>"


class Alias(Base):
    __tablename__ = "alias"

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(
        UInt,
        ForeignKey("domain.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    destination: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )

    domain: Mapped["Domain"] = relationship(back_populates="aliases")

    def __repr__(self) -> str:
        return f"<Alias id={self.id} {self.source!r} -> {self.destination!r}>"


class Quota(Base):
    """Current usage per mailbox, maintained by Dovecot (dict quota)."""

    __tablename__ = "quota"

    username: Mapped[str] = mapped_column(String(255), primary_key=True)
    bytes: Mapped[int] = mapped_column(UBigInt, nullable=False, default=0, server_default=text("0"))
    messages: Mapped[int] = mapped_column(UInt, nullable=False, default=0, server_default=text("0"))

    def __repr__(self) -> str:
        return f"<Quota {self.username!r} bytes={self.bytes}>"


class MailCollector(Base):
    """External IMAP/POP3 account collected into a local mailbox."""

    __tablename__ = "mail_collector"
    __table_args__ = (
        UniqueConstraint(
            "mailbox_id", "protocol", "host", "username", "folder",
            name="uq_collector_account",
        ),
    )

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    mailbox_id: Mapped[int] = mapped_column(
        UInt,
        ForeignKey("mailbox.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    protocol: Mapped[str] = mapped_column(String(8), nullable=False, default="imap", server_default=text("'imap'"))
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(USmallInt, nullable=False, default=993, server_default=text("993"))
    username: Mapped[str] = mapped_column(String(255), nullable=False)
    password_enc: Mapped[str] = mapped_column(Text, nullable=False)
    folder: Mapped[str] = mapped_column(String(255), nullable=False, default="INBOX", server_default=text("'INBOX'"))
    delete_after_fetch: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    only_new: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    initialized: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    interval_minutes: Mapped[int] = mapped_column(
        USmallInt, nullable=False, default=15, server_default=text("15")
    )
    last_uid: Mapped[int] = mapped_column(UBigInt, nullable=False, default=0, server_default=text("0"))
    uid_validity: Mapped[int] = mapped_column(UBigInt, nullable=False, default=0, server_default=text("0"))
    next_run_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    last_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="never", server_default=text("'never'")
    )
    last_error: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", server_default=text("''")
    )
    last_messages: Mapped[int] = mapped_column(UInt, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        Timestamp,
        default=utcnow_naive,
        server_default=func.current_timestamp(),
        server_onupdate=func.current_timestamp(),
        onupdate=utcnow_naive,
    )

    mailbox: Mapped["Mailbox"] = relationship(back_populates="collectors")
    seen_uids: Mapped[list["MailCollectorSeen"]] = relationship(
        back_populates="collector",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<MailCollector id={self.id} {self.username!r} -> mailbox {self.mailbox_id}>"


class MailCollectorSeen(Base):
    """POP3 UIDLs already delivered for a collector (POP3 has no UID cursor)."""

    __tablename__ = "mail_collector_seen"

    collector_id: Mapped[int] = mapped_column(
        UInt,
        ForeignKey("mail_collector.id", ondelete="CASCADE"),
        primary_key=True,
    )
    uidl: Mapped[str] = mapped_column(
        String(255).with_variant(String(255, collation="utf8mb4_bin"), "mysql"),
        primary_key=True,
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )

    collector: Mapped["MailCollector"] = relationship(back_populates="seen_uids")


class DkimKey(Base):
    __tablename__ = "dkim_key"
    __table_args__ = (
        UniqueConstraint("domain_id", "selector", name="uq_dkim_domain_selector"),
    )

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(
        UInt,
        ForeignKey("domain.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    selector: Mapped[str] = mapped_column(
        String(64), nullable=False, default="mailpoint2026", server_default=text("'mailpoint2026'")
    )
    algorithm: Mapped[str] = mapped_column(
        String(8), nullable=False, default="rsa", server_default=text("'rsa'")
    )
    bits: Mapped[int] = mapped_column(
        USmallInt, nullable=False, default=2048, server_default=text("2048")
    )
    private_key: Mapped[str] = mapped_column(Text, nullable=False)
    public_key: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )
    rotated_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)

    domain: Mapped["Domain"] = relationship(back_populates="dkim_keys")

    def __repr__(self) -> str:
        return f"<DkimKey id={self.id} selector={self.selector!r}>"


class Admin(Base):
    __tablename__ = "admin"

    id: Mapped[int] = mapped_column(UInt, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        Enum("superadmin", "admin", "viewer", name="admin_role"),
        nullable=False,
        default="admin",
        server_default=text("'admin'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    failed_logins: Mapped[int] = mapped_column(
        UInt, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)

    def __repr__(self) -> str:
        return f"<Admin id={self.id} email={self.email!r} role={self.role!r}>"


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(UBigId, primary_key=True, autoincrement=True)
    admin_id: Mapped[int | None] = mapped_column(
        UInt,
        ForeignKey("admin.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=text("''")
    )
    entity_id: Mapped[int | None] = mapped_column(UInt, nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str] = mapped_column(String(45), nullable=False, default="", server_default=text("''"))
    user_agent: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=text("''")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        Timestamp, default=utcnow_naive, server_default=func.current_timestamp()
    )

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action!r}>"
