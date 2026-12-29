"""用固定原文校验 Vite 问题集，按给定的排名回放证据覆盖情况。"""

import argparse
import json
from collections import defaultdict
from collections.abc import Iterator

import yaml

from scripts.vite_corpus import Document
from scripts.vite_dataset import Question, Span, load_dataset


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
    inputs = actions.add_parser("inputs", help="按行输出仅含 question 的 JSON，默认开发集")
    inputs.add_argument("--final", metavar="VERSION", help="仅在最终评测时指定锁定版本，选择留出集")
    actions.add_parser("show").add_argument("id")
    replay = actions.add_parser("trace", help="手动给出排名，回放每一步的证据覆盖")
    replay.add_argument("id")
    replay.add_argument("ranked", type=parse_span, nargs="+", help="文档ID:起始行-结束行")
    args = parser.parse_args()
    try:
        data, sources, raw = load_dataset()
        questions = data.dev
        if args.action == "verify":
            print(data.version)
            for label, subset in (("开发集", data.dev), ("留出集", data.holdout)):
                print(
                    f"{label} · {len(subset)} 题，{len({q.group for q in subset.values()})} 组，"
                    f"无答案 {sum(bool(q.abstain) for q in subset.values())} 题，"
                    f"多结论 {sum(len(q.claims) > 1 for q in subset.values())} 题"
                )
            rows = [*data.dev.values(), *data.holdout.values()]
            claims = [c for q in rows for c in q.claims]
            spans = [s for c in claims for s in c.any_of]
            print(f"{len(rows)} 题，{len({q.group for q in rows})} 组，"
                  f"无答案 {sum(bool(q.abstain) for q in rows)} 题，"
                  f"{len(claims)} 条结论，{len(spans)} 处标注，"
                  f"引用 {len({s.doc for s in spans})}/{len(sources)} 份文档")
        elif args.action == "inputs":
            for item in data.inputs(args.final):
                print(json.dumps(item, ensure_ascii=False))
        elif args.id not in questions:
            parser.error("开发集中没有该问题")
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
