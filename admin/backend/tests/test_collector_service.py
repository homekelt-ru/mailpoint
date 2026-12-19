"""Collector protocol logic with fake IMAP/POP3 servers."""
from __future__ import annotations

import socket
import ssl

import pytest
from sqlalchemy.orm import Session

from app.models import Domain, Mailbox, MailCollector, MailCollectorSeen
from app.services import collector as service


def _collector(db: Session, protocol: str) -> MailCollector:
    domain = Domain(name="example.com")
    db.add(domain)
    db.flush()
    mailbox = Mailbox(
        domain_id=domain.id,
        local_part="alice",
        email="alice@example.com",
        password="{BLF-CRYPT}$2y$fake",
    )
    db.add(mailbox)
    db.flush()
    collector = MailCollector(
        mailbox_id=mailbox.id,
        protocol=protocol,
        host="imap.yandex.ru" if protocol == "imap" else "pop.yandex.ru",
        port=993 if protocol == "imap" else 995,
        username="alice@yandex.ru",
        password_enc="encrypted",
        folder="INBOX",
        is_active=True,
    )
    db.add(collector)
    db.commit()
    return collector


def test_imap_only_new_skips_existing(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []
    state = {"uids": b"", "uidnext": b"6"}

    class FakeIMAP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, username, password):
            pass

        def select(self, folder, readonly=False):
            return "OK", [b"1"]

        def response(self, key):
            if key == "UIDVALIDITY":
                return "UIDVALIDITY", [b"55"]
            if key == "UIDNEXT":
                return "UIDNEXT", [state["uidnext"]]
            raise AssertionError(key)

        def uid(self, command, *args):
            if command == "search":
                return "OK", [state["uids"]]
            if command == "fetch":
                return "OK", [(b"x", b"From: a@example.org\r\n\r\nnew body")]
            raise AssertionError(command)

        def logout(self):
            pass

    monkeypatch.setattr(service.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "imap")
    collector.only_new = True
    collector.initialized = False
    db.commit()

    assert service.collect(collector, db) == (0, False)
    assert delivered == []
    assert collector.last_uid == 5
    assert collector.initialized is True

    state["uids"] = b"6"
    assert service.collect(collector, db) == (1, False)
    assert len(delivered) == 1
    assert collector.last_uid == 6


def test_pop3_only_new_skips_existing(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []
    state = {"lines": [b"1 uid-one", b"2 uid-two"], "next": 3}

    class FakePOP3:
        def __init__(self, *args, **kwargs):
            pass

        def user(self, username):
            pass

        def pass_(self, password):
            pass

        def uidl(self):
            return "+OK", list(state["lines"]), 0

        def list(self, number):
            return f"+OK {number} 100"

        def retr(self, number):
            return "+OK", [b"From: a@example.org", b"Subject: hi", b"", b"body"], 0

        def dele(self, number):
            pass

        def quit(self):
            pass

    monkeypatch.setattr(service.poplib, "POP3_SSL", FakePOP3)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "pop3")
    collector.only_new = True
    collector.initialized = False
    db.commit()

    assert service.collect(collector, db) == (0, False)
    assert delivered == []
    assert collector.initialized is True
    assert db.query(MailCollectorSeen).filter_by(collector_id=collector.id).count() == 2

    state["lines"].append(b"3 uid-three")
    assert service.collect(collector, db) == (1, False)
    assert len(delivered) == 1
    assert db.query(MailCollectorSeen).filter_by(collector_id=collector.id).count() == 3


def test_validate_external_host(monkeypatch) -> None:
    monkeypatch.setattr(
        service.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 993))],
    )
    with pytest.raises(service.CollectorError):
        service._validate_external_host("internal.example", 993)
    monkeypatch.setattr(
        service.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 993))],
    )
    service._validate_external_host("imap.yandex.ru", 993)


