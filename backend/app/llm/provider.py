"""LLM provider abstraction + failover chain (W7).

Each provider sends the system prompt and the user's text as *separate* messages —
user input never enters the system prompt (prompt-injection defense). Whatever comes
back is untrusted until it passes `ParsedList` validation.
"""
from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from functools import lru_cache

from pydantic import ValidationError

from app.config import PROMPTS_DIR
from app.models.schemas import ParsedList

log = logging.getLogger(__name__)


class LLMError(Exception):
    """A provider failed: network, quota, HTTP error, or output that isn't valid JSON."""


class LLMUnavailable(Exception):
    """Every provider failed — the caller should send the user to manual search (W4)."""


@lru_cache
def load_prompt(version: str) -> str:
    if not re.fullmatch(r"[a-z0-9_]+", version):
        raise ValueError(f"bad prompt version {version!r}")
    return (PROMPTS_DIR / f"{version}.txt").read_text(encoding="utf-8").strip()


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def complete_json(self, system_prompt: str, user_text: str) -> str:
        """Return the model's raw text answer (expected to be a JSON object)."""


def parse_output(raw: str) -> ParsedList:
    """Untrusted LLM text → ParsedList, or raise LLMError/ValidationError."""
    text = raw.strip()
    # Some models wrap JSON in a ```json fence despite being asked not to.
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"not JSON: {e}") from e
    if isinstance(data, list):           # tolerate a bare array of items
        data = {"items": data}
    if not isinstance(data, dict):
        raise LLMError(f"unexpected JSON type {type(data).__name__}")
    return ParsedList.model_validate(data)


class ProviderChain:
    """Try providers in order; the first one that returns valid output wins."""

    def __init__(self, providers: list[LLMProvider], prompt_version: str):
        self.providers = providers
        self.prompt_version = prompt_version

    @property
    def names(self) -> list[str]:
        return [p.name for p in self.providers]

    def parse_list(self, user_text: str) -> tuple[ParsedList, str]:
        system_prompt = load_prompt(self.prompt_version)
        for provider in self.providers:
            started = time.perf_counter()
            try:
                raw = provider.complete_json(system_prompt, user_text)
                parsed = parse_output(raw)
                # Which provider answered and how fast — never the user's text (A1).
                log.info("LLM %s ok in %.0f ms (%d items)", provider.name, _ms(started), len(parsed.items))
                return parsed, provider.name
            except (LLMError, ValidationError) as e:
                log.warning("LLM %s failed in %.0f ms: %s", provider.name, _ms(started), _short(e))
            except Exception as e:  # noqa: BLE001 — one provider must not take the chain down
                log.exception("LLM %s crashed in %.0f ms: %s", provider.name, _ms(started), type(e).__name__)
        raise LLMUnavailable("all LLM providers failed")


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


def _short(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return f"schema validation failed ({e.error_count()} errors)"
    return str(e)[:200]
