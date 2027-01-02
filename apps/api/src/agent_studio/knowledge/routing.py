"""审查选库。规则只提示技术信号，选择仍由模型结合用户问题做出。"""

import re
from pathlib import PurePosixPath

from sqlalchemy import select

from agent_studio.knowledge.bindings import KnowledgeAccessDenied, TurnScope
from agent_studio.knowledge.models import KnowledgeBase
from agent_studio.knowledge.schemas import KnowledgeReference


# 按可见路径、导入与依赖给提示。只看 TypeScript 后缀无法判断是否使用 Vue。
def review_signals(patches: list[dict]) -> dict[str, list[str]]:
    signals = {}
    for patch in patches:
        path = PurePosixPath(patch["path"])
        ext = path.suffix.lower()
        code = "\n".join(
            line[1:]
            for line in patch["diff"].splitlines()
            if line.startswith(("+", " "))
        )
        tags = set()
        if ext in {".ts", ".tsx", ".mts", ".cts"}:
            tags.add("TypeScript")
        if ext in {
            ".js",
            ".jsx",
            ".mjs",
            ".cjs",
            ".ts",
            ".tsx",
            ".mts",
            ".cts",
            ".vue",
        }:
            tags.add("JavaScript")
            if re.search(r"\b(?:async|await|Promise)\b", code):
                tags.add("Promise")
            if "node:" in code or "process.env" in code:
                tags.add("Node.js")
        if ext == ".vue":
            tags.add("Vue")
        if ext == ".py":
            tags.add("Python")
            if re.search(r"\b(?:asyncio|async def|await)\b", code):
                tags.add("asyncio")
        if ext in {
            ".py",
            ".js",
            ".jsx",
            ".ts",
            ".tsx",
            ".vue",
            ".mjs",
            ".cjs",
        } or path.name in {"package.json", "pyproject.toml", "requirements.txt"}:
            for match in re.finditer(
                r"""(?:\b(?:from|import)\s+|\brequire\(\s*|^\s*)["']?(vue|fastapi|sqlalchemy|asyncio|vite)\b""",
                code,
                re.IGNORECASE | re.MULTILINE,
            ):
                tags.add(match[1].lower())
        for tag in sorted({tag.casefold() for tag in tags}):
            signals.setdefault(tag, []).append(str(path))
    if signals:
        signals["code review"] = []
    return signals


# 别名始终对应快照中的固定位置，撤权只删选项，不让后面的库顶替之前的编号。
async def review_catalog(
    sessions, scope: TurnScope, pins: list[KnowledgeReference], signals: dict
) -> dict:
    options = {}
    async with sessions.begin() as db:
        for i, pin in enumerate(pins, 1):
            try:
                await scope.resolve(db, pin.base_id)
            except KnowledgeAccessDenied:
                continue
            description = await db.scalar(
                select(KnowledgeBase.description).where(KnowledgeBase.id == pin.base_id)
            )
            text = f"{pin.name} {description}".casefold()
            options[f"kb{i}"] = {
                "name": pin.name,
                "purpose": description[:360],
                "revision": pin.revision,
                "matched": [tag for tag in signals if tag in text],
            }
    return options
