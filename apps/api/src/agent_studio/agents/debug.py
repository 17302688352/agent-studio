from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.schemas import AgentSkillBinding
from agent_studio.agents.service import (
    AgentModelNotFoundError,
    AgentNotFoundError,
    AgentRevisionConflictError,
    get_agent_draft,
)
from agent_studio.models.service import get_model_option
from agent_studio.mcp.schemas import MCPBinding
from agent_studio.runtime.harness import ExecutionLimits


class AgentDraftNotConfiguredError(Exception):
    pass


@dataclass(frozen=True)
class AgentDebugSnapshot:
    agent_id: UUID
    revision: int
    model_id: str
    system_prompt: str
    max_tokens: int
    limits: ExecutionLimits
    skills: tuple[AgentSkillBinding, ...] = ()
    mcp_tools: tuple[MCPBinding, ...] = ()


# 固定同一修订的模型、提示词、执行限制和技能绑定，构建目录时再检查可用性。
async def prepare_debug_snapshot(
    session: AsyncSession,
    agent_id: UUID,
    revision: int,
) -> AgentDebugSnapshot:
    # 事务只覆盖草稿读取与校验，模型请求期间不占用数据库连接。
    async with session.begin():
        result = await get_agent_draft(session, agent_id)

        if result is None:
            raise AgentNotFoundError("Agent 不存在或已归档")

        if result.revision != revision:
            raise AgentRevisionConflictError("Agent 版本冲突，请刷新后重试")

        if result.draft is None:
            raise AgentDraftNotConfiguredError("Agent 尚未保存草稿")
        draft = result.draft

    model_option = get_model_option(draft.model_key)

    if model_option is None:
        raise AgentModelNotFoundError("模型不存在或不可用")

    return AgentDebugSnapshot(
        agent_id=agent_id,
        revision=revision,
        model_id=model_option.name,
        system_prompt=draft.system_prompt,
        max_tokens=draft.max_tokens,
        limits=draft.limits,
        skills=tuple(draft.skills),
        mcp_tools=tuple(draft.mcp_tools),
    )
