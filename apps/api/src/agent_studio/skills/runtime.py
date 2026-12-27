import asyncio
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_studio.agents.schemas import AgentSkillBinding
from agent_studio.skills.models import (
    SkillVersion,
    SkillVersionPolicy,
)
from agent_studio.skills.schemas import (
    ReadSkillArgs,
    ReadSkillResourceArgs,
)
from agent_studio.tools.registry import ToolExecutionError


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


# 每个 Turn 独立创建，激活状态和已读资源只在本轮内共享。
class SkillRuntime:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        catalog: dict[str, SkillCatalogEntry],
    ) -> None:
        self._session_factory = session_factory
        self._catalog = catalog

        self._activated: set[UUID] = set()

        self._loaded_resources: set[tuple[UUID, str]] = set()

        self._lock = asyncio.Lock()

    # 仅从本轮目录解析固定版本，拒绝时不把模型输入写进步骤摘要。
    def _get_entry(
        self,
        name: str,
    ) -> SkillCatalogEntry:
        entry = self._catalog.get(name)
        if entry is None:
            raise ToolExecutionError("TOOL_FORBIDDEN", "技能不存在或未开放")
        return entry

    # 首次激活时复查启用状态，读取成功后才标记，避免并发重复注入。
    async def read_skill(
        self,
        args: ReadSkillArgs,
    ) -> dict[str, object]:
        entry = self._get_entry(args.name)

        async with self._lock:
            if entry.version_id in self._activated:
                return {
                    "name": entry.name,
                    "version": entry.version,
                    "already_loaded": True,
                }
            stmt = (
                select(SkillVersion.instructions)
                .join(
                    SkillVersionPolicy,
                    SkillVersionPolicy.version_id == SkillVersion.id,
                )
                .where(
                    SkillVersion.id == entry.version_id,
                    SkillVersionPolicy.enabled.is_(True),
                )
            )
            async with self._session_factory() as session:
                instructions = await session.scalar(stmt)

            if instructions is None:
                raise ToolExecutionError(
                    "TOOL_FORBIDDEN", "当前技能版本不可用"
                )

            self._activated.add(entry.version_id)
            return {
                "name": entry.name,
                "version": entry.version,
                "already_loaded": False,
                "instructions": instructions,
            }

    # 资源只从已激活的技能版本快照读取，不访问磁盘。
    async def read_skill_resource(
        self,
        args: ReadSkillResourceArgs,
    ) -> dict[str, object]:
        entry = self._get_entry(args.name)

        async with self._lock:
            # 与正文读取共用本轮锁，等待正在进行的激活，并避免并发重复读取。
            if entry.version_id not in self._activated:
                raise ToolExecutionError(
                    "TOOL_FORBIDDEN",
                    "请先读取技能正文，再读取引用资源",
                )

            resource_key = (entry.version_id, args.path)
            if resource_key in self._loaded_resources:
                return {
                    "name": entry.name,
                    "version": entry.version,
                    "path": args.path,
                    "already_loaded": True,
                }

            # 把路径作为完整的 JSONB 键，只取对应文本，并重新检查版本是否启用。
            stmt = (
                select(SkillVersion.resources[args.path].as_string())
                .join(
                    SkillVersionPolicy,
                    SkillVersionPolicy.version_id == SkillVersion.id,
                )
                .where(
                    SkillVersion.id == entry.version_id,
                    SkillVersionPolicy.enabled.is_(True),
                )
            )
            async with self._session_factory() as session:
                resource_content = await session.scalar(stmt)

            if resource_content is None:
                raise ToolExecutionError(
                    "TOOL_DATA_NOT_FOUND",
                    "资源不可用，请检查技能正文中的引用和版本状态",
                )

            # 只有成功读到资源才记为已读，查询未命中可以重试。
            self._loaded_resources.add(resource_key)
            return {
                "name": entry.name,
                "version": entry.version,
                "path": args.path,
                "already_loaded": False,
                "content": resource_content,
            }
