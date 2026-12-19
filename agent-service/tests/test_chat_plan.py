from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import RouteResult
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import ChatService
from app.modules.chat_threads.exceptions import ChatThreadNotFoundError
from app.modules.insurance_plan.schemas import InsurancePlanCreate, PlanResponse


class PlanModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


class ChatPlanTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                "os.environ", APP_NAME="test", DEEPSEEK_API_KEY="test", MINERU_TOKEN="test"
            )
        )
        from app.agents.orchestrator import init_insurance_orchestrator, intent_router

        plan = {
            "plan_name": "测试方案",
            "items": [{"product_id": 17, "product_name": "测试产品", "category": "medical"}],
        }
        self.plan = InsurancePlanCreate.model_validate(plan)
        call = {"name": "save_insurance_plan", "args": {"plan": plan}, "id": "save"}
        model = PlanModel(
            responses=[
                AIMessage(content="", tool_calls=[call]),
                AIMessage(content="处理完成"),
            ]
        )
        route = RouteResult(intent="recommendation_plan", reason="保存方案")
        self.enterContext(patch.object(intent_router, "route", return_value=route))
        self.enterContext(
            patch("app.agents.insurance_advisor.init_chat_model", return_value=model)
        )
        self.enterContext(patch("app.modules.chat.service.logger"))
        self.enterContext(patch("app.agents.tools.AsyncSessionFactory"))
        saved = PlanResponse(id=uuid4(), plan_name="测试方案", status="uninsured", items=[])
        self.create_plan = self.enterContext(
            patch("app.agents.tools.InsurancePlanService.create_plan", return_value=saved)
        )
        self.thread_id = uuid4()
        agent = init_insurance_orchestrator(InMemorySaver())
        self.service = ChatService(AsyncMock(spec=AsyncSession), agent)
        self.find_owned = self.enterContext(
            patch.object(self.service.repository, "find_owned", return_value=object())
        )

    async def chat(self, user_id=42, **data):
        request = ChatRequest(thread_id=self.thread_id, **data)
        return [sse.event async for sse in await self.service.chat_stream(user_id, request)]

    async def asyncSetUp(self):
        events = await self.chat(message="保存方案")
        self.assertIn("interrupt", events)
        self.create_plan.assert_not_awaited()

    async def test_approval_uses_thread_owner(self):
        events = await self.chat(decision={"action": "approve", "user_id": 999})
        self.create_plan.assert_awaited_once_with(user_id=42, data=self.plan)
        self.assertIn("additional_info", events)
        self.assertEqual(events[-1], "done")

    async def test_rejection_skips_save(self):
        events = await self.chat(decision={"action": "reject"})
        self.create_plan.assert_not_awaited()
        self.assertEqual(events[-1], "done")

    async def test_other_user_cannot_resume(self):
        self.find_owned.return_value = None
        with self.assertRaises(ChatThreadNotFoundError):
            await self.chat(user_id=999, decision={"action": "approve"})
        self.find_owned.assert_awaited_with(self.thread_id, 999)
        self.create_plan.assert_not_awaited()
