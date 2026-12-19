"""Rspamd statistics client."""
from __future__ import annotations

import logging
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.schemas import RspamdStats

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5.0


class RspamdError(RuntimeError):
    """Rspamd is unavailable or rejected a scan request."""


def _counter(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    if isinstance(value, dict):
        value = value.get("count", value.get("value", 0))
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def drop_stats() -> RspamdStats:
    path = Path(get_settings().logs_dir) / "drop-status.json"
    try:
        with path.open() as handle:
            data = json.load(handle)
        if time.time() - path.stat().st_mtime > 120:
            return RspamdStats()
        count = int(data["count"])
        if count <= 0:
            return RspamdStats(drop_state="missing")
        updated = float(data["updated"])
        return RspamdStats(drop_updated=datetime.fromtimestamp(updated, timezone.utc),
                           drop_count=count, drop_state="stale" if time.time() - updated > 86400 else "ok")
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return RspamdStats()


def check_message(raw: bytes) -> tuple[bool, float, float]:
    """Scan a raw RFC 5322 message through rspamd's HTTP controller.

    Returns ``(is_spam, score, required_score)``. A controller error is raised
    as :class:`RspamdError` so the collector retries instead of bypassing the
    spam filter silently.
    """
    settings = get_settings()
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{settings.rspamd_url.rstrip('/')}/checkv2",
                content=raw,
                headers={
                    "Password": settings.rspamd_password,
                    "Content-Type": "application/octet-stream",
                },
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RspamdError("Rspamd check failed") from exc
    if not isinstance(payload, dict):
        raise RspamdError("Unexpected Rspamd response")
    action = str(payload.get("action", "no action")).lower()
    try:
        score = float(payload.get("score", 0) or 0)
        required = float(payload.get("required_score", 0) or 0)
    except (TypeError, ValueError):
        score = required = 0.0
    spam = action in {"reject", "add header", "rewrite subject", "soft reject"} or (
        required > 0 and score >= required
    )
    return spam, score, required


def get_rspamd_stats() -> RspamdStats:
    """Fetch scanned/ham/spam counters from rspamd; zeros when unavailable."""
    settings = get_settings()
    stats = drop_stats()
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(
                f"{settings.rspamd_url.rstrip('/')}/stat",
                # Different rspamd controller versions accept either of the
                # two authentication variants, so send both.
                auth=("rspamd", settings.rspamd_password),
                headers={"Password": settings.rspamd_password},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("Rspamd statistics unavailable, reporting zeros")
        return stats

    if not isinstance(payload, dict):
        return stats
    data = payload
    if isinstance(payload.get("stats"), dict):
        data = {**payload["stats"], **payload}
    stats.scanned = _counter(data, "scanned")
    stats.spam = _counter(data, "spam")
    stats.ham = _counter(data, "ham")
    return stats
