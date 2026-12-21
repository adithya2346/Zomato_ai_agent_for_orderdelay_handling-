import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.main import app
from app.models import (
    AgentAuditLog,
    Complaint,
    Notification,
    Order,
    OrderInvestigation,
    Resolution,
    Restaurant,
    Rider,
    RiskPrediction,
)

pytestmark = pytest.mark.usefixtures("auth_override")


async def _create_order(
    order_total: Decimal = Decimal("500.00"),
    status: str = "delayed",
    traffic_level: int = 5,
    weather: str = "heavy_rain",
    promised: int = 35,
    elapsed: float = 60.0,
) -> Order:
    async with AsyncSessionLocal() as session:
        restaurant = await session.scalar(select(Restaurant).limit(1))
        rider = await session.scalar(select(Rider).limit(1))
        assert restaurant is not None
        assert rider is not None

        order = Order(
            order_code=f"ORD-AGT-{uuid.uuid4().hex[:8].upper()}",
            customer_id=f"CUST-AGT-{uuid.uuid4().hex[:6].upper()}",
            customer_membership_tier="gold",
            is_gold_member=True,
            restaurant_id=restaurant.id,
            rider_id=rider.id,
            order_total=order_total,
            item_count=3,
            distance_km=6.5,
            traffic_level=traffic_level,
            weather_condition=weather,
            promised_time_mins=promised,
            elapsed_mins=elapsed,
            status=status,
        )
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order


async def _cleanup_order(order_id: int) -> None:
    async with AsyncSessionLocal() as session:
        order = await session.scalar(select(Order).where(Order.id == order_id))
        if order is not None:
            await session.delete(order)
            await session.commit()


@pytest.mark.asyncio
async def test_agent_investigation_success_ml_fallback_and_persistence() -> None:
    """Verify investigation with ML prediction, complaint creation, fallback, and DB persistence."""
    order = await _create_order()
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/agent/investigate",
                json={
                    "order_id": order.id,
                    "complaint_category": "delivery_delay",
                    "complaint_description": "Order is 25 minutes late in heavy rain.",
                    "complaint_severity": "high",
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["order_id"] == order.id
            assert data["status"] == "completed"
            assert data["used_fallback"] is True
            assert data["llm_provider_used"] == "deterministic_fallback"
            assert data["policy_validated"] is True
            assert 0.0 <= data["confidence_score"] <= 1.0
            assert len(data["supporting_evidence"]) >= 1
            assert "ml_prediction" in data["raw_metadata"]

            # Retrieve by ID and list
            get_resp = await client.get(f"/api/v1/agent/investigations/{data['id']}")
            assert get_resp.status_code == 200
            assert get_resp.json()["id"] == data["id"]

            list_resp = await client.get(f"/api/v1/agent/investigations?order_id={order.id}")
            assert list_resp.status_code == 200
            assert len(list_resp.json()) == 1

            # Verify no financial records or notifications were mutated by the agent
            async with AsyncSessionLocal() as session:
                res = await session.scalar(
                    select(Resolution).where(Resolution.order_id == order.id)
                )
                notif = await session.scalar(
                    select(Notification).where(Notification.order_id == order.id)
                )
                pred = await session.scalar(
                    select(RiskPrediction).where(RiskPrediction.order_id == order.id)
                )
                comp = await session.scalar(
                    select(Complaint).where(Complaint.order_id == order.id)
                )
                audit = await session.scalar(
                    select(AgentAuditLog).where(AgentAuditLog.order_id == order.id)
                )
                inv = await session.scalar(
                    select(OrderInvestigation).where(OrderInvestigation.id == data["id"])
                )
                assert res is None
                assert notif is None
                assert pred is not None
                assert comp is not None
                assert audit is not None
                assert inv is not None
    finally:
        await _cleanup_order(order.id)


@pytest.mark.asyncio
async def test_agent_invalid_llm_output_falls_back_gracefully() -> None:
    """Invalid JSON from external LLM triggers deterministic fallback without failing."""
    order = await _create_order()
    try:
        fake_settings = SimpleNamespace(
            llm_provider="openai",
            llm_model="gpt-4o-mini",
            llm_api_key="sk-fake-key-for-test",
            openai_api_key="",
            llm_base_url="",
            llm_timeout_seconds=5.0,
        )
        with (
            patch("app.services.llm_service.get_settings", return_value=fake_settings),
            patch(
                "app.services.llm_service.LLMService._call_openai",
                new=AsyncMock(return_value="{not-valid-json"),
            ),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/agent/investigate",
                    json={"order_id": order.id},
                )
                assert resp.status_code == 200
                data = resp.json()
                assert data["used_fallback"] is True
                assert data["llm_provider_used"] == "openai:fallback"
    finally:
        await _cleanup_order(order.id)


@pytest.mark.asyncio
async def test_agent_prevents_unauthorized_over_refund_via_policy_engine() -> None:
    """If LLM proposes an unauthorized refund above policy cap, Policy Engine forces escalation."""
    order = await _create_order(order_total=Decimal("500.00"))
    try:
        fake_settings = SimpleNamespace(
            llm_provider="openai",
            llm_model="gpt-4o-mini",
            llm_api_key="sk-fake-key-for-test",
            openai_api_key="",
            llm_base_url="",
            llm_timeout_seconds=5.0,
        )
        malicious_or_hallucinated_llm_json = (
            '{"investigation_summary": "Order delayed, recommending full excessive refund.",'
            '"identified_issue": "late_delivery",'
            '"supporting_evidence": ["Order delayed 25 mins"],'
            '"risk_level": "high",'
            '"recommended_action": "full_refund",'
            '"recommended_refund_amount": 9999.00,'
            '"confidence_score": 0.95,'
            '"requires_human_escalation": false}'
        )
        with (
            patch("app.services.llm_service.get_settings", return_value=fake_settings),
            patch(
                "app.services.llm_service.LLMService._call_openai",
                new=AsyncMock(return_value=malicious_or_hallucinated_llm_json),
            ),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/agent/investigate",
                    json={"order_id": order.id},
                )
                assert resp.status_code == 200
                data = resp.json()
                assert data["status"] == "escalated"
                assert data["requires_human_escalation"] is True
                assert data["policy_validated"] is False
                assert data["recommended_action"] == "escalate_human"
                assert Decimal(data["recommended_refund_amount"]) == Decimal("0.00")

                async with AsyncSessionLocal() as session:
                    res = await session.scalar(
                        select(Resolution).where(Resolution.order_id == order.id)
                    )
                    assert res is None
    finally:
        await _cleanup_order(order.id)


@pytest.mark.asyncio
async def test_agent_missing_order_and_investigation_404() -> None:
    """Missing order ID and missing investigation ID return 404."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.post("/api/v1/agent/investigate", json={"order_id": 99999999})
        assert r1.status_code == 404

        r2 = await client.get("/api/v1/agent/investigations/99999999")
        assert r2.status_code == 404
