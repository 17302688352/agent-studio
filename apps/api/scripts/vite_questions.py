"""用固定原文校验 Vite 问题集，按给定的排名回放证据覆盖情况。"""

import argparse
from collections import defaultdict
from collections.abc import Iterator

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from scripts.vite_corpus import API, Document, load_manifest

QUESTIONS = API / "corpora" / "vite-questions.yaml"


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


# 只接受能在已校验原文中定位的证据，并核对每题声明的文档版本。
def load_questions(
    sources: dict[str, Document], raw: dict[str, list[str]],
) -> dict[str, Question]:
    data = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    rows = TypeAdapter(list[Question]).validate_python(data)
    questions = {q.id: q for q in rows}
    if not rows or len(questions) != len(rows):
        raise ValueError("问题集为空或题目 ID 重复")
    for q in rows:
        versions = set()
        for claim in q.claims:
            for span in claim.any_of:
                span.positions(sources, raw)
                versions.add(sources[span.doc].version)
        if q.claims and versions != set(q.versions):
            raise ValueError(f"{q.id} 证据版本 {versions} 与标注 {q.versions} 不符")
    return questions


def show(q: Question, sources: dict[str, Document], raw: dict[str, list[str]]) -> None:
    print(f"{q.id} · {q.group} · {', '.join(q.versions)}\n{q.question}")
    if q.abstain:
        print(f"证据不足 · {q.abstain}")
        return
    for i, claim in enumerate(q.claims, 1):
        print(f"\n结论 {i} · {claim.text}")
        for span in claim.any_of:
            print(sources[span.doc].location(*span.lines))
            for n in sorted(span.positions(sources, raw)):
                print(f"{n:4} | {raw[span.doc][n - 1]}")


# 同一文档的片段可以合并覆盖一个范围。不同来源只能作为独立备选，不能拼凑。
def coverage_at_k(
    q: Question, ranked: list[Span], sources: dict[str, Document], raw: dict[str, list[str]],
) -> Iterator[list[int]]:
    if q.abstain:
        raise ValueError("无答案题不计算召回率，请单独评估回答是否合理拒答")
    covered: dict[str, set[int]] = defaultdict(set)
    for hit in ranked:
        covered[hit.doc].update(hit.positions(sources, raw))
        yield [
            i for i, claim in enumerate(q.claims, 1)
            if any(s.positions(sources, raw) <= covered[s.doc] for s in claim.any_of)
        ]


def parse_span(value: str) -> Span:
    doc, lines = value.split(":")
    start, end = lines.split("-")
    return Span(doc=doc, lines=(int(start), int(end)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("verify")
    actions.add_parser("show").add_argument("id")
    replay = actions.add_parser("trace", help="手动给出排名，回放每一步的证据覆盖")
    replay.add_argument("id")
    replay.add_argument("ranked", type=parse_span, nargs="+", help="文档ID:起始行-结束行")
    args = parser.parse_args()
    try:
        sources = {d.id: d for d in load_manifest()}
        raw = {d.id: d.verify(d.local.read_bytes()) for d in sources.values()}
        questions = load_questions(sources, raw)
        if args.action == "verify":
            rows = list(questions.values())
            claims = [c for q in rows for c in q.claims]
            spans = [s for c in claims for s in c.any_of]
            print(f"{len(rows)} 题，{len({q.group for q in rows})} 组，"
                  f"无答案 {sum(bool(q.abstain) for q in rows)} 题，"
                  f"{len(claims)} 条结论，{len(spans)} 处标注，"
                  f"引用 {len({s.doc for s in spans})}/{len(sources)} 份文档")
        elif args.id not in questions:
            parser.error(f"未知问题 {args.id}")
        elif args.action == "show":
            show(questions[args.id], sources, raw)
        else:
            q = questions[args.id]
            total = len(q.claims)
            for k, matched in enumerate(coverage_at_k(q, args.ranked, sources, raw), 1):
                hit = args.ranked[k - 1]
                print(
                    f"@{k}  {hit.doc} {hit.lines}  命中结论 {matched}  "
                    f"覆盖 {len(matched)}/{total} ({len(matched) / total:.0%})"
                )
    except FileNotFoundError as exc:
        parser.error(f"缺少 {exc.filename}，原文请用 scripts.vite_corpus sync 下载")
    except (ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
