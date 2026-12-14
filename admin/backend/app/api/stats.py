"""Dashboard statistics endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_session
from app.db import get_db
from app.schemas import StatsOverview
from app.security.sessions import SessionData
from app.services.stats import build_overview

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview", response_model=StatsOverview)
def stats_overview(
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_session()),
) -> StatsOverview:
    """Aggregated counts, queue size, rspamd counters and recent activity."""
    return build_overview(db)
