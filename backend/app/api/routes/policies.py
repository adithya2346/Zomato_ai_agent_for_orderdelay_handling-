from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin, require_authenticated_user
from app.core.database import get_db
from app.models.policy import PolicyRule
from app.schemas.policy import PolicyRuleRead, PolicyRuleUpdate

router = APIRouter(prefix="/policies", tags=["Policies"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get(
    "",
    response_model=list[PolicyRuleRead],
    summary="List configurable policy rules",
    dependencies=[Depends(require_authenticated_user)],
)
async def list_policies(db: DbSession) -> list[PolicyRule]:
    stmt = select(PolicyRule).order_by(PolicyRule.complaint_category, PolicyRule.min_delay_mins)
    return list((await db.scalars(stmt)).all())


@router.put(
    "/{policy_id}",
    response_model=PolicyRuleRead,
    summary="Update a configurable policy rule (admin only)",
    dependencies=[Depends(require_admin)],
)
async def update_policy(
    policy_id: int,
    payload: PolicyRuleUpdate,
    db: DbSession,
) -> PolicyRule:
    rule = await db.scalar(select(PolicyRule).where(PolicyRule.id == policy_id))
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Policy rule {policy_id} not found.",
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, field, value)

    await db.commit()
    await db.refresh(rule)
    return rule
