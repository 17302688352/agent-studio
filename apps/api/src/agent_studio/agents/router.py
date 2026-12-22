from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.schemas import AgentCreate, AgentRead
from agent_studio.agents.service import create_agent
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
