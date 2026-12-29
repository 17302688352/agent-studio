"""技能草稿只在控制面可见。发布入口是唯一将它转为运行时版本的路径。"""
import re
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.skills.models import SkillDraft
from agent_studio.skills.resources import validate_resource_references
from agent_studio.skills.schemas import (
    SkillDraftContent, SkillDraftCreate, SkillDraftRead, SkillDraftSummary, SkillDraftUpdate,
    SkillPackage, SkillVersionDetail, SkillVersionImport,
)
from agent_studio.skills.service import SkillVersionConflictError, insert_version

STALE = "草稿已被其他窗口修改或发布。请保留本地内容，再从技能库打开最新版本。"


async def list_drafts(db: AsyncSession) -> list[SkillDraftSummary]:
    async with db.begin():
        rows = await db.execute(
            select(SkillDraft.id, SkillDraft.name, SkillDraft.revision, SkillDraft.updated_at)
            .order_by(SkillDraft.updated_at.desc(), SkillDraft.name)
        )
        return [SkillDraftSummary.model_validate(row) for row in rows]


async def read_draft(db: AsyncSession, draft_id: UUID) -> SkillDraftRead | None:
    async with db.begin():
        row = await db.get(SkillDraft, draft_id)
        return SkillDraftRead.model_validate(row) if row else None


# 同名草稿不能被第二个窗口无条件覆盖。
async def create_draft(db: AsyncSession, data: SkillDraftCreate) -> SkillDraftRead:
    async with db.begin():
        row = await db.scalar(
            insert(SkillDraft).values(**data.model_dump())
            .on_conflict_do_nothing(index_elements=[SkillDraft.name]).returning(SkillDraft)
        )
        if row is None:
            raise SkillVersionConflictError("已有同名草稿，请从技能库继续编辑，或更换名称。")
        return SkillDraftRead.model_validate(row)


# 乐观锁和递增放在同一条 SQL，两个编辑者只能有一个保存成功。
async def update_draft(db: AsyncSession, draft_id: UUID, data: SkillDraftUpdate) -> SkillDraftRead:
    async with db.begin():
        row = await db.scalar(
            update(SkillDraft).where(SkillDraft.id == draft_id, SkillDraft.revision == data.revision)
            .values(content=data.content.model_dump(), revision=SkillDraft.revision + 1, updated_at=func.now())
            .returning(SkillDraft)
        )
        if row is None:
            raise SkillVersionConflictError(STALE)
        return SkillDraftRead.model_validate(row)


# 这里只检验依赖声明，具体 Agent 能否使用仍由绑定和运行时的权限检查裁决。
def validate_publication(name: str, content: SkillDraftContent) -> tuple[SkillPackage, SkillVersionImport]:
    try:
        policy = SkillVersionImport(
            name=name, required_tools=content.required_tools, optional_tools=content.optional_tools,
        )
        package = SkillPackage(
            name=name, metadata={"version": content.version}, description=content.description,
            instructions=content.instructions, resources=content.resources,
        )
    except ValidationError as exc:
        field = next(iter(exc.errors()[0]["loc"]), "")
        message = {
            "metadata": "请填写三段数字版本号，例如 1.0.0",
            "description": "请填写技能描述",
            "instructions": "请填写执行指令",
        }.get(field, "工具名不能为空、重复或同时出现在两组依赖中")
        raise ValueError(message) from exc

    for tool in policy.required_tools + policy.optional_tools:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tool) or tool in {"read_skill", "read_skill_resource"}:
            raise ValueError(f"请使用有效的本地工具名或 MCP 映射名：{tool}")
    for path in package.resources:
        if (not path.startswith("references/") or not path.lower().endswith(".md")
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or re.search(r'[\\:*?"<>|\x00-\x1f]', path)):
            raise ValueError(f"请使用 references/ 下的 Markdown 相对路径：{path}")
    validate_resource_references(package.instructions, package.resources)
    return package, policy


# DELETE RETURNING 原子取走指定修订，校验、插入或提交失败时数据库会恢复原草稿。
async def publish_draft(db: AsyncSession, draft_id: UUID, revision: int) -> SkillVersionDetail:
    async with db.begin():
        row = await db.scalar(
            delete(SkillDraft).where(SkillDraft.id == draft_id, SkillDraft.revision == revision)
            .returning(SkillDraft)
        )
        if row is None:
            raise SkillVersionConflictError(STALE)
        package, policy = validate_publication(row.name, SkillDraftContent.model_validate(row.content))
        return await insert_version(db, package, policy.required_tools, policy.optional_tools)
