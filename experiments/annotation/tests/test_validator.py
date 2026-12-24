"""Synthetic tests for the annotation schemas, span resolver, builder and validators."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest

from annotation_tools import spans
from annotation_tools.build import build_record
from annotation_tools.validator import (
    find_duplicate_pairs,
    pair_id,
    schema_errors,
    validate_article_record,
    validate_pair_record,
)

A = "a" * 64
B = "b" * 64
ARTICLE = {"article_id": A, "article_version": 1, "content_hash": B,
           "title": "FPT báo lãi tăng.", "clean_content": "FPT công bố lợi nhuận tăng."}

# The complete synthetic record from guideline section 3.6, verbatim.
GUIDELINE_RECORD = {
    "article_id": A, "article_version": 1, "content_hash": B,
    "entities": [
        {"mention_id": "m1", "label": "COMPANY", "company_id": "c1",
         "span": {"field": "title", "start": 0, "end": 3, "text": "FPT"}},
        {"mention_id": "m2", "label": "COMPANY", "company_id": "c1",
         "span": {"field": "clean_content", "start": 0, "end": 3, "text": "FPT"}},
    ],
    "companies": [{"company_id": "c1", "canonical_name": "FPT", "industry": "unknown",
                   "industry_evidence": []}],
    "events": [{
        "event_id": "e1", "event_type": "earnings", "summary": "FPT công bố lợi nhuận tăng.",
        "trigger": {"field": "title", "start": 4, "end": 16, "text": "báo lãi tăng"},
        "evidence": [{"field": "title", "start": 0, "end": 16, "text": "FPT báo lãi tăng"}],
        "participants": [{"company_id": "c1", "role": "actor"}],
        "event_date": None, "time_expression": None, "status": "occurred", "object": "lợi nhuận",
    }],
    "primary_event_id": "e1",
    "target_impacts": [{
        "company_id": "c1", "event_ids": ["e1"], "impact": "positive", "status": "LABELED",
        "evidence": [{"field": "title", "start": 0, "end": 16, "text": "FPT báo lãi tăng"}],
        "effect_timing": "realized", "reason": "Bài báo nêu lợi nhuận tăng.",
    }],
    "metadata": {"annotation_run_id": "synthetic-demo", "annotator_id": "demo", "model_id": None,
                 "guideline_version": "v0.1-pilot", "prompt_sha256": None,
                 "annotated_at": "2026-12-16T00:00:00Z", "review_status": "NOT_REVIEWED",
                 "review_flags": [], "notes": None},
}


def record() -> dict:
    return copy.deepcopy(GUIDELINE_RECORD)


def test_guideline_synthetic_record_is_valid() -> None:
    assert validate_article_record(record(), ARTICLE) == ([], [])


def test_unknown_field_and_bad_enum_rejected_by_schema() -> None:
    bad = record()
    bad["extra"] = 1
    bad["events"][0]["event_type"] = "aspect"
    errors = schema_errors(bad)
    assert any("extra" in e for e in errors) and any("aspect" in e for e in errors)


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda r: r["entities"][0]["span"].update(end=4, text="FPT "), "edge whitespace"),
        (lambda r: r["entities"][0]["span"].update(text="FTP"), "text mismatch"),
        (lambda r: r["entities"][0]["span"].update(end=99), "out of range"),
        (lambda r: r["entities"][1].update(company_id="c2"), "unknown c2"),
        (lambda r: r["events"][0]["participants"].append({"company_id": "c9", "role": "other"}),
         "participant c9 unknown"),
        (lambda r: r.update(primary_event_id=None), "primary_event_id must be null iff"),
        (lambda r: r.update(events=[], primary_event_id=None), "target_impacts must be empty"),
        (lambda r: r["target_impacts"][0].update(event_ids=["e7"]), "unknown e7"),
        (lambda r: r["target_impacts"].append(copy.deepcopy(r["target_impacts"][0])),
         "more than one impact"),
        (lambda r: r.update(content_hash="c" * 64), "content_hash differs"),
    ],
)
def test_semantic_violations(mutate, expected: str) -> None:
    bad = record()
    mutate(bad)
    errors, _ = validate_article_record(bad, ARTICLE)
    assert any(expected in e for e in errors), errors


def test_overlapping_ner_spans_rejected() -> None:
    bad = record()
    bad["entities"].append({"mention_id": "m3", "label": "COMPANY", "company_id": "c1",
                            "span": {"field": "title", "start": 1, "end": 3, "text": "PT"}})
    errors, _ = validate_article_record(bad, ARTICLE)
    assert any("overlapping" in e for e in errors)


def test_labeled_requires_impact_and_evidence_needs_review_requires_null() -> None:
    bad = record()
    bad["target_impacts"][0].update(impact=None)
    assert schema_errors(bad)
    bad = record()
    bad["target_impacts"][0].update(evidence=[])
    assert schema_errors(bad)
    review = record()
    review["target_impacts"][0].update(status="NEEDS_REVIEW", impact="neutral")
    assert schema_errors(review)
    review["target_impacts"][0].update(impact=None, evidence=[])
    errors, warnings = validate_article_record(review, ARTICLE)
    assert errors == [] and any("NEEDS_REVIEW" in w for w in warnings)


def test_regulator_labelled_company_is_flagged() -> None:
    article = dict(ARTICLE, title="Ngân hàng Nhà nước ban hành quy định mới về tín dụng.")
    rec = record()
    rec["entities"] = [{"mention_id": "m1", "label": "COMPANY", "company_id": "c1",
                        "span": {"field": "title", "start": 0, "end": 18, "text": "Ngân hàng Nhà nước"}}]
    rec["events"][0].update(trigger={"field": "title", "start": 19, "end": 27, "text": "ban hành"},
                            evidence=[{"field": "title", "start": 19, "end": 27, "text": "ban hành"}])
    rec["target_impacts"][0]["evidence"] = [{"field": "title", "start": 19, "end": 27, "text": "ban hành"}]
    errors, warnings = validate_article_record(rec, article)
    assert errors == [] and any("regulator" in w for w in warnings)


def test_span_resolver_requires_occurrence_for_repeated_quotes() -> None:
    article = dict(ARTICLE, clean_content="FPT và FPT Telecom. FPT tăng.")
    with pytest.raises(spans.SpanError, match="occurrence required"):
        spans.resolve(article, "clean_content", "FPT")
    span = spans.resolve(article, "clean_content", "FPT", occurrence=3)
    assert article["clean_content"][span["start"]:span["end"]] == "FPT" and span["start"] == 20
    with pytest.raises(spans.SpanError, match="not found"):
        spans.resolve(article, "clean_content", "Viettel")


def test_span_offsets_are_code_points_not_bytes() -> None:
    article = dict(ARTICLE, clean_content="Đầu tư vào Vingroup")
    span = spans.resolve(article, "clean_content", "Vingroup")
    assert (span["start"], span["end"]) == (11, 19)


def _draft() -> dict:
    return {
        "article_id": A,
        "entities": [
            {"mention_id": "m1", "label": "COMPANY", "company_id": "c1",
             "span": {"field": "title", "quote": "FPT"}},
            {"mention_id": "m2", "label": "COMPANY", "company_id": "c1",
             "span": {"field": "clean_content", "quote": "FPT"}},
        ],
        "companies": [{"company_id": "c1", "canonical_name": "FPT", "industry": "unknown",
                       "industry_evidence": []}],
        "events": [{
            "event_id": "e1", "event_type": "earnings", "summary": "FPT công bố lợi nhuận tăng.",
            "trigger": {"field": "title", "quote": "báo lãi tăng"},
            "evidence": [{"field": "title", "quote": "FPT báo lãi tăng"}],
            "participants": [{"company_id": "c1", "role": "actor"}],
            "event_date": None, "time_expression": None, "status": "occurred", "object": "lợi nhuận",
        }],
        "primary_event_id": "e1",
        "target_impacts": [{
            "company_id": "c1", "event_ids": ["e1"], "impact": "positive", "status": "LABELED",
            "evidence": [{"field": "title", "quote": "FPT báo lãi tăng"}],
            "effect_timing": "realized", "reason": "Bài báo nêu lợi nhuận tăng.",
        }],
        "review_flags": ["annotator: sample"],
        "notes": None,
    }


RUN = {"annotation_run_id": "synthetic-demo", "annotator_id": "demo", "model_id": None,
       "guideline_version": "v0.1-pilot", "prompt_sha256": None}


def test_builder_reproduces_guideline_record() -> None:
    built, outcome = build_record(_draft(), ARTICLE, RUN, now=datetime(2026, 12, 16, tzinfo=UTC))
    assert outcome["errors"] == []
    expected = record()
    expected["metadata"]["review_flags"] = ["annotator: sample"]
    assert built == expected


def test_builder_rejects_ungroundable_quote() -> None:
    draft = _draft()
    draft["events"][0]["evidence"][0]["quote"] = "FPT báo lỗ"
    built, outcome = build_record(draft, ARTICLE, RUN)
    assert built is None and "not found" in outcome["errors"][0]


def _pair() -> dict:
    left = {"article_id": A, "article_version": 1, "event_id": "e1"}
    right = {"article_id": B, "article_version": 1, "event_id": "e2"}
    span = {"field": "title", "start": 0, "end": 3, "text": "FPT"}
    return {"pair_id": pair_id(left, right, "run-1"), "left": left, "right": right,
            "article_annotation_run_id": "run-1", "label": "SAME_EVENT", "status": "LABELED",
            "reason": "Cùng công bố KQKD quý III/2026.", "left_evidence": [span],
            "right_evidence": [span], "candidate_method": ["tfidf_content"],
            "hard_negative": False, "metadata": record()["metadata"]}


def test_pair_record_rules() -> None:
    assert validate_pair_record(_pair()) == []
    swapped = _pair()
    swapped["left"], swapped["right"] = swapped["right"], swapped["left"]
    assert any("canonical order" in e for e in validate_pair_record(swapped))
    uncertain = _pair()
    uncertain.update(status="UNCERTAIN")
    assert validate_pair_record(uncertain)  # label must be null
    uncertain.update(label=None, hard_negative=None)
    assert validate_pair_record(uncertain) == []
    hard = _pair()
    hard.update(hard_negative=True)
    assert validate_pair_record(hard)  # hard negative must be DIFFERENT_EVENT
    self_pair = _pair()
    self_pair["right"] = dict(self_pair["left"])
    self_pair["pair_id"] = pair_id(self_pair["left"], self_pair["right"], "run-1")
    assert any("self-pair" in e for e in validate_pair_record(self_pair))
    assert find_duplicate_pairs([_pair(), _pair()]) == [_pair()["pair_id"]]


def test_pair_endpoint_integrity() -> None:
    other_run = {(A, 1): record(), (B, 1): record()}
    assert any("another run" in e for e in validate_pair_record(_pair(), annotations=other_run))
    same_run = copy.deepcopy(other_run)
    for annotation in same_run.values():
        annotation["metadata"]["annotation_run_id"] = "run-1"
    errors = validate_pair_record(_pair(), annotations=same_run)
    assert errors == ["right event e2 not in article annotation"]
    assert validate_pair_record(_pair(), annotations={(A, 1): same_run[(A, 1)]}) == [
        "right article annotation not found"]
