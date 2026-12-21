from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.concurrency import run_in_inference_pool
from app.models.audit_log import AgentAuditLog
from app.models.complaint import Complaint
from app.models.investigation import OrderInvestigation
from app.models.order import Order
from app.models.prediction import RiskPrediction
from app.models.resolution import Resolution
from app.models.restaurant import Restaurant
from app.models.rider import Rider
from app.schemas.prediction import PredictionScoreRequest
from app.services.llm_service import llm_service
from app.services.prediction_service import ModelNotLoadedError, prediction_service
from app.services.resolution_service import OrderNotFoundError, evaluate_order_policy


async def run_order_investigation(
    session: AsyncSession,
    order_id: int,
    complaint_category: str | None = None,
    complaint_description: str | None = None,
    complaint_severity: str = "medium",
) -> OrderInvestigation:
    """Investigate an order using DB facts, ML risk predictions, LLM, and Policy Engine.

    Safety guarantee: this agent NEVER executes refunds, modifies financial records,
    alters policy limits, or dispatches unauthorized notifications.
    """
    order = await session.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise OrderNotFoundError(f"Order {order_id} not found.")

    restaurant = await session.scalar(select(Restaurant).where(Restaurant.id == order.restaurant_id))
    rider = (
        await session.scalar(select(Rider).where(Rider.id == order.rider_id))
        if order.rider_id is not None
        else None
    )

    # Create complaint record if complaint details were submitted
    complaint_obj: Complaint | None = None
    if complaint_category and complaint_description:
        complaint_obj = Complaint(
            order_id=order.id,
            customer_id=order.customer_id,
            category=complaint_category,
            description=complaint_description,
            severity=complaint_severity,
            status="investigating",
        )
        session.add(complaint_obj)
        await session.flush()
    else:
        complaint_obj = await session.scalar(
            select(Complaint)
            .where(Complaint.order_id == order.id)
            .order_by(Complaint.created_at.desc())
            .limit(1)
        )

    # Retrieve latest ML prediction or compute live score if model is loaded
    latest_pred = await session.scalar(
        select(RiskPrediction)
        .where(RiskPrediction.order_id == order.id)
        .order_by(RiskPrediction.created_at.desc())
        .limit(1)
    )
    ml_data: dict[str, Any] = {}
    if latest_pred is not None:
        ml_data = {
            "predicted_delay_mins": latest_pred.predicted_delay_mins,
            "sla_breach_prob": latest_pred.sla_breach_prob,
            "risk_tier": latest_pred.risk_tier,
            "model_version": latest_pred.model_version,
        }
    elif restaurant is not None:
        try:
            now = datetime.now(UTC)
            req = PredictionScoreRequest(
                avg_prep_time_mins=restaurant.avg_prep_time_mins,
                current_kitchen_load=restaurant.current_kitchen_load,
                active_orders_count=restaurant.active_orders_count,
                rider_distance_to_restaurant_km=1.5 if rider else 3.0,
                rider_avg_speed_kmh=rider.avg_speed_kmh if rider else 20.0,
                rider_active_deliveries=rider.active_deliveries if rider else 0,
                traffic_level=order.traffic_level,
                weather_condition=order.weather_condition,
                order_total=float(order.order_total),
                item_count=order.item_count,
                distance_km=order.distance_km,
                hour_of_day=now.hour,
                day_of_week=now.weekday(),
                is_peak_hour=1 if now.hour in {12, 13, 14, 19, 20, 21, 22} else 0,
                promised_time_mins=order.promised_time_mins,
            )
            scored = await run_in_inference_pool(prediction_service.score, req)
            ml_data = {
                "predicted_delay_mins": scored.predicted_delay_minutes,
                "sla_breach_prob": scored.sla_breach_probability,
                "risk_tier": scored.risk_tier,
                "model_version": scored.model_version,
            }
            session.add(
                RiskPrediction(
                    order_id=order.id,
                    predicted_delay_mins=scored.predicted_delay_minutes,
                    sla_breach_prob=scored.sla_breach_probability,
                    risk_tier=scored.risk_tier,
                    top_factors={"factors": [f.model_dump() for f in scored.top_factors]},
                    model_version=scored.model_version,
                )
            )
        except ModelNotLoadedError:
            ml_data = {"predicted_delay_mins": 0.0, "sla_breach_prob": 0.0, "risk_tier": "low"}

    # Customer history (30d refunds + total complaints)
    thirty_days_ago = datetime.now(UTC) - timedelta(days=30)
    refunds_30d = int(
        await session.scalar(
            select(func.count(Resolution.id))
            .join(Order, Resolution.order_id == Order.id)
            .where(
                Order.customer_id == order.customer_id,
                Resolution.status == "executed",
                Resolution.refund_amount > Decimal("0.00"),
                Resolution.executed_at >= thirty_days_ago,
            )
        )
        or 0
    )
    complaints_count = int(
        await session.scalar(
            select(func.count(Complaint.id)).where(Complaint.customer_id == order.customer_id)
        )
        or 0
    )

    context: dict[str, Any] = {
        "order": {
            "id": order.id,
            "order_code": order.order_code,
            "status": order.status,
            "order_total": str(order.order_total),
            "item_count": order.item_count,
            "distance_km": order.distance_km,
            "traffic_level": order.traffic_level,
            "weather_condition": order.weather_condition,
            "promised_time_mins": order.promised_time_mins,
            "elapsed_mins": order.elapsed_mins,
            "customer_membership_tier": order.customer_membership_tier,
            "is_gold_member": order.is_gold_member,
        },
        "restaurant": (
            {
                "name": restaurant.name,
                "avg_prep_time_mins": restaurant.avg_prep_time_mins,
                "current_kitchen_load": restaurant.current_kitchen_load,
                "active_orders_count": restaurant.active_orders_count,
            }
            if restaurant
            else None
        ),
        "rider": (
            {
                "name": rider.name,
                "status": rider.status,
                "avg_speed_kmh": rider.avg_speed_kmh,
                "active_deliveries": rider.active_deliveries,
            }
            if rider
            else None
        ),
        "ml_prediction": ml_data,
        "complaint": (
            {
                "category": complaint_obj.category,
                "description": complaint_obj.description,
                "severity": complaint_obj.severity,
            }
            if complaint_obj
            else None
        ),
        "customer_history": {
            "refunds_30d": refunds_30d,
            "complaints_count": complaints_count,
        },
    }

    # Generate structured recommendation (LLM or deterministic fallback)
    rec, provider_used, used_fallback = await llm_service.generate_recommendation(context)

    # Validate recommendation through Phase 3 deterministic Policy Engine (read-only!)
    actual_delay = (
        float(order.elapsed_mins - order.promised_time_mins)
        if order.elapsed_mins > order.promised_time_mins
        else None
    )
    policy_eval = await evaluate_order_policy(
        session=session,
        order_id=order.id,
        predicted_delay_mins=float(ml_data.get("predicted_delay_mins", 0.0)),
        actual_delay_mins=actual_delay,
        complaint_category=complaint_obj.category if complaint_obj else None,
        proposed_action=rec.recommended_action,
        requested_refund_amount=(
            rec.recommended_refund_amount
            if rec.recommended_refund_amount > Decimal("0.00")
            else None
        ),
    )

    requires_escalation = bool(
        rec.requires_human_escalation or policy_eval.requires_escalation or rec.confidence_score < 0.65
    )
    final_action = (
        "escalate_human"
        if requires_escalation
        else (policy_eval.approved_action if policy_eval.approved_action != "rejected" else rec.recommended_action)
    )
    final_refund = (
        Decimal("0.00")
        if requires_escalation or not policy_eval.policy_passed
        else policy_eval.permitted_refund_amount
    )
    final_credit = (
        Decimal("0.00")
        if requires_escalation or not policy_eval.policy_passed
        else policy_eval.permitted_credit_amount
    )

    investigation = OrderInvestigation(
        order_id=order.id,
        complaint_id=complaint_obj.id if complaint_obj else None,
        status="escalated" if requires_escalation else "completed",
        investigation_summary=rec.investigation_summary,
        identified_issue=rec.identified_issue,
        supporting_evidence=rec.supporting_evidence,
        risk_level=rec.risk_level,
        recommended_action=final_action,
        recommended_refund_amount=final_refund,
        recommended_credit_amount=final_credit,
        confidence_score=rec.confidence_score,
        requires_human_escalation=requires_escalation,
        policy_validated=policy_eval.policy_passed,
        policy_outcome=policy_eval.approved_action,
        policy_reason=policy_eval.reason,
        llm_provider_used=provider_used,
        used_fallback=used_fallback,
        raw_metadata={"ml_prediction": ml_data, "llm_proposed_action": rec.recommended_action},
    )
    session.add(investigation)

    session.add(
        AgentAuditLog(
            order_id=order.id,
            tool_calls=[
                {"tool": "db.fetch_order_context"},
                {"tool": "ml.risk_prediction", "result": ml_data},
                {"tool": "llm.generate_recommendation", "provider": provider_used, "fallback": used_fallback},
                {"tool": "policy_engine.evaluate", "matched_policy": policy_eval.matched_policy_name},
            ],
            llm_reasoning=rec.investigation_summary,
            policy_checks=policy_eval.checks,
            final_outcome=investigation.status,
        )
    )

    await session.commit()
    await session.refresh(investigation)
    return investigation
