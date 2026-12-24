"""Unit tests for the Phase 3.19 helpers on small hand-built fixtures (no repository data needed)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from se363_baseline.config import EvalConfig  # noqa: E402
from se363_nlp_core.contracts import Article, ArticleAnnotation, EntityMention, Event  # noqa: E402

from advanced_eda import dataset as ds  # noqa: E402
from advanced_eda import event_errors as ee  # noqa: E402
from advanced_eda import ner_errors as ne  # noqa: E402
from advanced_eda import system as sy  # noqa: E402
from advanced_eda.data import Context, verify_sha256sums  # noqa: E402
from advanced_eda.reporting import write_checksums  # noqa: E402

S1 = "FPT ký hợp đồng 50 triệu USD với NEC tại Tokyo."
S2 = "Ông Bình cho biết FPT sẽ mở văn phòng tại Hà Nội."
CONTENT = f"{S1}\n{S2}"
EV = EvalConfig("t", 0.5, 0.1, (100,), (5.0,), (1, 2), 10, 1, "article")


def span(text: str, label: str, start_at: int = 0) -> EntityMention:
    start = CONTENT.index(text, start_at)
    return EntityMention("clean_content", start, start + len(text), label, text)


def make_ctx(entities=(), events=(), dev_entities=None) -> Context:
    a = Article("a", "cafef", "T", CONTENT, "2026-12-01T00:00:00+07:00")
    b = Article("b", "tuoitre", "T", CONTENT, "2026-12-02 08:00:00")
    refs = {
        "a": ArticleAnnotation("a", tuple(entities), tuple(events)),
        "b": ArticleAnnotation("b", tuple(dev_entities if dev_entities is not None else entities), ()),
    }
    return Context(
        {"a": a, "b": b},
        refs,
        {"a": "train", "b": "dev"},
        {"a": {"group_id": "g1"}, "b": {"group_id": "g2"}},
        {"train": ["a"], "dev": ["b"]},
    )


def test_normalize_form_and_surface_overlap() -> None:
    assert ds.normalize_form("  Ngân  hàng (VCB). ") == "ngân hàng (vcb"
    ctx = make_ctx(
        [span("FPT", "COMPANY"), span("Tokyo", "LOCATION")],
        dev_entities=[span("FPT", "COMPANY"), span("NEC", "COMPANY")],
    )
    ents = ds.entity_frame(ctx)
    table = ds.surface_overlap(ents).set_index("label")
    assert table.loc["COMPANY", "dev_forms"] == 2 and table.loc["COMPANY", "form_seen_rate"] == 0.5
    assert table.loc["LOCATION", "dev_forms"] == 0
    assert ds.frequency_bucket(0) == "unseen" and ds.frequency_bucket(11) == ">10"


def test_article_frame_counts_and_timezone() -> None:
    ctx = make_ctx([span("FPT", "COMPANY"), span("FPT", "COMPANY", 10)], [Event("business_deal", ("FPT",), (S1,))])
    frame = ds.article_frame(ctx, count_tokens=len).set_index("article_id")
    assert frame.loc["a", "n_COMPANY"] == 2 and frame.loc["a", "n_distinct_forms"] == 1
    assert frame.loc["a", "ev_business_deal"] == 1 and frame.loc["a", "event_bucket"] == "1"
    assert frame.loc["b", "published_at"].hour == 8  # naive split times are Vietnam local time
    assert frame.loc["a", "tokens"] == len(f"T\n{CONTENT}")


def test_long_tail_and_cooccurrence() -> None:
    tail = ds.long_tail(pd.Series(["a"] * 8 + ["b", "c"]))
    assert tail["forms"] == 3 and tail["singleton_forms_share"] == round(2 / 3, 4)
    assert tail["top10pct_forms_mention_share"] == 0.8
    co = ds.cooccurrence(pd.DataFrame({"x": [1, 0, 2], "y": [1, 1, 0]}))
    assert co.loc["x", "y"] == 1 and co.loc["x", "x"] == 2


def test_annotation_diagnostics_find_rule_violations_and_unlabelled_occurrences() -> None:
    entities = [span("FPT", "COMPANY"), span("Ông Bình", "PERSON"), span("Hà Nội", "LOCATION")]
    ctx = make_ctx(entities)
    hits = ds.boundary_rule_violations(ds.entity_frame(ctx))
    assert set(hits["rule"]) == {"honorific or title kept"}
    unlabelled = ds.unlabeled_occurrences(ctx)
    assert len(unlabelled[unlabelled["article_id"] == "a"]) == 1  # the second "FPT" (in S2) has no label
    overlap_ctx = make_ctx([span("FPT ký", "COMPANY"), span("FPT", "COMPANY")])
    assert len(ds.overlapping_spans(overlap_ctx)) == 2  # one per article (both articles share entities)


def test_participant_issues_and_robust_outliers() -> None:
    ctx = make_ctx([span("FPT", "COMPANY")], [Event("business_deal", ("FPT", "Samsung", "FPT"), (S1,))])
    issues = ds.participant_issues(ctx)
    assert set(issues["participant"]) == {"Samsung", "<duplicate participant in one event>"}
    frame = pd.DataFrame({"v": [1, 1, 1, 2, 2, 2, 50]})
    assert ds.robust_outliers(frame, "v")["v"].tolist() == [50]


def test_mention_tables_reproduce_strict_counts_and_form_omission() -> None:
    gold = [
        span("FPT", "COMPANY"),
        span("FPT", "COMPANY", 10),
        span("NEC", "COMPANY"),
        span("Tokyo", "LOCATION"),
    ]
    ctx = make_ctx(dev_entities=gold)
    preds = {
        "b": {
            "status": "ok",
            "entities": [g.to_dict() for g in gold[:2]] + [span("Hà Nội", "LOCATION").to_dict()],
        }
    }
    errors = [{"article_id": "b", "side": "missing", "category": "no_overlap", **g.to_dict()} for g in gold[2:]]
    errors.append(
        {
            "article_id": "b",
            "side": "spurious",
            "category": "no_overlap",
            **span("Hà Nội", "LOCATION").to_dict(),
        }
    )
    ref, pred = ne.mention_tables(ctx, preds, errors, ["b"])
    assert ne.recompute_from_tables(ref, pred) == {
        "tp": 2,
        "fp": 1,
        "fn": 2,
        "precision": 0.6667,
        "recall": 0.5,
        "f1": 0.5714,
    }
    omission = ne.form_omission(ref, pred).set_index("form")
    assert not omission.loc["fpt", "omitted"] and omission.loc["nec", "omitted"]
    sliced = ne.slice_prf(ref, pred, "label").set_index("label")
    assert sliced.loc["COMPANY", "recall"] == 2 / 3 and sliced.loc["LOCATION", "precision"] == 0.0
    assert "[[NEC]]" in ne.excerpt(CONTENT, gold[2].start, gold[2].end, 5)


def test_failed_article_predictions_are_not_scored() -> None:
    ctx = make_ctx(dev_entities=[span("FPT", "COMPANY")])
    preds = {"b": {"status": "failed", "entities": [span("FPT", "COMPANY").to_dict()]}}
    errors = [{"article_id": "b", "side": "missing", "category": "no_overlap", **span("FPT", "COMPANY").to_dict()}]
    ref, pred = ne.mention_tables(ctx, preds, errors, ["b"])
    assert len(pred) == 0 and ref["status"].tolist() == ["no_overlap"]


def test_chunk_window_losses() -> None:
    ref = pd.DataFrame(
        [
            {"article_id": "b", "field": "clean_content", "start": 5, "end": 9},
            {"article_id": "b", "field": "clean_content", "start": 40, "end": 44},
        ]
    )
    rows = [
        {"article_id": "b", "chunk_start": 0, "chunk_end": 30, "error": None, "finish_reason": "stop"},
        {"article_id": "b", "chunk_start": 20, "chunk_end": 60, "error": None, "finish_reason": "length"},
    ]
    assert ne.chunk_window_losses(ref, rows)["start"].tolist() == [40]


def test_event_tables_statuses_and_participant_causes() -> None:
    gold_events = [
        Event("business_deal", ("FPT", "NEC"), (S1,)),
        Event("product_operations", ("FPT",), (S2,)),
    ]
    ctx = make_ctx()
    ctx.references["b"] = ArticleAnnotation("b", (span("FPT", "COMPANY"), span("NEC", "COMPANY")), tuple(gold_events))
    preds = {
        "b": {
            "status": "ok",
            "events": [
                {"event_type": "business_deal", "participants": ["Công ty FPT", "Samsung"], "evidence": [S1]},
                {"event_type": "earnings", "participants": [], "evidence": [S2]},
                {"event_type": "other", "participants": [], "evidence": ["Tokyo"]},
            ],
        }
    }
    t = ee.event_tables(ctx, preds, ["b"], EV)
    assert t["gold"]["status"].tolist() == ["typed_tp", "wrong_type"]
    assert t["pred"]["status"].tolist() == ["typed_tp", "wrong_type", "spurious"]
    assert t["pred"]["detection_matched"].sum() == 2 and t["pred"]["redundant"].tolist() == [
        False,
        False,
        True,
    ]
    parts = t["participants"][t["participants"]["gold_index"] == 0]
    causes = dict(zip(parts["name"], parts["cause"], strict=True))
    assert causes["fpt"] == "surface_variant_of_predicted"
    assert causes["công ty fpt"] == "surface_variant_of_reference"
    assert causes["samsung"] == "ungrounded_name" and causes["nec"] == "not_extracted"


def test_alias_keys_and_other_cues() -> None:
    assert ee.alias_key("Công ty Cổ phần Hanel (HNL)") == "hanel"
    assert ee.is_surface_variant("Vingroup", "Tập đoàn Vingroup") and not ee.is_surface_variant("FPT", "fpt")
    assert ee.primary_cue("VN-Index tăng 10 điểm trong phiên") == "market_move"
    assert ee.primary_cue("Lễ trao giải thưởng doanh nghiệp") == "award_ranking"
    assert ee.primary_cue("Không có gì") == "no_cue"


def test_request_frame_latency_kinds() -> None:
    raw = {
        "a0": [
            {
                "article_id": "x",
                "chunk_index": 0,
                "n_chunks": 2,
                "chunk_start": 0,
                "chunk_end": 10,
                "task": "a0",
                "raw_text": '{"entities": []}',
                "finish_reason": "stop",
                "error": None,
                "prompt_tokens": 100,
                "completion_tokens": 10,
                "latency_s": 2.0,
                "timing": {"first_token_latency_s": 1.0, "decode_s": 1.0},
                "batch_index": 0,
                "batch_requests": 2,
                "batch_wall_s": 3.0,
            },
            {
                "article_id": "x",
                "chunk_index": 1,
                "n_chunks": 2,
                "chunk_start": 5,
                "chunk_end": 20,
                "task": "a0",
                "raw_text": '{"entities": [',
                "finish_reason": "length",
                "error": None,
                "prompt_tokens": 120,
                "completion_tokens": 30,
                "latency_s": 3.0,
                "timing": {},
                "batch_index": 0,
                "batch_requests": 2,
                "batch_wall_s": 3.0,
            },
        ]
    }
    req = sy.request_frame(raw)
    assert req["truncated"].tolist() == [False, True] and req["decode_tokens_per_s"].iloc[0] == 10.0
    batches = sy.batch_frame(req)
    assert len(batches) == 1 and batches["batch_wall_s"].iloc[0] == 3.0
    art = sy.article_frame(req)
    assert art["request_latency_sum_s"].iloc[0] == 5.0 and not art["usable_all"].iloc[0]
    table = sy.latency_table(req["latency_s"].tolist(), "request")
    assert table["n"] == 2 and table["p50"] == 2.5 and table["max"] == 3.0
    assert sy.latency_table([], "empty")["p95"] is None


def test_checksums_roundtrip(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "x.csv").write_text("a\n", encoding="utf-8")
    write_checksums(tmp_path)
    assert verify_sha256sums(tmp_path) == []
    (tmp_path / "sub" / "x.csv").write_text("b\n", encoding="utf-8")
    assert verify_sha256sums(tmp_path) == ["checksum mismatch x.csv"]


@pytest.mark.parametrize("split", ["test"])
def test_context_refuses_test_split(split: str) -> None:
    from se363_baseline.guard import TestSplitLocked

    with pytest.raises(TestSplitLocked):
        make_ctx().split_ids(split)


def test_alias_recoverable_and_money_kind() -> None:
    ref = pd.DataFrame(
        {
            "article_id": ["b", "b", "b"],
            "form": ["buffett", "warren buffett", "hải"],
            "label": ["PERSON"] * 3,
            "status": ["no_overlap", "tp", "no_overlap"],
        }
    )
    pred = pd.DataFrame({"article_id": ["b"], "form": ["warren buffett"], "label": ["PERSON"]})
    assert ne.alias_recoverable(ref, pred).tolist() == [True, False, False]
    assert ne.money_kind("0,25%") == "percent" and ne.money_kind("44 tỷ đồng") == "currency_amount"
    assert ne.money_kind("100.000 xe/năm") == "other_quantity"
    assert ne.is_public_body_or_index("Bộ Công Thương") and ne.is_public_body_or_index("VN-Index")
    assert not ne.is_public_body_or_index("Vingroup")


def test_event_slice_and_overlap_pairs() -> None:
    gold = pd.DataFrame(
        {"source": ["x", "x", "y"], "detection_matched": [True, False, True], "typed_matched": [True, False, False]}
    )
    pred = pd.DataFrame({"source": ["x", "y"], "detection_matched": [True, True], "typed_matched": [True, False]})
    t = ee.event_slice(gold, pred, "source", ["x", "y"]).set_index("source")
    assert t.loc["x", "detection_recall"] == 0.5 and t.loc["x", "typed_precision"] == 1.0
    assert t.loc["x", "typed_f1"] == pytest.approx(2 / 3) and t.loc["y", "typed_f1"] != t.loc["y", "typed_f1"]
    ctx = make_ctx()
    ctx.references["b"] = ArticleAnnotation("b", (), (Event("other", (), (S1,)), Event("other", (), (S2,))))
    preds = {"b": {"events": [{"event_type": "other", "participants": [], "evidence": [S1, S2]}]}}
    pairs = ee.evidence_overlap_pairs(ctx, preds, ["b"])
    assert pairs["gold_index"].tolist() == [0, 1]  # one prediction merging two reference events
