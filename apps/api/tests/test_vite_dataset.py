"""D12 离线校验只读 Git 中的基线，不请求 GitHub 或依赖本地原文缓存。"""

from pathlib import Path

import pytest


@pytest.fixture
def baseline(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import vite_dataset as ds

    lock = ds.DatasetLock.model_validate_json(ds.LOCK.read_bytes())
    questions = ds.QUESTIONS.read_bytes()
    lock.verify(ds.MANIFEST.read_bytes(), questions)
    return ds, lock, ds.parse_questions(questions)


def test_frozen_groups_and_model_inputs(baseline):
    ds, lock, rows = baseline
    data = ds.partition(lock, rows)
    assert (len(data.dev), len(data.holdout)) == (30, 10)
    assert {q.group for q in data.dev.values()}.isdisjoint(q.group for q in data.holdout.values())
    assert data.inputs() == [{"question": q.question} for q in data.dev.values()]
    assert data.inputs(data.version) == [{"question": q.question} for q in data.holdout.values()]
    assert data.inputs() == ds.partition(lock, rows[::-1]).inputs()
    with pytest.raises(ValueError, match="锁定版本"):
        data.inputs("old")


def test_drift_requires_a_new_version(baseline):
    ds, lock, _ = baseline
    manifest, questions = ds.MANIFEST.read_bytes(), ds.QUESTIONS.read_bytes()
    with pytest.raises(ValueError, match="语料清单"):
        lock.verify(manifest + b" ", questions)
    with pytest.raises(ValueError, match="问题或标注"):
        lock.verify(manifest, questions + b" ")
    lock.dev[0], lock.holdout[0] = lock.holdout[0], lock.dev[0]
    with pytest.raises(ValueError, match="分组"):
        lock.verify(manifest, questions)


def test_reject_duplicate_questions_and_missing_groups(baseline):
    ds, lock, rows = baseline
    rows[1].question = "  " + rows[0].question.upper().replace("？", "?")
    with pytest.raises(ValueError, match="重复问题"):
        ds.partition(lock, rows)
    lock.dev.pop()
    with pytest.raises(ValueError, match="分组"):
        ds.partition(lock, rows)


def test_reject_partial_overlap_in_alternative_evidence(baseline):
    ds, lock, rows = baseline
    data = ds.partition(lock, rows)
    # 只保留两题，在留出题的备选证据中制造一行交集。
    dev = next(q for q in data.dev.values() if q.claims)
    held = next(q for q in data.holdout.values() if q.claims)
    data.dev, data.holdout = {dev.id: dev}, {held.id: held}
    doc = ds.load_manifest()[0]
    dev.versions = held.versions = [doc.version]
    dev.claims = [ds.Claim(text="A", any_of=[ds.Span(doc=doc.id, lines=(1, 2))])]
    held.claims = [ds.Claim(text="B", any_of=[
        ds.Span(doc=doc.id, lines=(4, 4)), ds.Span(doc=doc.id, lines=(2, 3))
    ])]
    with pytest.raises(ValueError, match="相同原文行"):
        ds.check_evidence(data, {doc.id: doc}, {doc.id: ["a", "b", "c", "d"]})
