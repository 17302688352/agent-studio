from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.agents.schemas import AgentCreate, AgentRead


async def create_agent(
    session: AsyncSession,
    data: AgentCreate,
) -> AgentRead:
    async with session.begin():
        # 1. 使用 data 创建 Agent ORM 对象
        agent = Agent(
            name=data.name,
            description=data.description,
        )

        # 2. 添加到 session
        session.add(agent)

        # 3. 执行 flush，获取数据库生成的字段
        await session.flush()

        # 4. 将 ORM 对象转换为 AgentRead
        result = AgentRead.model_validate(agent)

    # 5. 返回创建结果
    return result
