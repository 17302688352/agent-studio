"""把 D12 官方原文合并到本地 Vite 知识库，禁止扫描评测标注目录。"""

import asyncio
from dataclasses import asdict
from time import perf_counter
from uuid import UUID

import httpx2
from agent_studio.config import ArkSettings
from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage
from agent_studio.knowledge.ingest import KnowledgeIngestor, Source, current_index
from agent_studio.knowledge.models import KnowledgeBase
from scripts.vite_corpus import load_manifest
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

NAME = "Vite 依赖升级"
DESCRIPTION = "Vite 5、6、7 的发布说明、迁移指南与构建配置。"


def read_sources() -> tuple[Source, ...]:
    sources = []
    for doc in load_manifest():
        content = doc.local.read_bytes()
        doc.verify(content)
        sources.append(
            Source(doc.id, doc.title, content.decode("utf-8"), doc.source, doc.version, doc.updated_at)
        )
    return tuple(sources)


# 仅初始化示例库时按约定名称认领，遇到同名用户库不会覆盖。
async def vite_base(sessions: async_sessionmaker[AsyncSession]) -> tuple[UUID, int]:
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('scripts.vite_import'))"))
        base = (
            await session.scalars(
                select(KnowledgeBase).where(
                    KnowledgeBase.name == NAME, KnowledgeBase.deleted_at.is_(None)
                )
            )
        ).one_or_none()
        if base is None:
            # 显式列名，避免 ORM 把没有 INSERT 权限的 deleted_at 也写成 NULL。
            base = await session.scalar(
                insert(KnowledgeBase)
                .values(name=NAME, description=DESCRIPTION)
                .returning(KnowledgeBase)
            )
        elif base.description != DESCRIPTION:
            raise ValueError("存在同名知识库，请核实来源后再导入")
        head = await current_index(session, base.id)
        return base.id, head.revision if head else 0


async def main() -> None:
    sources = read_sources()
    usage = EmbeddingUsage()
    engine = build_app_engine()
    start = perf_counter()
    try:
        sessions = build_session_factory(engine)
        async with httpx2.AsyncClient() as client:
            embedder = ArkEmbedder(client, ArkSettings())
            base_id, revision = await vite_base(sessions)
            print(f"{NAME} · {base_id} · 当前 r{revision} · {embedder.model}", flush=True)
            result = await KnowledgeIngestor(sessions, embedder).apply(
                base_id,
                expected_revision=revision,
                upserts=sources,
                usage=usage,
            )
            print(f"r{result.revision} · {result.index_id} · {'新建' if result.created else '未变更'}")
            print(
                f"{result.documents} 文档，{result.chunks} 片段，{result.unique_inputs} 种输入，历史命中 {result.cache_hits}"
            )
    finally:
        await engine.dispose()
        print(f"耗时 {perf_counter() - start:.2f}s，模型统计 {asdict(usage)}")


if __name__ == "__main__":
    asyncio.run(main())
