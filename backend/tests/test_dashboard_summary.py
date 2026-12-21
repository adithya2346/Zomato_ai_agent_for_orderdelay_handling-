"""Phase 9.7: dashboard summary contract + latest-prediction correctness.

The dashboard KPIs and the risk/delay distributions are now produced by a single
``DISTINCT ON``-backed aggregate (previously four separate window-function queries).
These tests lock the response contract and prove that the newest prediction per
order - not an arbitrary or duplicate one - drives the distributions and the recent
orders panel.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.database import AsyncSessionLocal
from app.main import app
from app.models import Order, Restaurant, Rider, RiskPrediction

pytestmark = pytest.mark.usefixtures("auth_override")

ENDPOINT = "/api/v1/dashboard/summary"
RISK_TIERS = ("Low", "Medium", "High", "Critical")
DELAY_BUCKETS = ("On Time", "1-10m", "10-20m", "20-35m", "35m+")

KPI_KEYS = {
    "total_orders",
    "active_orders",
    "delayed_orders",
    "high_risk_orders",
    "total_refunds",
    "total_credits",
    "total_investigations",
    "pending_escalations",
}

# Far-future timestamp so a freshly created order sorts first in recent_orders.
FUTURE_TIME = datetime(2030, 1, 1, 12, 0, 0, tzinfo=UTC)


def _new_token() -> str:
    return uuid.uuid4().hex[:10]


def _make_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _provision(token: str) -> tuple[int, int]:
    async with AsyncSessionLocal() as session:
        restaurant = Restaurant(
            name=f"T97R-{token}",
            cuisine_type="Test",
            city_zone="Zone-97",
            avg_prep_time_mins=15.0,
            current_kitchen_load=0.4,
            active_orders_count=0,
            rating=4.1,
        )
        rider = Rider(
            name=f"T97D-{token}",
            phone=f"T97P-{token}",
            vehicle_type="bike",
            status="available",
            current_lat=0.0,
            current_lng=0.0,
            avg_speed_kmh=25.0,
            active_deliveries=0,
        )
        session.add_all([restaurant, rider])
        await session.commit()
        await session.refresh(restaurant)
        await session.refresh(rider)
        return restaurant.id, rider.id


async def _add_order(
    restaurant_id: int,
    rider_id: int,
    token: str,
    index: int,
    *,
    status: str = "in_transit",
    created_at: datetime | None = None,
) -> int:
    ts = created_at or FUTURE_TIME
    async with AsyncSessionLocal() as session:
        order = Order(
            order_code=f"T97O-{token}-{index}",
            customer_id=f"T97C-{token}-{index}",
            customer_membership_tier="standard",
            is_gold_member=False,
            restaurant_id=restaurant_id,
            rider_id=rider_id,
            order_total=Decimal("300.00"),
            item_count=2,
            distance_km=3.0,
            traffic_level=3,
            weather_condition="clear",
            promised_time_mins=35,
            elapsed_mins=20.0,
            status=status,
            created_at=ts,
            updated_at=ts,
        )
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order.id


async def _add_prediction(
    order_id: int,
    *,
    tier: str,
    delay: float,
    prob: float,
    created_at: datetime,
) -> None:
    async with AsyncSessionLocal() as session:
        session.add(
            RiskPrediction(
                order_id=order_id,
                predicted_delay_mins=delay,
                sla_breach_prob=prob,
                risk_tier=tier,
                top_factors={"factors": []},
                model_version="test",
                created_at=created_at,
            )
        )
        await session.commit()


async def _teardown(restaurant_id: int, rider_id: int) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Order).where(Order.restaurant_id == restaurant_id))
        await session.execute(delete(Restaurant).where(Restaurant.id == restaurant_id))
        await session.execute(delete(Rider).where(Rider.id == rider_id))
        await session.commit()


async def _summary(client: AsyncClient) -> dict:
    resp = await client.get(ENDPOINT)
    assert resp.status_code == 200
    return resp.json()


@pytest.mark.asyncio
async def test_summary_response_contract_and_invariants() -> None:
    async with _make_client() as client:
        body = await _summary(client)

    assert set(body["kpis"].keys()) == KPI_KEYS

    charts = body["charts"]
    risk = charts["risk_distribution"]
    assert [r["name"] for r in risk] == list(RISK_TIERS)
    assert all(set(r.keys()) == {"name", "value"} for r in risk)

    delay = charts["delay_distribution"]
    assert [b["bucket"] for b in delay] == list(DELAY_BUCKETS)
    assert all(set(b.keys()) == {"bucket", "count"} for b in delay)

    # Every order contributes exactly one risk tier and one delay bucket, so the
    # distributions must sum to the total order count.
    total_orders = body["kpis"]["total_orders"]
    assert sum(r["value"] for r in risk) == total_orders
    assert sum(b["count"] for b in delay) == total_orders

    assert isinstance(body["recent_orders"], list)
    assert isinstance(body["recent_notifications"], list)
    assert isinstance(body["recent_rider_alerts"], list)


@pytest.mark.asyncio
async def test_latest_prediction_drives_risk_distribution() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        order_id = await _add_order(restaurant_id, rider_id, token, 1)
        # An older "low" prediction, then a newer "critical" one for the same order.
        await _add_prediction(
            order_id, tier="low", delay=2.0, prob=0.05, created_at=FUTURE_TIME
        )

        async with _make_client() as client:
            before = await _summary(client)
            before_counts = {r["name"]: r["value"] for r in before["charts"]["risk_distribution"]}

            await _add_prediction(
                order_id,
                tier="critical",
                delay=40.0,
                prob=0.9,
                created_at=FUTURE_TIME + timedelta(minutes=5),
            )
            after = await _summary(client)
            after_counts = {r["name"]: r["value"] for r in after["charts"]["risk_distribution"]}

        # The newest prediction wins: Critical +1, Low -1, and high-risk +1.
        assert after_counts["Critical"] - before_counts["Critical"] == 1
        assert after_counts["Low"] - before_counts["Low"] == -1
        assert after["kpis"]["high_risk_orders"] - before["kpis"]["high_risk_orders"] == 1
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_recent_orders_reflect_latest_prediction() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        order_id = await _add_order(restaurant_id, rider_id, token, 1)
        await _add_prediction(
            order_id, tier="high", delay=18.5, prob=0.71, created_at=FUTURE_TIME
        )

        async with _make_client() as client:
            body = await _summary(client)

        match = next(
            (o for o in body["recent_orders"] if o["order_code"] == f"T97O-{token}-1"),
            None,
        )
        assert match is not None
        assert match["risk_tier"] == "high"
        assert match["predicted_delay_mins"] == 18.5
        assert match["sla_breach_prob"] == 0.71
    finally:
        await _teardown(restaurant_id, rider_id)
