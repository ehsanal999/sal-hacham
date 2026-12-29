"""Endpoint tests with the database and LLM faked out (no network)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import queries
from app.db.connection import DatabaseUnavailable
from app.deps import get_llm_chain
from app.llm.provider import ProviderChain
from app.main import app
from app.routers import branches as branches_router
from app.routers import compare as compare_router
from app.routers import health as health_router
from app.routers import search as search_router
from tests.test_core import GOOD, Fake

A, B = "7290000000001", "7290000000002"
NOW = datetime.now(timezone.utc)
BRANCHES = [
    {"branch_id": "shufersal-35", "chain": "shufersal", "chain_name": "שופרסל", "store_id": 35,
     "name": "דיל", "address": "רחוב 1", "item_count": 100},
    {"branch_id": "yohananof-40", "chain": "yohananof", "chain_name": "יוחננוף", "store_id": 40,
     "name": "באר שבע", "address": "unknown", "item_count": 90},
]


@contextmanager
def fake_conn():
    yield object()


@pytest.fixture
def client(monkeypatch):
    for mod in (compare_router, branches_router, search_router, health_router):
        monkeypatch.setattr(mod, "get_conn", fake_conn)
    monkeypatch.setattr(queries, "latest_successful_run",
                        lambda c: {"source_updated_at": NOW - timedelta(hours=10), "finished_at": NOW})
    monkeypatch.setattr(queries, "all_branches", lambda c: BRANCHES)
    monkeypatch.setattr(queries, "branches_by_id",
                        lambda c, ids: [b for b in BRANCHES if b["branch_id"] in ids])
    monkeypatch.setattr(queries, "prices_for_items", lambda c, codes: [
        {"itemcode": A, "branch_id": "shufersal-35", "item_name": "חלב", "price": Decimal("6.00"),
         "price_update_date": NOW - timedelta(days=30)},
        {"itemcode": A, "branch_id": "yohananof-40", "item_name": "חלב", "price": Decimal("5.50"),
         "price_update_date": NOW - timedelta(days=3)},
        {"itemcode": B, "branch_id": "shufersal-35", "item_name": "לחם", "price": Decimal("9.00"),
         "price_update_date": NOW},
    ])
    app.dependency_overrides[get_llm_chain] = lambda: ProviderChain([Fake("groq", GOOD)], "parse_list_v1")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_compare_happy_path(client):
    r = client.post("/api/compare", json={
        "items": [{"itemcode": A, "qty": 2}, {"itemcode": B, "qty": 1}, {"itemcode": A, "qty": 1}],
        "branch_ids": ["shufersal-35", "yohananof-40"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [row["itemcode"] for row in body["comparable"]] == [A]
    assert body["comparable"][0]["qty"] == 3                                     # B3
    assert [p["line_total"] for p in body["comparable"][0]["prices"]] == ["18.00", "16.50"]  # B2
    assert body["not_comparable"][0]["missing_branch_ids"] == ["yohananof-40"]  # B1
    assert body["totals"] == [{"branch_id": "shufersal-35", "total": "18.00"},
                              {"branch_id": "yohananof-40", "total": "16.50"}]
    assert body["cheapest_branch_id"] == "yohananof-40"
    assert body["comparable"][0]["prices"][0]["price_age_days"] == 30         # B4 shown, not blocking
    assert body["freshness"]["status"] == "ok"
    assert body["branches"][1]["address"] is None


def test_compare_blocked_when_dataset_stale(client, monkeypatch):
    monkeypatch.setattr(queries, "latest_successful_run",
                        lambda c: {"source_updated_at": NOW - timedelta(days=9), "finished_at": NOW})
    r = client.post("/api/compare", json={"items": [{"itemcode": A, "qty": 1}], "branch_ids": ["shufersal-35"]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "data_stale"
    assert r.json()["detail"]["freshness"]["status"] == "blocked"


def test_compare_warns_but_allows_3_day_old_dataset(client, monkeypatch):
    monkeypatch.setattr(queries, "latest_successful_run",
                        lambda c: {"source_updated_at": NOW - timedelta(days=3), "finished_at": NOW})
    r = client.post("/api/compare", json={"items": [{"itemcode": A, "qty": 1}], "branch_ids": ["shufersal-35"]})
    assert r.status_code == 200 and r.json()["freshness"]["status"] == "warning"


def test_compare_unknown_branch(client):
    r = client.post("/api/compare", json={"items": [{"itemcode": A, "qty": 1}], "branch_ids": ["nope-1"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_branch"


def test_compare_rejects_bad_input(client):
    r = client.post("/api/compare", json={"items": [{"itemcode": "1; DROP TABLE prices", "qty": 1}],
                                          "branch_ids": ["shufersal-35"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_request"


def test_parse_list(client):
    r = client.post("/api/parse-list", json={"text": "חלב"})
    assert r.status_code == 200
    assert r.json() == {"items": [{"name": "חלב", "qty": 1.0, "unit": "יח'", "original": None}],
                        "provider": "groq", "prompt_version": "parse_list_v1", "cached": False}


def test_parse_list_llm_down_points_to_manual_search(client):
    app.dependency_overrides[get_llm_chain] = lambda: ProviderChain([Fake("groq", "garbage")], "parse_list_v1")
    r = client.post("/api/parse-list", json={"text": "חלב"})
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "llm_unavailable"
    assert r.json()["detail"]["fallback"] == "manual_search"


def test_parse_list_too_long(client):
    assert client.post("/api/parse-list", json={"text": "א" * 1001}).status_code == 422


def test_branches(client):
    r = client.get("/api/branches")
    assert r.status_code == 200 and len(r.json()["branches"]) == 2


def test_search_short_query_returns_nothing(client):
    r = client.get("/api/search", params={"q": "א"})
    assert r.status_code == 200 and r.json()["results"] == []


def _search_row(code):
    return {"itemcode": code, "name": "חלב", "manufacturer": "תנובה", "chain_count": 3, "branch_count": 8,
            "min_price": Decimal("5.90"), "max_price": Decimal("6.90")}


def test_search_includes_image_when_there_is_one(client, monkeypatch):
    monkeypatch.setattr(queries, "search_products", lambda c, q, limit: [_search_row(A), _search_row(B)])
    monkeypatch.setattr(queries, "product_images", lambda c, codes: {A: "https://images.openfoodfacts.org/a.jpg"})
    results = client.get("/api/search", params={"q": "חלב"}).json()["results"]
    assert [r["image_url"] for r in results] == ["https://images.openfoodfacts.org/a.jpg", None]


def test_search_works_without_the_images_table():
    class NoTable:
        def execute(self, *a):
            raise psycopg.errors.UndefinedTable("product_images")
    assert queries.product_images(NoTable(), [A]) == {}


def test_like_escape():
    assert queries.like_escape("3%_a\\") == "3\\%\\_a\\\\"


def test_health_degraded_when_db_down(client, monkeypatch):
    @contextmanager
    def down():
        raise DatabaseUnavailable("x")
        yield
    monkeypatch.setattr(health_router, "get_conn", down)
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "degraded" and r.json()["database"] is False


def test_db_down_returns_503(client, monkeypatch):
    @contextmanager
    def down():
        raise DatabaseUnavailable("x")
        yield
    monkeypatch.setattr(branches_router, "get_conn", down)
    r = client.get("/api/branches")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "db_unavailable"


def test_cors_only_frontend_origin(client):
    ok = client.options("/api/health", headers={"Origin": "http://localhost:5173",
                                                 "Access-Control-Request-Method": "GET"})
    bad = client.options("/api/health", headers={"Origin": "https://evil.example",
                                                  "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers
    assert ok.status_code in (200, 400)
