"""小语料的 BM25 基线，按当前候选集统计词频。"""

import math
import re
from collections import Counter
from collections.abc import Iterable


# 保留 build.target 等完整技术词，连续汉字用相邻双字，单字独立时保留。
def terms(text: str) -> Counter[str]:
    words = Counter(re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", text.lower()))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        words.update([run] if len(run) == 1 else (run[i : i + 2] for i in range(len(run) - 1)))
    return words


class BM25:
    def __init__(self, texts: Iterable[str]):
        self.words = [terms(text) for text in texts]
        n = len(self.words)
        self.avg = sum(w.total() for w in self.words) / max(1, n) or 1
        df = Counter(t for counts in self.words for t in counts)
        self.idf = {t: math.log(1 + (n - count + 0.5) / (count + 0.5)) for t, count in df.items()}

    # 同分保留输入顺序。完全没有共同词的片段不进入结果。
    def rank(self, query: str) -> list[tuple[int, float]]:
        tokens = terms(query)
        scores = []
        for i, counts in enumerate(self.words):
            norm = 1.2 * (0.25 + 0.75 * counts.total() / self.avg)
            score = sum(
                self.idf[t] * counts[t] * 2.2 / (counts[t] + norm) for t in tokens if t in counts
            )
            if score:
                scores.append((i, score))
        return sorted(scores, key=lambda item: item[1], reverse=True)
