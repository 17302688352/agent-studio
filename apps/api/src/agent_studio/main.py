import logging
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from agent_studio.agents.router import router as agents_router
from agent_studio.chat import ChatRequest, ChatResponse, generate_reply, stream_reply
from agent_studio.chat_http import (
    MODEL_ERROR_RESPONSES,
    SSE_RESPONSE,
    ModelErrorDetail,
    ModelErrorResponse,
    sse_response,
)
from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.exceptions import ModelError
from agent_studio.knowledge.ingest import KnowledgeNotFound, RevisionConflict
from agent_studio.knowledge.router import router as knowledge_router
from agent_studio.mcp.router import router as mcp_router
from agent_studio.models.router import router as models_router
from agent_studio.runtime.router import router as runtime_router
from agent_studio.runtime.service import interrupt_stale_turns
from agent_studio.runtime.tasks import TurnTaskManager
from agent_studio.skills.router import router as skills_router

logger = logging.getLogger(__name__)


# 单进程独占任务时，先处理上次退出遗留的轮次，再接受新请求。
@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = build_app_engine()

    app.state.session_factory = build_session_factory(engine)

    app.state.turn_task_manager = TurnTaskManager(app.state.session_factory)

    try:
        async with app.state.session_factory() as session:
            count = await interrupt_stale_turns(session)

        if count:
            logger.warning(
                "服务重启，已将 %d 个遗留任务标记为中断",
                count,
            )

        async with httpx2.AsyncClient() as client:
            app.state.embedding_client = client
            app.state.knowledge_ingestor = None
            yield
    finally:
        # shutdown 还需要写入终态，必须在释放连接池之前执行。
        try:
            await app.state.turn_task_manager.shutdown()
        finally:
            # 每个 MCP 调用自行关闭连接，等待 Turn 结束后再释放数据库连接池。
            await engine.dispose()


app = FastAPI(
    title="Agent Studio API",
    description="Agent Studio 后端服务",
    version="0.1.0",
    lifespan=lifespan,
)

# 创建 FastAPI 实例之后注册路由
app.include_router(agents_router)
app.include_router(models_router)
app.include_router(runtime_router)
app.include_router(skills_router)
app.include_router(mcp_router)
app.include_router(knowledge_router)


@app.exception_handler(KnowledgeNotFound)
@app.exception_handler(RevisionConflict)
async def knowledge_error_handler(request: Request, exc: KnowledgeNotFound | RevisionConflict):
    return JSONResponse(
        status_code=404 if isinstance(exc, KnowledgeNotFound) else 409, content={"detail": str(exc)}
    )


@app.exception_handler(ModelError)
async def model_error_handler(
    request: Request,
    exc: ModelError,
) -> JSONResponse:
    # 1. 从异常中获取业务错误码
    code = exc.code

    # 2. 从映射表查找 HTTP 状态码和提示信息，未找到时使用 MODEL_ERROR 通用配置
    status_code, message = MODEL_ERROR_RESPONSES.get(
        code,
        MODEL_ERROR_RESPONSES["MODEL_ERROR"],
    )

    body = ModelErrorResponse(detail=ModelErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


@app.get("/", tags=["System"], summary="获取服务信息")
async def root() -> dict[str, str]:
    return {"name": app.title, "version": app.version}


@app.get("/health", tags=["System"], summary="服务存活检查")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/api/chat",
    tags=["Chat"],
    summary="发送单轮对话",
    responses={
        502: {"model": ModelErrorResponse, "description": "上游请求失败或模型响应无效"},
        503: {"model": ModelErrorResponse, "description": "模型服务限流、不可用或配置异常"},
        504: {"model": ModelErrorResponse, "description": "模型调用超时"},
    },
)
async def chat(body: ChatRequest) -> ChatResponse:
    return await generate_reply(body.question)


@app.post(
    "/api/chat/stream",
    tags=["Chat"],
    summary="发送流式对话",
    response_class=StreamingResponse,
    responses={200: SSE_RESPONSE},
)
async def chat_stream(body: ChatRequest) -> StreamingResponse:
    return sse_response(stream_reply(body.question))
