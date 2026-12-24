"""Unit tests for leakage grouping, candidate retrieval, the group-aware splitter and config loading."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from se363_dataset_split.cli import check_split_invariants
from se363_dataset_split.config import ConfigError, LeakageConfig, load_config
from se363_dataset_split.grouping import DecisionError, ReviewDecision, build_groups
from se363_dataset_split.leakage import normalize_title, retrieve_candidates
from se363_dataset_split.splitter import FeatureBlock, assign_groups
from se363_nlp_core.contracts import Article, ArticleAnnotation, Event

LEAK = LeakageConfig(0.55, 0.45, 0.25, 168, 72, 0.12, 10)


def _decision(a: str, b: str, relation: str) -> ReviewDecision:
    return ReviewDecision.from_dict({"article_a": a, "article_b": b, "relation": relation})


def test_groups_link_only_confirmed_relations() -> None:
    decisions = [
        _decision("b", "a", "same_event"),
        _decision("b", "c", "near_duplicate"),
        _decision("d", "e", "related_distinct"),
        _decision("e", "f", "uncertain"),
        _decision("f", "g", "unrelated"),
    ]
    groups = build_groups("abcdefg", decisions)
    assert groups["g-a"] == ["a", "b", "c"]
    assert sorted(len(m) for m in groups.values()) == [1, 1, 1, 1, 3]
    assert sorted(x for m in groups.values() for x in m) == list("abcdefg")


def test_group_ids_are_order_independent() -> None:
    d1 = [_decision("x", "y", "same_event"), _decision("y", "z", "exact_duplicate")]
    assert build_groups(["z", "y", "x"], d1) == build_groups(["x", "y", "z"], list(reversed(d1)))


def test_decision_validation() -> None:
    with pytest.raises(DecisionError):
        _decision("a", "b", "same_company")
    with pytest.raises(DecisionError):
        _decision("a", "a", "same_event")
    with pytest.raises(DecisionError):
        build_groups(["a"], [_decision("a", "zz", "same_event")])


def _article(i: str, title: str, body: str, when: str, source: str = "s1") -> Article:
    return Article(i, source, title, body, when)


def test_retrieval_finds_duplicates_and_ignores_unrelated() -> None:
    body = "Công ty A ký hợp đồng mua 20 máy bay trị giá 19 tỷ USD tại Miami ngày 13/12. " * 5
    articles = {
        "a1": _article("a1", "Công ty A mua 20 máy bay", body, "2026-12-14T01:00:00+07:00"),
        "a2": _article("a2", "Công ty A mua 20 máy bay!", body, "2026-12-14T03:00:00+07:00", "s2"),
        "a3": _article(
            "a3",
            "Giá rau tăng mạnh",
            "Rau xanh tại chợ đầu mối tăng giá do mưa lũ. " * 5,
            "2026-10-01T03:00:00+07:00",
        ),
        "a4": _article(
            "a4",
            "Lãi suất tiết kiệm",
            "Ngân hàng điều chỉnh lãi suất huy động kỳ hạn dài. " * 5,
            "2026-11-01T03:00:00+07:00",
        ),
    }
    pairs = retrieve_candidates(articles, {"a1": "h", "a2": "h", "a3": "x", "a4": "y"}, {}, LEAK)
    keys = {p.key for p in pairs}
    assert ("a1", "a2") in keys
    assert all("a3" not in k or "a4" not in k for k in keys)
    top = next(p for p in pairs if p.key == ("a1", "a2"))
    assert {"content_hash", "normalized_title"} <= set(top.signals)
    assert retrieve_candidates(articles, {}, {}, LEAK) == retrieve_candidates(articles, {}, {}, LEAK)


def test_event_signal_requires_shared_participant_and_some_text_overlap() -> None:
    text = "Tập đoàn B công bố kết quả kinh doanh quý ba với lợi nhuận tăng mạnh so với cùng kỳ. "
    articles = {
        "e1": _article(
            "e1", "B báo lãi quý 3", text * 3 + "Doanh thu đạt kỷ lục.", "2026-10-21T01:00:00+07:00"
        ),
        "e2": _article(
            "e2", "Lợi nhuận B tăng", text * 2 + "Cổ phiếu tăng trần.", "2026-10-21T20:00:00+07:00"
        ),
    }
    ann = {i: ArticleAnnotation(i, (), (Event("earnings", ("B",), ("lợi nhuận",)),)) for i in articles}
    pairs = retrieve_candidates(articles, {}, ann, LEAK)
    assert any("event_signal" in p.signals for p in pairs)


def test_normalize_title() -> None:
    assert normalize_title("  Giá  VÀNG, hôm nay! ") == "giá vàng hôm nay"


def _toy_split(seed: int, pinned: dict[str, str] | None = None):
    rng = np.random.default_rng(0)
    group_ids = [f"g{i:03d}" for i in range(200)]
    sizes = {g: (3 if i % 25 == 0 else 1) for i, g in enumerate(group_ids)}
    feats = np.zeros((200, 4))
    feats[:, 0] = [sizes[g] for g in group_ids]
    feats[:, 1] = rng.integers(0, 3, 200)
    feats[:, 2] = 0
    feats[[5, 50, 120, 180], 2] = 1  # a rare label with four carriers
    feats[:, 3] = rng.integers(0, 2, 200)
    blocks = [
        FeatureBlock("n", ("n",), 1.0),
        FeatureBlock("lab", ("common", "rare"), 2.0, coverage=True),
        FeatureBlock("z", ("zero",), 1.0),
    ]
    total = sum(sizes.values())
    targets = {"train": total - 2 * (total // 10), "dev": total // 10, "test": total // 10}
    return (
        group_ids,
        sizes,
        assign_groups(group_ids, sizes, feats, blocks, targets, pinned or {}, seed, 5000),
        targets,
    )


def test_splitter_is_deterministic_and_keeps_groups_whole() -> None:
    gids, sizes, r1, targets = _toy_split(7)
    _, _, r2, _ = _toy_split(7)
    assert r1.assignment == r2.assignment
    assert set(r1.assignment) == set(gids)
    assert sum(r1.size_by_split.values()) == sum(sizes.values())
    assert r1.missing_coverage == []
    for split, target in targets.items():
        assert abs(r1.size_by_split[split] - target) <= 3


def test_splitter_respects_pinned_groups() -> None:
    pinned = {"g005": "train", "g050": "train", "g000": "train"}
    _, _, result, _ = _toy_split(11, pinned)
    assert all(result.assignment[g] == "train" for g in pinned)


def _files(rows: dict[str, list[dict[str, object]]]) -> dict[str, str]:
    return {
        f"{s}.jsonl": "".join(json.dumps(r) + "\n" for r in rows.get(s, [])) for s in ("train", "dev", "test")
    }


def test_invariants_detect_overlap_crossing_and_pilot_misplacement() -> None:
    ok = _files(
        {
            "train": [{"article_id": "a", "group_id": "g1", "owner_reviewed_pilot": True}],
            "dev": [{"article_id": "b", "group_id": "g2", "owner_reviewed_pilot": False}],
            "test": [{"article_id": "c", "group_id": "g3", "owner_reviewed_pilot": False}],
        }
    )
    assert check_split_invariants(ok, 3) == []
    bad = _files(
        {
            "train": [{"article_id": "a", "group_id": "g1", "owner_reviewed_pilot": False}],
            "dev": [{"article_id": "a", "group_id": "g1", "owner_reviewed_pilot": True}],
        }
    )
    problems = " ".join(check_split_invariants(bad, 3))
    assert "in train and dev" in problems
    assert "not in train" in problems
    assert "cross splits" in problems
    assert "expected 3" in problems


def _write_config(tmp: Path, **overrides: str) -> Path:
    for name in ("a.jsonl", "b.jsonl", "c.jsonl", "d.json"):
        (tmp / name).write_text("", encoding="utf-8")
    targets = overrides.get("targets", "{ train = 8, dev = 1, test = 1 }")
    text = f"""version = "t"
[inputs]
articles = "a.jsonl"
annotations = "b.jsonl"
record_manifest = "c.jsonl"
owner_review_record = "d.json"
[expectations]
articles = 10
[leakage]
title_char_cosine = {overrides.get("title", "0.5")}
content_cosine = 0.4
content_cosine_near_date = 0.2
near_date_hours = 24
event_signal_hours = 24
event_signal_content_cosine = 0.1
max_component_size = 5
[split]
output_dir = "out"
seed = 1
targets = {targets}
search_iterations = 10
"""
    path = tmp / "c.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_config_loads_and_validates(tmp_path: Path) -> None:
    cfg = load_config(_write_config(tmp_path), tmp_path)
    assert cfg.targets == {"train": 8, "dev": 1, "test": 1}
    assert cfg.leakage.max_component_size == 5
    with pytest.raises(ConfigError):
        load_config(_write_config(tmp_path, title="1.5"), tmp_path)
    with pytest.raises(ConfigError):
        load_config(_write_config(tmp_path, targets="{ train = 8, dev = 1 }"), tmp_path)
