from __future__ import annotations

import numpy as np
import pandas as pd

WEATHER_CONDITIONS = ("clear", "cloudy", "rain", "heavy_rain", "storm")
WEATHER_PROBS = (0.52, 0.23, 0.14, 0.07, 0.04)
WEATHER_SPEED_MULTIPLIER = {
    "clear": 1.00,
    "cloudy": 0.96,
    "rain": 0.80,
    "heavy_rain": 0.65,
    "storm": 0.50,
}

PEAK_HOURS = {12, 13, 14, 19, 20, 21, 22}


def generate_synthetic_dataset(n_samples: int = 25000, seed: int = 42) -> pd.DataFrame:
    """Generate a reproducible synthetic food-delivery dataset for risk modeling.

    All features are pre-delivery observable inputs; post-delivery outcomes
    (`actual_delivery_time_mins`, `actual_delay_minutes`, `is_sla_breached`)
    are strictly targets and must never be used as model inputs.
    """
    if n_samples <= 0:
        raise ValueError("n_samples must be positive")

    rng = np.random.default_rng(seed)

    # Time of day weighted towards lunch and dinner peaks
    hour_weights = np.array(
        [
            0.01, 0.005, 0.005, 0.005, 0.005, 0.01,
            0.015, 0.025, 0.035, 0.04, 0.045, 0.06,
            0.10, 0.11, 0.08, 0.04, 0.035, 0.04,
            0.06, 0.10, 0.11, 0.09, 0.05, 0.025,
        ]
    )
    hour_weights = hour_weights / hour_weights.sum()
    hour_of_day = rng.choice(24, size=n_samples, p=hour_weights)
    day_of_week = rng.integers(0, 7, size=n_samples)
    is_weekend = (day_of_week >= 4).astype(int)
    is_peak_hour = np.isin(hour_of_day, list(PEAK_HOURS)).astype(int)

    weather_condition = rng.choice(WEATHER_CONDITIONS, size=n_samples, p=WEATHER_PROBS)
    weather_severity = np.array(
        [
            {"clear": 0, "cloudy": 1, "rain": 2, "heavy_rain": 3, "storm": 4}[w]
            for w in weather_condition
        ]
    )

    # Restaurant & kitchen features
    avg_prep_time_mins = np.clip(rng.normal(18.0, 4.5, size=n_samples), 8.0, 38.0)
    base_load = rng.beta(2.2, 3.0, size=n_samples) + 0.22 * is_peak_hour + 0.08 * is_weekend
    current_kitchen_load = np.clip(base_load, 0.05, 1.0)
    active_orders_count = np.clip(
        rng.poisson(lam=3.0 + 22.0 * current_kitchen_load),
        0,
        45,
    )

    # Order features
    item_count = np.clip(rng.poisson(lam=2.4, size=n_samples) + 1, 1, 12)
    order_total = np.clip(
        item_count * rng.uniform(110.0, 240.0, size=n_samples) + rng.normal(40.0, 35.0, size=n_samples),
        100.0,
        3500.0,
    )
    distance_km = np.clip(rng.gamma(shape=2.6, scale=1.6, size=n_samples) + 0.5, 0.6, 15.0)

    # Traffic & Rider features
    traffic_raw = (
        1.5
        + 1.3 * is_peak_hour
        + 0.45 * weather_severity
        + 0.3 * is_weekend
        + rng.normal(0.0, 0.75, size=n_samples)
    )
    traffic_level = np.clip(np.rint(traffic_raw), 1, 5).astype(int)

    rider_distance_to_restaurant_km = np.clip(
        rng.gamma(shape=1.8, scale=0.9, size=n_samples) + 0.15, 0.15, 7.0
    )
    rider_avg_speed_kmh = np.clip(rng.normal(24.5, 4.2, size=n_samples), 12.0, 38.0)
    rider_active_deliveries = np.clip(
        rng.binomial(n=3, p=np.clip(0.18 + 0.28 * is_peak_hour, 0.05, 0.85)),
        0,
        3,
    )

    # Promised delivery SLA (estimated at order placement with standard prep & transit buffer)
    promised_time_mins = np.clip(
        np.rint(
            avg_prep_time_mins * 1.35
            + (distance_km / 20.0) * 60.0
            + 14.0
            + 4.0 * is_peak_hour
            + rng.normal(0.0, 2.5, size=n_samples)
        ),
        22,
        85,
    ).astype(int)

    # Actual delivery time simulation (non-linear interactions + noise)
    weather_mult = np.array([WEATHER_SPEED_MULTIPLIER[w] for w in weather_condition])
    traffic_mult = 1.0 - 0.11 * (traffic_level - 1)
    effective_speed = np.maximum(rider_avg_speed_kmh * weather_mult * traffic_mult, 6.0)

    actual_prep_mins = (
        avg_prep_time_mins * (1.0 + 0.75 * (current_kitchen_load**1.5))
        + 0.85 * (item_count - 1)
        + 0.25 * active_orders_count * current_kitchen_load
    )
    rider_pickup_mins = (rider_distance_to_restaurant_km / effective_speed) * 60.0 + (
        2.8 * rider_active_deliveries
    )
    transit_mins = (distance_km / effective_speed) * 60.0
    handoff_mins = 2.5 + 0.6 * weather_severity

    # Rider waits at restaurant if arriving before food is ready
    kitchen_ready_and_pickup = np.maximum(actual_prep_mins, rider_pickup_mins) + np.minimum(
        actual_prep_mins, rider_pickup_mins
    ) * 0.15
    noise = rng.normal(0.0, 3.2, size=n_samples)

    actual_delivery_time_mins = np.maximum(
        8.0,
        kitchen_ready_and_pickup + transit_mins + handoff_mins + noise,
    )
    actual_delay_minutes = np.maximum(0.0, actual_delivery_time_mins - promised_time_mins)
    is_sla_breached = (actual_delivery_time_mins > promised_time_mins).astype(int)

    return pd.DataFrame(
        {
            "avg_prep_time_mins": np.round(avg_prep_time_mins, 2),
            "current_kitchen_load": np.round(current_kitchen_load, 3),
            "active_orders_count": active_orders_count.astype(int),
            "rider_distance_to_restaurant_km": np.round(rider_distance_to_restaurant_km, 2),
            "rider_avg_speed_kmh": np.round(rider_avg_speed_kmh, 2),
            "rider_active_deliveries": rider_active_deliveries.astype(int),
            "traffic_level": traffic_level,
            "weather_condition": weather_condition,
            "order_total": np.round(order_total, 2),
            "item_count": item_count.astype(int),
            "distance_km": np.round(distance_km, 2),
            "hour_of_day": hour_of_day.astype(int),
            "day_of_week": day_of_week.astype(int),
            "is_peak_hour": is_peak_hour.astype(int),
            "promised_time_mins": promised_time_mins,
            "actual_delivery_time_mins": np.round(actual_delivery_time_mins, 2),
            "actual_delay_minutes": np.round(actual_delay_minutes, 2),
            "is_sla_breached": is_sla_breached,
        }
    )
