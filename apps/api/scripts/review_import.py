"""从已校验的审查语料初始化三个独立知识库。不会更新已有的用户文档。"""

import argparse
import asyncio
from dataclasses import asdict
from time import perf_counter

import httpx2
from sqlalchemy import insert, select, text

from agent_studio.config import ArkSettings
from agent_studio.database import build_app_engine, build_session_factory
from agent_studio.knowledge.embedding import ArkEmbedder, EmbeddingUsage
from agent_studio.knowledge.ingest import KnowledgeIngestor, Source, SplitConfig, current_index
from agent_studio.knowledge.models import KnowledgeBase, KnowledgeDocument
from scripts.review_corpus import BOOKS, documents, manifest

CONFIG = SplitConfig(strategy="heading", chunk_size=1100, chunk_overlap=0)


# 同名库只接受相同快照的重放，避免日后重跑脚本覆盖 Studio 中的手工修改。
async def prepare(sessions, book: dict, sources: tuple[Source, ...]):
    async with sessions.begin() as db:
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:name))"),
            {"name": "scripts.review_import/" + book["name"]},
        )
        base = (await db.scalars(select(KnowledgeBase).where(
            KnowledgeBase.name == book["name"], KnowledgeBase.deleted_at.is_(None)
        ))).one_or_none()
        if not base:
            base = await db.scalar(insert(KnowledgeBase).values(
                name=book["name"], description=book["description"]
            ).returning(KnowledgeBase))
            return base.id, 0
        if base.description != book["description"]:
            raise ValueError("已有同名知识库，停止导入")
        head = await current_index(db, base.id)
        if not head:
            return base.id, 0
        rows = await db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.index_id == head.id))
        current = {Source(d.source_key, d.title, d.content, d.source_url, d.source_version,
                          d.source_updated_at) for d in rows}
        if current != set(sources):
            raise ValueError("知识库已修改，停止导入")
        return base.id, head.revision


# 各库独立发布，复用 D13 的限流、缓存与事务。已成功的库重跑时跳过。
async def run(keys):
    engine = build_app_engine()
    sessions = build_session_factory(engine)
    try:
        async with httpx2.AsyncClient() as client:
            ingestor = KnowledgeIngestor(sessions, ArkEmbedder(client, ArkSettings()))
            for key in keys:
                book = manifest(key)
                sources = tuple(
                    Source(doc["id"], doc["title"], body, url,
                           book["repositories"][doc["origin"]]["snapshot"][:12])
                    for doc, url, body in documents(key)
                )
                base_id, revision = await prepare(sessions, book, sources)
                print(f"{book['name']} · {base_id} · r{revision}", flush=True)
                if revision:
                    print("当前语料相同，跳过")
                    continue
                usage = EmbeddingUsage()
                start = perf_counter()
                try:
                    result = await ingestor.apply(
                        base_id, expected_revision=0, upserts=sources, config=CONFIG, usage=usage
                    )
                    print(f"r{result.revision} · {result.documents} 份文档 · {result.chunks} 个片段")
                finally:
                    print(f"{key} · {perf_counter()-start:.2f}s · {asdict(usage)}", flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book", choices=BOOKS)
    selected = parser.parse_args().book
    asyncio.run(run((selected,) if selected else BOOKS))
