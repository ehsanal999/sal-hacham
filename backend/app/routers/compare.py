"""POST /api/compare — W3. Basket price per selected branch (DB only, no LLM)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.db import queries
from app.db.connection import get_conn
from app.deps import api_error, api_rate_limit
from app.models.schemas import CompareRequest, CompareResponse
from app.routers.branches import to_branch
from app.services import freshness
from app.services.comparison import build_comparison, merge_duplicates

router = APIRouter(dependencies=[Depends(api_rate_limit)])


@router.post("/compare", response_model=CompareResponse)
def compare(req: CompareRequest) -> CompareResponse:
    s = get_settings()
    items = merge_duplicates(req.items)  # B3
    codes = [it.itemcode for it in items]

    with get_conn() as conn:
        # W6 — freshness is checked on every comparison, before any prices are read.
        fresh = freshness.evaluate(queries.latest_successful_run(conn),
                                   fresh_days=s.fresh_days, block_days=s.stale_block_days)
        if freshness.blocks_comparison(fresh):
            raise api_error(409, "data_stale", fresh.message or "", freshness=fresh.model_dump(mode="json"))

        found = {r["branch_id"]: r for r in queries.branches_by_id(conn, req.branch_ids)}
        unknown = [b for b in req.branch_ids if b not in found]
        if unknown:
            raise api_error(422, "unknown_branch", "אחד הסניפים שנבחרו אינו קיים.", branch_ids=unknown)

        rows = queries.prices_for_items(conn, codes)

    comparable, not_comparable, totals, cheapest = build_comparison(items, req.branch_ids, rows)
    return CompareResponse(
        branches=[to_branch(found[b]) for b in req.branch_ids],
        comparable=comparable,
        not_comparable=not_comparable,
        totals=totals,
        cheapest_branch_id=cheapest,
        freshness=fresh,
    )
