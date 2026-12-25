"""Scoring with the unchanged Initial Baseline evaluator (eval-v3).

Every model's predictions are canonical span rows ``{"article_id", "status", "entities": [{field, start,
end, label, text}], "alignment": {...}}``; they are passed to ``se363_baseline.evaluation.evaluate_a0``
with the EvalConfig read from the baseline's own config file, so thresholds, bins, bootstrap resamples and
seed are those of the Initial Baseline. Token-level scores below are diagnostics only."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.config import EvalConfig, load_config
from se363_baseline.evaluation import evaluate_a0
from se363_nlp_core.contracts import ENTITY_LABELS, EntityMention

from se363_experiment_a.data import Dataset, RepoPaths

PRIMARY_METRIC = "strict_micro_f1"


def eval_config(root: Path) -> EvalConfig:
    paths = RepoPaths(root)
    return load_config(paths.baseline_config, root).evaluation


def check_predictions(
    predictions: Mapping[str, Mapping[str, Any]], dataset: Dataset, ids: Sequence[str]
) -> dict[str, int]:
    """Fail fast on malformed rows: every entity must be grounded exactly in its article field."""
    counts = Counter()
    for aid in ids:
        row = predictions.get(aid)
        if row is None:
            counts["missing_articles"] += 1
            continue
        for ent in row.get("entities", []):
            err = EntityMention.from_dict(ent).check(dataset.articles[aid])
            if err:
                raise ValueError(f"{aid}: {err}")
            counts["entities"] += 1
    extra = set(predictions) - set(ids)
    if extra:
        raise ValueError(f"{len(extra)} predicted articles are outside the evaluated split")
    return dict(counts)


def evaluate(
    predictions: Mapping[str, Mapping[str, Any]], dataset: Dataset, ids: Sequence[str], ev: EvalConfig
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    check_predictions(predictions, dataset, ids)
    return evaluate_a0(predictions, dataset.references, dataset.articles, ids, ev, dataset.groups)


def headline(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Flat summary of one eval-v3 metrics object (used by training logs and A09)."""
    s, o = metrics["strict_micro"], metrics["overlap_micro"]
    row = {
        "strict_micro_precision": s["precision"],
        "strict_micro_recall": s["recall"],
        "strict_micro_f1": s["f1"],
        "strict_macro_f1": metrics["strict_macro_f1"],
        "overlap_micro_f1": o["f1"],
        "overlap_macro_f1": metrics["overlap_macro_f1"],
        "tp": s["tp"],
        "fp": s["fp"],
        "fn": s["fn"],
    }
    ci = metrics.get("bootstrap", {}).get("strict_micro_f1")
    if isinstance(ci, Mapping) and ci.get("ci95"):
        row["strict_micro_f1_ci_low"], row["strict_micro_f1_ci_high"] = ci["ci95"]
    for label in ENTITY_LABELS:
        per = metrics["strict_per_label"][label]
        row[f"{label}_f1"] = per["f1"]
    return row


def strict_macro_prf(metrics: Mapping[str, Any]) -> dict[str, float]:
    """Macro precision and recall (mean over labels) next to the evaluator's macro F1."""
    per = metrics["strict_per_label"]
    labels = list(metrics.get("macro_labels", ENTITY_LABELS))
    return {
        "strict_macro_precision": round(sum(per[lab]["precision"] for lab in labels) / len(labels), 4),
        "strict_macro_recall": round(sum(per[lab]["recall"] for lab in labels) / len(labels), 4),
        "strict_macro_f1": metrics["strict_macro_f1"],
    }


def token_diagnostics(gold_tags: Sequence[Sequence[str]], pred_tags: Sequence[Sequence[str]]) -> dict[str, Any]:
    """Word-level tag accuracy and non-O tag F1. Diagnostic only; never the primary metric."""
    total = correct = tp = fp = fn = 0
    for g_seq, p_seq in zip(gold_tags, pred_tags, strict=True):
        for g, p in zip(g_seq, p_seq, strict=True):
            total += 1
            correct += g == p
            if p != "O" and p == g:
                tp += 1
            else:
                fp += p != "O"
                fn += g != "O"
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {
        "diagnostic_only": True,
        "word_tag_accuracy": round(correct / total, 6) if total else None,
        "word_tag_micro_f1_non_o": round(2 * prec * rec / (prec + rec), 6) if prec + rec else 0.0,
        "words": total,
    }
