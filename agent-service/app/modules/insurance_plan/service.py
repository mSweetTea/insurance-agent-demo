from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.insurance_plan.models import InsurancePlan
from app.modules.insurance_plan.repository import InsurancePlanRepository
from app.modules.insurance_plan.schemas import InsurancePlanCreate, PlanResponse


class InsurancePlanService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = InsurancePlanRepository(session)

    async def create_plan(
        self,
        user_id: int,
        data: InsurancePlanCreate,
    ) -> PlanResponse:
        async with self.session.begin():
            plan = await self.repository.create(
                user_id=user_id,
                data=data,
            )
            await self.session.flush()
            return await self._describe(plan)

    async def _owned_plan(self, user_id: int, plan_id: UUID, *, lock: bool = False) -> InsurancePlan:
        plan = await self.repository.find_owned(plan_id, user_id, lock=lock)
        if plan is None:
            raise HTTPException(404, "方案不存在")
        return plan

    async def get_plan(self, user_id: int, plan_id: UUID) -> PlanResponse:
        return await self._describe(await self._owned_plan(user_id, plan_id))

    async def mark_insured(self, user_id: int, plan_id: UUID, item_id: UUID) -> None:
        async with self.session.begin():
            # 同一方案的并发更新串行执行，避免最终状态与方案项不一致。
            plan = await self._owned_plan(user_id, plan_id, lock=True)
            items = await self.repository.items(plan)
            item = next((entry for entry in items if entry.id == item_id), None)
            if item is None:
                raise HTTPException(404, "方案项不存在")
            item.status = "insured"
            plan.status = "insured" if all(entry.status == "insured" for entry in items) else "applying"

    async def _describe(self, plan: InsurancePlan) -> PlanResponse:
        return PlanResponse(
            id=plan.id, plan_name=plan.plan_name, status=plan.status,
            items=await self.repository.items(plan),
        )
