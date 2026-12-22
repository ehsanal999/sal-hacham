"""W1 — in-memory cache of parsed lists, keyed by a hash of the input text.

Same list typed twice (or by two visitors) → one LLM call. Cleared on restart (section 8).
Only the SHA-256 of the text is kept as the key, never the text itself (A1).
The prompt version is part of the key, so a new prompt never serves stale parses.
Failures are not cached: a provider outage must not stick for the whole TTL.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from app.models.schemas import ParsedList


def normalize(text: str) -> str:
    """Whitespace-only normalization. Anything else (punctuation, digits) can change the parse."""
    return " ".join(text.split())


def cache_key(text: str, prompt_version: str) -> str:
    return hashlib.sha256(f"{prompt_version}\n{normalize(text)}".encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CachedParse:
    parsed: ParsedList
    provider: str


class TTLCache:
    """Small LRU + TTL map. Expired entries are dropped lazily on read and on insert."""

    def __init__(self, ttl_s: float, max_entries: int):
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self._data: OrderedDict[str, tuple[float, CachedParse]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str, now: float | None = None) -> CachedParse | None:
        now = time.monotonic() if now is None else now
        with self._lock:
            entry = self._data.get(key)
            if entry is None or entry[0] <= now:
                if entry is not None:
                    del self._data[key]
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return entry[1]

    def set(self, key: str, value: CachedParse, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._data[key] = (now + self.ttl_s, value)
            self._data.move_to_end(key)
            while self._data and next(iter(self._data.values()))[0] <= now:
                self._data.popitem(last=False)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = self.misses = 0

    def __len__(self) -> int:
        return len(self._data)
