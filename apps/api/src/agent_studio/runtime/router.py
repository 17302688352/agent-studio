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
from fastapi.responses import StreamingResponse

from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.debug import AgentDraftNotConfiguredError
from agent_studio.agents.service import (
    AgentNotFoundError,
    AgentRevisionConflictError,
)
from agent_studio.database import get_session
from agent_studio.chat_http import SSE_RESPONSE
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
    TurnNotFoundError,
    TurnRequestConflictError,
    create_session,
    create_turn,
    finish_turn,
    get_turn,
    list_sessions,
    list_turns,
)
from agent_studio.runtime.streaming import stream_turn_events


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


@router.get(
    "/{session_id}/turns/{turn_id}/events",
    response_class=StreamingResponse,
    summary="订阅任务执行事件",
    responses={
        200: SSE_RESPONSE,
        404: {
            "model": RuntimeErrorResponse,
            "description": "任务不存在",
        },
    },
)
async def subscribe_turn_events_endpoint(
    agent_id: UUID,
    session_id: UUID,
    turn_id: UUID,
    request: Request,
    after: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    try:
        await get_turn(
            session,
            agent_id=agent_id,
            session_id=session_id,
            turn_id=turn_id,
        )
    except TurnNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在",
        ) from exc

    return StreamingResponse(
        stream_turn_events(
            request.app.state.session_factory,
            turn_id=turn_id,
            after=after,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/{session_id}/turns/{turn_id}/cancel",
    response_model=TurnRead,
    summary="取消任务执行",
    responses={
        404: {
            "model": RuntimeErrorResponse,
            "description": "任务不存在",
        },
    },
)
async def cancel_turn_endpoint(
    agent_id: UUID,
    session_id: UUID,
    turn_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> TurnRead:
    try:
        await get_turn(
            session,
            agent_id=agent_id,
            session_id=session_id,
            turn_id=turn_id,
        )
        cancelled = await finish_turn(
            session,
            turn_id,
            status="cancelled",
        )
        if cancelled is not None:
            request.app.state.turn_task_manager.cancel(turn_id)
            return cancelled

        return await get_turn(
            session,
            agent_id=agent_id,
            session_id=session_id,
            turn_id=turn_id,
        )
    except TurnNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在",
        ) from exc
