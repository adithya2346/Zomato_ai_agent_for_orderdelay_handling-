import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.main import app
from app.models import (
    Order,
    PolicyRule,
    Resolution,
    Restaurant,
    Rider,
)
from app.services.policy_engine import PolicyEngine, PolicyEvaluationInput
from app.services.refund_service import DuplicateTransactionError, SimulatedRefundService

pytestmark = pytest.mark.usefixtures("auth_override")


async def _create_test_order(
    order_total: Decimal = Decimal("400.00"),
    status: str = "in_transit",
    is_gold: bool = False,
    tier: str = "standard",
    promised_time_mins: int = 35,
    elapsed_mins: float = 25.0,
) -> Order:
    async with AsyncSessionLocal() as session:
        restaurant = await session.scalar(select(Restaurant).limit(1))
        rider = await session.scalar(select(Rider).limit(1))
        assert restaurant is not None
        assert rider is not None

        order = Order(
            order_code=f"ORD-{uuid.uuid4().hex[:10].upper()}",
            customer_id=f"CUST-{uuid.uuid4().hex[:8].upper()}",
            customer_membership_tier=tier,
            is_gold_member=is_gold,
            restaurant_id=restaurant.id,
            rider_id=rider.id,
            order_total=order_total,
            item_count=3,
            distance_km=4.5,
            traffic_level=3,
            weather_condition="rain",
            promised_time_mins=promised_time_mins,
            elapsed_mins=elapsed_mins,
            status=status,
        )
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order


async def _delete_test_order(order_id: int) -> None:
    async with AsyncSessionLocal() as session:
        order = await session.scalar(select(Order).where(Order.id == order_id))
        if order is not None:
            await session.delete(order)
            await session.commit()


def test_policy_engine_unit_limits_and_daily_cap() -> None:
    """Verify per-order cap, requested amount escalation, and daily refund limit."""
    engine = PolicyEngine()
    rule = PolicyRule(
        name="moderate_delay_partial_refund",
        description="test",
        complaint_category="delivery_delay",
        min_delay_mins=20,
        refund_percent=25.0,
        gold_bonus_percent=10.0,
        max_refund_amount=Decimal("150.00"),
        auto_approve_limit=Decimal("150.00"),
        require_escalation_above=Decimal("150.00"),
        max_customer_refunds_30d=3,
        is_active=True,
    )
    order = Order(
        id=999,
        order_code="ORD-UNIT-001",
        customer_id="CUST-UNIT-1",
        customer_membership_tier="gold",
        is_gold_member=True,
        restaurant_id=1,
        rider_id=1,
        order_total=Decimal("1000.00"),
        item_count=4,
        distance_km=5.0,
        traffic_level=4,
        weather_condition="rain",
        promised_time_mins=35,
        elapsed_mins=60.0,
        status="delayed",
    )

    # 25% of 1000 = 250, capped at 150.00; Gold bonus 10% of 1000 = 100.00
    res = engine.evaluate(
        PolicyEvaluationInput(
            order=order,
            actual_delay_mins=25.0,
            proposed_action="partial_refund",
            active_policies=[rule],
        )
    )
    assert res.eligible is True
    assert res.policy_passed is True
    assert res.permitted_refund_amount == Decimal("150.00")
    assert res.permitted_credit_amount == Decimal("100.00")

    # Requesting above permitted cap must escalate and issue 0.00
    over_req = engine.evaluate(
        PolicyEvaluationInput(
            order=order,
            actual_delay_mins=25.0,
            proposed_action="partial_refund",
            requested_refund_amount=Decimal("500.00"),
            active_policies=[rule],
        )
    )
    assert over_req.requires_escalation is True
    assert over_req.policy_passed is False
    assert over_req.permitted_refund_amount == Decimal("0.00")

    # Exceeding daily limit must escalate
    daily_cap = engine.evaluate(
        PolicyEvaluationInput(
            order=order,
            actual_delay_mins=25.0,
            proposed_action="partial_refund",
            daily_refunds_total=Decimal("4950.00"),
            active_policies=[rule],
        )
    )
    assert daily_cap.requires_escalation is True
    assert daily_cap.approved_action == "escalate_human"
    assert daily_cap.permitted_refund_amount == Decimal("0.00")


def test_refund_service_prevents_duplicate_transaction() -> None:
    """SimulatedRefundService rejects processing when transaction_ref already exists."""
    service = SimulatedRefundService()
    resolution = Resolution(
        order_id=123,
        proposed_action="partial_refund",
        approved_action="partial_refund",
        refund_amount=Decimal("100.00"),
        credit_amount=Decimal("0.00"),
        policy_passed=True,
        status="executed",
    )
    tx = service.process_refund(resolution, Decimal("100.00"))
    assert tx.transaction_ref.startswith("SIM-TXN-123-")
    resolution.transaction_ref = tx.transaction_ref

    with pytest.raises(DuplicateTransactionError):
        service.process_refund(resolution, Decimal("100.00"))


