from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

RiskLevel = Literal["low", "medium", "high", "critical"]
RecommendedAction = Literal[
    "notify_only",
    "reroute_rider",
    "voucher",
    "partial_refund",
    "full_refund",
    "escalate_human",
]


class LLMRecommendation(BaseModel):
    """Strictly validated structured output from LLM or deterministic fallback."""

    investigation_summary: str = Field(..., min_length=5)
    identified_issue: str = Field(..., min_length=2, max_length=120)
    supporting_evidence: list[str] = Field(default_factory=list)
    risk_level: RiskLevel
    recommended_action: RecommendedAction
    recommended_refund_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    requires_human_escalation: bool = False


SYSTEM_PROMPT = (
    "You are an AI food-delivery investigation analyst for Zomato OrderPulse. "
    "Analyze ONLY the provided database facts and ML prediction telemetry. "
    "Never invent facts not present in the context. Never claim a refund has been executed. "
    "Return ONLY valid JSON matching these keys: "
    "investigation_summary (string), identified_issue (string), "
    "supporting_evidence (list of short strings), "
    "risk_level (one of: low, medium, high, critical), "
    "recommended_action (one of: notify_only, reroute_rider, voucher, partial_refund, full_refund, escalate_human), "
    "recommended_refund_amount (number >= 0), "
    "confidence_score (float 0.0 to 1.0), "
    "requires_human_escalation (boolean)."
)


def deterministic_fallback(context: dict[str, Any]) -> LLMRecommendation:
    """Grounded rule-based investigation fallback when external LLM is unavailable."""
    order = context["order"]
    restaurant = context.get("restaurant") or {}
    rider = context.get("rider") or {}
    ml = context.get("ml_prediction") or {}
    complaint = context.get("complaint") or {}
    history = context.get("customer_history") or {}

    evidence: list[str] = []
    order_status = order["status"]
    order_total = Decimal(str(order["order_total"]))
    elapsed = float(order["elapsed_mins"])
    promised = int(order["promised_time_mins"])
    actual_delay = max(0.0, elapsed - promised) if elapsed > promised else 0.0
    pred_delay = float(ml.get("predicted_delay_mins", 0.0))
    breach_prob = float(ml.get("sla_breach_prob", 0.0))
    effective_delay = actual_delay if actual_delay > 0 else pred_delay

    complaint_cat = complaint.get("category")
    refunds_30d = int(history.get("refunds_30d", 0))
    complaints_count = int(history.get("complaints_count", 0))

    kitchen_load = float(restaurant.get("current_kitchen_load", 0.0))
    active_orders = int(restaurant.get("active_orders_count", 0))
    traffic = int(order.get("traffic_level", 1))
    weather = str(order.get("weather_condition", "clear"))
    rider_deliveries = int(rider.get("active_deliveries", 0)) if rider else 0

    if actual_delay > 0:
        evidence.append(f"Order elapsed {elapsed:.1f} mins exceeds promised {promised} mins.")
    if pred_delay > 0:
        evidence.append(
            f"ML model predicts {pred_delay:.1f} min delay with {breach_prob:.0%} SLA breach probability."
        )
    if kitchen_load >= 0.70 or active_orders >= 15:
        evidence.append(
            f"Restaurant kitchen load is {kitchen_load:.0%} with {active_orders} active orders."
        )
    if traffic >= 4 or weather in {"rain", "heavy_rain", "storm"}:
        evidence.append(f"Transit impacted by traffic level {traffic}/5 and weather '{weather}'.")
    if not rider:
        evidence.append("No rider is currently assigned to this order.")
    elif rider_deliveries >= 2:
        evidence.append(f"Assigned rider has {rider_deliveries} active deliveries.")
    if complaint_cat:
        evidence.append(f"Customer complaint logged under category '{complaint_cat}'.")
    if refunds_30d >= 2 or complaints_count >= 2:
        evidence.append(
            f"Customer history shows {refunds_30d} refunds in 30d and {complaints_count} total complaints."
        )
    if not evidence:
        evidence.append(f"Order {order['order_code']} is currently '{order_status}' within SLA bounds.")

    # Identify primary issue & recommendation
    if order_status == "cancelled" or complaint_cat == "cancelled_order":
        return LLMRecommendation(
            investigation_summary=f"Order {order['order_code']} was cancelled; eligible for cancellation review.",
            identified_issue="cancelled_order",
            supporting_evidence=evidence,
            risk_level="high",
            recommended_action="full_refund",
            recommended_refund_amount=order_total,
            confidence_score=0.90,
            requires_human_escalation=order_total > Decimal("400.00"),
        )

    if complaint_cat in {"missing_items", "incorrect_items"}:
        return LLMRecommendation(
            investigation_summary=(
                f"Customer reported '{complaint_cat}' on order {order['order_code']}."
            ),
            identified_issue="missing_or_incorrect_items",
            supporting_evidence=evidence,
            risk_level="high",
            recommended_action="partial_refund",
            recommended_refund_amount=(order_total * Decimal("0.40")).quantize(Decimal("0.01")),
            confidence_score=0.84,
            requires_human_escalation=False,
        )

    if refunds_30d >= 3 or complaints_count >= 3:
        return LLMRecommendation(
            investigation_summary=(
                f"Repeated complaint/refund pattern detected for customer on order {order['order_code']}."
            ),
            identified_issue="repeated_customer_complaints",
            supporting_evidence=evidence,
            risk_level="high",
            recommended_action="escalate_human",
            recommended_refund_amount=Decimal("0.00"),
            confidence_score=0.72,
            requires_human_escalation=True,
        )

    if kitchen_load >= 0.70 or active_orders >= 15:
        issue = "restaurant_preparation_delay"
    elif traffic >= 4 or weather in {"rain", "heavy_rain", "storm"}:
        issue = "traffic_and_weather_delay"
    elif not rider or rider_deliveries >= 2:
        issue = "rider_related_delay"
    elif effective_delay >= 10.0 or breach_prob >= 0.60:
        issue = "late_delivery_sla_risk"
    else:
        issue = "nominal_order_status"

    if effective_delay >= 35.0:
        risk: RiskLevel = "critical"
        action: RecommendedAction = "partial_refund"
        rec_refund = (order_total * Decimal("0.50")).quantize(Decimal("0.01"))
        conf = 0.86
    elif effective_delay >= 20.0:
        risk = "high"
        action = "partial_refund"
        rec_refund = (order_total * Decimal("0.25")).quantize(Decimal("0.01"))
        conf = 0.82
    elif effective_delay >= 10.0 or breach_prob >= 0.50:
        risk = "medium"
        action = "reroute_rider" if rider and order_status in {"picked_up", "in_transit"} else "notify_only"
        rec_refund = Decimal("0.00")
        conf = 0.78
    else:
        risk = "low"
        action = "notify_only"
        rec_refund = Decimal("0.00")
        conf = 0.88

    return LLMRecommendation(
        investigation_summary=(
            f"Order {order['order_code']} investigated ({issue}); "
            f"effective delay {effective_delay:.1f} mins, breach prob {breach_prob:.0%}."
        ),
        identified_issue=issue,
        supporting_evidence=evidence,
        risk_level=risk,
        recommended_action=action,
        recommended_refund_amount=rec_refund,
        confidence_score=conf,
        requires_human_escalation=conf < 0.65,
    )


