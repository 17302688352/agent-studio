from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.skills.models import SkillVersion, SkillVersionPolicy


class SkillBindingError(Exception):
    """Agent 技能绑定配置无效。"""


# 编辑草稿允许暂缺工具。批量回退传入实际可用集合，避免误切到不可用的版本。
async def validate_skill_bindings(
    session: AsyncSession,
    *,
    version_ids: list[UUID],
    available_tools: frozenset[str] | None = None,
    retained: set[UUID] | None = None,
) -> None:
    if not version_ids:
        return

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
        .where(SkillVersion.id.in_(version_ids), SkillVersion.deleted_at.is_(None))
        # 固定顺序共享锁定策略，允许同时绑定，让并发停用等到草稿事务结束。
        .order_by(SkillVersionPolicy.version_id)
        .with_for_update(read=True, of=(SkillVersion, SkillVersionPolicy))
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

        if available_tools is not None:
            missing = set(row["required_tools"]) - available_tools
            if missing:
                raise SkillBindingError(f"技能 {name} 缺少必需工具 {min(missing)}")

        seen_names.add(name)
