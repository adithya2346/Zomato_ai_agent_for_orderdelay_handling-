from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import require_authenticated_user
from app.core.concurrency import run_in_inference_pool
from app.schemas.prediction import (
    PredictionMetricsResponse,
    PredictionScoreRequest,
    PredictionScoreResponse,
)
from app.services.prediction_service import ModelNotLoadedError, prediction_service

router = APIRouter(prefix="/predictions", tags=["Predictions"])


@router.post(
    "/score",
    response_model=PredictionScoreResponse,
    summary="Predict delivery delay and SLA breach probability",
    dependencies=[Depends(require_authenticated_user)],
)
async def score_order_risk(payload: PredictionScoreRequest) -> PredictionScoreResponse:
    """Score pre-delivery order telemetry using the trained PyTorch model.

    Inference is CPU-bound, so it runs in a bounded worker thread to keep the event
    loop responsive (Phase 9.8).
    """
    try:
        return await run_in_inference_pool(prediction_service.score, payload)
    except ModelNotLoadedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get(
    "/metrics",
    response_model=PredictionMetricsResponse,
    summary="Get ML model evaluation metrics and baseline comparisons",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_model_metrics() -> dict:
    """Return evaluation metrics from the latest trained model report."""
    try:
        return prediction_service.get_metrics()
    except ModelNotLoadedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
