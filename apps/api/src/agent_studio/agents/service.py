from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.agents.schemas import AgentCreate, AgentPage, AgentRead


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


async def get_agent(
    session: AsyncSession,
    agent_id: UUID,
) -> AgentRead | None:
    # 1. 根据主键查询 Agent
    agent = await session.get(Agent, agent_id)

    # 2. 不存在时返回 None
    if agent is None:
        return None

    # 3. 转换为 AgentRead 并返回
    return AgentRead.model_validate(agent)


async def list_agents(
    session: AsyncSession,
    page: int,
    page_size: int,
) -> AgentPage:
    # 1. 计算 offset
    offset = (page - 1) * page_size

    # 2. 构建总数查询
    count_stmt = select(func.count()).select_from(Agent)

    # 3. 获取 total
    total = await session.scalar(count_stmt) or 0

    # 4. 构建分页查询
    stmt = (
        select(Agent)
        .order_by(Agent.created_at.desc(), Agent.id.desc())
        .offset(offset)
        .limit(page_size)
    )

    # 5. 获取当前页 Agent 数据
    result = await session.scalars(stmt)
    agents = result.all()

    # 6. 转换为 AgentRead 列表
    items = [AgentRead.model_validate(agent) for agent in agents]

    # 7. 返回 AgentPage
    return AgentPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
