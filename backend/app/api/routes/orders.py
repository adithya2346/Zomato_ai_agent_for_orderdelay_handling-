import random
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_operations
from app.core.database import get_db
from app.models import (
    AgentAuditLog,
    Complaint,
    Notification,
    Order,
    OrderInvestigation,
    Resolution,
    Restaurant,
    Rider,
    RiderAlert,
    RiskPrediction,
)
from app.schemas.prediction import PredictionScoreRequest
from app.services.prediction_service import ModelNotLoadedError, prediction_service

router = APIRouter(prefix="/orders", tags=["Orders"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


class SimulateOrdersRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=25)
    high_risk_bias: bool = False


@router.get(
    "",
    summary="List orders with pagination, search, filters, and latest ML risk",
    dependencies=[Depends(require_authenticated_user)],
)
async def list_orders(
    db: DbSession,
    search: str | None = Query(default=None),
    order_status: str | None = Query(default=None, alias="status"),
    risk_tier: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
) -> dict[str, Any]:
    orders = list((await db.scalars(select(Order).order_by(Order.created_at.desc()))).all())
    restaurants = {r.id: r for r in (await db.scalars(select(Restaurant))).all()}
    riders = {r.id: r for r in (await db.scalars(select(Rider))).all()}

    preds_all = list(
        (await db.scalars(select(RiskPrediction).order_by(RiskPrediction.created_at.desc()))).all()
    )
    latest_pred_by_order: dict[int, RiskPrediction] = {}
    for p in preds_all:
        if p.order_id not in latest_pred_by_order:
            latest_pred_by_order[p.order_id] = p

    res_by_order = {
        r.order_id: r for r in (await db.scalars(select(Resolution))).all()
    }

    items: list[dict[str, Any]] = []
    for o in orders:
        rest = restaurants.get(o.restaurant_id)
        rider = riders.get(o.rider_id) if o.rider_id else None
        pred = latest_pred_by_order.get(o.id)
        res = res_by_order.get(o.id)

        tier = pred.risk_tier if pred else "low"
        pred_delay = pred.predicted_delay_mins if pred else 0.0
        breach_prob = pred.sla_breach_prob if pred else 0.0

        if order_status and o.status != order_status:
            continue
        if risk_tier and tier != risk_tier:
            continue
        if search:
            q = search.lower()
            haystack = " ".join(
                [
                    o.order_code,
                    o.customer_id,
                    rest.name if rest else "",
                    rider.name if rider else "",
                ]
            ).lower()
            if q not in haystack:
                continue

        items.append(
            {
                "id": o.id,
                "order_code": o.order_code,
                "customer_id": o.customer_id,
                "customer_membership_tier": o.customer_membership_tier,
                "is_gold_member": o.is_gold_member,
                "restaurant_id": o.restaurant_id,
                "restaurant_name": rest.name if rest else "Unknown",
                "rider_id": o.rider_id,
                "rider_name": rider.name if rider else "Unassigned",
                "order_total": float(o.order_total),
                "item_count": o.item_count,
                "distance_km": o.distance_km,
                "traffic_level": o.traffic_level,
                "weather_condition": o.weather_condition,
                "promised_time_mins": o.promised_time_mins,
                "elapsed_mins": o.elapsed_mins,
                "status": o.status,
                "predicted_delay_mins": round(pred_delay, 2),
                "sla_breach_prob": round(breach_prob, 4),
                "risk_tier": tier,
                "resolution_status": res.status if res else None,
                "created_at": o.created_at.isoformat(),
            }
        )

    reverse = sort_dir.lower() != "asc"
    if sort_by in {"predicted_delay_mins", "sla_breach_prob", "order_total", "elapsed_mins", "id"}:
        items.sort(key=lambda x: x[sort_by], reverse=reverse)
    else:
        items.sort(key=lambda x: x["created_at"], reverse=reverse)

    total = len(items)
    start = (page - 1) * page_size
    paged = items[start : start + page_size]

    return {
        "items": paged,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get(
    "/{order_id}",
    summary="Get detailed order telemetry, ML risk, and resolution state",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_order_detail(order_id: int, db: DbSession) -> dict[str, Any]:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found."
        )

    restaurant = await db.scalar(select(Restaurant).where(Restaurant.id == order.restaurant_id))
    rider = (
        await db.scalar(select(Rider).where(Rider.id == order.rider_id))
        if order.rider_id
        else None
    )
    latest_pred = await db.scalar(
        select(RiskPrediction)
        .where(RiskPrediction.order_id == order_id)
        .order_by(RiskPrediction.created_at.desc())
        .limit(1)
    )
    complaints = list(
        (
            await db.scalars(
                select(Complaint)
                .where(Complaint.order_id == order_id)
                .order_by(Complaint.created_at.desc())
            )
        ).all()
    )
    resolution = await db.scalar(select(Resolution).where(Resolution.order_id == order_id))
    notifications = list(
        (
            await db.scalars(
                select(Notification)
                .where(Notification.order_id == order_id)
                .order_by(Notification.sent_at.desc())
            )
        ).all()
    )
    rider_alerts = list(
        (
            await db.scalars(
                select(RiderAlert)
                .where(RiderAlert.order_id == order_id)
                .order_by(RiderAlert.created_at.desc())
            )
        ).all()
    )
    investigations = list(
        (
            await db.scalars(
                select(OrderInvestigation)
                .where(OrderInvestigation.order_id == order_id)
                .order_by(OrderInvestigation.created_at.desc())
            )
        ).all()
    )
    audit_logs = list(
        (
            await db.scalars(
                select(AgentAuditLog)
                .where(AgentAuditLog.order_id == order_id)
                .order_by(AgentAuditLog.created_at.desc())
            )
        ).all()
    )

    return {
        "order": {
            "id": order.id,
            "order_code": order.order_code,
            "customer_id": order.customer_id,
            "customer_membership_tier": order.customer_membership_tier,
            "is_gold_member": order.is_gold_member,
            "order_total": float(order.order_total),
            "item_count": order.item_count,
            "distance_km": order.distance_km,
            "traffic_level": order.traffic_level,
            "weather_condition": order.weather_condition,
            "promised_time_mins": order.promised_time_mins,
            "elapsed_mins": order.elapsed_mins,
            "status": order.status,
            "created_at": order.created_at.isoformat(),
        },
        "restaurant": (
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "cuisine_type": restaurant.cuisine_type,
                "city_zone": restaurant.city_zone,
                "avg_prep_time_mins": restaurant.avg_prep_time_mins,
                "current_kitchen_load": restaurant.current_kitchen_load,
                "active_orders_count": restaurant.active_orders_count,
                "rating": restaurant.rating,
            }
            if restaurant
            else None
        ),
        "rider": (
            {
                "id": rider.id,
                "name": rider.name,
                "vehicle_type": rider.vehicle_type,
                "status": rider.status,
                "avg_speed_kmh": rider.avg_speed_kmh,
                "active_deliveries": rider.active_deliveries,
            }
            if rider
            else None
        ),
        "prediction": (
            {
                "predicted_delay_mins": latest_pred.predicted_delay_mins,
                "sla_breach_prob": latest_pred.sla_breach_prob,
                "risk_tier": latest_pred.risk_tier,
                "top_factors": latest_pred.top_factors,
                "model_version": latest_pred.model_version,
            }
            if latest_pred
            else None
        ),
        "complaints": [
            {
                "id": c.id,
                "category": c.category,
                "description": c.description,
                "severity": c.severity,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in complaints
        ],
        "resolution": (
            {
                "id": resolution.id,
                "proposed_action": resolution.proposed_action,
                "approved_action": resolution.approved_action,
                "refund_amount": float(resolution.refund_amount),
                "credit_amount": float(resolution.credit_amount),
                "transaction_ref": resolution.transaction_ref,
                "policy_passed": resolution.policy_passed,
                "rejection_reason": resolution.rejection_reason,
                "status": resolution.status,
                "executed_at": resolution.executed_at.isoformat() if resolution.executed_at else None,
            }
            if resolution
            else None
        ),
        "notifications": [
            {
                "id": n.id,
                "channel": n.channel,
                "recipient_id": n.recipient_id,
                "message": n.message,
                "status": n.status,
                "sent_at": n.sent_at.isoformat(),
            }
            for n in notifications
        ],
        "rider_alerts": [
            {
                "id": a.id,
                "alert_type": a.alert_type,
                "urgency": a.urgency,
                "reason": a.reason,
                "suggested_action": a.suggested_action,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in rider_alerts
        ],
        "investigations": [
            {
                "id": inv.id,
                "status": inv.status,
                "identified_issue": inv.identified_issue,
                "investigation_summary": inv.investigation_summary,
                "supporting_evidence": inv.supporting_evidence,
                "risk_level": inv.risk_level,
                "recommended_action": inv.recommended_action,
                "recommended_refund_amount": float(inv.recommended_refund_amount),
                "recommended_credit_amount": float(inv.recommended_credit_amount),
                "confidence_score": inv.confidence_score,
                "requires_human_escalation": inv.requires_human_escalation,
                "policy_validated": inv.policy_validated,
                "policy_reason": inv.policy_reason,
                "created_at": inv.created_at.isoformat(),
            }
            for inv in investigations
        ],
        "audit_logs": [
            {
                "id": al.id,
                "tool_calls": al.tool_calls,
                "llm_reasoning": al.llm_reasoning,
                "policy_checks": al.policy_checks,
                "final_outcome": al.final_outcome,
                "created_at": al.created_at.isoformat(),
            }
            for al in audit_logs
        ],
    }


@router.post(
    "/simulate",
    summary="Simulate realistic delivery orders and score them with PyTorch",
    dependencies=[Depends(require_operations)],
)
async def simulate_orders(
    payload: SimulateOrdersRequest,
    db: DbSession,
) -> list[dict[str, Any]]:
    restaurants = list((await db.scalars(select(Restaurant))).all())
    riders = list((await db.scalars(select(Rider))).all())
    if not restaurants or not riders:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Seed restaurants and riders before simulating orders.",
        )

    now = datetime.now(UTC)
    created: list[dict[str, Any]] = []
    for _ in range(payload.count):
        rest = random.choice(restaurants)
        rider = random.choice(riders)
        is_high = payload.high_risk_bias or random.random() < 0.45

        traffic = random.randint(4, 5) if is_high else random.randint(1, 3)
        weather = (
            random.choice(["rain", "heavy_rain", "storm"])
            if is_high
            else random.choice(["clear", "cloudy"])
        )
        distance = round(random.uniform(5.5, 11.5) if is_high else random.uniform(1.2, 5.0), 2)
        promised = random.choice([30, 35, 40])
        elapsed = round(
            random.uniform(promised + 12.0, promised + 38.0)
            if is_high
            else random.uniform(8.0, promised - 5.0),
            1,
        )
        order_status = "delayed" if elapsed > promised else random.choice(["preparing", "in_transit", "delivered"])
        is_gold = random.random() < 0.35
        tier = "gold" if is_gold else random.choice(["standard", "silver"])

        order = Order(
            order_code=f"ZOM-{uuid.uuid4().hex[:8].upper()}",
            customer_id=f"CUST-{random.randint(1001, 9999)}",
            customer_membership_tier=tier,
            is_gold_member=is_gold,
            restaurant_id=rest.id,
            rider_id=rider.id,
            order_total=Decimal(str(round(random.uniform(220.0, 950.0), 2))),
            item_count=random.randint(1, 6),
            distance_km=distance,
            traffic_level=traffic,
            weather_condition=weather,
            promised_time_mins=promised,
            elapsed_mins=elapsed,
            status=order_status,
        )
        db.add(order)
        await db.flush()

        pred_delay = 0.0
        breach_prob = 0.0
        risk_tier = "low"
        try:
            score_req = PredictionScoreRequest(
                avg_prep_time_mins=rest.avg_prep_time_mins,
                current_kitchen_load=rest.current_kitchen_load,
                active_orders_count=rest.active_orders_count,
                rider_distance_to_restaurant_km=round(random.uniform(0.4, 3.8), 2),
                rider_avg_speed_kmh=rider.avg_speed_kmh,
                rider_active_deliveries=rider.active_deliveries,
                traffic_level=traffic,
                weather_condition=weather,
                order_total=float(order.order_total),
                item_count=order.item_count,
                distance_km=distance,
                hour_of_day=now.hour,
                day_of_week=now.weekday(),
                is_peak_hour=1 if now.hour in {12, 13, 14, 19, 20, 21, 22} else 0,
                promised_time_mins=promised,
            )
            scored = prediction_service.score(score_req)
            pred_delay = scored.predicted_delay_minutes
            breach_prob = scored.sla_breach_probability
            risk_tier = scored.risk_tier
            db.add(
                RiskPrediction(
                    order_id=order.id,
                    predicted_delay_mins=pred_delay,
                    sla_breach_prob=breach_prob,
                    risk_tier=risk_tier,
                    top_factors={"factors": [f.model_dump() for f in scored.top_factors]},
                    model_version=scored.model_version,
                )
            )
        except ModelNotLoadedError:
            pass

        created.append(
            {
                "id": order.id,
                "order_code": order.order_code,
                "status": order.status,
                "predicted_delay_mins": pred_delay,
                "sla_breach_prob": breach_prob,
                "risk_tier": risk_tier,
            }
        )

    await db.commit()
    return created
