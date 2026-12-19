import json
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from langchain.tools import ToolRuntime, tool
from langgraph.config import get_stream_writer
from langgraph.types import interrupt

from app.agents.citations import clause_prefix, product_source_id, product_sources
from app.agents.schemas import InsuranceAgentContext
from app.infra.database import AsyncSessionFactory
from app.modules.insurance_plan.schemas import InsurancePlanCreate
from app.modules.insurance_plan.service import InsurancePlanService
from app.modules.product.service import ProductService


@tool
async def query_candidate_products(
    categories: list[str],
    premium_min: Decimal | None = None,
    limit_per_category: int = 5,
) -> list[dict]:
    """根据险种和保费条件查询可用于推荐的候选保险产品。

    当用户咨询具体保险产品或需要保险产品推荐时使用。引用产品资料时使用返回的 source_id。

    Args:
        categories: 产品分类列表，可选值为 medical、
            critical_illness、life、accident。
        premium_min: 最低保费上限，可选参数，只返回最低保费小于该值的产品。
        limit_per_category: 每个险种最多返回的产品数量，可选参数，默认5。
    """

    async with AsyncSessionFactory() as session:
        service = ProductService(session)
        products = await service.list_candidates(
            categories=categories,
            premium_min=premium_min,
            limit_per_category=limit_per_category,
        )
    candidates = jsonable_encoder(products)
    for product in candidates:
        product["source_id"] = product_source_id(product)
    if candidates:
        writer = get_stream_writer()
        writer({
            "type": "additional_info",
            "kind": "products",
            "data": product_sources(candidates),
        })
    return candidates


@tool
async def save_insurance_plan(
    plan: InsurancePlanCreate,
    runtime: ToolRuntime[InsuranceAgentContext],
) -> dict[str, str]:
    """
    保存当前用户的保险推荐方案。
    当你查询完候选产品后，根据用户画像、候选产品生成保险组合方案，保存到数据库
    """
    decision = interrupt(  # 中断执行，把方案发给用户看看
        {
            "plan": plan.model_dump(mode="json"),
            "confirm_info": "是否确认保存这份保险推荐方案？",
            "action": ["approve", "reject"],
        }
    )
    # 如果用户拒绝，则拒绝向下执行
    if decision.get("action") != "approve":
        return {"message": f"用户取消保存保险方案, 原因:{decision.get('reject_reason')}"}

    async with AsyncSessionFactory() as session:
        service = InsurancePlanService(session)
        saved = await service.create_plan(
            user_id=runtime.context.user_id,
            data=plan,
        )

    # 仅在用户确认且事务已提交后，将真实方案项编号交给前端。
    runtime.stream_writer({
        "type": "additional_info",
        "data": {"plan_items": [item.model_dump(mode="json") for item in saved.items]},
    })
    return {
        "plan_id": str(saved.id),
        "message": "保险方案保存成功",
    }

@tool
async def query_product_clause(
    query: str,
    k: int,
    product_id: int,
    runtime: ToolRuntime[InsuranceAgentContext],
) -> str:
    """查询指定保险产品的条款内容。

    Args:
        query: 需要从保险条款中查询的问题。
        k: 需要查询的条款片段数量。
        product_id: 保险产品ID。
    """
    from app.rag import retriever

    chunks = await retriever.retrieve(query, k, product_id)
    prefix = clause_prefix(runtime.state["messages"], runtime.tool_call_id)
    sources = {
        f"{prefix}{i:03d}": {
            "product_id": chunk.product_id,
            "clause_name": chunk.clause_name,
            "section_path": chunk.section_path,
            "content": chunk.content,
        }
        for i, chunk in enumerate(chunks, start=1)
    }

    runtime.stream_writer({"type": "additional_info", "data": sources})
    if not sources:
        return "没有查询到相关保险条款。"
    return json.dumps(sources, ensure_ascii=False)
