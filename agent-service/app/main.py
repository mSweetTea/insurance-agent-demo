from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.exceptions import ApplicationError
import uvicorn
import sys


# 初始化日志系统
configure_logging(settings.logging.level)
logger = get_logger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"【{settings.app.name}】应用启动中...")
    from app.infra.database import check_database, close_database, engine
    from app.modules.user.models import UserSession
    from app.infra.checkpointer import init_checkpointer, close_checkpointer
    from app.agents.orchestrator import init_insurance_orchestrator
    from app.rag import close_rag
    
    try:
        await check_database()
        # 兼容已初始化的数据卷，只补登录会话表，保留已有用户及聊天数据。
        async with engine.begin() as connection:
            await connection.run_sync(UserSession.__table__.create, checkfirst=True)
        checkpointer = await init_checkpointer()
        app.state.agent = init_insurance_orchestrator(checkpointer)
        yield
    finally:
        logger.info("应用关闭中... ")
        close_rag()

        await close_database()
        await close_checkpointer()


app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)

from app.modules.product.router import router as product_router
# 创建 app 后注册路由
app.include_router(product_router)

from app.modules.chat_threads.router import router as chat_thread_router
app.include_router(chat_thread_router)

from app.modules.chat.router import router as chat_router
app.include_router(chat_router)

from app.modules.user.router import router as auth_router
from app.modules.insurance_plan.router import router as plan_router

app.include_router(auth_router)
app.include_router(plan_router)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/v1/auth/"):
        # FastAPI 默认校验错误包含原始输入，认证接口不得回显密码。
        return JSONResponse(status_code=422, content={"message": "请检查用户名、邮箱和密码格式"})
    return await request_validation_exception_handler(request, exc)


@app.get("/health", summary="健康检测接口")
async def health_check() -> dict[str, str]:
    logger.info("执行健康检查")
    return {"status": "ok"}

# 统一处理异常信息，发现是ChatThreadNotFoundError，返回对应的错误状态码和错误信息
@app.exception_handler(ApplicationError)
def handle_exception(request: Request, exc: ApplicationError):
    logger.error(f"处理异常, 请求路径: {request.url}, 异常信息: {exc}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.message
        }
    )


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
    )
