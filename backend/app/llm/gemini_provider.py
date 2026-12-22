"""Google Gemini — backup provider. REST generateContent with JSON output mode."""
from __future__ import annotations

import httpx

from app.llm.provider import LLMError, LLMProvider
from app.models.schemas import PARSED_LIST_JSON_SCHEMA

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_s: float, client: httpx.Client | None = None,
                 thinking_level: str | None = None):
        self.api_key = api_key
        self.model = model
        self.thinking_level = thinking_level
        self.client = client or httpx.Client(timeout=timeout_s)

    def complete_json(self, system_prompt: str, user_text: str) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseJsonSchema": PARSED_LIST_JSON_SCHEMA,
                "maxOutputTokens": 4096,
            },
        }
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        try:
            # Key in a header, not the URL, so it never shows up in request logs.
            r = self.client.post(GEMINI_URL.format(model=self.model), json=body,
                                 headers={"x-goog-api-key": self.api_key})
        except httpx.HTTPError as e:
            raise LLMError(f"gemini request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise LLMError(f"gemini HTTP {r.status_code}")
        try:
            parts = r.json()["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError("gemini response missing content") from e
        if not content.strip():
            raise LLMError("gemini returned empty content")
        return content
