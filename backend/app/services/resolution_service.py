from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AgentAuditLog
from app.models.escalation import Escalation
from app.models.order import Order
from app.models.policy import PolicyRule
from app.models.resolution import Resolution
from app.services.notification_service import notification_service
from app.services.policy_engine import (
    PolicyEvaluationInput,
    PolicyEvaluationResult,
    policy_engine,
)
from app.services.refund_service import refund_service
from app.services.rider_service import rider_alert_service


class OrderNotFoundError(LookupError):
    """Raised when an order does not exist."""


async def _load_policy_context(
    session: AsyncSession,
    order_id: int,
    predicted_delay_mins: float,
    actual_delay_mins: float | None,
    complaint_category: str | None,
    proposed_action: str,
    requested_refund_amount: Decimal | None,
) -> tuple[Order, PolicyEvaluationInput]:
    order = await session.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise OrderNotFoundError(f"Order {order_id} not found.")

    existing_resolution = await session.scalar(
        select(Resolution).where(Resolution.order_id == order_id)
    )
    active_policies = list(
        (await session.scalars(select(PolicyRule).where(PolicyRule.is_active.is_(True)))).all()
    )

    thirty_days_ago = datetime.now(UTC) - timedelta(days=30)
    customer_refunds_30d = int(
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

    start_of_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_refunds_total = Decimal(
        await session.scalar(
            select(func.coalesce(func.sum(Resolution.refund_amount), Decimal("0.00"))).where(
                Resolution.status == "executed",
                Resolution.executed_at >= start_of_day,
            )
        )
        or Decimal("0.00")
    )

    return order, PolicyEvaluationInput(
        order=order,
        predicted_delay_mins=predicted_delay_mins,
        actual_delay_mins=actual_delay_mins,
        complaint_category=complaint_category,
        proposed_action=proposed_action,
        requested_refund_amount=requested_refund_amount,
        customer_refunds_30d=customer_refunds_30d,
        daily_refunds_total=daily_refunds_total,
        existing_resolution=existing_resolution,
        active_policies=active_policies,
    )


async def evaluate_order_policy(
    session: AsyncSession,
    order_id: int,
    predicted_delay_mins: float = 0.0,
    actual_delay_mins: float | None = None,
    complaint_category: str | None = None,
    proposed_action: str = "notify_only",
    requested_refund_amount: Decimal | None = None,
) -> PolicyEvaluationResult:
    """Evaluate order eligibility against deterministic business policies (read-only)."""
    _, ctx = await _load_policy_context(
        session=session,
        order_id=order_id,
        predicted_delay_mins=predicted_delay_mins,
        actual_delay_mins=actual_delay_mins,
        complaint_category=complaint_category,
        proposed_action=proposed_action,
        requested_refund_amount=requested_refund_amount,
    )
    return policy_engine.evaluate(ctx)


async def execute_order_resolution(
    session: AsyncSession,
    order_id: int,
    idempotency_key: str,
    predicted_delay_mins: float = 0.0,
    actual_delay_mins: float | None = None,
    complaint_category: str | None = None,
    proposed_action: str = "notify_only",
    requested_refund_amount: Decimal | None = None,
    notify_channel: str = "push",
    send_rider_alert: bool = False,
) -> Resolution:
    """Validate policy and execute resolution atomically within a database transaction."""
    # Idempotency check before creating or mutating any records
    existing_by_key = await session.scalar(
        select(Resolution).where(Resolution.idempotency_key == idempotency_key)
    )
    if existing_by_key is not None:
        return existing_by_key

    order, ctx = await _load_policy_context(
        session=session,
        order_id=order_id,
        predicted_delay_mins=predicted_delay_mins,
        actual_delay_mins=actual_delay_mins,
        complaint_category=complaint_category,
        proposed_action=proposed_action,
        requested_refund_amount=requested_refund_amount,
    )
    eval_result = policy_engine.evaluate(ctx)

    now = datetime.now(UTC)

    # Duplicate order resolution guard: order_id is unique, so any existing resolution
    # (executed, escalated, rejected, pending_validation) must block a second insert and
    # be returned idempotently instead of raising a unique-constraint violation.
    if ctx.existing_resolution is not None:
        session.add(
            AgentAuditLog(
                order_id=order.id,
                tool_calls=[{"tool": "policy_engine.evaluate", "idempotency_key": idempotency_key}],
                llm_reasoning="Deterministic Phase 3 policy execution",
                policy_checks=eval_result.checks,
                final_outcome="duplicate_blocked",
            )
        )
        await session.commit()
        return ctx.existing_resolution

    if eval_result.requires_escalation:
        res_status = "escalated"
        refund_amt = Decimal("0.00")
        credit_amt = Decimal("0.00")
        tx_ref = None
        executed_at = None
    elif eval_result.approved_action == "rejected":
        res_status = "rejected"
        refund_amt = Decimal("0.00")
        credit_amt = Decimal("0.00")
        tx_ref = None
        executed_at = None
    else:
        res_status = "executed"
        refund_amt = eval_result.permitted_refund_amount
        credit_amt = eval_result.permitted_credit_amount
        tx_ref = None
        executed_at = now

    resolution = Resolution(
        order_id=order.id,
        proposed_action=proposed_action,
        approved_action=eval_result.approved_action,
        refund_amount=refund_amt,
        credit_amount=credit_amt,
        idempotency_key=idempotency_key,
        transaction_ref=None,
        policy_passed=eval_result.policy_passed,
        rejection_reason=None if eval_result.policy_passed else eval_result.reason,
        status=res_status,
        executed_at=executed_at,
    )
    session.add(resolution)
    await session.flush()

    if res_status == "executed" and (refund_amt > Decimal("0.00") or credit_amt > Decimal("0.00")):
        tx_result = refund_service.process_refund(
            resolution=resolution,
            refund_amount=refund_amt,
            credit_amount=credit_amt,
        )
        tx_ref = tx_result.transaction_ref
        resolution.transaction_ref = tx_ref

    if res_status == "escalated":
        session.add(
            Escalation(
                order_id=order.id,
                resolution_id=resolution.id,
                reason=eval_result.reason,
                decision="pending",
            )
        )

    # Simulated customer notification
    if res_status == "executed":
        msg = (
            f"Order {order.order_code}: {eval_result.reason}"
            + (f" Ref: {tx_ref}" if tx_ref else "")
        )
        await notification_service.send_notification(
            session=session,
            order_id=order.id,
            recipient_id=order.customer_id,
            message=msg,
            channel=notify_channel,
        )

    # Simulated rider alert when requested or reroute approved
    if (send_rider_alert or eval_result.approved_action == "reroute_rider") and order.rider_id:
        urgency = "high" if eval_result.checks.get("delay_evaluation", {}).get("effective_delay_mins", 0) >= 20 else "medium"
        await rider_alert_service.send_alert(
            session=session,
            rider_id=order.rider_id,
            order_id=order.id,
            urgency=urgency,
            reason=eval_result.reason,
            suggested_action="Prioritize handoff and follow alternate low-congestion route.",
            alert_type="reroute",
        )

    session.add(
        AgentAuditLog(
            order_id=order.id,
            tool_calls=[
                {"tool": "policy_engine.evaluate", "matched_policy": eval_result.matched_policy_name}
            ],
            llm_reasoning="Deterministic Phase 3 policy execution",
            policy_checks=eval_result.checks,
            final_outcome=res_status,
        )
    )

    await session.commit()
    await session.refresh(resolution)
    return resolution
