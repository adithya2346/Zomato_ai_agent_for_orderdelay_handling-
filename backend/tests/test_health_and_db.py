from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal, check_database_connection
from app.main import app
from app.models import PolicyRule, Restaurant, Rider


@pytest.mark.asyncio
async def test_database_connectivity() -> None:
    """Verify PostgreSQL responds to SELECT 1."""
    assert await check_database_connection() is True


@pytest.mark.asyncio
async def test_seed_data_present() -> None:
    """Verify default restaurants, riders, and policy rules are seeded."""
    async with AsyncSessionLocal() as session:
        restaurant_count = await session.scalar(select(func.count(Restaurant.id)))
        rider_count = await session.scalar(select(func.count(Rider.id)))
        policy_count = await session.scalar(select(func.count(PolicyRule.id)))

    assert restaurant_count >= 5
    assert rider_count >= 5
    assert policy_count >= 3


@pytest.mark.asyncio
async def test_health_endpoint_healthy() -> None:
    """GET /api/v1/health returns 200 and connected database status."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"
    assert data["app_name"] == "Zomato OrderPulse"


@pytest.mark.asyncio
async def test_health_endpoint_db_failure() -> None:
    """GET /api/v1/health returns 503 when database connectivity check fails."""
    with patch(
        "app.api.routes.health.check_database_connection",
        new=AsyncMock(side_effect=RuntimeError("DB connection lost")),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/health")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "unhealthy"
    assert data["database"] == "disconnected"