@pytest.mark.asyncio
async def test_resolutions_eligible_duplicate_notifications_and_alerts() -> None:
    """End-to-end DB & API test: evaluate, execute, idempotency, duplicate lock, and summary."""
    order = await _create_test_order(
        order_total=Decimal("500.00"),
        status="delayed",
        is_gold=True,
        tier="gold",
        promised_time_mins=30,
        elapsed_mins=55.0,
    )
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Evaluate policy
            eval_resp = await client.post(
                "/api/v1/resolutions/evaluate",
                json={
                    "order_id": order.id,
                    "actual_delay_mins": 25.0,
                    "complaint_category": "delivery_delay",
                    "proposed_action": "partial_refund",
                },
            )
            assert eval_resp.status_code == 200
            eval_data = eval_resp.json()
            assert eval_data["eligible"] is True
            assert eval_data["policy_passed"] is True
            assert Decimal(eval_data["permitted_refund_amount"]) == Decimal("125.00")
            assert Decimal(eval_data["permitted_credit_amount"]) == Decimal("50.00")

            # 2. Execute resolution with idempotency key + rider alert
            idem_key = f"idem-{uuid.uuid4().hex[:12]}"
            exec_resp = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order.id,
                    "idempotency_key": idem_key,
                    "actual_delay_mins": 25.0,
                    "complaint_category": "delivery_delay",
                    "proposed_action": "partial_refund",
                    "notify_channel": "sms",
                    "send_rider_alert": True,
                },
            )
            assert exec_resp.status_code == 200
            exec_data = exec_resp.json()
            assert exec_data["status"] == "executed"
            assert Decimal(exec_data["refund_amount"]) == Decimal("125.00")
            assert Decimal(exec_data["credit_amount"]) == Decimal("50.00")
            assert exec_data["transaction_ref"].startswith(f"SIM-TXN-{order.id}-")

            # 3. Same idempotency key returns identical resolution
            replay_resp = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order.id,
                    "idempotency_key": idem_key,
                    "actual_delay_mins": 25.0,
                    "complaint_category": "delivery_delay",
                    "proposed_action": "partial_refund",
                },
            )
            assert replay_resp.status_code == 200
            assert replay_resp.json()["transaction_ref"] == exec_data["transaction_ref"]

            # 4. Different idempotency key on same order is blocked as duplicate
            dup_resp = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order.id,
                    "idempotency_key": f"idem-dup-{uuid.uuid4().hex[:10]}",
                    "actual_delay_mins": 25.0,
                    "complaint_category": "delivery_delay",
                    "proposed_action": "partial_refund",
                },
            )
            assert dup_resp.status_code == 200
            assert dup_resp.json()["transaction_ref"] == exec_data["transaction_ref"]

            # 5. Summary endpoint shows refund, notification, rider alert, and audit logs
            summary_resp = await client.get(f"/api/v1/resolutions/refunds/{order.id}")
            assert summary_resp.status_code == 200
            summary = summary_resp.json()
            assert summary["resolution"]["id"] == exec_data["id"]
            assert len(summary["notifications"]) == 1
            assert summary["notifications"][0]["channel"] == "sms"
            assert len(summary["rider_alerts"]) == 1
            assert summary["rider_alerts"][0]["urgency"] == "high"
            assert len(summary["audit_logs"]) == 2
            assert summary["audit_logs"][0]["final_outcome"] == "duplicate_blocked"

            # 6. History & policies endpoints
            hist_resp = await client.get(f"/api/v1/resolutions/history?order_id={order.id}")
            assert hist_resp.status_code == 200
            assert len(hist_resp.json()) == 1

            pol_resp = await client.get("/api/v1/policies")
            assert pol_resp.status_code == 200
            assert len(pol_resp.json()) >= 6
    finally:
        await _delete_test_order(order.id)


@pytest.mark.asyncio
async def test_ineligible_on_time_order_and_invalid_order_id() -> None:
    """Delivered on-time order is ineligible for refund; missing order returns 404."""
    order = await _create_test_order(
        order_total=Decimal("300.00"),
        status="delivered",
        promised_time_mins=35,
        elapsed_mins=28.0,
    )
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/resolutions/evaluate",
                json={
                    "order_id": order.id,
                    "actual_delay_mins": 0.0,
                    "proposed_action": "partial_refund",
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["eligible"] is False
            assert data["approved_action"] == "rejected"
            assert Decimal(data["permitted_refund_amount"]) == Decimal("0.00")

            missing_resp = await client.post(
                "/api/v1/resolutions/evaluate",
                json={"order_id": 99999999, "actual_delay_mins": 25.0},
            )
            assert missing_resp.status_code == 404
    finally:
        await _delete_test_order(order.id)


@pytest.mark.asyncio
async def test_rejected_resolution_reexecution_is_idempotent_not_500() -> None:
    """A second execute on an order whose prior resolution is 'rejected' must not 500.

    Regression: order_id has a unique constraint, so re-executing after a rejected
    resolution previously raised a unique-constraint violation (HTTP 500).
    """
    order = await _create_test_order(
        order_total=Decimal("300.00"),
        status="delivered",
        promised_time_mins=35,
        elapsed_mins=28.0,
    )
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order.id,
                    "idempotency_key": f"idem-rej-{uuid.uuid4().hex[:10]}",
                    "actual_delay_mins": 0.0,
                    "proposed_action": "partial_refund",
                },
            )
            assert first.status_code == 200
            assert first.json()["status"] == "rejected"

            second = await client.post(
                "/api/v1/resolutions/execute",
                json={
                    "order_id": order.id,
                    "idempotency_key": f"idem-rej-again-{uuid.uuid4().hex[:10]}",
                    "actual_delay_mins": 0.0,
                    "proposed_action": "partial_refund",
                },
            )
            assert second.status_code == 200
            assert second.json()["id"] == first.json()["id"]
            assert second.json()["status"] == "rejected"
    finally:
        await _delete_test_order(order.id)
