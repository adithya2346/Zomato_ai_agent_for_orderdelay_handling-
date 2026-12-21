"""Phase 9.9 API-hardening regression tests.

Covers the cross-cutting guarantees added in Phase 9.9:

* correlation ids are generated/propagated on every response,
* oversized request bodies are rejected with ``413``,
* the rate limiter enforces its window and applies a stricter credential bucket,
* CORS reflects only the configured origin,
* protected endpoints reject unauthenticated callers with ``401``,
* the escalations listing is bounded/filterable at the SQL level.

The rate-limit tests build the middleware directly with low, explicit limits so they
never depend on the (test-disabled) application-wide limiter.
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.core.middleware import (
    RateLimiter,
    RateLimitMiddleware,
    RequestBodySizeLimitMiddleware,
)
from app.main import app

API_PREFIX = "/api/v1"


def _transport() -> ASGITransport:
    return ASGITransport(app=app)


# --------------------------------------------------------------------------- #
# Correlation ids + structured logging
# --------------------------------------------------------------------------- #
async def test_request_id_is_generated_when_absent() -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(f"{API_PREFIX}/health")

    assert resp.status_code in (200, 503)  # DB may be unavailable; header is unconditional
    assert resp.headers.get("X-Request-ID")


async def test_request_id_is_echoed_when_supplied() -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(
            f"{API_PREFIX}/health", headers={"X-Request-ID": "trace-abc-123"}
        )

    assert resp.headers["X-Request-ID"] == "trace-abc-123"


async def test_request_id_present_on_auth_failure() -> None:
    """A rejected request must still carry a correlation id for log tracing."""
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(f"{API_PREFIX}/orders")

    assert resp.status_code == 401
    assert resp.headers.get("X-Request-ID")


# --------------------------------------------------------------------------- #
# Rate limiter (unit + middleware)
# --------------------------------------------------------------------------- #
def test_rate_limiter_enforces_fixed_window() -> None:
    limiter = RateLimiter(limit=3, window_seconds=60.0)
    allowed = [limiter.check("client", now=100.0)[0] for _ in range(5)]

    assert allowed == [True, True, True, False, False]


def test_rate_limiter_resets_after_window() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60.0)
    assert limiter.check("client", now=100.0)[0] is True
    assert limiter.check("client", now=100.0)[0] is False
    assert limiter.check("client", now=200.0)[0] is True


async def _ok(request):
    return JSONResponse({"ok": True})


async def test_rate_limit_middleware_returns_429_after_limit() -> None:
    mini = Starlette(routes=[Route("/ping", _ok)])
    mini.add_middleware(RateLimitMiddleware, general_per_minute=2, auth_per_minute=2)

    async with AsyncClient(transport=ASGITransport(app=mini), base_url="http://test") as client:
        first = await client.get("/ping")
        second = await client.get("/ping")
        third = await client.get("/ping")

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.headers.get("Retry-After")
    assert third.json() == {"detail": "Too many requests"}


async def test_auth_bucket_is_stricter_than_general() -> None:
    mini = Starlette(routes=[Route("/api/v1/auth/login", _ok, methods=["POST"])])
    mini.add_middleware(RateLimitMiddleware, general_per_minute=1000, auth_per_minute=1)

    async with AsyncClient(transport=ASGITransport(app=mini), base_url="http://test") as client:
        first = await client.post("/api/v1/auth/login", json={})
        second = await client.post("/api/v1/auth/login", json={})

    assert first.status_code == 200
    assert second.status_code == 429


# --------------------------------------------------------------------------- #
# Request body size limit
# --------------------------------------------------------------------------- #
async def test_request_body_size_limit_rejects_oversized_payloads() -> None:
    async def echo(request):
        await request.body()
        return JSONResponse({"ok": True})

    mini = Starlette(routes=[Route("/upload", echo, methods=["POST"])])
    mini.add_middleware(RequestBodySizeLimitMiddleware, max_bytes=16)

    async with AsyncClient(transport=ASGITransport(app=mini), base_url="http://test") as client:
        within = await client.post("/upload", content=b"small")
        oversized = await client.post("/upload", content=b"x" * 64)

    assert within.status_code == 200
    assert oversized.status_code == 413
    assert oversized.json() == {"detail": "Request body too large"}


# --------------------------------------------------------------------------- #
# CORS
# --------------------------------------------------------------------------- #
async def test_cors_reflects_configured_origin() -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(
            f"{API_PREFIX}/health", headers={"Origin": "http://localhost:5173"}
        )

    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


# --------------------------------------------------------------------------- #
# Authentication boundary on protected endpoints
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "path",
    [
        f"{API_PREFIX}/orders",
        f"{API_PREFIX}/escalations",
        f"{API_PREFIX}/dashboard/summary",
        f"{API_PREFIX}/policies",
        f"{API_PREFIX}/agent/investigations",
        f"{API_PREFIX}/predictions/metrics",
    ],
)
async def test_protected_endpoints_require_authentication(path: str) -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(path)

    assert resp.status_code == 401
    assert resp.headers.get("WWW-Authenticate") == "Bearer"
    assert resp.json() == {"detail": "Not authenticated"}


# --------------------------------------------------------------------------- #
# Escalations listing: SQL-level filtering + pagination
# --------------------------------------------------------------------------- #
async def test_escalations_listing_is_bounded(auth_override) -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(f"{API_PREFIX}/escalations", params={"limit": 1})

    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) <= 1


async def test_escalations_listing_filters_by_decision(auth_override) -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        resp = await client.get(
            f"{API_PREFIX}/escalations", params={"decision": "pending", "limit": 25}
        )

    assert resp.status_code == 200
    assert all(item["decision"] == "pending" for item in resp.json())


async def test_escalations_listing_rejects_invalid_pagination(auth_override) -> None:
    async with AsyncClient(transport=_transport(), base_url="http://test") as client:
        zero_limit = await client.get(f"{API_PREFIX}/escalations", params={"limit": 0})
        negative_offset = await client.get(f"{API_PREFIX}/escalations", params={"offset": -1})

    assert zero_limit.status_code == 422
    assert negative_offset.status_code == 422
