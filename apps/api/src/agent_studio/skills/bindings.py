from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.skills.models import SkillVersion, SkillVersionPolicy
from agent_studio.tools import get_available_tools


class SkillBindingError(Exception):
    """Agent 技能绑定配置无效。"""


# 只查绑定校验需要的字段。缺可选工具允许保存，技能本身不授予工具权限。
async def validate_skill_bindings(
    session: AsyncSession,
    *,
    agent_id: UUID,
    version_ids: list[UUID],
    available_tools: frozenset[str] | None = None,
    retained: set[UUID] | None = None,
) -> None:
    if not version_ids:
        return

    if available_tools is None:
        available_tools = get_available_tools(agent_id)
    stmt = (
        select(
            SkillVersion.id.label("id"),
            SkillVersion.name.label("name"),
            SkillVersionPolicy.enabled.label("enabled"),
            SkillVersionPolicy.required_tools.label("required_tools"),
        )
        .join(
            SkillVersionPolicy,
            SkillVersionPolicy.version_id == SkillVersion.id,
        )
        .where(SkillVersion.id.in_(version_ids))
        # 固定顺序共享锁定策略，允许同时绑定，让并发停用等到草稿事务结束。
        .order_by(SkillVersionPolicy.version_id)
        .with_for_update(read=True, of=SkillVersionPolicy)
    )
    result = await session.execute(stmt)
    rows = result.mappings().all()

    found_ids = {row["id"] for row in rows}
    missing_ids = set(version_ids) - found_ids
    if missing_ids:
        raise SkillBindingError("技能版本不存在")

    seen_names: set[str] = set()
    for row in rows:
        name = row["name"]
        if name in seen_names:
            raise SkillBindingError("同一技能不能绑定多个版本")
        # 不能因旧技能失效阻止撤权。保留绑定供修复，运行目录仍按实时策略过滤。
        retained_version = retained and row["id"] in retained
        if not row["enabled"] and not retained_version:
            raise SkillBindingError(f"技能 {name} 已停用")

        missing_tools = set(row["required_tools"]) - available_tools
        if missing_tools and not retained_version:
            tool_name = sorted(missing_tools)[0]
            raise SkillBindingError(f"技能 {name} 缺少必需工具 {tool_name}")

        seen_names.add(name)
