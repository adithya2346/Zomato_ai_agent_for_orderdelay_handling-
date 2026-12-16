from typing import Any, Literal

from pydantic import BaseModel, Field

WeatherCondition = Literal["clear", "cloudy", "rain", "heavy_rain", "storm"]
RiskTier = Literal["low", "medium", "high", "critical"]


class PredictionScoreRequest(BaseModel):
    """Pre-delivery order telemetry payload for ML delay & SLA breach scoring."""

    avg_prep_time_mins: float = Field(..., gt=0, le=120)
    current_kitchen_load: float = Field(..., ge=0.0, le=1.0)
    active_orders_count: int = Field(..., ge=0, le=200)
    rider_distance_to_restaurant_km: float = Field(..., ge=0.0, le=30.0)
    rider_avg_speed_kmh: float = Field(..., gt=0.0, le=80.0)
    rider_active_deliveries: int = Field(default=0, ge=0, le=10)
    traffic_level: int = Field(..., ge=1, le=5)
    weather_condition: WeatherCondition = "clear"
    order_total: float = Field(..., ge=0.0)
    item_count: int = Field(..., ge=1, le=100)
    distance_km: float = Field(..., gt=0.0, le=50.0)
    hour_of_day: int = Field(..., ge=0, le=23)
    day_of_week: int = Field(..., ge=0, le=6)
    is_peak_hour: int = Field(..., ge=0, le=1)
    promised_time_mins: int = Field(..., gt=0, le=180)


class RiskFactor(BaseModel):
    factor: str
    impact: Literal["low", "moderate", "high"]
    detail: str


class PredictionScoreResponse(BaseModel):
    """Predicted delivery delay and SLA breach probability."""

    predicted_delay_minutes: float = Field(..., ge=0.0)
    sla_breach_probability: float = Field(..., ge=0.0, le=1.0)
    risk_tier: RiskTier
    top_factors: list[RiskFactor]
    model_version: str


class PredictionMetricsResponse(BaseModel):
    """Model evaluation metrics and baseline comparison report."""

    model_version: str
    prototype_disclaimer: str
    dataset: dict[str, Any]
    training: dict[str, Any]
    pytorch_model: dict[str, Any]
    baselines: dict[str, Any]
