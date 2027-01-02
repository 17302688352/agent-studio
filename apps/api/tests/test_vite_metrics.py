"""评测器的离线边界，不依赖本地原文、数据库或模型。"""

from pathlib import Path

import pytest
from agent_studio.knowledge.markdown import clean_markdown


@pytest.fixture
def metrics(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import vite_metrics

    return vite_metrics


# 两个半行共同覆盖第一条结论。第四名才是独立证据，重复命中不得重复计分。
def test_split_evidence_and_reciprocal_rank(metrics):
    from scripts.vite_corpus import load_manifest

    source = load_manifest()[0]
    key = source.id
    question = metrics.Question(
        id="split",
        group="example",
        versions=[source.version],
        question="A 和 B？",
        claims=[{"text": str(i), "any_of": [{"doc": key, "lines": (i, i)}]} for i in (1, 2)],
    )
    raw = {key: ["abcd", "xyz"]}
    docs = {key: clean_markdown("abcd\nxyz")}
    spans = {(key, 0): (0, 2), (key, 1): (2, 4), (key, 2): (5, 8)}
    hits = [((key, i), 0.0) for i in (0, 1, 0, 2)]
    scores = metrics.grade(question, hits, spans, docs, {key: source}, raw)
    assert scores[1]["recall"] == 0
    assert scores[3] == {"claims": [1], "recall": 0.5, "rr": 0}
    assert scores[5] == {"claims": [1, 2], "recall": 1, "rr": 0.25}
    assert metrics.summarize([scores, scores])[5]["claims"] == 4


def test_abstention_excluded(metrics):
    question = metrics.Question(id="none", group="none", versions=["7"], question="?", abstain="缺证据")
    with pytest.raises(ValueError, match="无答案"):
        metrics.grade(question, [], {}, {}, {}, {})


def test_ann_equal_distance_is_not_a_closer_match(metrics):
    first, second, tied = (("a", 1), 0.1), (("a", 2), 0.2), (("b", 1), 0.2)
    assert metrics.agreement([first, second], [first, tied]) == {"id_recall": 0.5, "tie_recall": 1}
    assert metrics.agreement([first, second], [second, tied])["tie_recall"] == 0.5
