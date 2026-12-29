"""Day 3 — rate limiting (A2/W9), LLM cache (W1), input hardening (Threat 7)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.deps import get_api_limiter, get_llm_cache, get_llm_chain, get_llm_limiter
from app.llm.provider import ProviderChain
from app.main import app
from app.models.schemas import ParsedList, ParseListRequest
from app.services.llm_cache import CachedParse, TTLCache, cache_key
from app.services.rate_limit import RateLimiter, client_ip
from tests.test_api import client  # noqa: F401 — fixture
from tests.test_core import GOOD, Fake


# --------------------------------------------------------------------------- limiter
def test_limiter_allows_up_to_count_then_blocks():
    rl = RateLimiter([(3, 60)])
    assert [rl.hit("ip", now=t) for t in (0, 1, 2)] == [0, 0, 0]
    assert rl.hit("ip", now=3) == pytest.approx(57)       # oldest hit (t=0) frees at t=60
    assert rl.hit("other-ip", now=3) == 0                  # per-IP


def test_limiter_window_slides():
    rl = RateLimiter([(2, 60)])
    rl.hit("ip", now=0); rl.hit("ip", now=30)
    assert rl.hit("ip", now=59) > 0
    assert rl.hit("ip", now=60.5) == 0                     # t=0 expired


def test_rejected_hits_are_not_counted():
    rl = RateLimiter([(1, 60)])
    rl.hit("ip", now=0)
    for t in range(1, 59):
        rl.hit("ip", now=t)                                # hammering while blocked...
    assert rl.hit("ip", now=60.5) == 0                     # ...doesn't extend the block


def test_limiter_minute_and_day_windows():
    rl = RateLimiter([(2, 60), (3, 86_400)])
    assert rl.hit("ip", now=0) == 0 and rl.hit("ip", now=1) == 0
    assert rl.hit("ip", now=2) > 0                         # minute limit
    assert rl.hit("ip", now=100) == 0                      # new minute, 3rd of the day
    wait = rl.hit("ip", now=200)
    assert wait == pytest.approx(86_400 - 200)             # daily limit until t=0 expires


def test_limiter_memory_is_bounded():
    rl = RateLimiter([(5, 60)], max_keys=100)
    for i in range(1000):
        rl.hit(f"10.0.{i // 256}.{i % 256}", now=i)
    assert len(rl) == 100


def _req(peer, xff=None):
    headers = {"x-forwarded-for": xff} if xff else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_client_ip_ignores_forwarded_for_without_trusted_proxy():
    assert client_ip(_req("1.1.1.1", "9.9.9.9"), trusted_proxy_hops=0) == "1.1.1.1"


def test_client_ip_cannot_be_spoofed_behind_proxy():
    # Client sends a forged header; Render's proxy appends the real address at the end.
    assert client_ip(_req("10.0.0.1", "6.6.6.6, 203.0.113.7"), trusted_proxy_hops=1) == "203.0.113.7"
    assert client_ip(_req("10.0.0.1", "203.0.113.7"), trusted_proxy_hops=1) == "203.0.113.7"
    assert client_ip(_req("10.0.0.1"), trusted_proxy_hops=1) == "10.0.0.1"


@pytest.mark.parametrize("forged", ["", "9.9.9.9,", "9.9.9.9, 8.8.8.8, 7.7.7.7,"])
def test_client_ip_on_render(forged):
    """Render's real header shape: <forged by client>, client, Cloudflare, Render-internal."""
    xff = f"{forged}203.0.113.7, 172.70.1.1, 10.25.1.1"
    assert client_ip(_req("127.0.0.1", xff), trusted_proxy_hops=3) == "203.0.113.7"


# --------------------------------------------------------------------------- cache
def _entry():
    return CachedParse(parsed=ParsedList.model_validate({"items": [{"name": "חלב"}]}), provider="groq")


