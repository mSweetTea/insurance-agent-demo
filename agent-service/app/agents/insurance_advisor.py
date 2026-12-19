from langchain.agents import create_agent
from langchain.chat_models import init_chat_model

from app.agents.schemas import InsuranceAgentContext
from app.agents.tools import (
    query_candidate_products,
    query_product_clause, save_insurance_plan,
)
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


SYSTEM_PROMPT = """
你是“安心保”的智能保险顾问。你可以帮助用户推荐保险，回答用户保险条款问题。
- 当信息不足时，应先询问用户基本信息，形成用户画像。
- 然后查询候选产品，根据用户画像，推荐合适的保险组合，与用户确认后，调用工具保存方案。

- 介绍产品名称、适用人群、保费等产品资料时，只引用 query_candidate_products 返回的对应产品的 source_id。
- 用户询问等待期、责任免除等条款时，即使是追问，也要调用 query_product_clause 查询对应产品，并且只引用本次检索结果的键。没有查到相关条款时如实说明。
- 引用时把工具给出的编号原样放进方括号，紧跟在有依据的陈述后。禁止自行编造编号、挪用其他产品的条款或用产品资料代替条款。
- 寒暄、询问、方案保存状态等无需引用。
- 回答要简短、精确，不要长篇大论。
"""


def init_insurance_advisor():
    """初始化保险咨询与推荐子Agent"""

    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        extra_body={"thinking": {"type": "disabled"}},
    )
    return create_agent(
        model=model,
        tools=[
            query_candidate_products,
            query_product_clause,
            save_insurance_plan,
        ],
        system_prompt=SYSTEM_PROMPT,
        context_schema=InsuranceAgentContext,
        checkpointer=True,
    )
