from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PolicyRuleBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    complaint_category: str = Field(default="delivery_delay", max_length=60)
    min_delay_mins: int = Field(..., ge=0)
    refund_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    gold_bonus_percent: float = Field(default=0.0, ge=0.0, le=50.0)
    max_refund_amount: Decimal = Field(..., ge=0)
    auto_approve_limit: Decimal = Field(..., ge=0)
    require_escalation_above: Decimal = Field(..., ge=0)
    max_customer_refunds_30d: int = Field(default=3, ge=1)
    is_active: bool = True


class PolicyRuleCreate(PolicyRuleBase):
    pass


class PolicyRuleUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=500)
    complaint_category: str | None = Field(default=None, max_length=60)
    min_delay_mins: int | None = Field(default=None, ge=0)
    refund_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    gold_bonus_percent: float | None = Field(default=None, ge=0.0, le=50.0)
    max_refund_amount: Decimal | None = Field(default=None, ge=0)
    auto_approve_limit: Decimal | None = Field(default=None, ge=0)
    require_escalation_above: Decimal | None = Field(default=None, ge=0)
    max_customer_refunds_30d: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class PolicyRuleRead(PolicyRuleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
