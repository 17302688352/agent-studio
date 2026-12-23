from contextlib import asynccontextmanager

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
from agent_studio.models.router import router as models_router
from agent_studio.runtime.router import router as runtime_router
from agent_studio.runtime.tasks import TurnTaskManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = build_app_engine()

    app.state.session_factory = build_session_factory(engine)

    app.state.turn_task_manager = TurnTaskManager(
        app.state.session_factory
    )

    try:
        yield
    finally:
        try:
            await app.state.turn_task_manager.shutdown()
        finally:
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
