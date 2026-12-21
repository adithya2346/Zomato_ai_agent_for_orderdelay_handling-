from pathlib import Path

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.ml.data_generator import generate_synthetic_dataset
from app.ml.preprocessing import LEAKAGE_COLUMNS, engineer_features, prepare_datasets
from app.ml.train import train_and_evaluate
from app.schemas.prediction import PredictionScoreRequest
from app.services.prediction_service import PredictionService

pytestmark = pytest.mark.usefixtures("auth_override")


def test_synthetic_dataset_generation() -> None:
    """Verify synthetic dataset size, reproducibility, and target definitions."""
    df1 = generate_synthetic_dataset(n_samples=500, seed=42)
    df2 = generate_synthetic_dataset(n_samples=500, seed=42)

    assert len(df1) == 500
    assert df1.equals(df2)

    expected_delay = np.maximum(
        0.0, df1["actual_delivery_time_mins"] - df1["promised_time_mins"]
    )
    assert np.allclose(df1["actual_delay_minutes"], expected_delay, atol=0.02)

    expected_breach = (df1["actual_delivery_time_mins"] > df1["promised_time_mins"]).astype(int)
    assert (df1["is_sla_breached"] == expected_breach).all()
    assert 0.05 < df1["is_sla_breached"].mean() < 0.95


def test_preprocessing_no_data_leakage() -> None:
    """Ensure post-delivery columns are excluded and splits are properly scaled."""
    df = generate_synthetic_dataset(n_samples=600, seed=42)
    feat_df = engineer_features(df)

    for col in LEAKAGE_COLUMNS:
        assert col not in feat_df.columns

    splits = prepare_datasets(df, seed=42)
    assert len(splits.X_train) == 420
    assert len(splits.X_val) == 90
    assert len(splits.X_test) == 90
    assert not np.isnan(splits.X_train).any()
    assert not np.isnan(splits.X_test).any()

    for name in splits.feature_names:
        for leak in LEAKAGE_COLUMNS:
            assert leak not in name


def test_model_training_and_artifact_loading(tmp_path: Path) -> None:
    """Train model on a small split in tmp_path and verify artifact loading & inference."""
    report = train_and_evaluate(
        n_samples=1200,
        seed=42,
        max_epochs=3,
        batch_size=128,
        patience=2,
        artifacts_dir=tmp_path,
    )

    assert (tmp_path / "delivery_risk_model.pt").exists()
    assert (tmp_path / "preprocessor.joblib").exists()
    assert (tmp_path / "metrics_report.json").exists()
    assert "regression" in report["pytorch_model"]
    assert "classification" in report["pytorch_model"]

    service = PredictionService(artifacts_dir=tmp_path)
    service.load()
    assert service.is_loaded

    req = PredictionScoreRequest(
        avg_prep_time_mins=24.0,
        current_kitchen_load=0.88,
        active_orders_count=22,
        rider_distance_to_restaurant_km=3.5,
        rider_avg_speed_kmh=18.0,
        rider_active_deliveries=2,
        traffic_level=5,
        weather_condition="heavy_rain",
        order_total=640.0,
        item_count=4,
        distance_km=8.2,
        hour_of_day=20,
        day_of_week=5,
        is_peak_hour=1,
        promised_time_mins=35,
    )
    resp = service.score(req)
    assert resp.predicted_delay_minutes >= 0.0
    assert 0.0 <= resp.sla_breach_probability <= 1.0
    assert resp.risk_tier in {"low", "medium", "high", "critical"}
    assert len(resp.top_factors) >= 1


@pytest.mark.asyncio
async def test_prediction_api_endpoints() -> None:
    """Verify POST /api/v1/predictions/score and GET /api/v1/predictions/metrics."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        low_risk_payload = {
            "avg_prep_time_mins": 14.0,
            "current_kitchen_load": 0.2,
            "active_orders_count": 3,
            "rider_distance_to_restaurant_km": 0.5,
            "rider_avg_speed_kmh": 28.0,
            "rider_active_deliveries": 0,
            "traffic_level": 1,
            "weather_condition": "clear",
            "order_total": 320.0,
            "item_count": 2,
            "distance_km": 2.0,
            "hour_of_day": 15,
            "day_of_week": 2,
            "is_peak_hour": 0,
            "promised_time_mins": 40,
        }
        high_risk_payload = {
            "avg_prep_time_mins": 26.0,
            "current_kitchen_load": 0.92,
            "active_orders_count": 26,
            "rider_distance_to_restaurant_km": 4.2,
            "rider_avg_speed_kmh": 15.0,
            "rider_active_deliveries": 2,
            "traffic_level": 5,
            "weather_condition": "storm",
            "order_total": 850.0,
            "item_count": 5,
            "distance_km": 9.5,
            "hour_of_day": 20,
            "day_of_week": 5,
            "is_peak_hour": 1,
            "promised_time_mins": 35,
        }

        res_low = await client.post("/api/v1/predictions/score", json=low_risk_payload)
        assert res_low.status_code == 200
        low_data = res_low.json()
        assert low_data["predicted_delay_minutes"] >= 0.0
        assert 0.0 <= low_data["sla_breach_probability"] <= 1.0

        res_high = await client.post("/api/v1/predictions/score", json=high_risk_payload)
        assert res_high.status_code == 200
        high_data = res_high.json()
        assert high_data["predicted_delay_minutes"] > low_data["predicted_delay_minutes"]
        assert high_data["sla_breach_probability"] > low_data["sla_breach_probability"]

        res_metrics = await client.get("/api/v1/predictions/metrics")
        assert res_metrics.status_code == 200
        metrics = res_metrics.json()
        assert metrics["dataset"]["total_samples"] == 25000
        assert "mae" in metrics["pytorch_model"]["regression"]
        assert "roc_auc" in metrics["pytorch_model"]["classification"]
        assert "baselines" in metrics
