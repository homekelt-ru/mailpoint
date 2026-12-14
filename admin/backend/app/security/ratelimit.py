"""Fixed-window rate limiting backed by Redis counters."""
from __future__ import annotations

import hashlib
import logging

from app.security.sessions import get_redis

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60


def _key(prefix: str, identity: str) -> str:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    return f"rl:{prefix}:{digest}"


def hit_rate_limit(
    prefix: str,
    identity: str,
    limit: int,
    window: int = WINDOW_SECONDS,
) -> bool:
    """Count one attempt and return ``True`` while the limit is not exceeded."""
    try:
        client = get_redis()
        key = _key(prefix, identity)
        count = int(client.incr(key))
        if count == 1:
            client.expire(key, window)
    except Exception:
        # Fail open: an unavailable Redis must not lock everybody out.
        logger.exception("Rate limiter unavailable, allowing request")
        return True
    return count <= limit


def reset_rate_limit(prefix: str, identity: str) -> None:
    """Drop the counter for one identity (used after a successful login)."""
    try:
        get_redis().delete(_key(prefix, identity))
    except Exception:
        logger.exception("Rate limiter reset failed")
