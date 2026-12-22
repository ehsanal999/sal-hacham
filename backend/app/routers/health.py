"""GET /api/health — liveness, DB reachability and data freshness.

The frontend calls this first: a slow answer means Render is cold-starting (W10).
Always answers 200 so a sleeping database doesn't look like a dead API.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.db import queries
from app.db.connection import DatabaseUnavailable, get_conn
from app.deps import get_llm_chain
from app.llm.provider import ProviderChain
from app.models.schemas import HealthResponse
from app.services import freshness

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(chain: ProviderChain = Depends(get_llm_chain)) -> HealthResponse:
    s = get_settings()
    try:
        with get_conn() as conn:
            run = queries.latest_successful_run(conn)
        db_ok = True
    except DatabaseUnavailable:
        run, db_ok = None, False
    fresh = freshness.evaluate(run, fresh_days=s.fresh_days, block_days=s.stale_block_days)
    ok = db_ok and bool(chain.names) and fresh.status in ("ok", "warning")
    return HealthResponse(status="ok" if ok else "degraded", database=db_ok,
                          llm_providers=chain.names, freshness=fresh)