class LLMService:
    """Provider-independent LLM client with strict Pydantic validation and fallback."""

    async def generate_recommendation(
        self, context: dict[str, Any]
    ) -> tuple[LLMRecommendation, str, bool]:
        settings = get_settings()
        provider = settings.llm_provider.strip().lower()
        api_key = (settings.llm_api_key or settings.openai_api_key).strip()

        if provider in {"none", "fallback", "deterministic", ""} or not api_key:
            return deterministic_fallback(context), "deterministic_fallback", True

        try:
            if provider == "openai":
                raw_json = await self._call_openai(
                    api_key=api_key,
                    model=settings.llm_model,
                    base_url=settings.llm_base_url or "https://api.openai.com/v1",
                    timeout=settings.llm_timeout_seconds,
                    context=context,
                )
            elif provider == "gemini":
                raw_json = await self._call_gemini(
                    api_key=api_key,
                    model=settings.llm_model,
                    timeout=settings.llm_timeout_seconds,
                    context=context,
                )
            else:
                logger.warning("Unsupported LLM provider '%s'; using fallback.", provider)
                return deterministic_fallback(context), f"{provider}:fallback", True

            parsed = LLMRecommendation.model_validate_json(raw_json)
            return parsed, provider, False
        except (httpx.HTTPError, ValidationError, ValueError, KeyError) as exc:
            logger.warning("LLM call/validation failed (%s); falling back to deterministic logic.", exc)
            return deterministic_fallback(context), f"{provider}:fallback", True

    async def _call_openai(
        self,
        api_key: str,
        model: str,
        base_url: str,
        timeout: float,
        context: dict[str, Any],
    ) -> str:
        url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context, default=str)},
            ],
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return str(data["choices"][0]["message"]["content"])

    async def _call_gemini(
        self,
        api_key: str,
        model: str,
        timeout: float,
        context: dict[str, Any],
    ) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={api_key}"
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": f"{SYSTEM_PROMPT}\n\nContext:\n{json.dumps(context, default=str)}"}
                    ]
                }
            ],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return str(data["candidates"][0]["content"]["parts"][0]["text"])


llm_service = LLMService()
