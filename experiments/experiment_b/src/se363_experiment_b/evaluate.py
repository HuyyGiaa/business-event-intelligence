"""Scoring with the unchanged eval-v3 evaluator (``se363_baseline.evaluation.evaluate_b0``, thresholds and
bootstrap from ``baseline_v1_vllm.toml``). Adds only derived views of its output (no new metric logic)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from se363_baseline.evaluation import evaluate_b0
from se363_experiment_a.data import Dataset


def score(
    predictions: Sequence[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
    dataset: Dataset,
    ids: Sequence[str],
    ev: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    by_id = predictions if isinstance(predictions, Mapping) else {p["article_id"]: p for p in predictions}
    return evaluate_b0(by_id, dataset.references, dataset.articles, list(ids), ev, dataset.groups)


def headline(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """The numbers reports compare; every value is copied from the evaluator output (multi-event recall is
    the evaluator's ``by_event_count`` bins of 2 and >= 3 reference events)."""
    out: dict[str, Any] = {}
    for block in (
        "typed_event_micro",
        "event_detection_micro",
        "participants_end_to_end",
        "participants_on_detection_matches",
        "evidence_tokens_on_detection_matches",
    ):
        for m in ("precision", "recall", "f1"):
            out[f"{block}_{m}"] = metrics.get(block, {}).get(m)
    for key in (
        "typed_event_macro_f1",
        "matched_event_type_accuracy",
        "event_count_mae",
        "zero_event_false_positive_rate",
        "exact_verbatim_grounding_rate",
        "ungrounded_evidence_rate",
        "article_failure_rate",
        "article_any_failure_rate",
    ):
        out[key] = metrics.get(key)
    bins = metrics.get("by_event_count", {})
    out["recall_articles_with_2_events"] = bins.get("[2,3)", {}).get("recall")
    out["recall_articles_with_3plus_events"] = bins.get(">=3", {}).get("recall")
    out["typed_f1_ci95"] = metrics.get("bootstrap", {}).get("typed_event_micro_f1", {}).get("ci95")
    return out
