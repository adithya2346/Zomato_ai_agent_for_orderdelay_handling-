"""Phase 9.4: SQL-level filtering, sorting, and pagination for the orders list.

Each test provisions an isolated restaurant + rider + orders whose identifiers
embed a unique token, so ``search=<token>`` deterministically scopes the
endpoint's SQL ``total`` to the rows created by that test.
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

ENDPOINT = "/api/v1/orders"

EXPECTED_ITEM_KEYS = {
    "id",
    "order_code",
    "customer_id",
    "customer_membership_tier",
    "is_gold_member",
    "restaurant_id",
    "restaurant_name",
    "rider_id",
    "rider_name",
    "order_total",
    "item_count",
    "distance_km",
    "traffic_level",
    "weather_condition",
    "promised_time_mins",
    "elapsed_mins",
    "status",
    "predicted_delay_mins",
    "sla_breach_prob",
    "risk_tier",
    "resolution_status",
    "created_at",
}

BASE_TIME = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _new_token() -> str:
    return uuid.uuid4().hex[:10]


def _make_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _provision(token: str) -> tuple[int, int]:
    """Create an isolated restaurant + rider whose names embed the token."""
    async with AsyncSessionLocal() as session:
        restaurant = Restaurant(
            name=f"T94R-{token}",
            cuisine_type="Test",
            city_zone="Zone-94",
            avg_prep_time_mins=15.0,
            current_kitchen_load=0.4,
            active_orders_count=0,
            rating=4.1,
        )
        rider = Rider(
            name=f"T94D-{token}",
            phone=f"T94P-{token}",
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
    order_total: Decimal = Decimal("300.00"),
    elapsed_mins: float = 20.0,
    created_at: datetime | None = None,
) -> int:
    ts = created_at or BASE_TIME
    async with AsyncSessionLocal() as session:
        order = Order(
            order_code=f"T94O-{token}-{index}",
            customer_id=f"T94C-{token}-{index}",
            customer_membership_tier="standard",
            is_gold_member=False,
            restaurant_id=restaurant_id,
            rider_id=rider_id,
            order_total=order_total,
            item_count=2,
            distance_km=3.0,
            traffic_level=3,
            weather_condition="clear",
            promised_time_mins=35,
            elapsed_mins=elapsed_mins,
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
    created_at: datetime | None = None,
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
                created_at=created_at or BASE_TIME,
            )
        )
        await session.commit()


async def _teardown(restaurant_id: int, rider_id: int) -> None:
    """Bulk-delete the provisioned rows; DB ON DELETE CASCADE removes children."""
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Order).where(Order.restaurant_id == restaurant_id))
        await session.execute(delete(Restaurant).where(Restaurant.id == restaurant_id))
        await session.execute(delete(Rider).where(Rider.id == rider_id))
        await session.commit()


@pytest.mark.asyncio
async def test_search_isolates_and_preserves_response_contract() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        await _add_order(restaurant_id, rider_id, token, 1)
        await _add_order(restaurant_id, rider_id, token, 2)

        async with _make_client() as client:
            resp = await client.get(ENDPOINT, params={"search": token})
            assert resp.status_code == 200
            body = resp.json()

        assert body["total"] == 2
        assert body["page"] == 1
        assert body["page_size"] == 15
        assert body["total_pages"] == 1
        assert len(body["items"]) == 2
        assert set(body["items"][0].keys()) == EXPECTED_ITEM_KEYS
        assert body["items"][0]["restaurant_name"] == f"T94R-{token}"
        assert body["items"][0]["rider_name"] == f"T94D-{token}"
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_search_matches_order_code_customer_restaurant_and_rider() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        await _add_order(restaurant_id, rider_id, token, 1)
        await _add_order(restaurant_id, rider_id, token, 2)

        async with _make_client() as client:
            # Exact order_code substring
            by_code = (await client.get(ENDPOINT, params={"search": f"T94O-{token}-2"})).json()
            assert by_code["total"] == 1
            assert by_code["items"][0]["order_code"] == f"T94O-{token}-2"

            # Restaurant name (case-insensitive)
            by_rest = (await client.get(
                ENDPOINT, params={"search": f"t94r-{token}".upper()}
            )).json()
            assert by_rest["total"] == 2

            # Rider name
            by_rider = (await client.get(ENDPOINT, params={"search": f"T94D-{token}"})).json()
            assert by_rider["total"] == 2
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_status_filter() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        await _add_order(restaurant_id, rider_id, token, 1, status="delayed")
        await _add_order(restaurant_id, rider_id, token, 2, status="delayed")
        await _add_order(restaurant_id, rider_id, token, 3, status="delivered")

        async with _make_client() as client:
            all_rows = (await client.get(ENDPOINT, params={"search": token})).json()
            delayed = (await client.get(
                ENDPOINT, params={"search": token, "status": "delayed"}
            )).json()
            delivered = (await client.get(
                ENDPOINT, params={"search": token, "status": "delivered"}
            )).json()

        assert all_rows["total"] == 3
        assert delayed["total"] == 2
        assert {i["status"] for i in delayed["items"]} == {"delayed"}
        assert delivered["total"] == 1
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_risk_tier_filter_uses_latest_prediction() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        # Order 1: two predictions -> the newest (critical) must win.
        o1 = await _add_order(restaurant_id, rider_id, token, 1)
        await _add_prediction(o1, tier="low", delay=2.0, prob=0.05, created_at=BASE_TIME)
        await _add_prediction(
            o1, tier="critical", delay=40.0, prob=0.9, created_at=BASE_TIME + timedelta(minutes=5)
        )
        # Order 2: single medium prediction.
        o2 = await _add_order(restaurant_id, rider_id, token, 2)
        await _add_prediction(o2, tier="medium", delay=12.0, prob=0.4)
        # Order 3: no prediction -> defaults to "low".
        await _add_order(restaurant_id, rider_id, token, 3)

        async with _make_client() as client:
            critical = (await client.get(
                ENDPOINT, params={"search": token, "risk_tier": "critical"}
            )).json()
            low = (await client.get(
                ENDPOINT, params={"search": token, "risk_tier": "low"}
            )).json()
            medium = (await client.get(
                ENDPOINT, params={"search": token, "risk_tier": "medium"}
            )).json()

        assert critical["total"] == 1
        assert critical["items"][0]["id"] == o1
        assert critical["items"][0]["risk_tier"] == "critical"
        # Only the order without a prediction counts as "low".
        assert low["total"] == 1
        assert low["items"][0]["risk_tier"] == "low"
        assert medium["total"] == 1
        assert medium["items"][0]["id"] == o2
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_sort_by_order_total_asc_and_desc() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        await _add_order(restaurant_id, rider_id, token, 1, order_total=Decimal("200.00"))
        await _add_order(restaurant_id, rider_id, token, 2, order_total=Decimal("100.00"))
        await _add_order(restaurant_id, rider_id, token, 3, order_total=Decimal("300.00"))

        async with _make_client() as client:
            asc = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "order_total", "sort_dir": "asc"},
            )).json()
            desc = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "order_total", "sort_dir": "desc"},
            )).json()

        assert [i["order_total"] for i in asc["items"]] == [100.0, 200.0, 300.0]
        assert [i["order_total"] for i in desc["items"]] == [300.0, 200.0, 100.0]
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_sort_by_predicted_delay_uses_latest_prediction() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        for idx, delay in ((1, 5.0), (2, 25.0), (3, 15.0)):
            oid = await _add_order(restaurant_id, rider_id, token, idx)
            await _add_prediction(oid, tier="medium", delay=delay, prob=0.3)

        async with _make_client() as client:
            desc = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "predicted_delay_mins", "sort_dir": "desc"},
            )).json()

        assert [i["predicted_delay_mins"] for i in desc["items"]] == [25.0, 15.0, 5.0]
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_pagination_and_total_counts() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        for idx in range(1, 6):
            await _add_order(
                restaurant_id,
                rider_id,
                token,
                idx,
                created_at=BASE_TIME + timedelta(minutes=idx),
            )

        async with _make_client() as client:
            p1 = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "id", "sort_dir": "asc", "page": 1, "page_size": 2},
            )).json()
            p2 = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "id", "sort_dir": "asc", "page": 2, "page_size": 2},
            )).json()
            p3 = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "id", "sort_dir": "asc", "page": 3, "page_size": 2},
            )).json()
            p4 = (await client.get(
                ENDPOINT,
                params={"search": token, "sort_by": "id", "sort_dir": "asc", "page": 4, "page_size": 2},
            )).json()

        assert p1["total"] == 5 and p1["total_pages"] == 3 and len(p1["items"]) == 2
        assert p2["total"] == 5 and len(p2["items"]) == 2
        assert p3["total"] == 5 and len(p3["items"]) == 1
        assert p4["total"] == 5 and len(p4["items"]) == 0

        ids_p1 = {i["id"] for i in p1["items"]}
        ids_p2 = {i["id"] for i in p2["items"]}
        assert ids_p1.isdisjoint(ids_p2)
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_combined_filter_sort_and_pagination() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        await _add_order(
            restaurant_id, rider_id, token, 1, status="delayed", order_total=Decimal("500.00")
        )
        await _add_order(
            restaurant_id, rider_id, token, 2, status="delayed", order_total=Decimal("600.00")
        )
        await _add_order(
            restaurant_id, rider_id, token, 3, status="delayed", order_total=Decimal("400.00")
        )
        await _add_order(
            restaurant_id, rider_id, token, 4, status="delivered", order_total=Decimal("900.00")
        )

        async with _make_client() as client:
            resp = (await client.get(
                ENDPOINT,
                params={
                    "search": token,
                    "status": "delayed",
                    "sort_by": "order_total",
                    "sort_dir": "desc",
                    "page": 1,
                    "page_size": 2,
                },
            )).json()

        assert resp["total"] == 3
        assert resp["total_pages"] == 2
        assert [i["order_total"] for i in resp["items"]] == [600.0, 500.0]
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_multiple_predictions_do_not_duplicate_rows() -> None:
    """Phase 9.7: the latest-prediction LATERAL join must yield exactly one row/order.

    An order with several historical predictions must still appear once, and the
    SQL ``total`` must equal the number of distinct orders (the count query does not
    join the prediction table at all).
    """
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        o1 = await _add_order(restaurant_id, rider_id, token, 1)
        o2 = await _add_order(restaurant_id, rider_id, token, 2)
        # Three predictions for o1 (newest wins) and two for o2.
        for i in range(3):
            await _add_prediction(
                o1,
                tier="medium",
                delay=10.0 + i,
                prob=0.3,
                created_at=BASE_TIME + timedelta(minutes=i),
            )
        for i in range(2):
            await _add_prediction(
                o2,
                tier="high",
                delay=20.0 + i,
                prob=0.6,
                created_at=BASE_TIME + timedelta(minutes=i),
            )

        async with _make_client() as client:
            body = (await client.get(
                ENDPOINT, params={"search": token, "page_size": 50}
            )).json()

        assert body["total"] == 2
        assert len(body["items"]) == 2
        ids = [i["id"] for i in body["items"]]
        assert sorted(ids) == sorted([o1, o2])
        assert len(set(ids)) == len(ids)  # no duplicates
        # The newest prediction per order drives the reported values.
        by_id = {i["id"]: i for i in body["items"]}
        assert by_id[o1]["risk_tier"] == "medium"
        assert by_id[o1]["predicted_delay_mins"] == 12.0  # newest of 10,11,12
        assert by_id[o2]["risk_tier"] == "high"
        assert by_id[o2]["predicted_delay_mins"] == 21.0  # newest of 20,21
    finally:
        await _teardown(restaurant_id, rider_id)


@pytest.mark.asyncio
async def test_default_and_unknown_sort_fall_back_to_created_at_desc() -> None:
    token = _new_token()
    restaurant_id, rider_id = await _provision(token)
    try:
        created = {}
        for idx in range(1, 4):
            created[idx] = await _add_order(
                restaurant_id,
                rider_id,
                token,
                idx,
                created_at=BASE_TIME + timedelta(minutes=idx),
            )

        async with _make_client() as client:
            default = (await client.get(ENDPOINT, params={"search": token})).json()
            unknown = (await client.get(
                ENDPOINT, params={"search": token, "sort_by": "does_not_exist"}
            )).json()

        expected = [created[3], created[2], created[1]]  # newest first
        assert [i["id"] for i in default["items"]] == expected
        assert [i["id"] for i in unknown["items"]] == expected
    finally:
        await _teardown(restaurant_id, rider_id)
