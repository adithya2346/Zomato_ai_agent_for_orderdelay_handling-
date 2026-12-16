from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class InvestigateOrderRequest(BaseModel):
    """Request payload to trigger AI investigation for an order."""

    order_id: int
    complaint_category: str | None = Field(default=None, max_length=60)
    complaint_description: str | None = None
    complaint_severity: Literal["low", "medium", "high", "critical"] = "medium"


class OrderInvestigationRead(BaseModel):
    """Dashboard-ready AI investigation result with policy & escalation status."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    complaint_id: int | None
    status: Literal["completed", "escalated", "failed"]
    investigation_summary: str
    identified_issue: str
    supporting_evidence: list[str]
    risk_level: Literal["low", "medium", "high", "critical"]
    recommended_action: str
    recommended_refund_amount: Decimal
    recommended_credit_amount: Decimal
    confidence_score: float
    requires_human_escalation: bool
    policy_validated: bool
    policy_outcome: str
    policy_reason: str
    llm_provider_used: str
    used_fallback: bool
    raw_metadata: dict[str, Any]
    created_at: datetime
