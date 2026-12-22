from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.schemas import (
    AgentArchive,
    AgentCreate,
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
    archive_agent,
    create_agent,
    get_agent,
    get_agent_draft,
    list_agents,
    save_agent_draft,
    update_agent,
)
from agent_studio.database import get_session

NOT_FOUND = {404: {"model": AgentError, "description": "Agent 不存在或已归档"}}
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


@router.post(
    "/{agent_id}/archive",
    response_model=AgentRead,
    summary="归档 Agent",
    responses=WRITE_ERRORS,
)
async def archive_agent_endpoint(
    agent_id: UUID,
    body: AgentArchive,
    session: AsyncSession = Depends(get_session),
) -> AgentRead:
    try:
        return await archive_agent(session, agent_id, body)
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


@router.put(
    "/{agent_id}/draft",
    response_model=AgentDraftRead,
    summary="保存 Agent 草稿",
    responses=WRITE_ERRORS,
)
async def save_agent_draft_endpoint(
    agent_id: UUID,
    body: AgentDraftSave,
    session: AsyncSession = Depends(get_session),
) -> AgentDraftRead:
    try:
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