def test_imap_batch_and_cursor(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []
    deleted: list[str] = []

    class FakeIMAP:
        capabilities = ("IMAP4REV1", "UIDPLUS")

        def __init__(self, host, port, ssl_context=None, timeout=20):
            assert (host, port) == ("imap.yandex.ru", 993)
            assert ssl_context is not None
            assert ssl_context.verify_mode == ssl.CERT_REQUIRED
            assert ssl_context.check_hostname is True

        def login(self, username, password):
            assert (username, password) == ("alice@yandex.ru", "app-password")

        def select(self, folder, readonly=False):
            assert folder == '"INBOX"'
            return "OK", [b"1"]

        def response(self, key):
            assert key == "UIDVALIDITY"
            return "UIDVALIDITY", [b"77"]

        def uid(self, command, *args):
            if command == "search":
                return "OK", [b"1 2 3"]
            if command == "fetch":
                return "OK", [(b"x", b"From: Alice <a@example.org>\r\nSubject: hi\r\n\r\nbody")]
            if command == "store":
                deleted.append("store")
                return "OK", [b"1"]
            if command == "expunge":
                deleted.append("expunge")
                return "OK", [b"1"]
            raise AssertionError(command)

        def logout(self):
            pass

    monkeypatch.setattr(service.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "imap")
    collector.delete_after_fetch = True
    db.commit()

    count, has_more = service.collect(collector, db)
    assert count == 3 and has_more is False
    assert len(delivered) == 3
    assert collector.last_uid == 3
    assert collector.uid_validity == 77
    assert deleted.count("store") == 3
    assert deleted[-1] == "expunge"
    assert service._envelope_sender(delivered[0]) == "a@example.org"


def test_imap_has_more_and_uidvalidity_reset(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []

    class FakeIMAP:
        capabilities = ("IMAP4REV1",)

        def __init__(self, *args, **kwargs):
            pass

        def login(self, username, password):
            pass

        def select(self, folder, readonly=False):
            return "OK", [b"1"]

        def response(self, key):
            return "UIDVALIDITY", [b"99"]

        def uid(self, command, *args):
            if command == "search":
                return "OK", [b" ".join(str(i).encode() for i in range(1, 61))]
            if command == "fetch":
                return "OK", [(b"x", b"From: a@example.org\r\n\r\nbody")]
            raise AssertionError(command)

        def logout(self):
            pass

    monkeypatch.setattr(service.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "imap")
    collector.uid_validity = 1
    collector.last_uid = 500
    db.commit()

    count, has_more = service.collect(collector, db)
    assert count == service.MAX_MESSAGES_PER_RUN
    assert has_more is True
    assert collector.uid_validity == 99
    assert collector.last_uid == service.MAX_MESSAGES_PER_RUN
    assert len(delivered) == service.MAX_MESSAGES_PER_RUN


def test_imap_skips_oversized_message(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []

    class FakeIMAP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, username, password):
            pass

        def select(self, folder, readonly=False):
            return "OK", [b"1"]

        def response(self, key):
            return "UIDVALIDITY", [b"42"]

        def uid(self, command, *args):
            if command == "search":
                return "OK", [b"7 8"]
            if command == "fetch":
                if args[-1] == "(RFC822.SIZE)":
                    uid = int(args[0])
                    size = 30_000_000 if uid == 7 else 100
                    return "OK", [f"1 (RFC822.SIZE {size})".encode()]
                return "OK", [(b"x", b"From: a@example.org\r\n\r\nbody")]
            raise AssertionError(command)

        def logout(self):
            pass

    monkeypatch.setattr(service.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "imap")
    collector.uid_validity = 42
    collector.last_uid = 0
    db.commit()

    count, has_more = service.collect(collector, db)
    assert count == 1
    assert has_more is False
    assert collector.last_uid == 8
    assert len(delivered) == 1


def test_pop3_skips_oversized_message(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []

    class FakePOP3:
        def __init__(self, *args, **kwargs):
            pass

        def user(self, username):
            pass

        def pass_(self, password):
            pass

        def uidl(self):
            return "+OK", [b"1 big-uidl", b"2 small-uidl"], 0

        def list(self, number):
            size = 30_000_000 if number == 1 else 100
            return f"+OK {number} {size}"

        def retr(self, number):
            return "+OK", [b"From: a@example.org", b"", b"body"], 0

        def dele(self, number):
            pass

        def quit(self):
            pass

    monkeypatch.setattr(service.poplib, "POP3_SSL", FakePOP3)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "pop3")

    count, has_more = service.collect(collector, db)
    assert count == 1
    assert has_more is False
    assert len(delivered) == 1
    assert db.query(MailCollectorSeen).filter_by(collector_id=collector.id).count() == 2


def test_imap_utf7_and_spam_header_filter() -> None:
    assert service._imap_utf7_encode("INBOX") == "INBOX"
    assert service._imap_utf7_encode("A&B") == "A&-B"
    assert service._imap_utf7_encode("Папка") == "&BB8EMAQ,BDoEMA-"
    raw = b"From: a@example.org\r\nX-Spam-Status: Yes\r\n\tfolded\r\nSubject: hi\r\n\r\nbody"
    cleaned = service._strip_spam_status(raw)
    assert b"X-Spam-Status" not in cleaned
    assert b"Subject: hi" in cleaned
    raw_last = b"From: a@example.org\r\nSubject: hi\r\nX-Spam-Status: Yes\r\n\r\ntext\r\n\r\nmore"
    assert service._strip_spam_status(raw_last) == b"From: a@example.org\r\nSubject: hi\r\n\r\ntext\r\n\r\nmore"


def test_pop3_uidl_dedup(db: Session, monkeypatch) -> None:
    delivered: list[bytes] = []

    class FakePOP3:
        def __init__(self, host, port, timeout=20, context=None):
            assert (host, port) == ("pop.yandex.ru", 995)
            assert context is not None
            assert context.verify_mode == ssl.CERT_REQUIRED
            assert context.check_hostname is True

        def user(self, username):
            assert username == "alice@yandex.ru"

        def pass_(self, password):
            assert password == "app-password"

        def uidl(self):
            return "+OK", [b"1 uid-one", b"2 uid-two"], 0

        def list(self, number):
            return f"+OK {number} 100"

        def retr(self, number):
            return "+OK", [b"From: a@example.org", b"Subject: hi", b"", b"body"], 0

        def dele(self, number):
            raise AssertionError("delete_after_fetch is disabled")

        def quit(self):
            pass

    monkeypatch.setattr(service.poplib, "POP3_SSL", FakePOP3)
    monkeypatch.setattr(service, "decrypt_secret", lambda _: "app-password")
    monkeypatch.setattr(service, "_deliver", lambda recipient, raw: delivered.append(raw))
    monkeypatch.setattr(service, "_validate_external_host", lambda host, port: None)
    collector = _collector(db, "pop3")

    count, has_more = service.collect(collector, db)
    assert count == 2 and has_more is False
    assert len(delivered) == 2
    assert db.query(MailCollectorSeen).filter_by(collector_id=collector.id).count() == 2

    count, has_more = service.collect(collector, db)
    assert count == 0 and has_more is False
    assert len(delivered) == 2
