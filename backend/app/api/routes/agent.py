from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_operations
from app.core.database import get_db
from app.models.investigation import OrderInvestigation
from app.schemas.agent import InvestigateOrderRequest, OrderInvestigationRead
from app.services.agent_service import run_order_investigation
from app.services.resolution_service import OrderNotFoundError

router = APIRouter(prefix="/agent", tags=["AI Investigation Agent"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post(
    "/investigate",
    response_model=OrderInvestigationRead,
    summary="Investigate an order and recommend a policy-validated resolution",
    dependencies=[Depends(require_operations)],
)
async def investigate_order(
    payload: InvestigateOrderRequest,
    db: DbSession,
) -> OrderInvestigation:
    try:
        return await run_order_investigation(
            session=db,
            order_id=payload.order_id,
            complaint_category=payload.complaint_category,
            complaint_description=payload.complaint_description,
            complaint_severity=payload.complaint_severity,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/investigations",
    response_model=list[OrderInvestigationRead],
    summary="List persisted AI order investigations",
    dependencies=[Depends(require_authenticated_user)],
)
async def list_investigations(
    db: DbSession,
    order_id: int | None = Query(default=None),
    investigation_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[OrderInvestigation]:
    stmt = select(OrderInvestigation).order_by(OrderInvestigation.created_at.desc()).limit(limit)
    if order_id is not None:
        stmt = stmt.where(OrderInvestigation.order_id == order_id)
    if investigation_status is not None:
        stmt = stmt.where(OrderInvestigation.status == investigation_status)
    return list((await db.scalars(stmt)).all())


@router.get(
    "/investigations/{investigation_id}",
    response_model=OrderInvestigationRead,
    summary="Retrieve a specific AI order investigation",
    dependencies=[Depends(require_authenticated_user)],
)
async def get_investigation(
    investigation_id: int,
    db: DbSession,
) -> OrderInvestigation:
    inv = await db.scalar(
        select(OrderInvestigation).where(OrderInvestigation.id == investigation_id)
    )
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation {investigation_id} not found.",
        )
    return inv
