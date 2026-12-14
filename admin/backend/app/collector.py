"""Background scheduler for external mailbox collectors."""
from __future__ import annotations

import logging
import threading
from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.db import get_session_factory
from app.models import MailCollector
from app.services.collector import collect, error_message
from app.utils import utcnow_naive

logger = logging.getLogger(__name__)

LOOP_SECONDS = 60
_FORCED: set[int] = set()
_LOCK = threading.Lock()
_WAKE = threading.Event()


def request_run(collector_id: int) -> None:
    """Ask the worker to collect this account on its next pass."""
    with _LOCK:
        _FORCED.add(collector_id)
    _WAKE.set()


def wake() -> None:
    _WAKE.set()


def _take_forced() -> set[int]:
    with _LOCK:
        ids = set(_FORCED)
        _FORCED.clear()
    return ids


def _run_one(db, collector_id: int) -> None:
    now = utcnow_naive()
    claimed = db.execute(
        update(MailCollector)
        .where(
            MailCollector.id == collector_id,
            or_(MailCollector.locked_until.is_(None), MailCollector.locked_until < now),
        )
        .values(locked_until=now + timedelta(minutes=15))
    ).rowcount
    db.commit()
    if claimed != 1:
        return
    try:
        collector = db.get(MailCollector, collector_id)
        if collector is None:
            return
        collector.last_run_at = utcnow_naive()
        collector.last_status = "running"
        collector.last_error = ""
        collector.last_messages = 0
        db.commit()

        has_more = False
        try:
            count, has_more = collect(collector, db)
            collector.last_status = "ok"
            collector.last_messages = count
            collector.last_error = ""
        except Exception as exc:  # noqa: BLE001 - one account must not stop the worker
            db.rollback()
            collector = db.get(MailCollector, collector_id)
            if collector is None:
                return
            message = error_message(exc)
            collector.last_status = "error"
            collector.last_error = message[:500]
            logger.warning("Collector %s failed: %s", collector.id, message)
        finally:
            if collector is not None:
                delay = 1 if has_more else max(int(collector.interval_minutes or 15), 1)
                collector.next_run_at = utcnow_naive() + timedelta(minutes=delay)
                db.commit()
    finally:
        db.execute(
            update(MailCollector)
            .where(MailCollector.id == collector_id)
            .values(locked_until=None)
        )
        db.commit()


def run_due(db: Session | None = None) -> None:
    """Process manual requests and accounts whose next_run_at has passed."""
    if db is None:
        with get_session_factory()() as session:
            _run_due(session)
    else:
        _run_due(db)


def _run_due(db: Session) -> None:
    now = utcnow_naive()
    forced = _take_forced()
    due = set(
        db.scalars(
            select(MailCollector.id).where(
                MailCollector.is_active.is_(True),
                or_(
                    MailCollector.next_run_at.is_(None),
                    MailCollector.next_run_at <= now,
                ),
            )
        )
    )
    ids = sorted(forced | due)
    if not ids:
        return
    collectors = db.scalars(
        select(MailCollector)
        .where(MailCollector.id.in_(ids))
        .order_by(MailCollector.id)
    ).all()
    for collector in collectors:
        _run_one(db, collector.id)


def run_forever(stop: threading.Event) -> None:
    logger.info("Mail collector worker started")
    while not stop.is_set():
        try:
            run_due()
        except Exception:  # noqa: BLE001 - keep the scheduler alive
            logger.exception("Mail collector pass failed")
        _WAKE.wait(LOOP_SECONDS)
        _WAKE.clear()
    logger.info("Mail collector worker stopped")
