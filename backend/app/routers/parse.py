"""POST /api/parse-list — W1. Free-text Hebrew list → structured items via the LLM.

Order per W1: rate limit (IP) → cache → LLM → Pydantic validation.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import api_error, get_llm_cache, get_llm_chain, llm_rate_limit
from app.llm.provider import LLMUnavailable, ProviderChain
from app.models.schemas import ParseListRequest, ParseListResponse
from app.services.corrections import with_corrections
from app.services.llm_cache import CachedParse, TTLCache, cache_key

router = APIRouter()


@router.post("/parse-list", response_model=ParseListResponse, dependencies=[Depends(llm_rate_limit)])
def parse_list(req: ParseListRequest,
               chain: ProviderChain = Depends(get_llm_chain),
               cache: TTLCache = Depends(get_llm_cache)) -> ParseListResponse:
    key = cache_key(req.text, chain.prompt_version)
    hit = cache.get(key)
    if hit is None:
        try:
            parsed, provider = chain.parse_list(req.text)
        except LLMUnavailable:
            # W7 → W4: the frontend switches to manual search on this code.
            raise api_error(503, "llm_unavailable",
                            "פענוח הרשימה אינו זמין כרגע. אפשר לחפש מוצרים ידנית.",
                            fallback="manual_search")
        hit = CachedParse(parsed=parsed, provider=provider)
        cache.set(key, hit)
        cached = False
    else:
        cached = True
    return ParseListResponse(items=with_corrections(hit.parsed.items, req.text), provider=hit.provider,
                             prompt_version=chain.prompt_version, cached=cached)
