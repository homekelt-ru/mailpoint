"""Shared test fixtures.

The suite runs without external services: MariaDB is replaced by in-memory
SQLite and Redis by a tiny in-process fake (see ``tests.helpers``).
"""
from __future__ import annotations

import os
from collections.abc import Generator

import pytest

# Deterministic test secrets: production requires real values from .env.
os.environ.setdefault("SESSION_SECRET", "test-session-secret")
os.environ.setdefault("COLLECTOR_SECRET", "test-collector-secret")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.main import app
from app.models import Base
from app.security import sessions as sessions_mod
from tests.helpers import FakeRedis


@pytest.fixture()
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> Generator[FakeRedis, None, None]:
    fake = FakeRedis()
    monkeypatch.setattr(sessions_mod, "_client", fake)
    yield fake


@pytest.fixture()
def db() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, connection_record):  # type: ignore[no-untyped-def]
        # SQLite enforces ON DELETE CASCADE only with this pragma; MariaDB
        # always does, so this keeps the tests faithful to production.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def client(
    fake_redis: FakeRedis,
    db: Session,
) -> Generator[TestClient, None, None]:
    def _get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()
