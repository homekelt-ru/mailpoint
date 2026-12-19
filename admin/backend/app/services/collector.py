"""Fetch messages from external IMAP/POP3 accounts and deliver them via LMTP."""
from __future__ import annotations

import base64
import imaplib
import ipaddress
import logging
import poplib
import re
import smtplib
import socket
import ssl
import time
from email.parser import BytesParser
from email.policy import default as default_policy
from email.utils import parseaddr
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MailCollector, MailCollectorSeen
from app.security.secrets import SecretError, decrypt_secret
from app.services.rspamd import RspamdError, check_message

logger = logging.getLogger(__name__)

MAX_MESSAGES_PER_RUN = 50
MAX_MESSAGE_BYTES = 25 * 1024 * 1024
MAX_RUN_SECONDS = 300


class CollectorError(RuntimeError):
    """A safe error message that can be shown to the administrator."""


class _PinnedIMAP4_SSL(imaplib.IMAP4_SSL):
    """IMAP4_SSL that connects to the address already validated for SSRF."""

    def __init__(self, host: str, port: int, *, address: str, **kwargs):
        self._pinned_address = address
        super().__init__(host, port, **kwargs)

    def _create_socket(self, timeout):
        sock = socket.create_connection((self._pinned_address, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


class _PinnedPOP3_SSL(poplib.POP3_SSL):
    """POP3_SSL that connects to the address already validated for SSRF."""

    def __init__(self, host: str, port: int, *, address: str, **kwargs):
        self._pinned_address = address
        super().__init__(host, port, **kwargs)

    def _create_socket(self, timeout):
        sock = socket.create_connection((self._pinned_address, self.port), timeout)
        return self.context.wrap_socket(sock, server_hostname=self.host)


class _UnixLMTP(smtplib.LMTP):
    """LMTP client over a Unix socket (smtplib only speaks TCP by default)."""

    def __init__(self, path: Path, timeout: int = 30) -> None:
        self._socket_path = str(path)
        super().__init__("localhost", 0, timeout=timeout)

    def _get_socket(self, host: str, port: int, timeout: float):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if timeout is not None:
            sock.settimeout(timeout)
        sock.connect(self._socket_path)
        return sock


def error_message(exc: Exception) -> str:
    """Map provider/library errors to safe text without host or credentials."""
    if isinstance(exc, CollectorError):
        return str(exc)
    if isinstance(exc, SecretError):
        return "Не удалось расшифровать пароль внешнего ящика"
    if isinstance(exc, socket.gaierror):
        return "Не удалось разрешить имя внешнего сервера"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "Внешний сервер не ответил вовремя"
    if isinstance(exc, imaplib.IMAP4.error):
        return "Внешний IMAP-сервер отклонил подключение или вход"
    if isinstance(exc, poplib.error_proto):
        return "Внешний POP3-сервер отклонил подключение или вход"
    if isinstance(exc, smtplib.SMTPException):
        return "Не удалось доставить письмо в MailPoint"
    if isinstance(exc, OSError):
        return "Нет связи с внешним сервером"
    return "Ошибка сборщика почты"


def _validate_external_host(host: str, port: int) -> list[str]:
    """Resolve once, reject local/reserved IPs and return addresses for pinning."""
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise CollectorError("Не удалось разрешить имя внешнего сервера") from exc
    approved: list[str] = []
    for _family, _type, _proto, _canonname, sockaddr in addresses:
        address = ipaddress.ip_address(sockaddr[0])
        if not address.is_global:
            raise CollectorError("Внешний сервер указывает на внутренний адрес")
        if sockaddr[0] not in approved:
            approved.append(sockaddr[0])
    if not approved:
        raise CollectorError("Не удалось разрешить имя внешнего сервера")
    return sorted(approved, key=lambda value: (":" in value, value))


def _envelope_sender(raw: bytes) -> str:
    """Use the original From address as envelope sender when possible."""
    header = raw.split(b"\r\n\r\n", 1)[0][:65536]
    message = BytesParser(policy=default_policy).parsebytes(header)
    _, address = parseaddr(message.get("From", ""))
    return address if "@" in address else ""


def _strip_spam_status(raw: bytes) -> bytes:
    """Remove untrusted X-Spam-Status headers (including folded continuations)."""
    separator = b"\r\n\r\n" if b"\r\n\r\n" in raw else b"\n\n"
    head, found, body = raw.partition(separator)
    if not found:
        return raw
    kept: list[bytes] = []
    skipping = False
    for line in head.splitlines(keepends=True):
        if skipping and line[:1] in (b" ", b"\t"):
            continue
        skipping = False
        if line.lower().startswith(b"x-spam-status:"):
            skipping = True
            continue
        kept.append(line)
    # head не содержит финального разделителя; не добавляем лишний CRLF/LF.
    return b"".join(kept).rstrip(b"\r\n") + separator + body


def _scan_for_spam(raw: bytes) -> bytes:
    """Scan via Rspamd and prepend a trusted X-Spam-Status for Dovecot sieve."""
    settings = get_settings()
    if not settings.rspamd_password:
        return raw
    cleaned = _strip_spam_status(raw)
    try:
        spam, score, required = check_message(cleaned)
    except RspamdError as exc:
        raise CollectorError("Не удалось проверить письмо антиспамом") from exc
    status = "Yes" if spam else "No"
    header = f"X-Spam-Status: {status}, score={score:.1f} required={required:.1f}\r\n".encode()
    return header + cleaned


def _deliver(recipient: str, raw: bytes) -> None:
    settings = get_settings()
    if not raw.strip():
        raise CollectorError("Пустое письмо от внешнего сервера")
    raw = _scan_for_spam(raw)
    sender = _envelope_sender(raw)
    if settings.lmtp_socket:
        path = Path(settings.lmtp_socket)
        if not path.exists():
            raise CollectorError("LMTP-сокет MailPoint недоступен")
        client = _UnixLMTP(path)
    else:
        client = smtplib.LMTP(settings.lmtp_host, settings.lmtp_port, timeout=30)
    with client:
        client.sendmail(sender, [recipient], raw)


def collect(collector: MailCollector, db: Session) -> tuple[int, bool]:
    """Deliver one batch and return ``(messages, has_more)``."""
    mailbox = collector.mailbox
    if mailbox is None:
        raise CollectorError("Почтовый ящик не найден")
    if not mailbox.is_active:
        raise CollectorError("Почтовый ящик отключён")
    if mailbox.send_only:
        raise CollectorError("Ящик работает только на отправку")
    if mailbox.domain is not None and not mailbox.domain.is_active:
        raise CollectorError("Домен отключён")
    resolved = _validate_external_host(collector.host, collector.port)
    addresses = resolved if isinstance(resolved, list) else []
    password = decrypt_secret(collector.password_enc)
    if collector.protocol == "pop3":
        return _collect_pop3(collector, db, password, mailbox.email, addresses)
    return _collect_imap(collector, db, password, mailbox.email, addresses)


def _imap_message_size(client: imaplib.IMAP4, uid: int) -> int | None:
    status, parts = client.uid("fetch", str(uid), "(RFC822.SIZE)")
    if status != "OK":
        return None
    for part in parts:
        candidates = part if isinstance(part, tuple) else (part,)
        for item in candidates:
            if isinstance(item, bytes):
                match = re.search(rb"RFC822\.SIZE (\d+)", item)
                if match:
                    return int(match.group(1))
    return None


def _imap_baseline(client: imaplib.IMAP4) -> int:
    """Highest existing UID, so the first run with only_new skips old mail."""
    response, data = client.response("UIDNEXT")
    if response == "UIDNEXT" and data and data[0] is not None:
        return max(int(data[0]) - 1, 0)
    status, data = client.uid("search", None, "ALL")
    if status != "OK":
        raise CollectorError("Не удалось определить границу старых писем")
    uids = [int(item) for item in (data[0] or b"").split() if item.isdigit()]
    return max(uids, default=0)


def _imap_utf7_encode(value: str) -> str:
    """Encode an IMAP mailbox name using modified UTF-7 (RFC 3501)."""
    out: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        if not buffer:
            return
        encoded = base64.b64encode("".join(buffer).encode("utf-16-be")).decode("ascii")
        encoded = encoded.rstrip("=").replace("/", ",")
        out.append("&" + encoded + "-")
        buffer.clear()

    for char in value:
        if ord(char) < 128:
            flush()
            out.append("&-" if char == "&" else char)
        else:
            buffer.append(char)
    flush()
    return "".join(out)


def _imap_login(client: imaplib.IMAP4, username: str, password: str) -> None:
    if username.isascii() and password.isascii():
        client.login(username, password)
        return
    def authenticate(_challenge: bytes) -> bytes:
        return b"\x00" + username.encode("utf-8") + b"\x00" + password.encode("utf-8")
    status, _data = client.authenticate("PLAIN", authenticate)
    if status != "OK":
        raise CollectorError("Внешний IMAP-сервер отклонил подключение или вход")


def _collect_imap(
    collector: MailCollector, db: Session, password: str, recipient: str,
    addresses: list[str] | None = None,
) -> tuple[int, bool]:
    context = ssl.create_default_context()
    if addresses:
        client = _PinnedIMAP4_SSL(
            collector.host, collector.port, address=addresses[0],
            ssl_context=context, timeout=20,
        )
    else:
        client = imaplib.IMAP4_SSL(
            collector.host, collector.port, ssl_context=context, timeout=20
        )
    try:
        _imap_login(client, collector.username, password)
        encoded_folder = _imap_utf7_encode(collector.folder)
        status, _ = client.select(f'"{encoded_folder}"', readonly=False)
        if status != "OK":
            raise CollectorError("Не удалось открыть папку внешнего ящика")
        response, uidvalidity_data = client.response("UIDVALIDITY")
        if response != "UIDVALIDITY" or not uidvalidity_data or uidvalidity_data[0] is None:
            raise CollectorError("Сервер не сообщил UIDVALIDITY")
        uidvalidity = int(uidvalidity_data[0])
        if collector.only_new and (not collector.initialized or collector.uid_validity != uidvalidity):
            # First run (or changed UIDVALIDITY): remember the current edge and skip history.
            baseline = _imap_baseline(client)
            collector.uid_validity = uidvalidity
            collector.last_uid = baseline
            collector.initialized = True
            db.commit()
            return 0, False
        if collector.uid_validity != uidvalidity:
            collector.uid_validity = uidvalidity
            collector.last_uid = 0
            db.commit()
        if not collector.initialized:
            collector.initialized = True
            db.commit()
        last_uid = collector.last_uid
        status, data = client.uid("search", None, f"UID {last_uid + 1}:*")
        if status != "OK":
            raise CollectorError("Не удалось получить список писем")
        uids = sorted(
            int(item) for item in (data[0] or b"").split() if item.isdigit()
        )
        uids = [uid for uid in uids if uid > last_uid]
        has_more = len(uids) > MAX_MESSAGES_PER_RUN
        deadline = time.monotonic() + MAX_RUN_SECONDS
        delivered = []
        for uid in uids[:MAX_MESSAGES_PER_RUN]:
            if time.monotonic() > deadline:
                has_more = True
                break
            size = _imap_message_size(client, uid)
            if size is not None and size > MAX_MESSAGE_BYTES:
                logger.warning(
                    "Collector %s skipped oversized IMAP message UID %s (%s bytes)",
                    collector.id, uid, size,
                )
                collector.last_uid = uid
                db.commit()
                continue
            status, parts = client.uid("fetch", str(uid), "(BODY.PEEK[])")
            raw = next(
                (part[1] for part in parts if isinstance(part, tuple) and len(part) > 1),
                None,
            )
            if status != "OK" or not raw:
                raise CollectorError(f"Не удалось прочитать письмо UID {uid}")
            _deliver(recipient, raw)
            collector.last_uid = uid
            collector.last_messages += 1
            db.commit()
            if collector.delete_after_fetch:
                status_del, _ = client.uid("store", str(uid), "+FLAGS", "(\\Deleted)")
                if status_del != "OK":
                    raise CollectorError("Не удалось пометить письмо удалённым на сервере")
            delivered.append(uid)

        if collector.delete_after_fetch and delivered:
            uid_set = ",".join(str(uid) for uid in delivered)
            try:
                status, _ = client.uid("expunge", uid_set)
            except imaplib.IMAP4.error:
                status = "BAD"
            if status != "OK":
                try:
                    client.uid("store", uid_set, "-FLAGS", "(\\Deleted)")
                except Exception:  # noqa: BLE001 - best-effort cleanup
                    pass
                raise CollectorError(
                    "Сервер не поддерживает удаление по UID; письма не удалены"
                )
        return len(delivered), has_more
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001 - logout must not hide the real error
            pass


def _pop3_message_size(client: poplib.POP3, number: int) -> int | None:
    try:
        response = client.list(number)
    except poplib.error_proto:
        return None
    if isinstance(response, bytes):
        response = response.decode("ascii", "replace")
    if isinstance(response, tuple):
        # Совместимость с простыми тестовыми/сторонними реализациями.
        response = " ".join(
            part.decode("ascii", "replace") if isinstance(part, bytes) else str(part)
            for part in response if part is not None
        )
    parts = str(response).split()
    if len(parts) >= 3 and parts[0].upper() == "+OK" and parts[2].isdigit():
        return int(parts[2])
    return None


def _collect_pop3(
    collector: MailCollector, db: Session, password: str, recipient: str,
    addresses: list[str] | None = None,
) -> tuple[int, bool]:
    context = ssl.create_default_context()
    if addresses:
        client = _PinnedPOP3_SSL(
            collector.host, collector.port, address=addresses[0],
            timeout=20, context=context,
        )
    else:
        client = poplib.POP3_SSL(
            collector.host, collector.port, timeout=20, context=context
        )
    try:
        client.user(collector.username)
        client.pass_(password)
        _response, listings, _octets = client.uidl()
        seen_rows = db.execute(
            select(MailCollectorSeen.uidl).where(
                MailCollectorSeen.collector_id == collector.id
            )
        ).scalars().all()
        seen = set(seen_rows)
        current: set[str] = set()
        pending: list[tuple[int, str]] = []
        for line in listings:
            parts = line.decode("ascii", "replace").split(None, 1)
            if len(parts) != 2:
                continue
            current.add(parts[1])
            if parts[1] not in seen:
                pending.append((int(parts[0]), parts[1]))
        if collector.only_new and not collector.initialized:
            # First run: remember existing UIDLs without downloading their messages.
            for uidl in current:
                db.add(MailCollectorSeen(collector_id=collector.id, uidl=uidl[:255]))
            collector.initialized = True
            db.commit()
            return 0, False
        stale = seen - current
        if stale:
            stale_list = list(stale)
            for start in range(0, len(stale_list), 500):
                db.execute(
                    delete(MailCollectorSeen).where(
                        MailCollectorSeen.collector_id == collector.id,
                        MailCollectorSeen.uidl.in_(stale_list[start:start + 500]),
                    )
                )
            db.commit()
        has_more = len(pending) > MAX_MESSAGES_PER_RUN
        deadline = time.monotonic() + MAX_RUN_SECONDS
        delivered = 0
        for number, uidl in pending[:MAX_MESSAGES_PER_RUN]:
            if time.monotonic() > deadline:
                has_more = True
                break
            size = _pop3_message_size(client, number)
            if size is not None and size > MAX_MESSAGE_BYTES:
                logger.warning(
                    "Collector %s skipped oversized POP3 message UIDL %s (%s bytes)",
                    collector.id, uidl, size,
                )
                db.add(MailCollectorSeen(collector_id=collector.id, uidl=uidl[:255]))
                db.commit()
                continue
            _response, lines, _octets = client.retr(number)
            _deliver(recipient, b"\r\n".join(lines) + b"\r\n")
            collector.last_messages += 1
            db.add(MailCollectorSeen(collector_id=collector.id, uidl=uidl[:255]))
            db.commit()
            if collector.delete_after_fetch:
                client.dele(number)
            delivered += 1
        if not collector.initialized:
            collector.initialized = True
            db.commit()
        return delivered, has_more
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001 - quit must not hide the real error
            pass
