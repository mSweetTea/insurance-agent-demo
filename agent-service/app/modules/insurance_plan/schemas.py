from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import AliasPath, BaseModel, Field

from app.common.schemas import BaseSchema


class InsurancePlanItemCreate(BaseModel):
    """保险方案项"""

    product_id: int
    product_name: str = Field(description="产品的名称") # 用于方案展示
    category: str = Field(description="产品的险种类型") # 用于方案展示
    priority: int = Field(default=1, ge=1)
    recommendation_reason: str | None = None
    annual_premium_budget: Decimal | None = Field(default=None, ge=0, description="该产品的最低保费")


class InsurancePlanCreate(BaseModel):
    """保险方案"""

    plan_name: str = Field(min_length=1, max_length=120)
    summary: str | None = None
    insured_profile: dict[str, Any] = Field(default_factory=dict)
    items: list[InsurancePlanItemCreate] = Field(min_length=1)


class PlanItemResponse(BaseSchema):
    id: UUID
    plan_id: UUID
    product_id: int
    product_name: str = Field(validation_alias=AliasPath("product", "name"))
    category: str = Field(validation_alias=AliasPath("product", "category"))
    image_url: str | None = Field(validation_alias=AliasPath("product", "image_url"))
    status: str
    priority: int
    recommendation_reason: str | None
    annual_premium_budget: Decimal | None


class PlanResponse(BaseModel):
    id: UUID
    plan_name: str
    status: str
    items: list[PlanItemResponse]
