from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_operations
from app.core.database import get_db
from app.models.audit_log import AgentAuditLog
from app.models.notification import Notification
from app.models.order import Order
from app.models.resolution import Resolution
from app.models.rider_alert import RiderAlert
from app.schemas.resolution import (
    OrderRefundSummaryResponse,
    PolicyEvaluateRequest,
    PolicyEvaluateResponse,
    ResolutionExecuteRequest,
    ResolutionRead,
)
from app.services.resolution_service import (
    OrderNotFoundError,
    evaluate_order_policy,
    execute_order_resolution,
)

router = APIRouter(prefix="/resolutions", tags=["Resolutions"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post(
    "/evaluate",
    response_model=PolicyEvaluateResponse,
    summary="Evaluate order eligibility against deterministic business policies",
    dependencies=[Depends(require_authenticated_user)],
)
async def evaluate_policy(
    payload: PolicyEvaluateRequest,
    db: DbSession,
) -> PolicyEvaluateResponse:
    try:
        result = await evaluate_order_policy(
            session=db,
            order_id=payload.order_id,
            predicted_delay_mins=payload.predicted_delay_mins,
            actual_delay_mins=payload.actual_delay_mins,
            complaint_category=payload.complaint_category,
            proposed_action=payload.proposed_action,
            requested_refund_amount=payload.requested_refund_amount,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return PolicyEvaluateResponse(
        eligible=result.eligible,
        policy_passed=result.policy_passed,
        approved_action=result.approved_action,
        permitted_refund_amount=result.permitted_refund_amount,
        permitted_credit_amount=result.permitted_credit_amount,
        matched_policy_name=result.matched_policy_name,
        requires_escalation=result.requires_escalation,
        reason=result.reason,
        checks=result.checks,
    )


@router.post(
    "/execute",
    response_model=ResolutionRead,
    summary="Execute policy-validated order resolution atomically",
    dependencies=[Depends(require_operations)],
)
async def execute_resolution(
    payload: ResolutionExecuteRequest,
    db: DbSession,
) -> Resolution:
    try:
        return await execute_order_resolution(
            session=db,
            order_id=payload.order_id,
            idempotency_key=payload.idempotency_key,
            predicted_delay_mins=payload.predicted_delay_mins,
            actual_delay_mins=payload.actual_delay_mins,
            complaint_category=payload.complaint_category,
            proposed_action=payload.proposed_action,
            requested_refund_amount=payload.requested_refund_amount,
            notify_channel=payload.notify_channel,
            send_rider_alert=payload.send_rider_alert,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/history",
    response_model=list[ResolutionRead],
    summary="Retrieve order resolution history",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_resolution_history(
    db: DbSession,
    order_id: int | None = Query(default=None),
    resolution_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[Resolution]:
    stmt = select(Resolution).order_by(Resolution.created_at.desc()).limit(limit)
    if order_id is not None:
        stmt = stmt.where(Resolution.order_id == order_id)
    if resolution_status is not None:
        stmt = stmt.where(Resolution.status == resolution_status)
    return list((await db.scalars(stmt)).all())


@router.get(
    "/refunds/{order_id}",
    response_model=OrderRefundSummaryResponse,
    summary="Retrieve refund, notification, rider alert, and audit details for an order",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_order_refund_summary(
    order_id: int,
    db: DbSession,
) -> OrderRefundSummaryResponse:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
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
    audit_logs = list(
        (
            await db.scalars(
                select(AgentAuditLog)
                .where(AgentAuditLog.order_id == order_id)
                .order_by(AgentAuditLog.created_at.desc())
            )
        ).all()
    )

    return OrderRefundSummaryResponse(
        order_id=order_id,
        resolution=resolution,
        notifications=notifications,
        rider_alerts=rider_alerts,
        audit_logs=audit_logs,
    )
