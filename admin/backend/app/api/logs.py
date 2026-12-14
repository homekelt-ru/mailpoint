"""Mail service log reading (tails of postfix/dovecot/rspamd logs)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_session
from app.schemas import LogSource, LogsResponse
from app.security.sessions import SessionData
from app.services.logs import read_log

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("", response_model=LogsResponse)
def get_logs(
    source: LogSource = Query(default="postfix"),
    q: str = Query(default="", max_length=255),
    limit: int = Query(default=200, ge=1, le=2000),
    session: SessionData = Depends(require_session()),
) -> LogsResponse:
    """Return the tail of a log file, optionally filtered by a substring."""
    return read_log(source, q, limit)
