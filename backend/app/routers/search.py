"""GET /api/search — W2 / W4. Text search over product names (no LLM)."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query

from app.config import get_settings
from app.db import queries
from app.db.connection import get_conn
from app.deps import api_rate_limit
from app.models.schemas import ProductSuggestion, SearchResponse

router = APIRouter(dependencies=[Depends(api_rate_limit)])


@router.get("/search", response_model=SearchResponse)
def search(q: str = Query(min_length=1, max_length=100),
           limit: int = Query(default=5, ge=1, le=20)) -> SearchResponse:
    q = " ".join(q.split())
    if len(q) < 2:
        return SearchResponse(query=q, results=[])
    limit = min(limit, get_settings().search_limit)
    with get_conn() as conn:
        rows = queries.search_products(conn, q, limit)
        images = queries.product_images(conn, [r["itemcode"] for r in rows]) if rows else {}
    return SearchResponse(query=q, results=[
        ProductSuggestion(
            itemcode=r["itemcode"],
            name=r["name"],
            manufacturer=_clean(r["manufacturer"]),
            chain_count=r["chain_count"],
            branch_count=r["branch_count"],
            min_price=Decimal(r["min_price"]),
            max_price=Decimal(r["max_price"]),
            image_url=images.get(r["itemcode"]),
        )
        for r in rows
    ])


def _clean(manufacturer: str | None) -> str | None:
    """Chains put placeholders like '---' or 'לא ידוע' where the manufacturer is unknown."""
    if not manufacturer or not manufacturer.strip(" -.") or manufacturer.strip() == "לא ידוע":
        return None
    return manufacturer.strip()
