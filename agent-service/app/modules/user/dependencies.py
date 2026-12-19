from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from .schemas import UserSummary
from .service import session_user

COOKIE_NAME = "insurance_session"
COOKIE_PATH = "/api/v1"
DatabaseSession = Annotated[AsyncSession, Depends(get_session)]


def check_origin(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin")
    site = request.headers.get("sec-fetch-site")
    if (origin and origin != str(request.base_url).rstrip("/")) or (site and site != "same-origin"):
        raise HTTPException(403, "不允许跨站请求")


async def current_user(
    request: Request, session: DatabaseSession, _: Annotated[None, Depends(check_origin)],
) -> UserSummary:
    return await session_user(session, request.cookies.get(COOKIE_NAME))


CurrentUser = Annotated[UserSummary, Depends(current_user)]
