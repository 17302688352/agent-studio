"""授权属于 Agent，索引属于 Turn。检索范围由二者共同决定。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.models import Agent
from agent_studio.knowledge.models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeGrant,
    KnowledgeIndex,
)
from agent_studio.runtime.models import ConversationSession, Turn


class KnowledgeBindingError(Exception):
    pass


class KnowledgeAccessDenied(Exception):
    pass


async def bound_ids(db: AsyncSession, agent_id: UUID) -> list[UUID]:
    return list(
        await db.scalars(
            select(KnowledgeGrant.base_id)
            .where(KnowledgeGrant.agent_id == agent_id)
            .order_by(KnowledgeGrant.base_id)
        )
    )


# 发布和删除都先独占库行。按 ID 顺序共享锁定后，再取最新版本，空索引不能退回旧内容。
async def _available(db: AsyncSession, ids: set[UUID]):
    if not ids:
        return []
    await db.execute(
        select(KnowledgeBase.id)
        .where(KnowledgeBase.id.in_(ids))
        .order_by(KnowledgeBase.id)
        .with_for_update(read=True)
    )
    latest = (
        select(KnowledgeIndex.id)
        .where(KnowledgeIndex.base_id == KnowledgeBase.id)
        .order_by(KnowledgeIndex.revision.desc())
        .limit(1)
        .correlate(KnowledgeBase)
        .scalar_subquery()
    )
    return (
        await db.execute(
            select(
                KnowledgeBase.id.label("base_id"),
                KnowledgeBase.name,
                KnowledgeIndex.id.label("index_id"),
                KnowledgeIndex.revision,
            )
            .join(KnowledgeIndex, KnowledgeIndex.id == latest)
            .where(
                KnowledgeBase.id.in_(ids),
                KnowledgeBase.deleted_at.is_(None),
                select(KnowledgeChunk.id)
                .where(KnowledgeChunk.index_id == KnowledgeIndex.id)
                .exists(),
            )
            .order_by(KnowledgeBase.id)
        )
    ).all()


# 调用方已独占 Agent 行。差量更新保留未修改的授权 ID，旧客户端缺字段时完全不写。
async def save_bindings(
    db: AsyncSession, agent_id: UUID, ids: list[UUID] | None
) -> list[UUID]:
    current = await bound_ids(db, agent_id)
    if ids is None:
        return current
    selected = set(ids)
    if len(selected) != len(ids):
        raise KnowledgeBindingError("同一知识库不能重复绑定")
    added = selected.difference(current)
    if len(await _available(db, added)) != len(added):
        raise KnowledgeBindingError(
            "所选知识库已删除、不存在或没有可检索的片段，请刷新目录"
        )
    removed = set(current) - selected
    if removed:
        await db.execute(
            delete(KnowledgeGrant).where(
                KnowledgeGrant.agent_id == agent_id, KnowledgeGrant.base_id.in_(removed)
            )
        )
    if added:
        await db.execute(
            insert(KnowledgeGrant),
            [{"agent_id": agent_id, "base_id": k} for k in sorted(added)],
        )
    return sorted(selected)


# 在创建 Turn 的事务内拍照。缺失、删除或已清空的库不会进入本轮范围。
async def pin_knowledge(db: AsyncSession, agent_id: UUID) -> list[dict]:
    grants = dict(
        (
            await db.execute(
                select(KnowledgeGrant.base_id, KnowledgeGrant.id).where(
                    KnowledgeGrant.agent_id == agent_id
                )
            )
        ).all()
    )
    return [
        {
            "base_id": str(row.base_id),
            "name": row.name,
            "index_id": str(row.index_id),
            "revision": row.revision,
            "grant_id": str(grants[row.base_id]),
        }
        for row in await _available(db, set(grants))
    ]


@dataclass(frozen=True)
class TurnScope:
    """只由执行器从受信的 Agent 和 Turn 标识构建，不作为工具参数暴露。"""

    agent_id: UUID
    turn_id: UUID

    # 在读片段的短事务中复核归属、状态、原授权及索引。新增或重新授予的权限不会进入旧轮次。
    async def resolve(self, db: AsyncSession, base_id: UUID) -> KnowledgeIndex:
        denied = KnowledgeAccessDenied("本轮无权访问该知识库")
        snapshot = await db.scalar(
            select(Turn.knowledge_snapshot)
            .join(ConversationSession, Turn.session_id == ConversationSession.id)
            .join(Agent, Agent.id == ConversationSession.agent_id)
            .where(
                Turn.id == self.turn_id,
                Agent.id == self.agent_id,
                Turn.status == "running",
            )
            .with_for_update(read=True, of=[Agent, Turn])
        )
        pin = next(
            (item for item in snapshot or [] if item["base_id"] == str(base_id)), None
        )
        if not pin:
            raise denied
        index = await db.scalar(
            select(KnowledgeIndex)
            .join(KnowledgeBase, KnowledgeBase.id == KnowledgeIndex.base_id)
            .join(KnowledgeGrant, KnowledgeGrant.base_id == KnowledgeBase.id)
            .where(
                KnowledgeIndex.id == UUID(pin["index_id"]),
                KnowledgeBase.id == base_id,
                KnowledgeIndex.revision == pin["revision"],
                KnowledgeBase.deleted_at.is_(None),
                KnowledgeGrant.agent_id == self.agent_id,
                KnowledgeGrant.id == UUID(pin["grant_id"]),
            )
            .with_for_update(read=True, of=KnowledgeBase)
        )
        if index is None:
            raise denied
        return index
