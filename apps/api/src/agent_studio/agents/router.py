from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.debug import (
    AgentDraftNotConfiguredError,
    prepare_debug_snapshot,
)
from agent_studio.agents.schemas import (
    AgentCreate,
    AgentDebugRequest,
    AgentDraftRead,
    AgentDraftSave,
    AgentError,
    AgentPage,
    AgentRead,
    AgentUpdate,
)
from agent_studio.agents.service import (
    AgentModelNotFoundError,
    AgentNotFoundError,
    AgentRevisionConflictError,
    create_agent,
    delete_agent,
    get_agent,
    get_agent_draft,
    list_agents,
    save_agent_draft,
    update_agent,
)
from agent_studio.chat import stream_reply
from agent_studio.chat_http import SSE_RESPONSE, sse_response
from agent_studio.database import get_session
from agent_studio.knowledge.bindings import KnowledgeBindingError
from agent_studio.mcp.bindings import MCPBindingError, list_options
from agent_studio.mcp.router import local_management
from agent_studio.mcp.schemas import MCPOptions
from agent_studio.skills.bindings import SkillBindingError

NOT_FOUND = {404: {"model": AgentError, "description": "Agent 不存在"}}
WRITE_ERRORS = {
    **NOT_FOUND,
    409: {"model": AgentError, "description": "Agent 版本冲突"},
}

# 创建 APIRouter 实例，以后这个文件里写的所有接口都自动拼接 /api/agents 为前缀
router = APIRouter(
    prefix="/api/agents",
    tags=["Agents"],
)


@router.post(
    "",
    response_model=AgentRead, # 校验返回值是否符合 AgentRead 结构
    status_code=status.HTTP_201_CREATED, # 成功返回状态码 201
    summary="创建 Agent",
)
async def create_agent_endpoint(
    body: AgentCreate, # 请求体必须符合 AgentCreate 结构
    session: AsyncSession = Depends(get_session), # 依赖注入 session
) -> AgentRead: # 返回值必须符合 AgentRead 结构
    return await create_agent(session, body) # 调用 service 层的 create_agent() 方法


@router.get(
    "",
    response_model=AgentPage,
    summary="获取 Agent 分页列表",
)
async def list_agents_endpoint(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    session: AsyncSession = Depends(get_session),
) -> AgentPage:
    return await list_agents(session, page=page, page_size=page_size)


@router.get(
    "/{agent_id}",
    response_model=AgentRead,
    summary="获取 Agent 详情",
    responses=NOT_FOUND,
)
async def get_agent_endpoint(
    agent_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> AgentRead:
    # 1. 调用 Service
    agent = await get_agent(session, agent_id)

    # 2. 判断是否存在
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在",
        )

    # 3. 返回查询结果
    return agent


@router.patch(
    "/{agent_id}",
    response_model=AgentRead,
    summary="更新 Agent",
    responses=WRITE_ERRORS,
)
async def update_agent_endpoint(
    agent_id: UUID,
    body: AgentUpdate,
    session: AsyncSession = Depends(get_session),
) -> AgentRead:
    try:
        return await update_agent(session, agent_id, body)
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在",
        ) from exc
    except AgentRevisionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent 已被其他操作修改，请刷新后重试",
        ) from exc


@router.get(
    "/{agent_id}/draft",
    response_model=AgentDraftRead,
    summary="获取 Agent 草稿",
    responses=NOT_FOUND,
)
async def get_agent_draft_endpoint(
    agent_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> AgentDraftRead:
    draft = await get_agent_draft(session, agent_id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在",
        )
    return draft


@router.get("/{agent_id}/mcp-options", summary="读取可选 MCP 工具和独立的本地权限")
async def mcp_options(agent_id: UUID, request: Request, session: AsyncSession = Depends(get_session)) -> MCPOptions:
    if not local_management(request):
        raise HTTPException(403, "仅允许本机管理 MCP 工具")
    return await list_options(session, agent_id)


# 将业务校验失败映射到草稿字段，方便编辑器区分绑定失效和修订冲突。
@router.put(
    "/{agent_id}/draft",
    response_model=AgentDraftRead,
    summary="保存 Agent 草稿",
    responses=WRITE_ERRORS,
)
async def save_agent_draft_endpoint(
    agent_id: UUID,
    body: AgentDraftSave,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AgentDraftRead:
    try:
        if "knowledge_base_ids" in body.draft.model_fields_set and not local_management(request):
            raise HTTPException(403, "仅允许本机管理知识库授权")
        if "mcp_tools" in body.draft.model_fields_set and not local_management(request):
            raise HTTPException(403, "仅允许本机管理 MCP 工具")
        return await save_agent_draft(session, agent_id, body)
    except AgentModelNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[{
                "loc": ["body", "draft", "model_key"],
                "type": "value_error",
                "msg": "模型不存在或不可用",
            }],
        ) from exc
    except (SkillBindingError, MCPBindingError, KnowledgeBindingError) as exc:
        field = "mcp_tools" if isinstance(exc, MCPBindingError) else "skills"
        if isinstance(exc, KnowledgeBindingError):
            field = "knowledge_base_ids"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[{
                "loc": ["body", "draft", field],
                "type": "value_error",
                "msg": str(exc),
            }],
        ) from exc
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在",
        ) from exc
    except AgentRevisionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent 已被其他操作修改，请刷新后重试",
        ) from exc


@router.post(
    "/{agent_id}/debug/stream",
    summary="基于 Agent 草稿进行流式调试",
    response_class=StreamingResponse,
    responses={
        200: {
            **SSE_RESPONSE,
            "headers": {
                "X-Agent-Revision": {
                    "description": "本次调试使用的草稿修订号",
                    "schema": {"type": "integer"},
                },
            },
        },
        **NOT_FOUND,
        409: {
            "model": AgentError,
            "description": "版本冲突或尚未配置草稿",
        },
        503: {
            "model": AgentError,
            "description": "草稿指定的模型不可用",
        },
    },
)
async def debug_agent_stream_endpoint(
    agent_id: UUID,
    body: AgentDebugRequest,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    try:
        snapshot = await prepare_debug_snapshot(
            session=session,
            agent_id=agent_id,
            revision=body.revision,
        )
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在",
        ) from exc
    except AgentRevisionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent 已被修改，请刷新后重试",
        ) from exc
    except AgentDraftNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请先保存 Agent 草稿",
        ) from exc
    except AgentModelNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="草稿指定的模型暂不可用",
        ) from exc

    events = stream_reply(
        question=body.question,
        model_id=snapshot.model_id,
        system_prompt=snapshot.system_prompt,
        max_tokens=snapshot.max_tokens,
    )
    return sse_response(
        events,
        headers={
            "X-Agent-Revision": str(snapshot.revision),
        },
    )


@router.delete("/{agent_id}", status_code=204, summary="永久删除智能体及会话", responses=WRITE_ERRORS)
async def delete_agent_endpoint(
    request: Request, agent_id: UUID, revision: Annotated[int, Query(ge=1)],
    db: AsyncSession = Depends(get_session),
):
    if not local_management(request):
        raise HTTPException(403, "仅允许本机删除智能体")
    try:
        await delete_agent(db, agent_id, revision)
    except AgentNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except AgentRevisionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
