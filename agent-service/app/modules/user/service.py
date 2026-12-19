import hashlib
import secrets
from datetime import timedelta

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import User, UserSession
from .schemas import LoginRequest, RegisterRequest, UserSummary

SESSION_TTL = timedelta(days=7)
passwords = PasswordHash.recommended()
_DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def register(session: AsyncSession, data: RegisterRequest) -> User:
    hashed = await run_in_threadpool(passwords.hash, data.password.get_secret_value())
    # 由数据库唯一约束处理并发注册，避免先查后写的竞态。
    user = await session.scalar(
        insert(User)
        .values(username=data.username, email=data.email, password_hash=hashed)
        .on_conflict_do_nothing()
        .returning(User)
    )
    if user is None:
        raise HTTPException(409, "用户名或邮箱已被注册")
    return user


async def login(session: AsyncSession, data: LoginRequest) -> User:
    account = data.username
    condition = User.email == account.lower() if "@" in account else User.username == account
    user = await session.scalar(select(User).where(condition))
    hashed = user.password_hash if user else _DUMMY_HASH
    try:
        valid = await run_in_threadpool(passwords.verify, data.password.get_secret_value(), hashed)
    except (UnknownHashError, HashVerificationError):
        # 初始化数据中的旧演示密码不能作为有效凭据。
        valid = False
    if not valid or user is None or user.status != "active":
        raise HTTPException(401, "用户名、邮箱或密码错误")
    return user


async def create_session(session: AsyncSession, user: User, previous: str | None) -> str:
    if previous:
        await revoke_session(session, previous)
    await session.execute(delete(UserSession).where(UserSession.expires_at <= func.now()))
    token = secrets.token_urlsafe(32)
    session.add(UserSession(
        token_hash=token_hash(token), user_id=user.id, expires_at=func.now() + SESSION_TTL,
    ))
    return token


async def revoke_session(session: AsyncSession, token: str) -> None:
    await session.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))


async def session_user(session: AsyncSession, token: str | None) -> UserSummary:
    if token:
        # 在业务服务开启自己的事务前结束认证查询，避免占用流式响应的连接。
        async with session.begin():
            user = await session.scalar(
                select(User).join(UserSession).where(
                    UserSession.token_hash == token_hash(token),
                    UserSession.expires_at > func.now(),
                    User.status == "active",
                )
            )
            if user:
                return UserSummary.model_validate(user)
    raise HTTPException(401, "请先登录或重新登录")
