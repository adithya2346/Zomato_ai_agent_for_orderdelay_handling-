from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_operations
from app.core.database import get_db
from app.models import AgentAuditLog, Escalation, Order, Resolution
from app.services.notification_service import notification_service
from app.services.refund_service import refund_service

router = APIRouter(prefix="/escalations", tags=["Escalations"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


class EscalationDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer_notes: str = Field(default="", max_length=500)
    assigned_to: str = Field(default="ops_lead", max_length=120)


@router.get(
    "",
    summary="List human-in-the-loop escalations",
    dependencies=[Depends(require_authenticated_user)],
)
async def list_escalations(
    db: DbSession,
    decision: str | None = Query(default=None),
    search: str | None = Query(default=None, description="Case-insensitive order code search"),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    """Return escalations with filtering, sorting, and pagination pushed into SQL.

    The response stays a plain array (matching the frontend contract) but is now
    bounded and index-friendly: the previous implementation materialised every
    escalation row for every request.
    """
    stmt = (
        select(
            Escalation,
            Order.order_code,
            Order.order_total,
            Resolution.proposed_action,
            Resolution.refund_amount,
        )
        .outerjoin(Order, Order.id == Escalation.order_id)
        .outerjoin(Resolution, Resolution.id == Escalation.resolution_id)
    )

    if decision:
        stmt = stmt.where(Escalation.decision == decision)
    if search:
        escaped = search.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(
            func.lower(func.coalesce(Order.order_code, "")).like(f"%{escaped}%", escape="\\")
        )

    sort_columns = {
        "created_at": Escalation.created_at,
        "order_total": Order.order_total,
        "refund_amount": Resolution.refund_amount,
        "id": Escalation.id,
    }
    sort_expr = sort_columns.get(sort_by, Escalation.created_at)
    primary = sort_expr.asc() if sort_dir.lower() == "asc" else sort_expr.desc()

    rows = (
        await db.execute(
            stmt.order_by(primary, Escalation.id.desc()).limit(limit).offset(offset)
        )
    ).all()

    return [
        {
            "id": e.id,
            "order_id": e.order_id,
            "order_code": order_code if order_code is not None else f"ORD-{e.order_id}",
            "order_total": float(order_total) if order_total is not None else 0.0,
            "resolution_id": e.resolution_id,
            "proposed_action": proposed_action,
            "refund_amount": float(refund_amount) if refund_amount is not None else 0.0,
            "reason": e.reason,
            "assigned_to": e.assigned_to,
            "decision": e.decision,
            "reviewer_notes": e.reviewer_notes,
            "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
            "created_at": e.created_at.isoformat(),
        }
        for e, order_code, order_total, proposed_action, refund_amount in rows
    ]


@router.post(
    "/{escalation_id}/decide",
    summary="Approve or reject a pending escalation",
    dependencies=[Depends(require_operations)],
)
async def decide_escalation(
    escalation_id: int,
    payload: EscalationDecisionRequest,
    db: DbSession,
) -> dict[str, Any]:
    escalation = await db.scalar(select(Escalation).where(Escalation.id == escalation_id))
    if escalation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Escalation {escalation_id} not found.",
        )
    if escalation.decision != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Escalation {escalation_id} is already '{escalation.decision}'.",
        )

    resolution = await db.scalar(select(Resolution).where(Resolution.id == escalation.resolution_id))
    order = await db.scalar(select(Order).where(Order.id == escalation.order_id))
    if resolution is None or order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked order/resolution missing.")

    now = datetime.now(UTC)
    escalation.decision = payload.decision
    escalation.reviewer_notes = payload.reviewer_notes
    escalation.assigned_to = payload.assigned_to
    escalation.resolved_at = now

    if payload.decision == "approved":
        resolution.status = "executed"
        resolution.policy_passed = True
        resolution.approved_action = resolution.proposed_action
        resolution.executed_at = now
        if resolution.refund_amount > Decimal("0.00") or resolution.credit_amount > Decimal("0.00"):
            tx = refund_service.process_refund(
                resolution=resolution,
                refund_amount=resolution.refund_amount,
                credit_amount=resolution.credit_amount,
            )
            resolution.transaction_ref = tx.transaction_ref
        await notification_service.send_notification(
            session=db,
            order_id=order.id,
            recipient_id=order.customer_id,
            message=f"Order {order.order_code}: Escalation approved. {payload.reviewer_notes}".strip(),
            channel="push",
        )
    else:
        resolution.status = "rejected"
        resolution.approved_action = "rejected"
        resolution.refund_amount = Decimal("0.00")
        resolution.credit_amount = Decimal("0.00")
        resolution.rejection_reason = payload.reviewer_notes or "Rejected by human reviewer."

    db.add(
        AgentAuditLog(
            order_id=order.id,
            tool_calls=[{"tool": "human_escalation.decide", "decision": payload.decision}],
            llm_reasoning=payload.reviewer_notes or f"Human reviewer {payload.decision} escalation.",
            policy_checks={"human_override": True, "reviewer": payload.assigned_to},
            final_outcome=f"human_{payload.decision}",
        )
    )

    await db.commit()
    return {
        "id": escalation.id,
        "decision": escalation.decision,
        "resolution_status": resolution.status,
        "transaction_ref": resolution.transaction_ref,
        "resolved_at": escalation.resolved_at.isoformat(),
    }
