from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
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
    SessionPage,
    SessionRead,
    TurnCreate,
    TurnPage,
    TurnRead,
)
from agent_studio.runtime.service import (
    ActiveTurnExistsError,
    SessionNotFoundError,
    TurnRequestConflictError,
    create_session,
    create_turn,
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


@router.post(
    "/{session_id}/turns",
    response_model=TurnRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建会话轮次",
    responses={
        200: {
            "model": TurnRead,
            "description": "幂等请求，返回已有轮次",
        },
        404: {
            "model": RuntimeErrorResponse,
            "description": "智能体或会话不存在",
        },
        409: {
            "model": RuntimeErrorResponse,
            "description": "请求冲突、配置变更或已有活跃轮次",
        },
    },
)
async def create_turn_endpoint(
    agent_id: UUID,
    session_id: UUID,
    body: TurnCreate,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TurnRead:
    try:
        turn, created = await create_turn(
            session=session,
            agent_id=agent_id,
            session_id=session_id,
            data=body,
        )

        if not created:
            response.status_code = status.HTTP_200_OK
        else:
            request.app.state.turn_task_manager.submit(
                agent_id=agent_id,
                turn_id=turn.id,
            )

        return turn
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="智能体不存在或已归档",
        ) from exc
    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="会话不存在",
        ) from exc
    except AgentRevisionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="智能体配置已更新，请创建新会话",
        ) from exc
    except AgentDraftNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请先保存智能体草稿",
        ) from exc
    except TurnRequestConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请求标识已被用于其他问题",
        ) from exc
    except ActiveTurnExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="当前会话已有任务正在执行",
        ) from exc
