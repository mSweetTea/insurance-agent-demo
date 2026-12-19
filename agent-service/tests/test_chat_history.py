import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Interrupt
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import InsuranceAgentState
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import ChatService
from app.modules.chat_threads.service import ChatThreadService


async def answer_with_source(state: InsuranceAgentState):
    question = state["messages"][-1].text
    sources = {"ref-001": {"content": f"{question}条款原文"}}
    get_stream_writer()({"type": "additional_info", "data": sources})
    text = f"{question}说明[ref-001]"
    # 第一轮分片输出，第二轮直接返回完整消息。
    if len(state["messages"]) == 1:
        reply = await FakeListChatModel(responses=[text]).ainvoke(state["messages"])
    else:
        reply = AIMessage(content=text)
    return {"messages": [reply]}


class ChatHistoryTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.thread_id = uuid4()
        self.session = AsyncMock(spec=AsyncSession)
        self.session.scalar.return_value = object()

    async def test_history_matches_stream_after_two_queries(self):
        graph = StateGraph(InsuranceAgentState)
        graph.add_node("answer", answer_with_source)
        graph.add_edge(START, "answer")
        graph.add_edge("answer", END)
        agent = graph.compile(checkpointer=InMemorySaver())
        chat = ChatService(self.session, agent)
        threads = ChatThreadService(self.session, agent)
        streamed = []
        for question in ("等待期", "免赔额"):
            request = ChatRequest(thread_id=self.thread_id, message=question)
            async for event in await chat.chat_stream(42, request):
                if event.event == "additional_info":
                    streamed.append(event.data)

            history = await threads.get_history(self.thread_id, 42)
            messages = history.model_dump(mode="json")["messages"]
            replies = [m for m in messages if m["role"] == "assistant"]
            self.assertEqual([m["additional_info"] for m in replies], streamed)
        self.assertEqual(len(streamed), 2)
        self.assertNotEqual(streamed[0], streamed[1])

    async def read_snapshot(self, messages, info=None, interrupts=()):
        agent = AsyncMock()
        agent.aget_state.return_value = SimpleNamespace(
            values={"messages": messages, "additional_info": info}, interrupts=interrupts
        )
        history = await ChatThreadService(self.session, agent).get_history(self.thread_id, 42)
        return history.model_dump(mode="json")

    async def test_legacy_null_map_uses_only_the_current_answers_sources(self):
        sources = {"ref-001": {"content": "第一条"}, "ref-002": {"content": "第二条"}}
        tool = ToolMessage(json.dumps(sources), name="query_product_clause", tool_call_id="t1")
        history = await self.read_snapshot(
            [
                HumanMessage("等待期"),
                tool,
                AIMessage("说明[ref-002]"),
                HumanMessage("免赔额"),
                AIMessage("其他说明[ref-002]"),
            ]
        )
        messages = history["messages"]
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[1]["additional_info"], {"ref-002": sources["ref-002"]})
        self.assertIsNone(messages[3]["additional_info"])

    async def test_saved_sources_take_precedence_over_tool_output(self):
        saved = {"ref-001": {"content": "已保存的来源"}}
        raw = json.dumps({"ref-001": {"content": "工具输出"}})
        tool = ToolMessage(raw, name="query_product_clause", tool_call_id="t1")
        history = await self.read_snapshot(
            [tool, AIMessage("说明[ref-001]", id="a1")], info={"a1": saved}
        )
        self.assertEqual(history["messages"][0]["additional_info"], saved)

    async def test_followups_reuse_the_matching_product_and_clause_only(self):
        products = [
            {"id": 4, "category": "medical", "name": "测试医疗险（个人版）"},
            {"id": 8, "category": "life", "name": "测试寿险", "min_premium": 1500},
        ]
        catalog = ToolMessage(
            json.dumps(products), name="query_candidate_products", tool_call_id="products"
        )

        def clause(product_id):
            refs = {"ref-001": {"product_id": product_id, "content": f"原文{product_id}"}}
            return ToolMessage(
                json.dumps(refs), name="query_product_clause", tool_call_id=str(product_id)
            )

        result = await self.read_snapshot(
            [
                HumanMessage("推荐产品"), catalog, AIMessage("测试寿险[ref-life-8]"),
                HumanMessage("确定"), AIMessage("已保存测试寿险[ref-life-8]"),
                HumanMessage("医疗险"), clause(4), AIMessage("说明[ref-001]"),
                HumanMessage("测试寿险"), AIMessage("还没查询[ref-001]"),
                HumanMessage("寿险"), clause(8), AIMessage("说明[ref-001]"),
                HumanMessage("再解释一下"), AIMessage("测试医疗险(个人版)说明[ref-001]"),
                HumanMessage("测试寿险呢"), AIMessage("说明[ref-001]"),
            ]
        )
        replies = [m for m in result["messages"] if m["role"] == "assistant"]
        for reply in replies[:2]:
            source = reply["additional_info"]["ref-life-8"]
            self.assertIn("产品资料", source["document_name"])
            self.assertIn("1500", source["content"])
        self.assertIsNone(replies[3]["additional_info"])
        self.assertIn("来源未核实", replies[3]["content"])
        self.assertEqual(replies[5]["additional_info"]["ref-001"]["content"], "原文4")
        self.assertEqual(replies[6]["additional_info"]["ref-001"]["content"], "原文8")

    async def test_ambiguous_or_invalid_results_do_not_become_citations(self):
        source = json.dumps({"ref-001": {"content": "原文"}})
        for results in ([source, source], ["没有查询到相关保险条款。"], []):
            with self.subTest(results=results):
                tools = [
                    ToolMessage(text, name="query_product_clause", tool_call_id=str(i))
                    for i, text in enumerate(results)
                ]
                history = await self.read_snapshot([*tools, AIMessage("说明[ref-001]")])
                self.assertIsNone(history["messages"][0]["additional_info"])

    async def test_history_includes_pending_confirmation(self):
        pending = {"plan": {"plan_name": "测试方案"}, "action": ["approve", "reject"]}
        history = await self.read_snapshot([], interrupts=(Interrupt(value=pending),))
        self.assertEqual(history["interrupt"], pending)
