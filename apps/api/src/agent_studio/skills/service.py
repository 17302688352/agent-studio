import asyncio
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.agents.service import AgentNotFoundError
from agent_studio.config import API_DIR
from agent_studio.mcp.models import MCPServerRecord, MCPToolRecord
from agent_studio.skills.models import SkillVersion, SkillVersionPolicy
from agent_studio.skills.resources import load_skill_package
from agent_studio.skills.schemas import (
    SkillDependencyCheck, SkillToolOption,
    SkillPackage,
    SkillVersionDetail,
    SkillVersionImport,
    SkillVersionPage,
    SkillVersionPolicyRead,
    SkillVersionSummary,
)
from agent_studio.tools import build_tool_registry, get_available_tools


class SkillVersionConflictError(Exception):
    """相同名称和版本的技能已经存在。"""


class SkillPackageImportError(Exception):
    """技能目录不存在或技能包内容无效。"""


# 预览时合并不可变的版本内容与当前启用状态，停用后仍可查看原文。
def _version_detail(version: SkillVersion, policy: SkillVersionPolicy) -> SkillVersionDetail:
    return SkillVersionDetail(
        id=version.id,
        origin=version.origin,
        name=version.name,
        version=version.version,
        description=version.description,
        instructions=version.instructions,
        resources=version.resources,
        created_at=version.created_at,
        enabled=policy.enabled,
        required_tools=policy.required_tools,
        optional_tools=policy.optional_tools,
    )


# 版本和策略在同一事务内写入，任意一步失败都会回滚。
async def create_skill_version(
    session: AsyncSession,
    package: SkillPackage,
    *,
    required_tools: list[str],
    optional_tools: list[str],
) -> SkillVersionDetail:
    async with session.begin():
        return await insert_version(session, package, required_tools, optional_tools)


# 事务由导入或发布入口持有，让版本、策略和草稿状态一起提交。
async def insert_version(
    session: AsyncSession, package: SkillPackage,
    required_tools: list[str], optional_tools: list[str], origin: str = "directory",
) -> SkillVersionDetail:
    # 联合唯一约束裁决并发导入，冲突时不覆盖旧快照，也不会返回新行。
    stmt = (
        insert(SkillVersion)
        .values(
            name=package.name,
            origin=origin,
            version=package.metadata.version,
            description=package.description,
            instructions=package.instructions,
            resources=package.resources,
        )
        .on_conflict_do_nothing(index_elements=[SkillVersion.name, SkillVersion.version],
                                index_where=SkillVersion.deleted_at.is_(None))
        .returning(SkillVersion)
    )

    result = await session.execute(stmt)
    skill_version = result.scalar_one_or_none()

    if skill_version is None:
        raise SkillVersionConflictError(
            f"技能 {package.name} 的版本 {package.metadata.version} 已存在"
        )

    policy = SkillVersionPolicy(
        version_id=skill_version.id,
        required_tools=required_tools,
        optional_tools=optional_tools,
    )
    session.add(policy)
    # PostgreSQL 通过 RETURNING 带回默认启用状态，无需提交后再查两次。
    await session.flush()
    return _version_detail(skill_version, policy)


