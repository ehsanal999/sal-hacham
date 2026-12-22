"""GET /api/branches — the selectable branches (2–3 central ones per chain)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db import queries
from app.db.connection import get_conn
from app.deps import api_rate_limit
from app.models.schemas import Branch, BranchesResponse

router = APIRouter(dependencies=[Depends(api_rate_limit)])


def to_branch(r: dict) -> Branch:
    # Yohananof's store file has no address ("unknown") — don't show that to users.
    address = r["address"] if r["address"] and r["address"].lower() != "unknown" else None
    return Branch(branch_id=r["branch_id"], chain=r["chain"], chain_name=r["chain_name"],
                  store_id=r["store_id"], name=r["name"], address=address,
                  item_count=r["item_count"])


@router.get("/branches", response_model=BranchesResponse)
def list_branches() -> BranchesResponse:
    with get_conn() as conn:
        rows = queries.all_branches(conn)
    return BranchesResponse(branches=[to_branch(r) for r in rows])
