from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.skills.models import SkillVersion
from agent_studio.skills.schemas import (
    SkillPackage,
    SkillVersionDetail,
    SkillVersionPage,
    SkillVersionSummary,
)


class SkillVersionConflictError(Exception):
    """相同名称和版本的技能已经存在。"""


# 只接收已校验的完整技能包，文件读取放在事务外。
async def create_skill_version(
    session: AsyncSession,
    package: SkillPackage,
) -> SkillVersion:
    async with session.begin():
        # 联合唯一约束裁决并发导入，冲突时不覆盖旧快照，也不会返回新行。
        stmt = (
            insert(SkillVersion)
            .values(
                name=package.name,
                version=package.metadata.version,
                description=package.description,
                instructions=package.instructions,
                resources=package.resources,
            )
            .on_conflict_do_nothing(constraint="uq_skill_versions_name_version")
            .returning(SkillVersion)
        )

        result = await session.execute(stmt)
        skill_version = result.scalar_one_or_none()

        if skill_version is None:
            raise SkillVersionConflictError(
                f"技能 {package.name} 的版本 {package.metadata.version} 已存在"
            )

    return skill_version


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
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


# 列表只查摘要列，避免每次翻页都传输正文和 JSONB 资源。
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
        total = await session.scalar(select(func.count()).select_from(SkillVersion)) or 0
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
            )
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
        skill_version = await session.get(SkillVersion, version_id)
        if skill_version is None:
            return None

        return SkillVersionDetail.model_validate(skill_version)
