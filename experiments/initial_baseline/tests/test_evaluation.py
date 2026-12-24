"""Evaluator unit tests with hand-computed expected values (eval v3). No model, no data files."""

from __future__ import annotations

from se363_nlp_core.contracts import Article, ArticleAnnotation, EntityMention, Event
from se363_nlp_core.evidence import GroundedSpan

from se363_baseline.config import EvalConfig
from se363_baseline.evaluation import (
    bin_label,
    bootstrap_micro_f1,
    evaluate_a0,
    evaluate_b0,
    evidence_score,
    max_cardinality_assignment,
    prf,
)

S1 = "FPT ký hợp đồng 50 triệu USD với NEC tại Tokyo."
S2 = "Ông Trương Gia Bình cho biết FPT sẽ mở văn phòng tại Hà Nội."
S3 = "Vingroup công bố lợi nhuận 1.000 tỷ đồng."
CONTENT = f"{S1}\n{S2}\n{S3}"
ART = Article("a1", "src1", "FPT và NEC hợp tác", CONTENT, "2026-12-01")
EV = EvalConfig(
    version="test",
    evidence_overlap_threshold=0.5,
    participant_weight=0.1,
    length_bin_edges=(100, 1000),
    entity_density_bin_edges=(5.0, 10.0),
    event_count_bin_edges=(1, 2, 3),
    bootstrap_resamples=200,
    bootstrap_seed=1,
    bootstrap_unit="leakage_group",
)


def span(text: str, field: str = "clean_content", label: str = "COMPANY", start_at: int = 0) -> EntityMention:
    source = ART.title if field == "title" else CONTENT
    start = source.index(text, start_at)
    return EntityMention(field, start, start + len(text), label, text)


def as_pred(m: EntityMention, label: str | None = None) -> dict:
    return {"field": m.field, "start": m.start, "end": m.end, "label": label or m.label, "text": m.text}


# ----------------------------------------------------------------------------------------- assignment


def test_optimal_assignment_finds_more_pairs_than_greedy() -> None:
    # Greedy by score takes (g0, p0) = 1.0 first and leaves g1 unmatched (1 pair).
    # The optimal assignment pairs g0-p1 and g1-p0 (2 pairs).
    scores = [[1.0, 0.9], [0.6, None]]
    assert max_cardinality_assignment(scores) == [(0, 1), (1, 0)]


def test_assignment_prefers_higher_total_at_equal_cardinality_and_handles_empty() -> None:
    assert max_cardinality_assignment([[0.9, 0.2], [0.8, 0.7]]) == [(0, 0), (1, 1)]
    assert max_cardinality_assignment([]) == [] and max_cardinality_assignment([[None]]) == []


def test_bin_labels() -> None:
    assert [bin_label(v, (1, 2, 3)) for v in (0, 1, 2, 3, 7)] == ["<1", "[1,2)", "[2,3)", ">=3", ">=3"]


def test_bootstrap_is_deterministic_and_resamples_groups() -> None:
    rows = [
        {"article_id": "a", "leakage_group": "g", "tp": 1, "fp": 0, "fn": 1},
        {"article_id": "b", "leakage_group": "g", "tp": 0, "fp": 1, "fn": 0},
        {"article_id": "c", "leakage_group": "h", "tp": 2, "fp": 0, "fn": 0},
    ]
    first = bootstrap_micro_f1(rows, lambda r: r["leakage_group"], ("tp", "fp", "fn"), 500, 7)
    again = bootstrap_micro_f1(rows, lambda r: r["leakage_group"], ("tp", "fp", "fn"), 500, 7)
    assert first == again and first["units"] == 2
    assert first["point"] == round(2 * 3 / (2 * 3 + 1 + 1), 4)
    assert first["ci95"][0] <= first["point"] <= first["ci95"][1]


# ------------------------------------------------------------------------------------------------ A0


def test_a0_strict_overlap_boundary_and_confusion_hand_computed() -> None:
    fpt, nec, money, tokyo = (
        span("FPT"),
        span("NEC"),
        span("50 triệu USD", label="MONEY"),
        span("Tokyo", label="LOCATION"),
    )
    hanoi = span("Hà Nội", label="LOCATION")
    gold = {"a1": ArticleAnnotation("a1", (fpt, nec, money, tokyo), ())}
    boundary = {
        "field": "clean_content",
        "start": money.start,
        "end": money.start + 8,
        "label": "MONEY",
        "text": "50 triệu",
    }
    pred = {
        "a1": {
            "status": "ok",
            "n_chunks": 1,
            "entities": [as_pred(fpt), as_pred(nec, "PERSON"), boundary, as_pred(hanoi)],
            "alignment": {"unaligned": 1, "duplicates": 2, "invalid": 1},
            "unaligned_items": [{"field": "clean_content", "label": "COMPANY", "text": "Samsung"}],
        }
    }
    m, rows, errors = evaluate_a0(pred, gold, {"a1": ART}, ["a1"], EV, {"a1": "g1"})
    assert m["strict_micro"] == prf(1, 3, 3)
    assert m["overlap_micro"] == prf(2, 2, 2)  # FPT exact + MONEY boundary
    assert m["strict_per_label"]["COMPANY"] == {**prf(1, 0, 1), "support": 2}
    assert m["strict_macro_f1"] == round(prf(1, 0, 1)["f1"] / 4, 4)  # all four labels are active
    assert m["boundary_errors"]["overlap_matched_not_strict"] == 1
    assert m["boundary_errors"]["missing_by_category"] == {
        "label": 1,
        "boundary": 1,
        "label_and_boundary": 0,
        "no_overlap": 1,
    }
    assert m["boundary_errors"]["spurious_by_category"]["no_overlap"] == 1  # Hà Nội
    assert m["label_confusion_exact_span"]["COMPANY"] == {"PERSON": 1}
    assert m["ungrounded_entities"] == 1 and m["duplicate_entities_removed"] == 2 and m["invalid_items"] == 1
    assert rows[0]["overlap_tp"] == 2 and rows[0]["length_bin"] == "[100,1000)"
    assert m["by_source"]["src1"]["tp"] == 1
    assert sum(1 for e in errors if e["side"] == "ungrounded") == 1
    assert m["bootstrap"]["strict_micro_f1"]["units"] == 1


