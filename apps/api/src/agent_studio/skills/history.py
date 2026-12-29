"""版本历史属于控制面。切换绑定不改写历史内容，也不自动授权工具。"""
from uuid import UUID

from sqlalchemy import delete, func, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.mcp.bindings import read_bindings, validate_selection
from agent_studio.skills.bindings import validate_skill_bindings
from agent_studio.skills.models import SkillDraft, SkillSwitch, SkillVersion, SkillVersionPolicy
from agent_studio.skills.schemas import (
    RemoveSkill, RestoreRequest, SkillDraftRead, SkillDraftSummary, SkillHistory,
    SkillReference, SkillVersionSummary, SwitchRequest,
)
from agent_studio.tools import get_available_tools


class HistoryConflict(Exception):
    pass


# JSONB 中只有 UUID。只取含有目标版本的智能体。
async def references(db: AsyncSession, ids: set[UUID]) -> list[SkillReference]:
    if not ids:
        return []
    skills = Agent.draft_config["skills"]
    bindings = func.jsonb_array_elements(skills).table_valued("value").lateral()
    version = bindings.c.value.op("->>")("version_id")
    rows = await db.execute(
        select(Agent.id, Agent.name, Agent.revision, version)
        .select_from(Agent).join(bindings, onclause=true())
        .where(version.in_([str(i) for i in ids])).order_by(Agent.name, Agent.id)
    )
    return [
        SkillReference(agent_id=aid, name=name, revision=rev, version_id=vid)
        for aid, name, rev, vid in rows
    ]


# 历史列表只读摘要。选中对比对象后，前端才按 UUID 分别拉取两份完整快照。
async def history(db: AsyncSession, name: str) -> SkillHistory:
    async with db.begin():
        rows = await db.execute(
            select(SkillVersion.id, SkillVersion.name, SkillVersion.version, SkillVersion.description,
                   SkillVersion.created_at, SkillVersion.origin, SkillVersionPolicy.enabled)
            .join(SkillVersionPolicy)
            .where(SkillVersion.name == name, SkillVersion.deleted_at.is_(None))
            .order_by(SkillVersion.created_at.desc(), SkillVersion.id.desc())
        )
        versions = [SkillVersionSummary.model_validate(row) for row in rows]
        draft = (await db.execute(
            select(SkillDraft.id, SkillDraft.name, SkillDraft.updated_at, SkillDraft.revision)
            .where(SkillDraft.name == name)
        )).one_or_none()
        return SkillHistory(
            versions=versions, references=await references(db, {v.id for v in versions}),
            draft=SkillDraftSummary.model_validate(draft) if draft else None,
        )


# 恢复和清空技能都必须核对用户确认时看到的那份草稿。
async def lock_draft(db: AsyncSession, name: str, expected: RestoreRequest) -> SkillDraft | None:
    draft = await db.scalar(select(SkillDraft).where(SkillDraft.name == name).with_for_update())
    if (expected.draft_id, expected.revision) != (
        (draft.id, draft.revision) if draft else (None, None)
    ):
        raise HistoryConflict("草稿已变化，请重新打开历史")
    return draft


# 复制历史内容到工作副本。建议版本号基于最近发布的版本，用户仍可自行调整。
async def restore(db: AsyncSession, name: str, vid: UUID, expected: RestoreRequest) -> SkillDraftRead:
    async with db.begin():
        draft = await lock_draft(db, name, expected)
        result = await db.execute(
            select(SkillVersion, SkillVersionPolicy).join(SkillVersionPolicy)
            .where(SkillVersion.id == vid, SkillVersion.name == name, SkillVersion.deleted_at.is_(None))
            .with_for_update(read=True)
        )
        row = result.one_or_none()
        if not row:
            raise HistoryConflict("版本已移除")
        version, policy = row
        latest = await db.scalar(
            select(SkillVersion.version).where(SkillVersion.name == name, SkillVersion.deleted_at.is_(None))
            .order_by(SkillVersion.created_at.desc(), SkillVersion.id.desc()).limit(1)
        )
        prefix, patch = latest.rsplit(".", 1)
        proposed = f"{prefix}.{int(patch) + 1}"
        content = dict(
            version=proposed if len(proposed) <= 32 else latest, description=version.description,
            instructions=version.instructions, resources=version.resources,
            required_tools=policy.required_tools, optional_tools=policy.optional_tools,
        )
        if draft:
            stmt = (update(SkillDraft).where(SkillDraft.id == draft.id)
                    .values(content=content, origin="restore", revision=draft.revision + 1, updated_at=func.now())
                    .returning(SkillDraft).execution_options(populate_existing=True))
        else:
            stmt = (insert(SkillDraft).values(name=name, content=content, origin="restore")
                    .on_conflict_do_nothing(index_elements=[SkillDraft.name]).returning(SkillDraft))
        saved = await db.scalar(stmt)
        if not saved:
            raise HistoryConflict("已有新草稿，请重新打开历史")
        return SkillDraftRead.model_validate(saved)


