from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.modules.user.dependencies import CurrentUser, DatabaseSession
from .schemas import ChatRequest
from .service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["与AI对话接口"])


async def open_chat(
    request: Request, data: ChatRequest, user: CurrentUser, session: DatabaseSession,
) -> AsyncIterator[ServerSentEvent]:
    # 在发送 SSE 响应头之前完成归属检查，保证无权限时返回 HTTP 404。
    service = ChatService(session, request.app.state.agent)
    async with session.begin():
        return await service.chat_stream(user.id, data)


@router.post("", response_class=EventSourceResponse)
async def chat(
    stream: Annotated[AsyncIterator[ServerSentEvent], Depends(open_chat)],
):
    async for sse in stream:
        yield sse
