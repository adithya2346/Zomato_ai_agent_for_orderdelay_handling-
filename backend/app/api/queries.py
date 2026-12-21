"""Shared SQL helpers for the latest ML risk prediction per order (Phase 9.7).

Both the order list and the dashboard need, for every order, only the single most
recent ``RiskPrediction`` row. Two shapes are provided because the call sites read
very different numbers of orders:

* :func:`latest_prediction_lateral` - a correlated ``LATERAL`` subquery used when a
  bounded number of orders is read (order-list page, dashboard recent orders).
  Postgres resolves it with one index lookup per order against
  ``ix_risk_predictions_order_created`` instead of materialising every prediction
  and nested-looping over the whole set.
* :func:`latest_prediction_distinct_on` - a ``DISTINCT ON (order_id)`` subquery used
  for the dashboard's whole-table aggregates, so the latest prediction per order is
  computed in a single index-backed pass instead of repeated window-function scans.

"Latest" is defined consistently by ordering on ``(created_at DESC, id DESC)``,
matching the ordering the previous window-function implementation used.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.sql.selectable import Lateral, Subquery

from app.models import Order, RiskPrediction

_LATEST_COLUMNS = (
    RiskPrediction.order_id,
    RiskPrediction.risk_tier,
    RiskPrediction.predicted_delay_mins,
    RiskPrediction.sla_breach_prob,
)


def latest_prediction_lateral() -> Lateral:
    """Correlated one-row-per-order latest prediction for bounded joins.

    Combine with ``.outerjoin(latest_prediction_lateral(), true())`` on a query whose
    FROM is ``Order``; the subquery references ``Order.id`` and is auto-correlated.
    """
    return (
        select(*_LATEST_COLUMNS)
        .where(RiskPrediction.order_id == Order.id)
        .order_by(RiskPrediction.created_at.desc(), RiskPrediction.id.desc())
        .limit(1)
        .lateral("latest_pred")
    )


def latest_prediction_distinct_on() -> Subquery:
    """Latest prediction per order via ``DISTINCT ON`` for whole-table aggregates.

    Returns a subquery exposing ``order_id``, ``risk_tier``, ``predicted_delay_mins``
    and ``sla_breach_prob``; join it to ``Order`` on ``order_id``.
    """
    return (
        select(*_LATEST_COLUMNS)
        .ext(distinct_on(RiskPrediction.order_id))
        .order_by(
            RiskPrediction.order_id,
            RiskPrediction.created_at.desc(),
            RiskPrediction.id.desc(),
        )
        .subquery("latest_pred")
    )
