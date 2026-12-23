from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)

from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.debug import AgentDraftNotConfiguredError
from agent_studio.agents.service import (
    AgentNotFoundError,
    AgentRevisionConflictError,
)
from agent_studio.database import get_session
from agent_studio.runtime.schemas import (
    RuntimeErrorResponse,
    SessionCreate,
    SessionRead,
    SessionPage,
    TurnPage,
)
from agent_studio.runtime.service import (
    SessionNotFoundError,
    create_session,
    list_sessions,
    list_turns,
)


router = APIRouter(
    prefix="/api/agents/{agent_id}/sessions",
    tags=["Sessions"],
)


@router.post(
    "",
    response_model=SessionRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建调试会话",
    responses={
        404: {
            "model": RuntimeErrorResponse,
            "description": "Agent 不存在或已归档",
        },
        409: {
            "model": RuntimeErrorResponse,
            "description": "版本冲突或尚未保存草稿",
        },
    },
)
async def create_session_endpoint(
    agent_id: UUID,
    body: SessionCreate,
    session: AsyncSession = Depends(get_session),
) -> SessionRead:
    try:
        return await create_session(
            session=session,
            agent_id=agent_id,
            data=body,
        )
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在或已归档",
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


@router.get(
    "",
    response_model=SessionPage,
    summary="获取会话列表",
    responses={
        404: {
            "model": RuntimeErrorResponse,
            "description": "Agent 不存在或已归档",
        },
    },
)
async def list_sessions_endpoint(
    agent_id: UUID,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    session: AsyncSession = Depends(get_session),
) -> SessionPage:
    try:
        return await list_sessions(
            session=session,
            agent_id=agent_id,
            page=page,
            page_size=page_size,
        )
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 不存在或已归档",
        ) from exc


@router.get(
    "/{session_id}/turns",
    response_model=TurnPage,
    summary="获取会话轮次历史",
    responses={
        404: {
            "model": RuntimeErrorResponse,
            "description": "会话不存在",
        },
    },
)
async def list_turns_endpoint(
    agent_id: UUID,
    session_id: UUID,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    session: AsyncSession = Depends(get_session),
) -> TurnPage:
    try:
        return await list_turns(
            session=session,
            agent_id=agent_id,
            session_id=session_id,
            page=page,
            page_size=page_size,
        )
    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在",
        ) from exc
