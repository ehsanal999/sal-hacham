"""Shared singletons, rate-limit dependencies and error helpers used by the routers."""
from __future__ import annotations

from functools import lru_cache

from fastapi import HTTPException, Request

from app.config import get_settings
from app.llm.gemini_provider import GeminiProvider
from app.llm.groq_provider import GroqProvider
from app.llm.provider import LLMProvider, ProviderChain
from app.services.llm_cache import TTLCache
from app.services.rate_limit import RateLimiter, client_ip, retry_after_header


@lru_cache
def get_llm_chain() -> ProviderChain:
    """W7 — Groq first, Gemini as backup. A provider without a key is skipped."""
    s = get_settings()
    return build_chain(s)


def build_chain(s) -> ProviderChain:
    """Shared by the API and the eval runner, so evals test exactly what's deployed."""
    providers: list[LLMProvider] = []
    if s.groq_api_key:
        providers.append(GroqProvider(s.groq_api_key, s.groq_model, s.llm_timeout_s,
                                      reasoning_effort=s.groq_reasoning_effort))
    if s.gemini_api_key:
        providers.append(GeminiProvider(s.gemini_api_key, s.gemini_model, s.llm_timeout_s,
                                        thinking_level=s.gemini_thinking_level))
    return ProviderChain(providers, s.prompt_version)


@lru_cache
def get_llm_cache() -> TTLCache:
    s = get_settings()
    return TTLCache(ttl_s=s.llm_cache_ttl_s, max_entries=s.llm_cache_max_entries)


@lru_cache
def get_llm_limiter() -> RateLimiter:
    s = get_settings()
    return RateLimiter([(s.llm_per_minute, 60), (s.llm_per_day, 86_400)])


@lru_cache
def get_api_limiter() -> RateLimiter:
    return RateLimiter([(get_settings().api_per_minute, 60)])


def api_error(status: int, code: str, message: str, headers: dict | None = None, **extra) -> HTTPException:
    """Uniform error body: {"detail": {"code", "message" (Hebrew), ...}}."""
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra},
                         headers=headers)


def _enforce(limiter: RateLimiter, request: Request, message: str, **extra) -> None:
    wait = limiter.hit(client_ip(request, get_settings().trusted_proxy_hops))
    if wait > 0:
        raise api_error(429, "rate_limited", message,
                        headers={"Retry-After": retry_after_header(wait)},
                        retry_after_s=int(retry_after_header(wait)), **extra)


def llm_rate_limit(request: Request) -> None:
    """A2 — checked before the cache and before the LLM (W1 order). W9: manual search stays open."""
    _enforce(get_llm_limiter(), request,
             "שלחתם הרבה רשימות בזמן קצר. אפשר לנסות שוב בעוד רגע, או לחפש מוצרים ידנית.",
             fallback="manual_search")


def api_rate_limit(request: Request) -> None:
    _enforce(get_api_limiter(), request, "יותר מדי בקשות בזמן קצר. נסו שוב בעוד רגע.")
