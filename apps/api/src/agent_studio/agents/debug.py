from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.service import (
    AgentModelNotFoundError,
    AgentNotFoundError,
    AgentRevisionConflictError,
    get_agent_draft,
)
from agent_studio.models.service import get_model_option


class AgentDraftNotConfiguredError(Exception):
    pass


@dataclass(frozen=True)
class AgentDebugSnapshot:
    agent_id: UUID
    revision: int
    model_id: str
    system_prompt: str
    max_tokens: int


async def prepare_debug_snapshot(
    session: AsyncSession,
    agent_id: UUID,
    revision: int,
) -> AgentDebugSnapshot:

    # 1. 开启一个短事务
    async with session.begin():
        # 2. 调用 get_agent_draft 查询草稿
        result = await get_agent_draft(session, agent_id)

        # 3. 判断 Agent 是否存在
        if result is None:
            raise AgentNotFoundError("Agent 不存在或已归档")

        # 4. 判断 revision 是否一致
        if result.revision != revision:
            raise AgentRevisionConflictError("Agent 版本冲突，请刷新后重试")

        # 5. 判断是否已经配置草稿
        if result.draft is None:
            raise AgentDraftNotConfiguredError("Agent 尚未保存草稿")
        draft = result.draft

    # 6. 解析模型配置
    model_option = get_model_option(draft.model_key)

    # 7. 判断模型是否可用
    if model_option is None:
        raise AgentModelNotFoundError("模型不存在或不可用")

    # 8. 构造并返回 AgentDebugSnapshot
    return AgentDebugSnapshot(
        agent_id=agent_id,
        revision=revision,
        model_id=model_option.name,
        system_prompt=draft.system_prompt,
        max_tokens=draft.max_tokens,
    )
