from uuid import UUID

from fastapi import APIRouter

from app.modules.user.dependencies import CurrentUser, DatabaseSession
from .schemas import PlanResponse
from .service import InsurancePlanService

router = APIRouter(prefix="/api/v1/insurance-plans", tags=["保险方案"])


@router.get("/{plan_id}")
async def get_plan(plan_id: UUID, user: CurrentUser, session: DatabaseSession) -> PlanResponse:
    return await InsurancePlanService(session).get_plan(user.id, plan_id)


@router.patch("/{plan_id}/items/{item_id}/insured", status_code=204)
async def mark_insured(plan_id: UUID, item_id: UUID, user: CurrentUser, session: DatabaseSession) -> None:
    """投保演示，仅更新当前用户的方案状态。"""
    await InsurancePlanService(session).mark_insured(user.id, plan_id, item_id)
