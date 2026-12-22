"""FastAPI entry point.

Run locally from backend/:  uvicorn app.main:app --reload --no-proxy-headers

Always pass --no-proxy-headers: by default uvicorn trusts X-Forwarded-For from 127.0.0.1 and
rewrites the client address with it, which lets any local caller pick their own IP and bypass
the per-IP rate limit. The client IP is resolved in app code instead (services/rate_limit.py).
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db.connection import DatabaseUnavailable, close_pool, open_pool
from app.routers import branches, compare, health, parse, search

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sal_hacham")


@asynccontextmanager
async def lifespan(app: FastAPI):
    open_pool(get_settings().database_url)
    yield
    close_pool()


app = FastAPI(title="Sal Hacham API", version="0.2.0", lifespan=lifespan)

# Security rule 4 — only the frontend origin(s); no cookies are used (A1).
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().frontend_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def _harden(request: Request, call_next):
    # Threat 7 — refuse oversized bodies before they are read and parsed. Field limits
    # (1,000 chars, 50 items) still apply; this stops a multi-MB JSON blob earlier.
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > get_settings().max_body_bytes):
        return JSONResponse(status_code=413, content={"detail": {
            "code": "payload_too_large", "message": "הבקשה גדולה מדי."}})
    if request.method == "POST" and length is None:
        # Chunked bodies have no declared size; every real client sends Content-Length.
        return JSONResponse(status_code=411, content={"detail": {
            "code": "length_required", "message": "הבקשה אינה תקינה."}})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"   # prices change nightly; answers are per-basket
    return response


@app.exception_handler(DatabaseUnavailable)
async def _db_unavailable(_: Request, exc: DatabaseUnavailable) -> JSONResponse:
    log.warning("database unavailable: %s", exc)
    return JSONResponse(status_code=503, content={"detail": {
        "code": "db_unavailable", "message": "מאגר המחירים אינו זמין כרגע. נסו שוב בעוד רגע."}})


@app.exception_handler(RequestValidationError)
async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Keep the field locations, drop the echoed input (it may be long or odd).
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": {
        "code": "invalid_request", "message": "הבקשה אינה תקינה.", "errors": errors}})


for r in (parse.router, search.router, compare.router, branches.router, health.router):
    app.include_router(r, prefix="/api")

# TEMPORARY (Day 6): verify TRUSTED_PROXY_HOPS on Render, then delete this block.
# Off unless DEBUG_CLIENT_IP=1. It echoes only the caller's own request back to them.
if os.environ.get("DEBUG_CLIENT_IP") == "1":
    from app.services.rate_limit import client_ip

    @app.get("/api/debug/client-ip", include_in_schema=False)
    async def _debug_client_ip(request: Request) -> dict:
        return {
            "x_forwarded_for": request.headers.get("x-forwarded-for"),
            "peer": request.client.host if request.client else None,
            "trusted_proxy_hops": get_settings().trusted_proxy_hops,
            "resolved_client_ip": client_ip(request, get_settings().trusted_proxy_hops),
        }
