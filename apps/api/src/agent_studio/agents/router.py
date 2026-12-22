from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.schemas import AgentCreate, AgentPage, AgentRead
from agent_studio.agents.service import create_agent, get_agent, list_agents
from agent_studio.database import get_session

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
