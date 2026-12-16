from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ActionType = Literal[
    "notify_only",
    "reroute_rider",
    "voucher",
    "partial_refund",
    "full_refund",
    "escalate_human",
]
ApprovedActionType = Literal[
    "notify_only",
    "reroute_rider",
    "voucher",
    "partial_refund",
    "full_refund",
    "escalate_human",
    "rejected",
]
ResolutionStatus = Literal["pending_validation", "executed", "escalated", "rejected"]
EscalationDecision = Literal["pending", "approved", "modified", "rejected"]


class ComplaintCreate(BaseModel):
    order_id: int
    customer_id: str = Field(..., min_length=1, max_length=64)
    category: str = Field(..., min_length=1, max_length=60)
    description: str = Field(..., min_length=1)
    severity: Literal["low", "medium", "high", "critical"] = "medium"


class ComplaintRead(ComplaintCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    created_at: datetime


class ResolutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    proposed_action: ActionType
    approved_action: ApprovedActionType
    refund_amount: Decimal
    credit_amount: Decimal
    idempotency_key: str | None
    transaction_ref: str | None
    policy_passed: bool
    rejection_reason: str | None
    status: ResolutionStatus
    executed_at: datetime | None
    created_at: datetime


class EscalationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    resolution_id: int
    reason: str
    assigned_to: str | None
    decision: EscalationDecision
    reviewer_notes: str | None
    resolved_at: datetime | None
    created_at: datetime


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    channel: str
    recipient_id: str
    message: str
    status: str
    sent_at: datetime


class RiderAlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rider_id: int
    order_id: int
    alert_type: str
    urgency: str
    reason: str
    suggested_action: str
    status: str
    created_at: datetime


class AgentAuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    tool_calls: list[dict[str, Any]]
    llm_reasoning: str
    policy_checks: dict[str, Any]
    final_outcome: str
    created_at: datetime


class PolicyEvaluateRequest(BaseModel):
    order_id: int
    predicted_delay_mins: float = Field(default=0.0, ge=0.0)
    actual_delay_mins: float | None = Field(default=None, ge=0.0)
    complaint_category: str | None = None
    proposed_action: ActionType = "notify_only"
    requested_refund_amount: Decimal | None = Field(default=None, ge=0)


class PolicyEvaluateResponse(BaseModel):
    eligible: bool
    policy_passed: bool
    approved_action: ApprovedActionType
    permitted_refund_amount: Decimal
    permitted_credit_amount: Decimal
    matched_policy_name: str | None
    requires_escalation: bool
    reason: str
    checks: dict[str, Any]


class ResolutionExecuteRequest(PolicyEvaluateRequest):
    idempotency_key: str = Field(..., min_length=4, max_length=64)
    notify_channel: Literal["push", "sms", "email", "in_app"] = "push"
    send_rider_alert: bool = False


class OrderRefundSummaryResponse(BaseModel):
    order_id: int
    resolution: ResolutionRead | None
    notifications: list[NotificationRead]
    rider_alerts: list[RiderAlertRead]
    audit_logs: list[AgentAuditLogRead]