def test_a0_failed_and_missing_articles_keep_reference_in_denominator() -> None:
    gold = {"a1": ArticleAnnotation("a1", (span("FPT"),), ())}
    failed = {"a1": {"status": "failed", "n_chunks": 1, "entities": [as_pred(span("FPT"))]}}
    m, _, _ = evaluate_a0(failed, gold, {"a1": ART}, ["a1"], EV, {})
    assert m["strict_micro"] == prf(0, 0, 1) and m["article_failure_rate"] == 1.0
    m, _, _ = evaluate_a0({}, gold, {"a1": ART}, ["a1"], EV, {})
    assert m["strict_micro"] == prf(0, 0, 1) and m["article_status"] == {"missing": 1}


# ------------------------------------------------------------------------------------------------ B0


def gold(*events: Event) -> dict[str, ArticleAnnotation]:
    return {"a1": ArticleAnnotation("a1", (), tuple(events))}


def pred(*events: dict, status: str = "ok") -> dict[str, dict]:
    return {"a1": {"status": status, "n_chunks": 1, "events": list(events)}}


def ev(t: str, parts: list[str], evidence: list[str]) -> dict:
    return {"event_type": t, "participants": parts, "evidence": evidence}


def b0(p: dict, g: dict, groups: dict | None = None) -> dict:
    metrics, _, _ = evaluate_b0(p, g, {"a1": ART}, ["a1"], EV, groups or {})
    return metrics


def test_b0_detection_is_type_agnostic_and_typed_requires_type() -> None:
    m = b0(pred(ev("earnings", ["FPT", "NEC"], [S1])), gold(Event("business_deal", ("FPT", "NEC"), (S1,))))
    assert m["event_detection_micro"] == prf(1, 0, 0)
    assert m["typed_event_micro"] == prf(0, 1, 1)
    assert m["matched_event_type_accuracy"] == 0.0
    assert m["event_type_confusion"]["business_deal"] == {"earnings": 1}
    assert m["typed_per_type"]["business_deal"]["fn"] == 1 and m["typed_per_type"]["earnings"]["fp"] == 1
    assert m["participants_on_detection_matches"] == prf(2, 0, 0)  # participants judged on detection matches
    assert m["participants_end_to_end"] == prf(0, 2, 2)  # but end-to-end follows the typed matching


def test_b0_two_events_of_the_same_type_are_matched_one_to_one() -> None:
    g = gold(Event("business_deal", ("FPT", "NEC"), (S1,)), Event("business_deal", ("FPT",), (S2,)))
    m = b0(pred(ev("business_deal", ["FPT"], [S2]), ev("business_deal", ["FPT", "NEC"], [S1])), g)
    assert m["typed_event_micro"] == prf(2, 0, 0) and m["participant_exact_set_match"] == 1.0
    assert m["typed_event_macro_f1"] == 1.0 and m["macro_types"] == ["business_deal"]


def test_b0_duplicate_prediction_is_spurious_and_redundant() -> None:
    m = b0(
        pred(ev("business_deal", ["FPT", "NEC"], [S1]), ev("business_deal", ["FPT"], ["FPT ký hợp đồng"])),
        gold(Event("business_deal", ("FPT", "NEC"), (S1,))),
    )
    assert m["typed_event_micro"] == prf(1, 1, 0)
    assert m["spurious_events"] == 1 and m["redundant_predictions"] == 1
    assert m["event_count_mae"] == 1.0


def test_b0_empty_participants_on_both_sides() -> None:
    m = b0(pred(ev("legal_regulatory", [], [S3])), gold(Event("legal_regulatory", (), (S3,))))
    assert m["typed_event_micro"] == prf(1, 0, 0) and m["participant_exact_set_match"] == 1.0
    assert m["participants_on_detection_matches"] == prf(0, 0, 0)


