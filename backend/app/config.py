"""Settings from environment variables. Secrets are never hardcoded (security rule 3).

Locally, a `.env` at the repo root is read as a convenience; on Render the real
environment wins because values already set are never overwritten.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
PROMPTS_DIR = BACKEND_DIR / "prompts"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    database_url: str
    groq_api_key: str
    gemini_api_key: str
    groq_model: str
    gemini_model: str
    # Hidden reasoning before answering. Evals 2026-11-12 (30 cases): Groq default 98.5% at
    # 0.97s median vs "low" 92.4% at 0.67s — accuracy wins, so Groq keeps its default.
    groq_reasoning_effort: str | None
    gemini_thinking_level: str | None
    frontend_origins: tuple[str, ...]
    llm_timeout_s: float
    prompt_version: str

    # A2 / W9 — per-IP limits. LLM: Groq's free tier is ~30/min and ~1,000/day in total.
    llm_per_minute: int
    llm_per_day: int
    api_per_minute: int          # search / compare / branches (protects Neon compute hours)
    # Proxies in front of the app whose X-Forwarded-For entries we trust (Render: 1).
    trusted_proxy_hops: int

    # W1 — parsed-list cache
    llm_cache_ttl_s: float
    llm_cache_max_entries: int

    max_body_bytes: int = 32 * 1024   # Threat 7 — the largest valid request is ~5 KB

    # W6 / B4 — freshness is measured on the *dataset* (pipeline_runs.source_updated_at),
    # not on each row's price_update_date, which only records when a price last changed.
    fresh_days: float = 2.0
    stale_block_days: float = 7.0

    # W2 — suggestions per item. Input size limits (Threat 7) live on the request
    # models in schemas.py so they are enforced before any handler runs.
    search_limit: int = 5


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(REPO_ROOT / ".env")
    origins = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")
    return Settings(
        database_url=os.environ.get("DATABASE_URL", ""),
        groq_api_key=os.environ.get("GROQ_API_KEY", ""),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        groq_model=os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
        # Flash-Lite: evals 98.5% at ~1s median (2026-11-12), and its free-tier daily
        # quota is separate from (and larger than) gemini-3.5-flash's, which ran out in testing.
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        groq_reasoning_effort=os.environ.get("GROQ_REASONING_EFFORT") or None,
        gemini_thinking_level=os.environ.get("GEMINI_THINKING_LEVEL", "low") or None,
        frontend_origins=tuple(o.strip().rstrip("/") for o in origins.split(",") if o.strip()),
        llm_timeout_s=float(os.environ.get("LLM_TIMEOUT_S", "20")),
        prompt_version=os.environ.get("PROMPT_VERSION", "parse_list_v1"),
        llm_per_minute=int(os.environ.get("RATE_LIMIT_LLM_PER_MINUTE", "10")),
        llm_per_day=int(os.environ.get("RATE_LIMIT_LLM_PER_DAY", "100")),
        api_per_minute=int(os.environ.get("RATE_LIMIT_API_PER_MINUTE", "120")),
        trusted_proxy_hops=int(os.environ.get("TRUSTED_PROXY_HOPS", "0")),
        llm_cache_ttl_s=float(os.environ.get("LLM_CACHE_TTL_S", str(24 * 3600))),
        llm_cache_max_entries=int(os.environ.get("LLM_CACHE_MAX_ENTRIES", "2000")),
    )
