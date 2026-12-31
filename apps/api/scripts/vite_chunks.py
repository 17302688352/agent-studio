"""用 D12 开发集诊断切分质量。离线关键词对照，不访问方舟或数据库。"""

import argparse
import math
import re
from collections import Counter

from agent_studio.knowledge.chunking import Chunk, split_markdown
from agent_studio.knowledge.markdown import Markdown, clean_markdown
from scripts.vite_dataset import Claim, Question, load_dataset


# 只统计完整的清洗后行。碰到长行的几个字符，不能证明整条结论被保留。
def complete_lines(doc: Markdown, chunk: Chunk) -> set[int]:
    return {line.number for line in doc.lines if chunk.start <= line.start and line.end <= chunk.end}


def terms(text: str) -> Counter[str]:
    return Counter(re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", text.lower()))


# 简单 BM25 只用问题和片段正文中的技术词。所有策略固定 k1、b 和排序规则。
def rank(query: str, words: list[Counter[str]], idf: dict[str, float], avg: float) -> list[int]:
    tokens = terms(query)
    scores = {}
    for i, counts in enumerate(words):
        norm = 1.2 * (0.25 + 0.75 * counts.total() / avg)
        score = sum(idf[t] * counts[t] * 2.2 / (counts[t] + norm) for t in tokens if t in counts)
        if score:
            scores[i] = score
    return sorted(scores, key=scores.get, reverse=True)


def compare(
    docs: dict[str, Markdown],
    questions: list[Question],
    required: dict[tuple[str, int, int], set[int]],
    strategy: str,
    size: int,
    overlap: int,
    inspect_id: str | None,
) -> None:
    pieces = [
        (key, chunk)
        for key, doc in docs.items()
        for chunk in split_markdown(doc, strategy=strategy, chunk_size=size, chunk_overlap=overlap)
    ]
    words = [terms(chunk.content) for _, chunk in pieces]
    avg = sum(w.total() for w in words) / len(words)
    df = Counter(t for counts in words for t in counts)
    idf = {t: math.log(1 + (len(words) - n + 0.5) / (n + 0.5)) for t, n in df.items()}
    full = [complete_lines(docs[key], chunk) for key, chunk in pieces]

    def supporting(claim: Claim) -> set[int]:
        matches = set()
        for ref in claim.any_of:
            needed = required[ref.doc, *ref.lines]
            matches.update(
                i for i, (key, _) in enumerate(pieces) if key == ref.doc and needed <= full[i]
            )
        return matches

    total = intact = top = 0
    for q in questions:
        ranked = rank(q.question, words, idf, avg)
        candidates = set(ranked[:5])
        ranks = []
        for claim in q.claims:
            hits = supporting(claim)
            total += 1
            intact += bool(hits)
            top += bool(hits & candidates)
            if q.id == inspect_id:
                ranks.append(next((str(j) for j, i in enumerate(ranked, 1) if i in hits), "未命中"))
        if q.id == inspect_id:
            first = [f"{pieces[i][0]}#{pieces[i][1].ordinal}" for i in ranked[:5]]
            print(f"{strategy} {size}/{overlap} · 各结论首个完整证据排名 {', '.join(ranks)}")
            print(" → ".join(first))

    # 用清洗后的坐标计算实际重复字符，避免把不同文档中的相同术语当作重叠。
    repeated = 0
    previous = {}
    for key, chunk in pieces:
        repeated += max(0, previous.get(key, 0) - chunk.start)
        previous[key] = chunk.end
    length = sum(len(chunk.content) for _, chunk in pieces)
    extra = repeated / (length - repeated)
    print(
        f"{strategy:8} {size:4} {overlap:4} {len(pieces):5} {length:7} {extra:6.1%} "
        f"{intact:3}/{total} {top:3}/{total}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--doc", help="查看单篇文档，例如 vite-7-migration")
    mode.add_argument("--question", help="诊断单道开发题的排名，例如 target-upgrade")
    parser.add_argument("--strategy", choices=["fixed", "heading"])
    parser.add_argument("--size", type=int, help="自定义窗口上限，按字符计")
    parser.add_argument("--overlap", type=int, help="自定义重叠长度，按字符计")
    parser.add_argument("--line", type=int, help="只看触及指定原文行的块")
    args = parser.parse_args()
    size = 500 if args.size is None else args.size
    overlap = 0 if args.overlap is None else args.overlap
    if not 0 <= overlap < size:
        parser.error("重叠长度必须非负且小于片段大小")
    if args.line is not None and not args.doc:
        parser.error("--line 需要配合 --doc")
    data, sources, raw = load_dataset()
    docs = {key: clean_markdown("\n".join(lines)) for key, lines in raw.items()}
    if args.doc:
        if args.doc not in docs:
            parser.error("未知文档")
        doc = docs[args.doc]
        if args.line is not None and not any(l.number == args.line for l in doc.lines):
            parser.error("该行不存在或在清洗时已过滤")
        for chunk in split_markdown(
            doc, strategy=args.strategy or "heading", chunk_size=size, chunk_overlap=overlap
        ):
            if args.line is not None and not any(a <= args.line < b for a, b in chunk.source_lines):
                continue
            print(f"\n#{chunk.ordinal}  {' / '.join(chunk.heading_path)}  {len(chunk.content)} 字符")
            for a, b in chunk.source_lines:
                print(sources[args.doc].location(a, b - 1))
            print(chunk.content)
        return

    questions = [q for q in data.dev.values() if q.claims]
    if args.question and not any(q.id == args.question for q in questions):
        parser.error("请选择有标准证据的开发题")
    # 要求的非空行来自原文，不能因清洗遗漏而降低评分标准。
    required = {}
    lengths = []
    positions = {k: {line.number: line for line in doc.lines} for k, doc in docs.items()}
    for q in questions:
        for claim in q.claims:
            for ref in claim.any_of:
                needed = ref.positions(sources, raw)
                mapping = positions[ref.doc]
                if not needed <= mapping.keys():
                    parser.error(f"清洗丢失开发题的证据 {ref}")
                required[ref.doc, *ref.lines] = needed
                lengths.append(mapping[max(needed)].end - mapping[min(needed)].start)
    lengths.sort()
    print(f"{data.version} · {len(docs)} 份文档 · {len(questions)} 道有答案的开发题")
    print(
        f"{len(lengths)} 处证据长度 P50/P90/最长 · "
        f"{lengths[len(lengths) // 2]} / {lengths[math.ceil(len(lengths) * 0.9) - 1]} / {max(lengths)} 字符"
    )
    print("策略     大小 重叠  块数  总字符  重复增量  完整  前五")
    windows = [(250, 0), (250, 25), (500, 0), (500, 50), (500, 100), (800, 0), (800, 80)]
    if args.size is not None or args.overlap is not None:
        windows = [(size, overlap)]
    for size, overlap in windows:
        for strategy in [args.strategy] if args.strategy else ["fixed", "heading"]:
            compare(docs, questions, required, strategy, size, overlap, args.question)


if __name__ == "__main__":
    main()
