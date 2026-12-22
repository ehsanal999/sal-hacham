"""A2 / W9 — in-memory sliding-window rate limiter, keyed by client IP.

One process, one worker on Render, so a dict in memory is the whole store: no Redis.
Counters reset on restart, which is acceptable for a free-tier portfolio site.
Only the IP is kept, only for the length of the window, and it is never logged (A1).
"""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque

from starlette.requests import Request


class RateLimiter:
    """Allow at most `count` hits per `seconds` for every (count, seconds) pair in `limits`."""

    def __init__(self, limits: list[tuple[int, float]], max_keys: int = 10_000):
        if not limits:
            raise ValueError("at least one limit is required")
        self.limits = sorted(limits, key=lambda l: l[1])
        self.longest = max(s for _, s in self.limits)
        self.max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()   # sync endpoints run in a thread pool

    def hit(self, key: str, now: float | None = None) -> float:
        """Record a hit. Returns 0 if allowed, else seconds until the next hit would be allowed.

        A rejected hit is not recorded, so a client that keeps retrying isn't locked out
        for longer than the window itself.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
                self._evict()
            else:
                self._hits.move_to_end(key)
            while hits and hits[0] <= now - self.longest:
                hits.popleft()

            retry_after = 0.0
            for count, seconds in self.limits:
                in_window = [t for t in hits if t > now - seconds] if seconds < self.longest else hits
                if len(in_window) >= count:
                    # The oldest hit inside this window must expire before another is allowed.
                    oldest = in_window[len(in_window) - count]
                    retry_after = max(retry_after, oldest + seconds - now)
            if retry_after > 0:
                return retry_after
            hits.append(now)
            return 0.0

    def _evict(self) -> None:
        """Bound memory: drop least-recently-seen IPs once there are too many."""
        while len(self._hits) > self.max_keys:
            self._hits.popitem(last=False)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def __len__(self) -> int:
        return len(self._hits)


def client_ip(request: Request, trusted_proxy_hops: int) -> str:
    """The caller's IP, resistant to spoofed X-Forwarded-For headers.

    Every proxy *appends* the address it received the request from, so only the last
    `trusted_proxy_hops` entries were written by infrastructure we trust; anything to
    their left came from the client and can be forged. With 0 hops (local dev) the
    TCP peer address is used and the header is ignored.
    """
    if trusted_proxy_hops > 0:
        parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(parts) >= trusted_proxy_hops:
            return parts[-trusted_proxy_hops]
    return request.client.host if request.client else "unknown"


def retry_after_header(seconds: float) -> str:
    return str(max(1, math.ceil(seconds)))
