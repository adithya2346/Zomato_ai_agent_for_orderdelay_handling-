from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch

from app.ml.model import DeliveryRiskNet
from app.ml.preprocessing import engineer_features
from app.ml.train import DEFAULT_ARTIFACTS_DIR
from app.schemas.prediction import (
    PredictionScoreRequest,
    PredictionScoreResponse,
    RiskFactor,
    RiskTier,
)

logger = logging.getLogger(__name__)


class ModelNotLoadedError(RuntimeError):
    """Raised when ML model artifacts are missing or not loaded."""


def _classify_risk_tier(delay_mins: float, breach_prob: float) -> RiskTier:
    if breach_prob >= 0.80 or delay_mins >= 25.0:
        return "critical"
    if breach_prob >= 0.60 or delay_mins >= 15.0:
        return "high"
    if breach_prob >= 0.30 or delay_mins >= 7.0:
        return "medium"
    return "low"


def _extract_risk_factors(req: PredictionScoreRequest) -> list[RiskFactor]:
    factors: list[RiskFactor] = []
    if req.current_kitchen_load >= 0.70 or req.active_orders_count >= 15:
        factors.append(
            RiskFactor(
                factor="kitchen_congestion",
                impact="high" if req.current_kitchen_load >= 0.8 else "moderate",
                detail=f"Kitchen load at {req.current_kitchen_load:.0%} with {req.active_orders_count} active orders",
            )
        )
    if req.traffic_level >= 4:
        factors.append(
            RiskFactor(
                factor="heavy_traffic",
                impact="high" if req.traffic_level == 5 else "moderate",
                detail=f"Traffic congestion level {req.traffic_level}/5",
            )
        )
    if req.weather_condition in {"rain", "heavy_rain", "storm"}:
        factors.append(
            RiskFactor(
                factor="adverse_weather",
                impact="high" if req.weather_condition in {"heavy_rain", "storm"} else "moderate",
                detail=f"Weather condition: {req.weather_condition}",
            )
        )
    if req.rider_distance_to_restaurant_km >= 3.0 or req.rider_active_deliveries >= 2:
        factors.append(
            RiskFactor(
                factor="rider_availability",
                impact="moderate",
                detail=(
                    f"Rider {req.rider_distance_to_restaurant_km:.1f} km from restaurant "
                    f"with {req.rider_active_deliveries} active deliveries"
                ),
            )
        )
    if req.distance_km >= 7.0:
        factors.append(
            RiskFactor(
                factor="long_delivery_distance",
                impact="moderate",
                detail=f"Delivery distance {req.distance_km:.1f} km",
            )
        )
    if not factors:
        factors.append(
            RiskFactor(
                factor="nominal_conditions",
                impact="low",
                detail="Kitchen, rider, and traffic parameters within normal operating bounds",
            )
        )
    return factors[:4]


class PredictionService:
    """CPU-backed PyTorch inference service for delivery delay and SLA breach scoring."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        self.artifacts_dir = artifacts_dir or DEFAULT_ARTIFACTS_DIR
        self._model: DeliveryRiskNet | None = None
        self._preprocessor: Any = None
        self._model_version: str = "unknown"
        self._metrics_report: dict[str, Any] | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._preprocessor is not None

    def load(self) -> None:
        """Load trained PyTorch checkpoint, preprocessor, and metrics report."""
        model_path = self.artifacts_dir / "delivery_risk_model.pt"
        prep_path = self.artifacts_dir / "preprocessor.joblib"
        metrics_path = self.artifacts_dir / "metrics_report.json"

        if not model_path.exists() or not prep_path.exists():
            raise ModelNotLoadedError(
                f"ML artifacts not found in {self.artifacts_dir}. Run training first."
            )

        checkpoint = torch.load(model_path, map_location=torch.device("cpu"), weights_only=True)
        model = DeliveryRiskNet(
            input_dim=int(checkpoint["input_dim"]),
            hidden_dims=tuple(checkpoint["hidden_dims"]),
            dropout=float(checkpoint["dropout"]),
        )
        model.load_state_dict(checkpoint["model_state_dict"])
        model.eval()

        self._model = model
        self._preprocessor = joblib.load(prep_path)
        self._model_version = str(checkpoint.get("model_version", "v1"))

        if metrics_path.exists():
            with metrics_path.open("r", encoding="utf-8") as f:
                self._metrics_report = json.load(f)

        logger.info("Loaded ML prediction artifacts (%s) from %s", self._model_version, self.artifacts_dir)

    def _ensure_loaded(self) -> None:
        if not self.is_loaded:
            self.load()

    def score(self, request: PredictionScoreRequest) -> PredictionScoreResponse:
        """Run single-order inference for delay minutes and SLA breach probability."""
        self._ensure_loaded()
        assert self._model is not None
        assert self._preprocessor is not None

        raw_df = pd.DataFrame([request.model_dump()])
        feat_df = engineer_features(raw_df)
        x_array = self._preprocessor.transform(feat_df).astype(np.float32)

        with torch.no_grad():
            x_tensor = torch.from_numpy(x_array)
            delay_tensor, logit_tensor = self._model(x_tensor)
            delay_mins = max(0.0, float(delay_tensor.item()))
            breach_prob = float(np.clip(torch.sigmoid(logit_tensor).item(), 0.0, 1.0))

        return PredictionScoreResponse(
            predicted_delay_minutes=round(delay_mins, 2),
            sla_breach_probability=round(breach_prob, 4),
            risk_tier=_classify_risk_tier(delay_mins, breach_prob),
            top_factors=_extract_risk_factors(request),
            model_version=self._model_version,
        )

    def get_metrics(self) -> dict[str, Any]:
        """Return saved model evaluation metrics and baseline comparison."""
        self._ensure_loaded()
        if self._metrics_report is None:
            raise ModelNotLoadedError("metrics_report.json not found in artifacts directory.")
        return self._metrics_report


prediction_service = PredictionService()
