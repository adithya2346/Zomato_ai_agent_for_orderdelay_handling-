from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.config import get_settings
from app.models.order import Order
from app.models.policy import PolicyRule
from app.models.resolution import Resolution


def _round_currency(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class PolicyEvaluationInput:
    """Inputs required for deterministic policy & safety evaluation."""

    order: Order
    predicted_delay_mins: float = 0.0
    actual_delay_mins: float | None = None
    complaint_category: str | None = None
    proposed_action: str = "notify_only"
    requested_refund_amount: Decimal | None = None
    customer_refunds_30d: int = 0
    daily_refunds_total: Decimal = Decimal("0.00")
    existing_resolution: Resolution | None = None
    active_policies: list[PolicyRule] = field(default_factory=list)


@dataclass
class PolicyEvaluationResult:
    """Deterministic policy & safety evaluation outcome."""

    eligible: bool
    policy_passed: bool
    approved_action: str
    permitted_refund_amount: Decimal
    permitted_credit_amount: Decimal
    matched_policy_name: str | None
    requires_escalation: bool
    reason: str
    checks: dict[str, Any]


class PolicyEngine:
    """Deterministic business policy and financial safety guardrail engine."""

    def evaluate(self, ctx: PolicyEvaluationInput) -> PolicyEvaluationResult:
        settings = get_settings()
        order = ctx.order
        checks: dict[str, Any] = {}

        # 1. Duplicate resolution / refund prevention
        if ctx.existing_resolution is not None and ctx.existing_resolution.status in {
            "executed",
            "escalated",
        }:
            checks["duplicate_check"] = {
                "passed": False,
                "existing_status": ctx.existing_resolution.status,
                "existing_transaction_ref": ctx.existing_resolution.transaction_ref,
            }
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=False,
                approved_action="rejected",
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=None,
                requires_escalation=False,
                reason="Duplicate resolution blocked: order already has an executed or escalated resolution.",
                checks=checks,
            )
        checks["duplicate_check"] = {"passed": True}

        # 2. Effective delay (prefer actual delay when available)
        if ctx.actual_delay_mins is not None:
            effective_delay = max(0.0, float(ctx.actual_delay_mins))
            delay_source = "actual"
        elif order.elapsed_mins > order.promised_time_mins:
            effective_delay = float(order.elapsed_mins - order.promised_time_mins)
            delay_source = "elapsed_over_promised"
        else:
            effective_delay = max(0.0, float(ctx.predicted_delay_mins))
            delay_source = "predicted"

        checks["delay_evaluation"] = {
            "effective_delay_mins": round(effective_delay, 2),
            "source": delay_source,
        }

        # 3. Validate order state for refund eligibility
        is_cancelled = order.status == "cancelled" or ctx.complaint_category == "cancelled_order"
        is_item_issue = ctx.complaint_category in {"missing_items", "incorrect_items"}
        is_gold = bool(order.is_gold_member or order.customer_membership_tier == "gold")
        checks["membership"] = {
            "tier": order.customer_membership_tier,
            "is_gold_member": is_gold,
        }

        if order.status == "delivered" and effective_delay < 10.0 and not is_item_issue:
            checks["order_state_check"] = {"passed": False, "status": order.status}
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=False,
                approved_action="notify_only" if ctx.proposed_action == "notify_only" else "rejected",
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=None,
                requires_escalation=False,
                reason="Order delivered within SLA tolerance without item complaint; refund not eligible.",
                checks=checks,
            )
        checks["order_state_check"] = {"passed": True, "status": order.status}

        # 4. Select matching active policy deterministically
        active = [p for p in ctx.active_policies if p.is_active]
        matched_rule = self._select_rule(
            active=active,
            effective_delay=effective_delay,
            is_cancelled=is_cancelled,
            is_item_issue=is_item_issue,
            is_gold=is_gold,
        )

        if matched_rule is None:
            checks["policy_match"] = {"matched": False}
            action = "notify_only" if effective_delay >= 5.0 else "rejected"
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=action == "notify_only" and ctx.proposed_action == "notify_only",
                approved_action=action,
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=None,
                requires_escalation=False,
                reason="No active refund/credit policy threshold met for current order telemetry.",
                checks=checks,
            )

        checks["policy_match"] = {
            "matched": True,
            "rule_name": matched_rule.name,
            "complaint_category": matched_rule.complaint_category,
            "min_delay_mins": matched_rule.min_delay_mins,
        }

        # 5. Compute permitted refund and Gold credit capped strictly by policy & system limits
        raw_refund = (order.order_total * Decimal(str(matched_rule.refund_percent))) / Decimal(100)
        per_order_cap = Decimal(str(settings.max_per_order_refund_inr))
        permitted_refund = _round_currency(
            min(raw_refund, matched_rule.max_refund_amount, order.order_total, per_order_cap)
        )

        permitted_credit = Decimal("0.00")
        if is_gold and matched_rule.gold_bonus_percent > 0:
            raw_credit = (
                order.order_total * Decimal(str(matched_rule.gold_bonus_percent))
            ) / Decimal(100)
            permitted_credit = _round_currency(min(raw_credit, Decimal("100.00")))

        # Check explicit requested refund against policy limit
        if (
            ctx.requested_refund_amount is not None
            and ctx.requested_refund_amount > permitted_refund
        ):
            checks["requested_amount_check"] = {
                "passed": False,
                "requested": str(ctx.requested_refund_amount),
                "permitted_max": str(permitted_refund),
            }
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=False,
                approved_action="escalate_human",
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=matched_rule.name,
                requires_escalation=True,
                reason=(
                    f"Requested refund INR {ctx.requested_refund_amount} exceeds "
                    f"policy cap INR {permitted_refund}; escalated for human review."
                ),
                checks=checks,
            )
        checks["requested_amount_check"] = {"passed": True}

        # 6. Safety Guardrails: 30-day refund velocity & daily refund budget
        if permitted_refund > Decimal("0.00") and (
            ctx.customer_refunds_30d >= matched_rule.max_customer_refunds_30d
        ):
            checks["velocity_check"] = {
                "passed": False,
                "customer_refunds_30d": ctx.customer_refunds_30d,
                "limit": matched_rule.max_customer_refunds_30d,
            }
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=False,
                approved_action="escalate_human",
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=matched_rule.name,
                requires_escalation=True,
                reason="Customer 30-day refund frequency limit reached; escalated for human review.",
                checks=checks,
            )
        checks["velocity_check"] = {
            "passed": True,
            "customer_refunds_30d": ctx.customer_refunds_30d,
            "limit": matched_rule.max_customer_refunds_30d,
        }

        daily_limit = Decimal(str(settings.daily_refund_limit_inr))
        if (
            permitted_refund > Decimal("0.00")
            and ctx.daily_refunds_total + permitted_refund > daily_limit
        ):
            checks["daily_limit_check"] = {
                "passed": False,
                "daily_total": str(ctx.daily_refunds_total),
                "daily_limit": str(daily_limit),
            }
            return PolicyEvaluationResult(
                eligible=False,
                policy_passed=False,
                approved_action="escalate_human",
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=Decimal("0.00"),
                matched_policy_name=matched_rule.name,
                requires_escalation=True,
                reason="Daily platform refund safety limit reached; escalated for human review.",
                checks=checks,
            )
        checks["daily_limit_check"] = {
            "passed": True,
            "daily_total": str(ctx.daily_refunds_total),
            "daily_limit": str(daily_limit),
        }

        # 7. Auto-approval threshold check
        if (
            permitted_refund > matched_rule.auto_approve_limit
            or (
                matched_rule.require_escalation_above > Decimal("0.00")
                and permitted_refund > matched_rule.require_escalation_above
            )
        ):
            checks["auto_approve_check"] = {
                "passed": False,
                "permitted_refund": str(permitted_refund),
                "auto_approve_limit": str(matched_rule.auto_approve_limit),
            }
            return PolicyEvaluationResult(
                eligible=True,
                policy_passed=False,
                approved_action="escalate_human",
                permitted_refund_amount=permitted_refund,
                permitted_credit_amount=permitted_credit,
                matched_policy_name=matched_rule.name,
                requires_escalation=True,
                reason=(
                    f"Refund INR {permitted_refund} exceeds auto-approve limit "
                    f"INR {matched_rule.auto_approve_limit}; human approval required."
                ),
                checks=checks,
            )
        checks["auto_approve_check"] = {"passed": True}

        # 8. Determine final approved action
        if ctx.proposed_action == "escalate_human":
            return PolicyEvaluationResult(
                eligible=True,
                policy_passed=True,
                approved_action="escalate_human",
                permitted_refund_amount=permitted_refund,
                permitted_credit_amount=permitted_credit,
                matched_policy_name=matched_rule.name,
                requires_escalation=True,
                reason="Escalation requested; policy limits verified.",
                checks=checks,
            )

        if permitted_refund == Decimal("0.00"):
            if ctx.proposed_action in {"partial_refund", "full_refund"}:
                return PolicyEvaluationResult(
                    eligible=False,
                    policy_passed=False,
                    approved_action="notify_only",
                    permitted_refund_amount=Decimal("0.00"),
                    permitted_credit_amount=permitted_credit,
                    matched_policy_name=matched_rule.name,
                    requires_escalation=False,
                    reason=(
                        f"Matched policy '{matched_rule.name}' does not permit monetary refund; "
                        "downgraded to proactive notification."
                    ),
                    checks=checks,
                )
            approved_action = (
                "reroute_rider"
                if ctx.proposed_action == "reroute_rider"
                else ("voucher" if permitted_credit > Decimal("0.00") else "notify_only")
            )
            return PolicyEvaluationResult(
                eligible=True,
                policy_passed=True,
                approved_action=approved_action,
                permitted_refund_amount=Decimal("0.00"),
                permitted_credit_amount=permitted_credit,
                matched_policy_name=matched_rule.name,
                requires_escalation=False,
                reason=f"Approved '{approved_action}' under policy '{matched_rule.name}'.",
                checks=checks,
            )

        approved_action = (
            "full_refund" if permitted_refund >= order.order_total else "partial_refund"
        )
        return PolicyEvaluationResult(
            eligible=True,
            policy_passed=True,
            approved_action=approved_action,
            permitted_refund_amount=permitted_refund,
            permitted_credit_amount=permitted_credit,
            matched_policy_name=matched_rule.name,
            requires_escalation=False,
            reason=f"Approved {approved_action} of INR {permitted_refund} under '{matched_rule.name}'.",
            checks=checks,
        )

    def _select_rule(
        self,
        active: list[PolicyRule],
        effective_delay: float,
        is_cancelled: bool,
        is_item_issue: bool,
        is_gold: bool,
    ) -> PolicyRule | None:
        if is_cancelled:
            cancelled_rules = [p for p in active if p.complaint_category == "cancelled_order"]
            if cancelled_rules:
                return cancelled_rules[0]

        if is_item_issue:
            item_rules = [p for p in active if p.complaint_category == "missing_items"]
            if item_rules:
                return item_rules[0]

        candidates = [
            p
            for p in active
            if p.complaint_category == "delivery_delay" and effective_delay >= p.min_delay_mins
        ]
        if is_gold:
            candidates.extend(
                p
                for p in active
                if p.complaint_category == "gold_delay" and effective_delay >= p.min_delay_mins
            )

        if not candidates:
            return None

        # Pick the rule offering the highest refund_percent (tie-break by min_delay_mins desc)
        return max(candidates, key=lambda p: (p.refund_percent, p.gold_bonus_percent, p.min_delay_mins))


policy_engine = PolicyEngine()
