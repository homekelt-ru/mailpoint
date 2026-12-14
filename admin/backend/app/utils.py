"""Small shared utilities."""
from __future__ import annotations

from datetime import datetime, timezone


def utcnow_naive() -> datetime:
    """Current UTC time as a naive datetime (matches MySQL DATETIME/TIMESTAMP)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