# 按名称和精确版本读取快照，找不到时不回退到其他版本。
async def get_skill_version(
    session: AsyncSession,
    *,
    name: str,
    version: str,
) -> SkillVersion | None:
    async with session.begin():
        stmt = select(SkillVersion).where(
            SkillVersion.name == name,
            SkillVersion.version == version,
            SkillVersion.deleted_at.is_(None),
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# 计数与分页使用相同的策略关联条件，列表不读取正文和 JSONB 资源。
async def list_skill_versions(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
) -> SkillVersionPage:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("page 必须为正数，page_size 必须在 1 到 100 之间")

    offset = (page - 1) * page_size
    async with session.begin():
        total_stmt = (
            select(func.count())
            .select_from(SkillVersion)
            .where(SkillVersion.deleted_at.is_(None))
            .join(
                SkillVersionPolicy,
                SkillVersionPolicy.version_id == SkillVersion.id,
            )
        )
        total = await session.scalar(total_stmt) or 0
        # 越界页直接返回，避免将超大偏移量传给 PostgreSQL。
        if offset >= total:
            return SkillVersionPage(items=[], total=total, page=page, page_size=page_size)

        stmt = (
            select(
                SkillVersion.id,
                SkillVersion.name,
                SkillVersion.version,
                SkillVersion.description,
                SkillVersion.created_at,
                SkillVersion.origin,
                SkillVersionPolicy.enabled,
            )
            .join(
                SkillVersionPolicy,
                SkillVersionPolicy.version_id == SkillVersion.id,
            )
            .where(SkillVersion.deleted_at.is_(None))
            # 创建时间相同时用唯一 ID 确定顺序。
            .order_by(SkillVersion.created_at.desc(), SkillVersion.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        # 多列查询保留字段名，让 Pydantic 按名称构造摘要。
        result = await session.execute(stmt)
        rows = result.mappings().all()

    items = [SkillVersionSummary.model_validate(row) for row in rows]
    return SkillVersionPage(items=items, total=total, page=page, page_size=page_size)


# 详情按版本主键读取完整快照，缺失时由路由层返回 404。
async def get_skill_version_by_id(
    session: AsyncSession,
    version_id: UUID,
) -> SkillVersionDetail | None:
    async with session.begin():
        stmt = (
            select(SkillVersion, SkillVersionPolicy)
            .join(
                SkillVersionPolicy,
                SkillVersionPolicy.version_id == SkillVersion.id,
            )
            .where(SkillVersion.id == version_id, SkillVersion.deleted_at.is_(None))
        )
        result = await session.execute(stmt)
        row = result.one_or_none()
        if row is None:
            return None

        skill_version, policy = row
        return _version_detail(skill_version, policy)


# 在事务外读取、校验本地技能包，避免文件 I/O 占用数据库连接。
async def import_skill_version(
    session: AsyncSession,
    data: SkillVersionImport,
) -> SkillVersionDetail:
    # 请求只提供已校验的目录名，导入根目录由服务器决定。
    skill_directory = API_DIR / "skills" / data.name
    try:
        package = await asyncio.to_thread(load_skill_package, skill_directory)
    except (OSError, ValueError) as exc:
        raise SkillPackageImportError("技能目录不存在或技能包内容无效") from exc

    return await create_skill_version(
        session,
        package,
        required_tools=data.required_tools,
        optional_tools=data.optional_tools,
    )


# 只更新启用状态，重复设置同一值也会返回当前策略。
async def set_skill_version_enabled(
    session: AsyncSession,
    version_id: UUID,
    enabled: bool,
) -> SkillVersionPolicyRead | None:
    stmt = (
        update(SkillVersionPolicy)
        .where(SkillVersionPolicy.version_id == version_id, SkillVersionPolicy.version_id == SkillVersion.id,
               SkillVersion.deleted_at.is_(None))
        .values(enabled=enabled)
        .returning(SkillVersionPolicy)
    )
    async with session.begin():
        policy = await session.scalar(stmt)
        return SkillVersionPolicyRead.model_validate(policy) if policy else None


# 必需工具缺失阻止使用，可选工具缺失只提示调用方。
async def check_skill_dependencies(
    session: AsyncSession,
    version_id: UUID,
    agent_id: UUID,
    *,
    available_tools: frozenset[str] | None = None,
) -> SkillDependencyCheck | None:
    async with session.begin():
        policy = await session.scalar(
            select(SkillVersionPolicy).join(SkillVersion).where(
                SkillVersion.id == version_id, SkillVersion.deleted_at.is_(None),
            )
        )
        if policy is None:
            return None

        active_agent_id = await session.scalar(
            select(Agent.id).where(
                Agent.id == agent_id,
            )
        )
        if active_agent_id is None:
            raise AgentNotFoundError("Agent 不存在")
        enabled = policy.enabled
        required = set(policy.required_tools)
        optional = set(policy.optional_tools)

    # 结束读事务后再取运行配置，避免读取环境文件时持有数据库连接。
    if available_tools is None:
        available_tools = get_available_tools(agent_id)
    missing_required = required - available_tools
    missing_optional = optional - available_tools

    return SkillDependencyCheck(
        version_id=version_id,
        agent_id=agent_id,
        enabled=enabled,
        available=enabled and not missing_required,
        missing_required_tools=sorted(missing_required),
        missing_optional_tools=sorted(missing_optional),
    )


# 仅从本地注册表和已保存的有效 MCP 目录读取候选项。技能只保存依赖名。
async def list_tool_options(db: AsyncSession) -> list[SkillToolOption]:
    rows = await db.execute(
        select(MCPToolRecord.name, MCPServerRecord.name)
        .join(MCPServerRecord, MCPServerRecord.id == MCPToolRecord.server_id)
        .where(MCPServerRecord.enabled, MCPServerRecord.last_error.is_(None))
        .order_by(MCPServerRecord.name, MCPToolRecord.name)
    )
    options = [SkillToolOption(name=n, source="内置工具") for n in sorted(build_tool_registry().names)]
    options.extend(SkillToolOption(name=name, source=source) for name, source in rows)
    return options
