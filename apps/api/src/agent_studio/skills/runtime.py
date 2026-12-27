from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.schemas import AgentSkillBinding
from agent_studio.skills.models import (
    SkillVersion,
    SkillVersionPolicy,
)


# 目录只保留发现和定位版本所需的元数据，正文和资源在命中后再查。
@dataclass(frozen=True)
class SkillCatalogEntry:
    version_id: UUID
    name: str
    version: str
    description: str
    preload: bool


# 批量筛选本轮可用的绑定，停用或缺少必需工具的版本不进入目录。
async def load_skill_catalog(
    session: AsyncSession,
    *,
    bindings: tuple[AgentSkillBinding, ...],
    available_tools: frozenset[str],
) -> dict[str, SkillCatalogEntry]:
    if not bindings:
        return {}

    version_ids = [binding.version_id for binding in bindings]
    stmt = (
        select(
            SkillVersion.id.label("id"),
            SkillVersion.name.label("name"),
            SkillVersion.version.label("version"),
            SkillVersion.description.label("description"),
            SkillVersionPolicy.required_tools.label("required_tools"),
        )
        .join(
            SkillVersionPolicy,
            SkillVersionPolicy.version_id == SkillVersion.id,
        )
        .where(
            SkillVersion.id.in_(version_ids),
            SkillVersionPolicy.enabled.is_(True),
        )
    )
    async with session.begin():
        result = await session.execute(stmt)
        rows = result.mappings().all()

    # SQL 的 IN 不保证返回顺序，按版本建立索引后再按草稿顺序组装。
    versions = {row["id"]: row for row in rows}
    catalog: dict[str, SkillCatalogEntry] = {}
    for binding in bindings:
        row = versions.get(binding.version_id)
        if row is None:
            continue
        if set(row["required_tools"]) - available_tools:
            continue

        catalog[row["name"]] = SkillCatalogEntry(
            version_id=row["id"],
            name=row["name"],
            version=row["version"],
            description=row["description"],
            preload=binding.preload,
        )

    return catalog
