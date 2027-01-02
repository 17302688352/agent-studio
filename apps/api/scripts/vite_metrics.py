"""D12 的证据口径。检索只接触问题，排名产生后才读取标准答案。"""

from collections import defaultdict
from statistics import mean

from agent_studio.knowledge.markdown import Markdown
from scripts.vite_dataset import Question

KS = (1, 3, 5)
type Piece = tuple[str, int]
type Hit = tuple[Piece, float]


# 同一文档里相邻或重叠的片段可以拼回整行，只有半行不能算命中。
def covered_lines(doc: Markdown, intervals: list[tuple[int, int]]) -> set[int]:
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return {
        line.number for line in doc.lines if any(a <= line.start and line.end <= b for a, b in merged)
    }


# 每条结论任一备选范围完整即计一次。RR 单独检查每一个片段，不累加前面的命中。
def grade(
    q: Question,
    ranked: list[Hit],
    spans: dict[Piece, tuple[int, int]],
    docs: dict[str, Markdown],
    sources,
    raw,
) -> dict:
    if not q.claims:
        raise ValueError("无答案题单独统计")
    expected = [[(s.doc, s.positions(sources, raw)) for s in claim.any_of] for claim in q.claims]

    def matches(covered):
        return [
            i
            for i, options in enumerate(expected, 1)
            if any(lines <= covered.get(key, set()) for key, lines in options)
        ]

    partial = defaultdict(list)
    coverage = {}
    first = None
    scores = {}
    for rank in range(1, max(KS) + 1):
        if rank <= len(ranked):
            piece, _ = ranked[rank - 1]
            doc, _ = piece
            interval = spans[piece]
            if first is None and matches({doc: covered_lines(docs[doc], [interval])}):
                first = rank
            partial[doc].append(interval)
            coverage[doc] = covered_lines(docs[doc], partial[doc])
        if rank in KS:
            found = matches(coverage)
            scores[rank] = {
                "claims": found,
                "recall": len(found) / len(expected),
                "rr": 1 / first if first else 0,
            }
    return scores


# ID 重合率与业务证据召回分开算。边界同距替换不应被解释为图检索距离损失。
def agreement(reference: list[Hit], actual: list[Hit]) -> dict:
    gold = dict(reference)
    overlap = len(gold.keys() & dict(actual).keys())
    boundary = reference[-1][1]
    tied = sum(key not in gold and distance == boundary for key, distance in actual)
    replaceable = sum(key not in dict(actual) and d == boundary for key, d in reference)
    return {
        "id_recall": overlap / len(gold),
        "tie_recall": (overlap + min(tied, replaceable)) / len(gold),
    }


def summarize(grades: list[dict]) -> dict:
    return {
        k: {
            "recall": mean(g[k]["recall"] for g in grades),
            "mrr": mean(g[k]["rr"] for g in grades),
            "all": sum(g[k]["recall"] == 1 for g in grades),
            "claims": sum(len(g[k]["claims"]) for g in grades),
        }
        for k in KS
    }