def test_cache_key_normalizes_whitespace_only():
    assert cache_key("חלב,  2 לחם\n", "v1") == cache_key(" חלב, 2 לחם", "v1")
    assert cache_key("חלב, 2 לחם", "v1") != cache_key("חלב, 3 לחם", "v1")
    assert cache_key("חלב", "v1") != cache_key("חלב", "v2")     # new prompt → new key


def test_cache_ttl_and_lru():
    c = TTLCache(ttl_s=100, max_entries=2)
    c.set("a", _entry(), now=0)
    assert c.get("a", now=99) is not None
    assert c.get("a", now=100) is None                          # expired
    c.set("a", _entry(), now=0); c.set("b", _entry(), now=0)
    c.get("a", now=1)                                           # a is now most recent
    c.set("c", _entry(), now=2)
    assert c.get("b", now=3) is None and c.get("a", now=3) is not None


def test_cache_stores_no_raw_text():
    c = TTLCache(ttl_s=100, max_entries=10)
    c.set(cache_key("רשימה פרטית", "v1"), _entry())
    assert all("רשימה" not in k for k in c._data)


# --------------------------------------------------------------------------- endpoints
def test_parse_list_second_call_served_from_cache(client):
    groq = Fake("groq", GOOD)
    app.dependency_overrides[get_llm_chain] = lambda: ProviderChain([groq], "parse_list_v1")
    r1 = client.post("/api/parse-list", json={"text": "חלב"})
    r2 = client.post("/api/parse-list", json={"text": "  חלב "})
    assert r1.json()["cached"] is False and r2.json()["cached"] is True
    assert r1.json()["items"] == r2.json()["items"]
    assert len(groq.calls) == 1


def test_llm_failure_is_not_cached(client):
    app.dependency_overrides[get_llm_chain] = lambda: ProviderChain([Fake("groq", "garbage")], "parse_list_v1")
    assert client.post("/api/parse-list", json={"text": "חלב"}).status_code == 503
    app.dependency_overrides[get_llm_chain] = lambda: ProviderChain([Fake("groq", GOOD)], "parse_list_v1")
    r = client.post("/api/parse-list", json={"text": "חלב"})
    assert r.status_code == 200 and r.json()["cached"] is False


def test_parse_list_rate_limited_with_hebrew_message(client):
    limiter = get_llm_limiter()
    for _ in range(limiter.limits[0][0]):
        assert client.post("/api/parse-list", json={"text": "חלב"}).status_code == 200
    r = client.post("/api/parse-list", json={"text": "חלב"})
    assert r.status_code == 429
    body = r.json()["detail"]
    assert body["code"] == "rate_limited" and body["fallback"] == "manual_search"
    assert int(r.headers["Retry-After"]) >= 1
    # W9 — manual search still works for the same IP.
    assert client.get("/api/search", params={"q": "א"}).status_code == 200


def test_cache_hits_still_count_toward_rate_limit(client):
    """W1 order: rate limit before cache — otherwise one cached text could be replayed freely."""
    n = get_llm_limiter().limits[0][0]
    codes = [client.post("/api/parse-list", json={"text": "חלב"}).status_code for _ in range(n + 1)]
    assert codes[-1] == 429


def test_db_endpoints_rate_limited(client):
    n = get_api_limiter().limits[0][0]
    for _ in range(n):
        client.get("/api/branches")
    assert client.get("/api/branches").status_code == 429
    assert client.get("/api/health").status_code == 200        # health is never limited (W10 polling)


def test_oversized_body_rejected(client):
    r = client.post("/api/parse-list", content=b'{"text": "' + b"a" * 40_000 + b'"}',
                    headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "payload_too_large"


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_control_and_bidi_chars_stripped():
    assert ParseListRequest(text="חלב‮\x00, לחם\r\n").text == "חלב, לחם\n"
    with pytest.raises(ValidationError):
        ParseListRequest(text="‏​\x00")
