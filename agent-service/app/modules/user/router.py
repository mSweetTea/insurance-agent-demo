from fastapi import APIRouter, Depends, Request, Response

from app.core.config import settings
from . import service
from .dependencies import COOKIE_NAME, COOKIE_PATH, CurrentUser, DatabaseSession, check_origin
from .schemas import AuthSession, LoginRequest, RegisterRequest, UserSummary

router = APIRouter(prefix="/api/v1/auth", tags=["用户认证"], dependencies=[Depends(check_origin)])


async def authenticate(
    data: RegisterRequest | LoginRequest, request: Request, response: Response, session: DatabaseSession,
) -> AuthSession:
    async with session.begin():
        if isinstance(data, RegisterRequest):
            user = await service.register(session, data)
        else:
            user = await service.login(session, data)
        token = await service.create_session(session, user, request.cookies.get(COOKIE_NAME))
        summary = UserSummary.model_validate(user)

    response.set_cookie(
        COOKIE_NAME, token, path=COOKIE_PATH, max_age=int(service.SESSION_TTL.total_seconds()),
        httponly=True, secure=settings.app.cookie_secure or request.url.scheme == "https",
        samesite="lax",
    )
    return AuthSession(user=summary)


@router.post("/register", status_code=201)
async def register(data: RegisterRequest, request: Request, response: Response, session: DatabaseSession) -> AuthSession:
    return await authenticate(data, request, response, session)


@router.post("/login")
async def login(data: LoginRequest, request: Request, response: Response, session: DatabaseSession) -> AuthSession:
    return await authenticate(data, request, response, session)


@router.get("/me")
async def me(user: CurrentUser) -> AuthSession:
    return AuthSession(user=user)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, session: DatabaseSession) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        async with session.begin():
            await service.revoke_session(session, token)
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH, httponly=True, samesite="lax")
