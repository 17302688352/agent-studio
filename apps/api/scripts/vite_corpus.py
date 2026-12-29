"""D12 的固定语料。只获取原始 Markdown，清洗和切分留给入库流程。"""

import argparse
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Literal

import httpx2
from pydantic import BaseModel, Field, TypeAdapter

API = Path(__file__).resolve().parents[1]
MANIFEST = API / "corpora" / "vite-upgrade.json"
RAW = API / ".data" / "rag" / "raw"
REPO = "vitejs/vite"


class Document(BaseModel):
    id: str
    version: str
    kind: Literal["release", "migration", "build"]
    title: str
    snapshot: str = Field(pattern=r"^[a-f0-9]{40}$")
    last_change: str = Field(pattern=r"^[a-f0-9]{40}$")
    path: str = Field(pattern=r"^docs/[a-z]+/[a-z0-9-]+\.md$")
    updated_at: datetime
    fetched_at: datetime
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    line_count: int = Field(gt=0)

    @property
    def source(self) -> str:
        return f"https://github.com/{REPO}/blob/{self.snapshot}/{self.path}"

    @property
    def local(self) -> Path:
        return RAW / f"{self.sha256}.md"

    # 行号从 1 开始，首尾都包含。引用永远定位到同一份上游原文。
    def location(self, start: int, end: int) -> str:
        if not 1 <= start <= end <= self.line_count:
            raise ValueError(f"{self.id} 的原文行号范围为 1 至 {self.line_count}")
        return f"{self.source}#L{start}-L{end}"

    # 从原始字节核对内容，不让 Windows 的换行转换悄悄改变样本。
    def verify(self, data: bytes) -> list[str]:
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise ValueError(f"{self.id} 原文摘要不匹配")
        lines = data.decode("utf-8").splitlines()
        if len(lines) != self.line_count:
            raise ValueError(f"{self.id} 原文行数不匹配")
        return lines


# 文档 ID 供后续问题标注引用，同一清单内必须唯一。
def load_manifest(data: bytes | None = None) -> list[Document]:
    docs = TypeAdapter(list[Document]).validate_json(MANIFEST.read_bytes() if data is None else data)
    if not docs or len({d.id for d in docs}) != len(docs):
        raise ValueError("语料清单为空或文档 ID 重复")
    return docs


# 只下载缺失或损坏的快照。先验证再替换，失败时不会把错误页当成证据。
def sync(docs: list[Document]) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    with httpx2.Client(timeout=20) as client:
        for doc in docs:
            if doc.local.exists() and hashlib.sha256(doc.local.read_bytes()).hexdigest() == doc.sha256:
                continue
            url = f"https://raw.githubusercontent.com/{REPO}/{doc.snapshot}/{doc.path}"
            response = client.get(url)
            response.raise_for_status()
            doc.verify(response.content)
            tmp = doc.local.with_suffix(".part")
            tmp.write_bytes(response.content)
            tmp.replace(doc.local)
            print(f"下载 {doc.id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["sync", "verify", "show"])
    parser.add_argument("--version", help="精确版本，如 7.0.0")
    parser.add_argument("--kind", choices=["release", "migration", "build"])
    parser.add_argument("--lines", help="原文行号，例如 3:5，仅用于 show")
    args = parser.parse_args()
    docs = [
        doc for doc in load_manifest()
        if (not args.version or doc.version == args.version)
        and (not args.kind or doc.kind == args.kind)
    ]
    if not docs:
        parser.error("清单没有这个版本或类型，不会自动改用相邻版本")
    if args.lines and args.action != "show":
        parser.error("--lines 仅用于 show")
    if args.action == "sync":
        sync(docs)
    for doc in docs:
        if not doc.local.is_file():
            parser.error(f"缺少 {doc.id}，先运行 sync")
        try:
            lines = doc.verify(doc.local.read_bytes())
        except ValueError as exc:
            parser.error(f"{exc}，请运行 sync 重新校验")
        print(f"{doc.id}  {doc.version}  {doc.title}  {doc.line_count} 行  {doc.sha256[:12]}")
        if args.action != "show":
            continue
        if args.lines:
            try:
                start, end = map(int, args.lines.split(":"))
                print(doc.location(start, end))
            except ValueError:
                parser.error(f"{doc.id} 请使用 1:{doc.line_count} 内的起止行号")
            for number in range(start, end + 1):
                print(f"{number:4} | {lines[number - 1]}")
        else:
            print(doc.source)


if __name__ == "__main__":
    main()
