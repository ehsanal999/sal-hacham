"""Groq — primary provider. OpenAI-compatible chat completions API with JSON mode."""
from __future__ import annotations

import httpx

from app.llm.provider import LLMError, LLMProvider
from app.models.schemas import PARSED_LIST_JSON_SCHEMA

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str, timeout_s: float, client: httpx.Client | None = None,
                 reasoning_effort: str | None = None):
        self.api_key = api_key
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.client = client or httpx.Client(timeout=timeout_s)

    def complete_json(self, system_prompt: str, user_text: str) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0,
            "max_completion_tokens": 4096,
            # Strict structured output: the unit enum is enforced while generating.
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "parsed_list", "strict": True, "schema": PARSED_LIST_JSON_SCHEMA},
            },
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        try:
            r = self.client.post(GROQ_URL, json=body,
                                 headers={"Authorization": f"Bearer {self.api_key}"})
        except httpx.HTTPError as e:
            raise LLMError(f"groq request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise LLMError(f"groq HTTP {r.status_code}")
        try:
            content = r.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LLMError("groq response missing content") from e
        if not isinstance(content, str) or not content.strip():
            raise LLMError("groq returned empty content")
        return content
