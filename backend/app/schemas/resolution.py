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
