"""固定 Vite 评测基线。分组、标注与语料共同决定数据集版本。"""

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from itertools import chain

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from scripts.vite_corpus import API, MANIFEST, Document, load_manifest

QUESTIONS = API / "corpora" / "vite-questions.yaml"
LOCK = API / "corpora" / "vite-dataset.lock.json"


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)


class Span(Annotation):
    doc: str
    lines: tuple[int, int]

    # 标注和候选片段共用原文坐标。空行不参与覆盖率计算。
    def positions(self, sources: dict[str, Document], raw: dict[str, list[str]]) -> set[int]:
        if self.doc not in sources:
            raise ValueError(f"未知文档 {self.doc}")
        start, end = self.lines
        sources[self.doc].location(start, end)
        numbers = {i for i in range(start, end + 1) if raw[self.doc][i - 1].strip()}
        if not numbers:
            raise ValueError(f"{self.doc} {self.lines} 只有空行")
        return numbers


class Claim(Annotation):
    text: str
    any_of: list[Span] = Field(min_length=1)


class Question(Annotation):
    id: str
    group: str
    versions: list[str] = Field(min_length=1)
    question: str
    claims: list[Claim] = Field(default_factory=list)
    abstain: str | None = None

    # 无答案题单独检查拒答，不把空证据算成召回成功。
    @model_validator(mode="after")
    def check_answer(self) -> "Question":
        if bool(self.claims) == bool(self.abstain):
            raise ValueError(f"{self.id} 应提供结论或拒答理由，二选一")
        return self


class DatasetLock(Annotation):
    version: str
    corpus_sha256: str
    questions_sha256: str
    dev: list[str] = Field(min_length=1)
    holdout: list[str] = Field(min_length=1)

    # 完整文件摘要固定语料与标注。组内排序变化不影响身份，移动组会改变版本。
    def verify(self, manifest: bytes, annotations: bytes) -> None:
        if hashlib.sha256(manifest).hexdigest() != self.corpus_sha256:
            raise ValueError("语料清单与锁定版本不一致")
        if hashlib.sha256(annotations).hexdigest() != self.questions_sha256:
            raise ValueError("问题或标注与锁定版本不一致")
        if self.version != self.version_id():
            raise ValueError("分组与锁定版本不一致")

    def version_id(self) -> str:
        payload = [self.corpus_sha256, self.questions_sha256, sorted(self.dev), sorted(self.holdout)]
        digest = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
        return f"vite-upgrade-v1-{digest[:16]}"


@dataclass
class Dataset:
    version: str
    dev: dict[str, Question]
    holdout: dict[str, Question]

    # 模型输入采用白名单。题目 ID、分组、版本及答案只供评测侧对照。
    def inputs(self, final: str | None = None) -> list[dict[str, str]]:
        if final is not None and final != self.version:
            raise ValueError("最终评测必须明确指定当前锁定版本")
        rows = self.dev if final is None else self.holdout
        return [{"question": q.question} for q in rows.values()]


def normalized(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip("?!.。")


# 每组只能出现一次，既不允许漏组，也不把新增问题默认放进开发集。
def partition(lock: DatasetLock, rows: list[Question]) -> Dataset:
    groups = lock.dev + lock.holdout
    if len(set(groups)) != len(groups) or set(groups) != {q.group for q in rows}:
        raise ValueError("分组重复、缺失或包含未知组")
    if len({q.id for q in rows}) != len(rows):
        raise ValueError("题目 ID 重复")
    if len({normalized(q.question) for q in rows}) != len(rows):
        raise ValueError("存在重复问题，请核对文本")
    data = Dataset(lock.version, {}, {})
    # 原始 YAML 按题型排列。固定打散，避免题序暴露末尾集中出现的拒答题。
    for q in sorted(rows, key=lambda row: hashlib.sha256(row.id.encode()).digest()):
        target = data.dev if q.group in lock.dev else data.holdout
        target[q.id] = q
    return data


# 同一文档可以两边共用，但标注到相同原文行的题不能跨集合。
def check_evidence(
    data: Dataset, sources: dict[str, Document], raw: dict[str, list[str]],
) -> None:
    dev_lines: set[tuple[str, int]] = set()
    for q in chain(data.dev.values(), data.holdout.values()):
        versions = set()
        for claim in q.claims:
            for span in claim.any_of:
                lines = {(span.doc, n) for n in span.positions(sources, raw)}
                if q.id in data.dev:
                    dev_lines.update(lines)
                elif dev_lines.intersection(lines):
                    raise ValueError("开发集和留出集引用了相同原文行，请合并相关问题组")
                versions.add(sources[span.doc].version)
        if q.claims and versions != set(q.versions):
            raise ValueError(f"{q.id} 的证据版本与标注不符")


def parse_questions(annotations: bytes) -> list[Question]:
    return TypeAdapter(list[Question]).validate_python(yaml.safe_load(annotations))


# 校验和解析使用同一份字节，任一环节失败都不输出问题。
def load_dataset() -> tuple[Dataset, dict[str, Document], dict[str, list[str]]]:
    lock = DatasetLock.model_validate_json(LOCK.read_bytes())
    manifest, annotations = MANIFEST.read_bytes(), QUESTIONS.read_bytes()
    lock.verify(manifest, annotations)
    data = partition(lock, parse_questions(annotations))
    sources = {d.id: d for d in load_manifest(manifest)}
    raw = {d.id: d.verify(d.local.read_bytes()) for d in sources.values()}
    check_evidence(data, sources, raw)
    return data, sources, raw
