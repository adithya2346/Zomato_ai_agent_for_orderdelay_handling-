from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, literal, or_, select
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

ACTIVE_STATUSES = ("placed", "preparing", "picked_up", "in_transit", "delayed")
RISK_TIERS = ("low", "medium", "high", "critical")
DELAY_BUCKETS = ("On Time", "1-10m", "10-20m", "20-35m", "35m+")


def _latest_prediction_subquery():
    """One row per order: the most recent risk prediction (Phase 9.3).

    Replaces the previous "load every prediction, keep the first per order in
    Python" pattern with a single index-backed window-function subquery that
    keeps only row_number() == 1 per order_id.
    """
    ranked = (
        select(
            RiskPrediction.order_id.label("order_id"),
            RiskPrediction.risk_tier.label("risk_tier"),
            RiskPrediction.predicted_delay_mins.label("predicted_delay_mins"),
            RiskPrediction.sla_breach_prob.label("sla_breach_prob"),
            func.row_number()
            .over(
                partition_by=RiskPrediction.order_id,
                order_by=(RiskPrediction.created_at.desc(), RiskPrediction.id.desc()),
            )
            .label("rn"),
        )
        .subquery()
    )
    return (
        select(
            ranked.c.order_id,
            ranked.c.risk_tier,
            ranked.c.predicted_delay_mins,
            ranked.c.sla_breach_prob,
        )
        .where(ranked.c.rn == 1)
        .subquery()
    )


@router.get(
    "/summary",
    summary="Get live KPIs, distributions, and analytics from PostgreSQL",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_dashboard_summary(db: DbSession) -> dict[str, Any]:
    latest_pred = _latest_prediction_subquery()

    # --- KPIs: computed in SQL as bounded aggregates (no full-table loads) ---
    kpi_row = (
        await db.execute(
            select(
                func.count().label("total_orders"),
                func.count()
                .filter(Order.status.in_(ACTIVE_STATUSES))
                .label("active_orders"),
                func.count()
                .filter(
                    or_(
                        Order.status == "delayed",
                        Order.elapsed_mins > Order.promised_time_mins,
                    )
                )
                .label("delayed_orders"),
            ).select_from(Order)
        )
    ).one()

    high_risk_orders = (
        await db.scalar(
            select(func.count())
            .select_from(Order)
            .join(latest_pred, latest_pred.c.order_id == Order.id)
            .where(latest_pred.c.risk_tier.in_(("high", "critical")))
        )
    ) or 0

    refund_row = (
        await db.execute(
            select(
                func.coalesce(func.sum(Resolution.refund_amount), 0).label("refunds"),
                func.coalesce(func.sum(Resolution.credit_amount), 0).label("credits"),
            ).where(Resolution.status == "executed")
        )
    ).one()
    total_refunds = round(float(refund_row.refunds), 2)
    total_credits = round(float(refund_row.credits), 2)

    total_investigations = (
        await db.scalar(select(func.count()).select_from(OrderInvestigation))
    ) or 0
    pending_escalations = (
        await db.scalar(
            select(func.count())
            .select_from(Escalation)
            .where(Escalation.decision == "pending")
        )
    ) or 0

    # --- Risk distribution: GROUP BY on the latest prediction tier ---
    tier_expr = func.coalesce(latest_pred.c.risk_tier, literal("low")).label("tier")
    tier_rows = (
        await db.execute(
            select(tier_expr, func.count().label("cnt"))
            .select_from(Order)
            .outerjoin(latest_pred, latest_pred.c.order_id == Order.id)
            .group_by(tier_expr)
        )
    ).all()
    tier_counts = {tier: count for tier, count in tier_rows}
    risk_distribution = [
        {"name": tier.capitalize(), "value": tier_counts.get(tier, 0)} for tier in RISK_TIERS
    ]

    # --- Delay distribution: bucket in SQL using the latest prediction (or SLA gap) ---
    delay_expr = func.coalesce(
        latest_pred.c.predicted_delay_mins,
        func.greatest(0.0, Order.elapsed_mins - Order.promised_time_mins),
    )
    bucket_expr = case(
        (delay_expr <= 1.0, "On Time"),
        (delay_expr < 10.0, "1-10m"),
        (delay_expr < 20.0, "10-20m"),
        (delay_expr < 35.0, "20-35m"),
        else_="35m+",
    ).label("bucket")
    bucket_rows = (
        await db.execute(
            select(bucket_expr, func.count().label("cnt"))
            .select_from(Order)
            .outerjoin(latest_pred, latest_pred.c.order_id == Order.id)
            .group_by(bucket_expr)
        )
    ).all()
    bucket_counts = {bucket: count for bucket, count in bucket_rows}
    delay_distribution = [
        {"bucket": bucket, "count": bucket_counts.get(bucket, 0)} for bucket in DELAY_BUCKETS
    ]

    # --- Resolution categories: GROUP BY approved_action (newest action first) ---
    category_rows = (
        await db.execute(
            select(Resolution.approved_action, func.count().label("cnt"))
            .group_by(Resolution.approved_action)
            .order_by(func.max(Resolution.created_at).desc())
        )
    ).all()
    resolution_categories = [
        {"action": action, "count": count} for action, count in category_rows
    ]

    # --- Dimension tables (small, bounded) for performance charts & name lookups ---
    restaurants = {r.id: r for r in (await db.scalars(select(Restaurant))).all()}
    riders = {r.id: r for r in (await db.scalars(select(Rider))).all()}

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

    # --- Recent orders: bounded LIMIT 8 with a LEFT JOIN to the latest prediction ---
    recent_rows = (
        await db.execute(
            select(
                Order.id,
                Order.order_code,
                Order.status,
                Order.created_at,
                Order.restaurant_id,
                latest_pred.c.predicted_delay_mins,
                latest_pred.c.sla_breach_prob,
                latest_pred.c.risk_tier,
            )
            .outerjoin(latest_pred, latest_pred.c.order_id == Order.id)
            .order_by(Order.created_at.desc())
            .limit(8)
        )
    ).all()
    recent_orders = [
        {
            "id": row.id,
            "order_code": row.order_code,
            "restaurant_name": restaurants[row.restaurant_id].name
            if row.restaurant_id in restaurants
            else "Unknown",
            "status": row.status,
            "predicted_delay_mins": round(row.predicted_delay_mins, 1)
            if row.predicted_delay_mins is not None
            else 0.0,
            "sla_breach_prob": round(row.sla_breach_prob, 3)
            if row.sla_breach_prob is not None
            else 0.0,
            "risk_tier": row.risk_tier if row.risk_tier is not None else "low",
            "created_at": row.created_at.isoformat(),
        }
        for row in recent_rows
    ]

    notifications = list(
        (await db.scalars(select(Notification).order_by(Notification.sent_at.desc()).limit(25))).all()
    )
    rider_alerts = list(
        (await db.scalars(select(RiderAlert).order_by(RiderAlert.created_at.desc()).limit(25))).all()
    )

    return {
        "kpis": {
            "total_orders": kpi_row.total_orders,
            "active_orders": kpi_row.active_orders,
            "delayed_orders": kpi_row.delayed_orders,
            "high_risk_orders": high_risk_orders,
            "total_refunds": total_refunds,
            "total_credits": total_credits,
            "total_investigations": total_investigations,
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
