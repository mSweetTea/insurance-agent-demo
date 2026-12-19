from collections.abc import AsyncIterator

from fastapi.sse import ServerSentEvent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.stream import CustomTransformer
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.citations import CitationSources, CitationStream
from app.core.logging import get_logger
from app.modules.chat.schemas import ChatRequest
from app.modules.chat_threads.exceptions import ChatThreadNotFoundError
from app.modules.chat_threads.repository import ChatThreadRepository

logger = get_logger(__name__)


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def chat_stream(
        self,
        user_id: int,
        request: ChatRequest,
    ) -> AsyncIterator[ServerSentEvent]:
        # 1.校验会话是否属于当前用户
        thread = await self.repository.find_owned(
            request.thread_id,
            user_id,
        )
        if thread is None:
            raise ChatThreadNotFoundError

        return self._stream(user_id, request)

    async def _stream(
        self, user_id: int, request: ChatRequest,
    ) -> AsyncIterator[ServerSentEvent]:
        # 2.校验通过后，调用Agent

        # 2.1.准备Agent输入
        if request.decision:
            _input = Command(resume=request.decision)
        else:
            _input = {"messages": [HumanMessage(content=request.message)]}

        config = {"configurable": {"thread_id": str(request.thread_id)}}

        # 2.2.使用v3协议获取异步事件流
        stream = await self.agent.astream_events(
            _input,
            config,
            version="v3",
            transformers=[CustomTransformer],
            context={"user_id": user_id},
        )

        sources = CitationSources()
        citations = CitationStream(sources)
        history_loaded = False
        message_id: str | None = None
        extra_info = {}

        async for event in stream:
            method = event["method"]
            params = event["params"]
            # 主图的首个状态包含会话历史。只加载一次，避免把子图回放当作新的检索。
            if method == "values" and not params.get("namespace") and not history_loaded:
                for message in params["data"].get("messages", []):
                    sources.observe(message)
                history_loaded = True
            elif method == "custom":
                data = params["data"]
                if isinstance(data, dict) and data.get("type") == "additional_info":
                    info = data.get("data") or {}
                    if data.get("kind") == "products":
                        sources.products.update(info)
                    elif not info or any(key.startswith("ref-") for key in info):
                        sources.add_clauses(info)
                    else:
                        extra_info.update(info)
                        yield ServerSentEvent(data=info, event="additional_info")
            elif method == "messages":
                data = params["data"][0]
                if isinstance(data, AIMessage):
                    message_id = data.id
                    text, final = data.text, True
                elif isinstance(data, dict) and data.get("event") == "message-start":
                    message_id = data.get("id")
                    continue
                elif isinstance(data, dict):
                    text = (data.get("delta") or {}).get("text", "")
                    final = data.get("event") == "message-finish"
                    if not text and not final:
                        continue
                else:
                    continue

                text, info = citations.feed(text, message_id, final=final)
                if info:
                    yield ServerSentEvent(data=info, event="additional_info")
                if text:
                    yield ServerSentEvent(data=text, event="message")

        interrupts = await stream.interrupts()
        for item in interrupts:
            yield ServerSentEvent(data=item.value, event="interrupt")

        # 中断时保留原检查点，以便用户确认后能继续执行保存方案的工具。
        if extra_info and message_id:
            citations.by_message.setdefault(message_id, {}).update(extra_info)
        if citations.by_message and not interrupts:
            await self.agent.aupdate_state(config, {"additional_info": citations.by_message})
        # 2.6.返回结束标识
        yield ServerSentEvent(data="[DONE]", event="done")
