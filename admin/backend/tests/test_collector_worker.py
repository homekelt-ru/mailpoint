"""Scheduler status transitions for the mail collector worker."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app import collector as worker
from app.models import Domain, MailCollector, Mailbox
from app.utils import utcnow_naive


def _due_collector(db: Session) -> MailCollector:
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
        protocol="imap",
        host="imap.yandex.ru",
        port=993,
        username="alice@yandex.ru",
        password_enc="encrypted",
        next_run_at=utcnow_naive() - timedelta(minutes=1),
    )
    db.add(collector)
    db.commit()
    return collector


def test_worker_success(db: Session, monkeypatch) -> None:
    collector = _due_collector(db)
    monkeypatch.setattr(worker, "collect", lambda _collector, _db: (2, False))
    worker.run_due(db)
    db.expire_all()
    stored = db.get(MailCollector, collector.id)
    assert stored is not None
    assert stored.last_status == "ok"
    assert stored.last_messages == 2
    assert stored.last_error == ""
    assert stored.last_run_at is not None
    assert stored.next_run_at is not None and stored.next_run_at > utcnow_naive()


def test_worker_error_and_retry(db: Session, monkeypatch) -> None:
    collector = _due_collector(db)

    def fail(_collector, _db):
        raise RuntimeError("LOGIN failed")

    monkeypatch.setattr(worker, "collect", fail)
    worker.run_due(db)
    db.expire_all()
    stored = db.get(MailCollector, collector.id)
    assert stored is not None
    assert stored.last_status == "error"
    assert stored.last_error == "Ошибка сборщика почты"
    assert "LOGIN" not in stored.last_error
    assert stored.next_run_at is not None and stored.next_run_at > utcnow_naive()


def test_worker_more_messages_retry_soon(db: Session, monkeypatch) -> None:
    collector = _due_collector(db)
    monkeypatch.setattr(worker, "collect", lambda _collector, _db: (50, True))
    worker.run_due(db)
    db.expire_all()
    stored = db.get(MailCollector, collector.id)
    assert stored is not None
    assert stored.last_status == "ok"
    assert stored.next_run_at is not None
    assert stored.next_run_at <= utcnow_naive() + timedelta(minutes=2)
