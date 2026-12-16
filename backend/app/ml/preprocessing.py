from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder, StandardScaler

LEAKAGE_COLUMNS = (
    "actual_delivery_time_mins",
    "actual_delay_minutes",
    "is_sla_breached",
)

RAW_INPUT_COLUMNS = (
    "avg_prep_time_mins",
    "current_kitchen_load",
    "active_orders_count",
    "rider_distance_to_restaurant_km",
    "rider_avg_speed_kmh",
    "rider_active_deliveries",
    "traffic_level",
    "weather_condition",
    "order_total",
    "item_count",
    "distance_km",
    "hour_of_day",
    "day_of_week",
    "is_peak_hour",
    "promised_time_mins",
)

NUMERICAL_FEATURES = [
    "avg_prep_time_mins",
    "current_kitchen_load",
    "active_orders_count",
    "rider_distance_to_restaurant_km",
    "rider_avg_speed_kmh",
    "rider_active_deliveries",
    "traffic_level",
    "order_total",
    "item_count",
    "distance_km",
    "hour_of_day",
    "day_of_week",
    "is_peak_hour",
    "promised_time_mins",
    "estimated_transit_mins",
    "rider_pickup_mins",
    "kitchen_pressure",
    "expected_total_vs_promised",
]

CATEGORICAL_FEATURES = ["weather_condition"]


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute pre-delivery engineered features without touching target columns."""
    out = df.copy()
    for col in LEAKAGE_COLUMNS:
        if col in out.columns:
            out = out.drop(columns=[col])

    safe_speed = np.maximum(out["rider_avg_speed_kmh"].to_numpy(dtype=float), 1.0)
    out["estimated_transit_mins"] = (out["distance_km"] / safe_speed) * 60.0
    out["rider_pickup_mins"] = (out["rider_distance_to_restaurant_km"] / safe_speed) * 60.0
    out["kitchen_pressure"] = out["current_kitchen_load"] * out["active_orders_count"]
    out["expected_total_vs_promised"] = (
        out["avg_prep_time_mins"] + out["estimated_transit_mins"] + out["rider_pickup_mins"]
    ) - out["promised_time_mins"]
    return out


def build_preprocessor() -> ColumnTransformer:
    """Build Scikit-learn ColumnTransformer with StandardScaler and OneHotEncoder."""
    return ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), NUMERICAL_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ],
        remainder="drop",
    )


@dataclass
class PreparedSplits:
    """Container for leakage-free train/val/test arrays and fitted preprocessor."""

    X_train: np.ndarray
    X_val: np.ndarray
    X_test: np.ndarray
    y_delay_train: np.ndarray
    y_delay_val: np.ndarray
    y_delay_test: np.ndarray
    y_breach_train: np.ndarray
    y_breach_val: np.ndarray
    y_breach_test: np.ndarray
    preprocessor: ColumnTransformer
    feature_names: list[str]


def prepare_datasets(
    df: pd.DataFrame,
    seed: int = 42,
    val_size: float = 0.15,
    test_size: float = 0.15,
) -> PreparedSplits:
    """Split data into train/val/test and fit preprocessor strictly on training split."""
    y_delay = df["actual_delay_minutes"].to_numpy(dtype=np.float32)
    y_breach = df["is_sla_breached"].to_numpy(dtype=np.float32)

    X_features = engineer_features(df)

    # First split off test set
    (
        X_temp,
        X_test_df,
        y_delay_temp,
        y_delay_test,
        y_breach_temp,
        y_breach_test,
    ) = train_test_split(
        X_features,
        y_delay,
        y_breach,
        test_size=test_size,
        random_state=seed,
        stratify=y_breach,
    )

    # Split remaining into train and validation
    relative_val = val_size / (1.0 - test_size)
    (
        X_train_df,
        X_val_df,
        y_delay_train,
        y_delay_val,
        y_breach_train,
        y_breach_val,
    ) = train_test_split(
        X_temp,
        y_delay_temp,
        y_breach_temp,
        test_size=relative_val,
        random_state=seed,
        stratify=y_breach_temp,
    )

    preprocessor = build_preprocessor()
    X_train = preprocessor.fit_transform(X_train_df).astype(np.float32)
    X_val = preprocessor.transform(X_val_df).astype(np.float32)
    X_test = preprocessor.transform(X_test_df).astype(np.float32)

    feature_names = list(preprocessor.get_feature_names_out())

    return PreparedSplits(
        X_train=X_train,
        X_val=X_val,
        X_test=X_test,
        y_delay_train=y_delay_train,
        y_delay_val=y_delay_val,
        y_delay_test=y_delay_test,
        y_breach_train=y_breach_train,
        y_breach_val=y_breach_val,
        y_breach_test=y_breach_test,
        preprocessor=preprocessor,
        feature_names=feature_names,
    )
