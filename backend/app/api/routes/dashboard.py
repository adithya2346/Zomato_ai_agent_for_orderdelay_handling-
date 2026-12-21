from collections import Counter
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user
from app.core.database import get_db
from app.models import (
    Escalation,
    Notification,
    Order,
    OrderInvestigation,
    Resolution,
    Restaurant,
    Rider,
    RiderAlert,
    RiskPrediction,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard & Analytics"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get(
    "/summary",
    summary="Get live KPIs, distributions, and analytics from PostgreSQL",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_dashboard_summary(db: DbSession) -> dict[str, Any]:
    orders = list((await db.scalars(select(Order).order_by(Order.created_at.desc()))).all())
    restaurants = {r.id: r for r in (await db.scalars(select(Restaurant))).all()}
    riders = {r.id: r for r in (await db.scalars(select(Rider))).all()}
    predictions = list(
        (await db.scalars(select(RiskPrediction).order_by(RiskPrediction.created_at.desc()))).all()
    )
    resolutions = list((await db.scalars(select(Resolution).order_by(Resolution.created_at.desc()))).all())
    investigations = list(
        (await db.scalars(select(OrderInvestigation).order_by(OrderInvestigation.created_at.desc()))).all()
    )
    escalations = list((await db.scalars(select(Escalation))).all())
    notifications = list(
        (await db.scalars(select(Notification).order_by(Notification.sent_at.desc()).limit(25))).all()
    )
    rider_alerts = list(
        (await db.scalars(select(RiderAlert).order_by(RiderAlert.created_at.desc()).limit(25))).all()
    )

    latest_pred: dict[int, RiskPrediction] = {}
    for p in predictions:
        if p.order_id not in latest_pred:
            latest_pred[p.order_id] = p

    active_statuses = {"placed", "preparing", "picked_up", "in_transit", "delayed"}
    total_orders = len(orders)
    active_orders = sum(1 for o in orders if o.status in active_statuses)
    delayed_orders = sum(
        1 for o in orders if o.status == "delayed" or o.elapsed_mins > o.promised_time_mins
    )
    high_risk_orders = sum(
        1
        for o in orders
        if o.id in latest_pred and latest_pred[o.id].risk_tier in {"high", "critical"}
    )

    executed_resolutions = [r for r in resolutions if r.status == "executed"]
    total_refunds = round(sum(float(r.refund_amount) for r in executed_resolutions), 2)
    total_credits = round(sum(float(r.credit_amount) for r in executed_resolutions), 2)
    pending_escalations = sum(1 for e in escalations if e.decision == "pending")

    # Risk distribution
    risk_counts = Counter(
        latest_pred[o.id].risk_tier if o.id in latest_pred else "low" for o in orders
    )
    risk_distribution = [
        {"name": tier.capitalize(), "value": risk_counts.get(tier, 0)}
        for tier in ("low", "medium", "high", "critical")
    ]

    # Delay distribution buckets
    delay_buckets = {"On Time": 0, "1-10m": 0, "10-20m": 0, "20-35m": 0, "35m+": 0}
    for o in orders:
        d = (
            latest_pred[o.id].predicted_delay_mins
            if o.id in latest_pred
            else max(0.0, o.elapsed_mins - o.promised_time_mins)
        )
        if d <= 1.0:
            delay_buckets["On Time"] += 1
        elif d < 10.0:
            delay_buckets["1-10m"] += 1
        elif d < 20.0:
            delay_buckets["10-20m"] += 1
        elif d < 35.0:
            delay_buckets["20-35m"] += 1
        else:
            delay_buckets["35m+"] += 1
    delay_distribution = [{"bucket": k, "count": v} for k, v in delay_buckets.items()]

    # Resolution categories
    res_counts = Counter(r.approved_action for r in resolutions)
    resolution_categories = [
        {"action": k, "count": v} for k, v in res_counts.items()
    ]

    # Restaurant performance
    restaurant_performance = [
        {
            "name": r.name.split(" ")[0],
            "full_name": r.name,
            "avg_prep_mins": r.avg_prep_time_mins,
            "kitchen_load_pct": round(r.current_kitchen_load * 100, 1),
            "active_orders": r.active_orders_count,
        }
        for r in restaurants.values()
    ]

    # Rider performance
    rider_performance = [
        {
            "name": r.name.split(" ")[0],
            "full_name": r.name,
            "avg_speed_kmh": r.avg_speed_kmh,
            "active_deliveries": r.active_deliveries,
            "status": r.status,
        }
        for r in riders.values()
    ]

    recent_orders = [
        {
            "id": o.id,
            "order_code": o.order_code,
            "restaurant_name": restaurants[o.restaurant_id].name if o.restaurant_id in restaurants else "Unknown",
            "status": o.status,
            "predicted_delay_mins": round(latest_pred[o.id].predicted_delay_mins, 1) if o.id in latest_pred else 0.0,
            "sla_breach_prob": round(latest_pred[o.id].sla_breach_prob, 3) if o.id in latest_pred else 0.0,
            "risk_tier": latest_pred[o.id].risk_tier if o.id in latest_pred else "low",
            "created_at": o.created_at.isoformat(),
        }
        for o in orders[:8]
    ]

    return {
        "kpis": {
            "total_orders": total_orders,
            "active_orders": active_orders,
            "delayed_orders": delayed_orders,
            "high_risk_orders": high_risk_orders,
            "total_refunds": total_refunds,
            "total_credits": total_credits,
            "total_investigations": len(investigations),
            "pending_escalations": pending_escalations,
        },
        "charts": {
            "risk_distribution": risk_distribution,
            "delay_distribution": delay_distribution,
            "resolution_categories": resolution_categories,
            "restaurant_performance": restaurant_performance,
            "rider_performance": rider_performance,
        },
        "recent_orders": recent_orders,
        "recent_notifications": [
            {
                "id": n.id,
                "order_id": n.order_id,
                "channel": n.channel,
                "recipient_id": n.recipient_id,
                "message": n.message,
                "status": n.status,
                "sent_at": n.sent_at.isoformat(),
            }
            for n in notifications
        ],
        "recent_rider_alerts": [
            {
                "id": a.id,
                "rider_id": a.rider_id,
                "order_id": a.order_id,
                "alert_type": a.alert_type,
                "urgency": a.urgency,
                "reason": a.reason,
                "suggested_action": a.suggested_action,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in rider_alerts
        ],
    }