def test_b0_zero_event_articles_and_false_positive_rate() -> None:
    m = b0(pred(), gold())
    assert m["typed_event_micro"] == prf(0, 0, 0) and m["zero_event_false_positive_rate"] == 0.0
    m = b0(pred(ev("other", [], [S3])), gold())
    assert m["typed_event_micro"] == prf(0, 1, 0) and m["zero_event_false_positive_rate"] == 1.0
    assert m["event_count_mae"] == 1.0


def test_b0_partial_evidence_and_threshold() -> None:
    g = gold(Event("earnings", ("Vingroup",), (S3,)))
    assert (
        b0(pred(ev("earnings", ["Vingroup"], ["lợi nhuận 1.000 tỷ đồng"])), g)["typed_event_micro"]["tp"] == 1
    )
    assert b0(pred(ev("earnings", ["Vingroup"], [S1])), g)["typed_event_micro"] == prf(0, 1, 1)
    a = [GroundedSpan("clean_content", 0, 10, "exact")]
    b = [GroundedSpan("clean_content", 6, 30, "exact")]
    assert evidence_score(a, b) == 0.4 and evidence_score(a, [GroundedSpan("title", 0, 10, "exact")]) == 0.0


def test_b0_missing_and_extra_participants() -> None:
    m = b0(
        pred(ev("business_deal", ["fpt ", "Vingroup"], [S1])),
        gold(Event("business_deal", ("FPT", "NEC"), (S1,))),
    )
    assert m["typed_event_micro"]["tp"] == 1 and m["participant_exact_set_match"] == 0.0
    assert m["participants_on_detection_matches"] == prf(1, 1, 1)
    assert m["missing_participants_on_matches"] == 1 and m["spurious_participants_on_matches"] == 1


def test_b0_failed_article_keeps_reference_events() -> None:
    m = b0(
        pred(ev("business_deal", ["FPT"], [S1]), status="failed"),
        gold(Event("business_deal", ("FPT",), (S1,))),
    )
    assert m["typed_event_micro"] == prf(0, 0, 1) and m["article_failure_rate"] == 1.0


def test_b0_grounding_exact_vs_normalized_vs_ungrounded() -> None:
    g = gold(Event("business_deal", ("FPT",), (S1,)))
    lowered = b0(pred(ev("business_deal", ["FPT"], [S1[0].lower() + S1[1:]])), g)
    assert lowered["exact_verbatim_grounding_rate"] == 0.0 and lowered["normalized_grounding_rate"] == 1.0
    assert lowered["normalized_grounding_breakdown"] == {"whitespace_nfc": 0, "lowercase": 1}
    assert lowered["typed_event_micro"]["tp"] == 1  # grounded, so it can match
    paraphrase = b0(pred(ev("business_deal", ["FPT"], ["FPT bắt tay NEC"])), g)
    assert paraphrase["ungrounded_evidence_rate"] == 1.0 and paraphrase["typed_event_micro"] == prf(0, 1, 1)
    assert paraphrase["predicted_events_without_grounded_evidence"] == 1


def test_b0_evidence_token_scores_on_matches() -> None:
    # S1 has 11 word tokens; the prediction covers the first 7.
    m = b0(
        pred(ev("business_deal", ["FPT"], ["FPT ký hợp đồng 50 triệu USD"])),
        gold(Event("business_deal", ("FPT",), (S1,))),
    )
    assert m["evidence_tokens_on_detection_matches"] == prf(7, 0, 4)


def test_b0_ungrounded_participant_is_counted() -> None:
    m = b0(pred(ev("business_deal", ["FPT", "Samsung"], [S1])), gold(Event("business_deal", ("FPT",), (S1,))))
    assert m["predicted_participants"] == 2 and m["ungrounded_participants"] == 1


def test_b0_repeated_excerpt_matches_at_any_occurrence() -> None:
    """First-occurrence grounding (eval v2) would place "FPT ký hợp đồng" in sentence 1 and miss the
    reference evidence in sentence 4; grounding every occurrence fixes that."""
    s4 = "Tháng sau FPT ký hợp đồng với Samsung."
    art = Article("a1", "src1", "T", f"{CONTENT}\n{s4}", "")
    g = {"a1": ArticleAnnotation("a1", (), (Event("business_deal", ("FPT", "Samsung"), (s4,)),))}
    p = pred(ev("business_deal", ["FPT", "Samsung"], ["FPT ký hợp đồng"]))
    m, _, _ = evaluate_b0(p, g, {"a1": art}, ["a1"], EV, {})
    assert m["typed_event_micro"] == prf(1, 0, 0)


def test_b0_slices_and_bootstrap_units() -> None:
    m = b0(
        pred(ev("business_deal", ["FPT"], [S1])), gold(Event("business_deal", ("FPT",), (S1,))), {"a1": "g9"}
    )
    assert m["by_source"]["src1"]["f1"] == 1.0 and m["by_event_count"]["[1,2)"]["articles"] == 1
    assert m["bootstrap"]["typed_event_micro_f1"]["units"] == 1
    assert m["bootstrap"]["typed_event_micro_f1"]["ci95"] == [1.0, 1.0]
