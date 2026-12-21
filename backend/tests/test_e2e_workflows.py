import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.main import app
from app.models import Order, Restaurant, Rider

pytestmark = pytest.mark.usefixtures("auth_override")


async def _cleanup_orders(order_ids: list[int]) -> None:
    async with AsyncSessionLocal() as session:
        for oid in order_ids:
            order = await session.scalar(select(Order).where(Order.id == oid))
            if order is not None:
                await session.delete(order)
        await session.commit()


async def _create_delayed_order(order_total: Decimal, elapsed: float, promised: int) -> Order:
    async with AsyncSessionLocal() as session:
        restaurant = await session.scalar(select(Restaurant).limit(1))
        rider = await session.scalar(select(Rider).limit(1))
        assert restaurant is not None
        assert rider is not None

        order = Order(
            order_code=f"E2E-{uuid.uuid4().hex[:8].upper()}",
            customer_id=f"CUST-E2E-{uuid.uuid4().hex[:6].upper()}",
            customer_membership_tier="gold",
            is_gold_member=True,
            restaurant_id=restaurant.id,
            rider_id=rider.id,
            order_total=order_total,
            item_count=3,
            distance_km=6.0,
            traffic_level=4,
            weather_condition="rain",
            promised_time_mins=promised,
            elapsed_mins=elapsed,
            status="delayed",
        )
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order


@pytest.mark.asyncio
async def test_e2e_simulate_investigate_resolve_and_dashboard() -> None:
    """E2E: simulate order -> ML score -> list/detail -> AI investigate -> resolve -> dashboard."""
    created_ids: list[int] = []
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Simulate 1 high-risk order (includes live PyTorch scoring)
            sim_resp = await client.post(
                "/api/v1/orders/simulate",
                json={"count": 1, "high_risk_bias": True},
            )
            assert sim_resp.status_code == 200
            sim_data = sim_resp.json()
            assert len(sim_data) == 1
            order_id = sim_data[0]["id"]
            created_ids.append(order_id)
            assert sim_data[0]["predicted_delay_mins"] >= 0.0
            assert 0.0 <= sim_data[0]["sla_breach_prob"] <= 1.0

            # 2. Verify order appears in paginated list & detail
            list_resp = await client.get(f"/api/v1/orders?search={sim_data[0]['order_code']}")
            assert list_resp.status_code == 200
            assert list_resp.json()["total"] == 1

            detail_resp = await client.get(f"/api/v1/orders/{order_id}")
            assert detail_resp.status_code == 200
            assert detail_resp.json()["prediction"] is not None

            # 3. Run AI investigation
            inv_resp = await client.post(
                "/api/v1/agent/investigate",
                json={
                    "order_id": order_id,
                    "complaint_category": "delivery_delay",
                    "complaint_description": "Order is significantly delayed.",
                    "complaint_severity": "high",
                },
            )
            assert inv_resp.status_code == 200
            inv_data = inv_resp.json()
            assert inv_data["order_id"] == order_id

            # 4. Execute resolution through deterministic policy engine
            exec_resp = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order_id,
                    "idempotency_key": f"e2e-exec-{order_id}-{uuid.uuid4().hex[:8]}",
                    "actual_delay_mins": 25.0,
                    "complaint_category": "delivery_delay",
                    "proposed_action": "partial_refund",
                    "notify_channel": "push",
                    "send_rider_alert": True,
                },
            )
            assert exec_resp.status_code == 200
            assert exec_resp.json()["status"] in {"executed", "escalated"}

            # 5. Dashboard summary reflects live DB state
            dash_resp = await client.get("/api/v1/dashboard/summary")
            assert dash_resp.status_code == 200
            dash = dash_resp.json()
            assert dash["kpis"]["total_orders"] >= 1
            assert dash["kpis"]["total_investigations"] >= 1
    finally:
        await _cleanup_orders(created_ids)


@pytest.mark.asyncio
async def test_e2e_human_escalation_and_decision_flow() -> None:
    """E2E: over-cap refund triggers escalation -> list escalations -> human approve/reject."""
    order_approve = await _create_delayed_order(
        order_total=Decimal("600.00"), elapsed=60.0, promised=35
    )
    order_reject = await _create_delayed_order(
        order_total=Decimal("600.00"), elapsed=60.0, promised=35
    )
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Requesting INR 450 on 25-min delay exceeds policy cap (150) -> escalates
            exec1 = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order_approve.id,
                    "idempotency_key": f"e2e-esc-1-{uuid.uuid4().hex[:8]}",
                    "actual_delay_mins": 25.0,
                    "proposed_action": "partial_refund",
                    "requested_refund_amount": 450.0,
                },
            )
            assert exec1.status_code == 200
            assert exec1.json()["status"] == "escalated"
            assert Decimal(exec1.json()["refund_amount"]) == Decimal("0.00")

            exec2 = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order_reject.id,
                    "idempotency_key": f"e2e-esc-2-{uuid.uuid4().hex[:8]}",
                    "actual_delay_mins": 25.0,
                    "proposed_action": "partial_refund",
                    "requested_refund_amount": 450.0,
                },
            )
            assert exec2.status_code == 200
            assert exec2.json()["status"] == "escalated"

            # 2. List pending escalations
            esc_list = await client.get("/api/v1/escalations?decision=pending")
            assert esc_list.status_code == 200
            pending = {e["order_id"]: e["id"] for e in esc_list.json()}
            assert order_approve.id in pending
            assert order_reject.id in pending

            # 3. Approve first escalation
            app_resp = await client.post(
                f"/api/v1/escalations/{pending[order_approve.id]}/decide",
                json={"decision": "approved", "reviewer_notes": "Approved after manual check"},
            )
            assert app_resp.status_code == 200
            assert app_resp.json()["decision"] == "approved"
            assert app_resp.json()["resolution_status"] == "executed"

            # Double decision must return 409 Conflict
            dup_decide = await client.post(
                f"/api/v1/escalations/{pending[order_approve.id]}/decide",
                json={"decision": "rejected", "reviewer_notes": "Too late"},
            )
            assert dup_decide.status_code == 409

            # 4. Reject second escalation
            rej_resp = await client.post(
                f"/api/v1/escalations/{pending[order_reject.id]}/decide",
                json={"decision": "rejected", "reviewer_notes": "Outside policy"},
            )
            assert rej_resp.status_code == 200
            assert rej_resp.json()["decision"] == "rejected"
            assert rej_resp.json()["resolution_status"] == "rejected"
    finally:
        await _cleanup_orders([order_approve.id, order_reject.id])
