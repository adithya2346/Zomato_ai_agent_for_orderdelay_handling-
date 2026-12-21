"""Phase 9.8: event-loop offloading and connection-pool configuration.

These tests pin the concurrency guarantees introduced in Phase 9.8:

* CPU-bound PyTorch inference runs in a bounded worker pool, so the async event
  loop keeps making progress while inference is in flight.
* The database engine applies the configured pool limits/recycling and sets
  PostgreSQL server-side statement/idle timeouts so a runaway query cannot pin a
  pooled connection.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.concurrency import get_inference_executor, run_in_inference_pool
from app.core.config import Settings, get_settings
from app.core.database import _connect_args, engine
from app.main import app

pytestmark = pytest.mark.usefixtures("auth_override")

SCORE_PAYLOAD = {
    "avg_prep_time_mins": 18.0,
    "current_kitchen_load": 0.55,
    "active_orders_count": 9,
    "rider_distance_to_restaurant_km": 1.8,
    "rider_avg_speed_kmh": 22.0,
    "rider_active_deliveries": 1,
    "traffic_level": 3,
    "weather_condition": "clear",
    "order_total": 420.0,
    "item_count": 3,
    "distance_km": 4.0,
    "hour_of_day": 13,
    "day_of_week": 1,
    "is_peak_hour": 1,
    "promised_time_mins": 38,
}


def test_engine_pool_configuration_matches_settings() -> None:
    """The engine must honour the configured pool size, overflow, timeout, recycle."""
    settings = get_settings()
    pool = engine.pool

    assert pool.size() == settings.db_pool_size
    assert pool._max_overflow == settings.db_max_overflow
    assert pool._timeout == settings.db_pool_timeout_seconds
    assert pool._recycle == settings.db_pool_recycle_seconds


def test_connect_args_sets_postgres_timeouts() -> None:
    """PostgreSQL connections receive server-side statement/idle timeouts."""
    settings = get_settings()
    args = _connect_args(settings)

    assert args["command_timeout"] == settings.db_statement_timeout_ms / 1000.0
    server_settings = args["server_settings"]
    assert server_settings["statement_timeout"] == str(settings.db_statement_timeout_ms)
    assert server_settings["idle_in_transaction_session_timeout"] == str(
        settings.db_idle_tx_timeout_ms
    )


def test_connect_args_skips_command_timeout_when_disabled() -> None:
    """A zero statement timeout disables the client-side command timeout."""
    stub = Settings(
        database_url="postgresql+asyncpg://user:pw@localhost/db",
        db_statement_timeout_ms=0,
        _env_file=None,
    )
    args = _connect_args(stub)

    assert "command_timeout" not in args
    assert args["server_settings"]["statement_timeout"] == "0"


def test_connect_args_ignored_for_non_postgres() -> None:
    """Non-PostgreSQL dialects must receive no extra connection arguments."""
    stub = Settings(database_url="sqlite+aiosqlite:///:memory:", _env_file=None)
    assert _connect_args(stub) == {}


def test_connect_args_omits_statement_cache_size_by_default() -> None:
    """The asyncpg prepared-statement cache is left at its default (-1)."""
    settings = get_settings()
    assert "statement_cache_size" not in _connect_args(settings)


def test_connect_args_sets_statement_cache_size_as_int() -> None:
    """A pooled proxy (Neon/PgBouncer) needs the cache disabled with an int value."""
    stub = Settings(
        database_url="postgresql+asyncpg://user:pw@localhost/db",
        db_statement_cache_size=0,
        _env_file=None,
    )
    args = _connect_args(stub)
    assert args["statement_cache_size"] == 0
    assert isinstance(args["statement_cache_size"], int)


def test_inference_executor_is_bounded_by_settings() -> None:
    """The inference pool caps concurrency at ML_INFERENCE_MAX_WORKERS."""
    settings = get_settings()
    executor = get_inference_executor()
    assert executor._max_workers == settings.ml_inference_max_workers


@pytest.mark.asyncio
async def test_run_in_inference_pool_offloads_blocking_work() -> None:
    """A blocking callable must not freeze the event loop while it runs."""
    ticks = 0
    done = asyncio.Event()

    async def heartbeat() -> None:
        nonlocal ticks
        while not done.is_set():
            ticks += 1
            await asyncio.sleep(0.005)

    def blocking() -> int:
        time.sleep(0.3)  # stand-in for a CPU-bound forward pass
        return 7

    heartbeat_task = asyncio.create_task(heartbeat())
    try:
        result = await run_in_inference_pool(blocking)
    finally:
        done.set()
        await heartbeat_task

    assert result == 7
    # ~60 ticks are expected in 300ms; require a wide margin to stay non-flaky.
    assert ticks > 10, f"event loop was blocked during inference (ticks={ticks})"


@pytest.mark.asyncio
async def test_concurrent_prediction_requests_succeed() -> None:
    """Many simultaneous score requests all succeed without blocking each other."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = await asyncio.gather(
            *(client.post("/api/v1/predictions/score", json=SCORE_PAYLOAD) for _ in range(8))
        )

    assert all(resp.status_code == 200 for resp in responses)
    for resp in responses:
        body = resp.json()
        assert body["predicted_delay_minutes"] >= 0.0
        assert 0.0 <= body["sla_breach_probability"] <= 1.0
        assert body["risk_tier"] in {"low", "medium", "high", "critical"}
