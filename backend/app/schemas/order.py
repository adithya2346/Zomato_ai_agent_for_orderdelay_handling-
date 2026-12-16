from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

WeatherCondition = Literal["clear", "cloudy", "rain", "heavy_rain", "storm"]
OrderStatus = Literal[
    "placed", "preparing", "picked_up", "in_transit", "delayed", "delivered", "cancelled"
]
RiskTier = Literal["low", "medium", "high", "critical"]


class OrderBase(BaseModel):
    order_code: str = Field(..., min_length=3, max_length=32)
    customer_id: str = Field(..., min_length=1, max_length=64)
    customer_membership_tier: Literal["standard", "silver", "gold"] = "standard"
    is_gold_member: bool = False
    restaurant_id: int
    rider_id: int | None = None
    order_total: Decimal = Field(..., ge=0)
    item_count: int = Field(default=1, ge=1)
    distance_km: float = Field(..., gt=0)
    traffic_level: int = Field(default=2, ge=1, le=5)
    weather_condition: WeatherCondition = "clear"
    promised_time_mins: int = Field(default=35, gt=0)
    elapsed_mins: float = Field(default=0.0, ge=0.0)
    status: OrderStatus = "placed"


class OrderCreate(OrderBase):
    pass


class OrderRead(OrderBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class RiskPredictionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    predicted_delay_mins: float
    sla_breach_prob: float
    risk_tier: RiskTier
    top_factors: dict[str, Any]
    model_version: str
    created_at: datetime