# 固定顺序锁定所选智能体。任一修订、旧绑定或依赖不符时整批回滚。
async def switch_agents(db: AsyncSession, name: str, vid: UUID, data: SwitchRequest) -> None:
    expected = {item.agent_id: item for item in data.agents}
    if len(expected) != len(data.agents):
        raise HistoryConflict("不能重复选择智能体")
    local = {aid: get_available_tools(aid) for aid in expected}
    async with db.begin():
        agents = (await db.scalars(
            select(Agent).where(Agent.id.in_(expected))
            .order_by(Agent.id).with_for_update()
        )).all()
        if len(agents) != len(expected):
            raise HistoryConflict("智能体已删除")
        ids = {vid, *(i.version_id for i in data.agents)}
        found = set(await db.scalars(
            select(SkillVersion.id).where(SkillVersion.id.in_(ids), SkillVersion.name == name,
                                          SkillVersion.deleted_at.is_(None))
        ))
        if found != ids:
            raise HistoryConflict("请在同一技能内选择有效版本")
        for agent in agents:
            before = expected[agent.id]
            config = agent.draft_config or {}
            skills = config.get("skills", [])
            if (agent.revision != before.revision or before.version_id == vid
                    or not any(v["version_id"] == str(before.version_id) for v in skills)):
                raise HistoryConflict(f"{agent.name} 的绑定已变化，请重新打开历史")
            grants = await read_bindings(db, agent.id)
            tools = await validate_selection(db, grants, grants, local[agent.id], lock=True)
            # 仅校验要切入的版本，保留其他绑定的顺序和 preload。
            await validate_skill_bindings(db, version_ids=[vid], available_tools=tools)
            agent.draft_config = {**config, "skills": [
                {**v, "version_id": str(vid)} if v["version_id"] == str(before.version_id) else v
                for v in skills
            ]}
            agent.revision += 1
            db.add(SkillSwitch(agent_id=agent.id, previous_id=before.version_id,
                               target_id=vid, revision=agent.revision))


# 与绑定校验的共享锁互斥。已开始的 Turn 仍可按原始 UUID 读取删除前的快照。
async def remove_versions(db: AsyncSession, name: str, data: RemoveSkill, *, entire: bool) -> None:
    async with db.begin():
        draft = await lock_draft(db, name, data) if entire else None
        wanted = set(data.version_ids)
        stmt = select(SkillVersion.id).where(SkillVersion.name == name, SkillVersion.deleted_at.is_(None))
        if not entire:
            stmt = stmt.where(SkillVersion.id.in_(wanted))
        locked = set(await db.scalars(stmt.order_by(SkillVersion.id).with_for_update()))
        if locked != wanted:
            raise HistoryConflict("版本列表已变化，请重新打开历史")
        refs = await references(db, locked)
        if refs:
            raise HistoryConflict(f"请先解除「{refs[0].name}」等 {len(refs)} 个智能体的绑定")
        await db.execute(update(SkillVersion).where(SkillVersion.id.in_(locked)).values(deleted_at=func.now()))
        if draft:
            await db.delete(draft)


async def discard(db: AsyncSession, draft_id: UUID, revision: int) -> None:
    async with db.begin():
        removed = await db.scalar(
            delete(SkillDraft).where(SkillDraft.id == draft_id, SkillDraft.revision == revision)
            .returning(SkillDraft.id)
        )
        if not removed:
            raise HistoryConflict("草稿已变化，请刷新后重试")
