"""Error analysis of the Experiment B Extension (BX01, BX02) against B06 on Dev. Everything here reads the Dev
reference and is a diagnostic of results already produced (never an input of BX01/BX02)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from se363_experiment_b import extension as ext
from se363_experiment_b.analysis.systems import System

COST_RECORD = "experiments/outputs/experiment_b/_extension_costs/bx01_bx02_gpu_cost.json"
PREFLIGHT = "experiments/outputs/experiment_b/_extension_preflight/extension_cpu_preflight.json"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


# ----------------------------------------------------------------------------------------- BX01


def bx01_candidates(root: Path, bx01: System, b06: System, dataset: Any, ev: Any) -> pd.DataFrame:
    """Candidate log of the BX01 run + diagnostic label: is the candidate a typed TP when added to B06 (alone with
    the other filtered candidates of its article, i.e. the naive union)?"""
    log = _jsonl(bx01.run_dir / "predictions/dev_candidate_log.jsonl")
    b03_path = Path(bx01.config["method"]["b03_predictions"])
    b03 = {p["article_id"]: p for p in _jsonl(Path(root) / b03_path)}
    rows = []
    by_article: dict[str, list[dict[str, Any]]] = {}
    for c in log:
        by_article.setdefault(c["article_id"], []).append(c)
    for aid, cs in by_article.items():
        sent = [c for c in cs if c.get("stage") == "verifier"]
        labels = {}
        if sent:
            added = [b03[aid]["events"][c["candidate_index"]] for c in sent]
            ok = ext.candidate_labels(
                dataset.articles[aid],
                dataset.references[aid].events,
                b06.predictions[aid].get("events") or [],
                added,
                ev,
            )
            labels = {c["candidate_index"]: o for c, o in zip(sent, ok, strict=True)}
        for c in cs:
            e = b03[aid]["events"][c["candidate_index"]]
            rows.append(
                {
                    "article_id": aid,
                    "candidate_index": c["candidate_index"],
                    "event_type": e["event_type"],
                    "filter_reason": c["reason"] if c.get("stage") != "verifier" else "to_verifier",
                    "verdict": c.get("verdict"),
                    "added": c.get("decision") == "added",
                    "would_be_tp": labels.get(c["candidate_index"]),
                    "verifier_reason": c.get("verifier_reason"),
                }
            )
    return pd.DataFrame(rows)


def verifier_quality(c: pd.DataFrame) -> pd.DataFrame:
    """The verifier as a binary classifier of the candidates it saw (positive = candidate is a typed TP)."""
    v = c[c.filter_reason == "to_verifier"]
    tp = int((v.added & v.would_be_tp).sum())
    fp = int((v.added & ~v.would_be_tp.astype(bool)).sum())
    fn = int((~v.added & v.would_be_tp.astype(bool)).sum())
    tn = int((~v.added & ~v.would_be_tp.astype(bool)).sum())
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    rows = {
        "candidates seen by the verifier": len(v),
        "ACCEPT": int((v.verdict == "ACCEPT").sum()),
        "REJECT": int((v.verdict == "REJECT").sum()),
        "INVALID (counted as REJECT)": int((v.verdict == "INVALID").sum()),
        "accept rate": round(len(v[v.added]) / len(v), 4) if len(v) else None,
        "correct candidates (would be TP)": tp + fn,
        "correct accepted (TP recovered)": tp,
        "correct rejected": fn,
        "wrong accepted (new FP)": fp,
        "wrong rejected": tn,
        "verifier precision": round(p, 4) if p is not None else None,
        "verifier recall": round(r, 4) if r is not None else None,
        "base rate of correct candidates": round((tp + fn) / len(v), 4) if len(v) else None,
    }
    return pd.DataFrame([{"item": k, "value": v_} for k, v_ in rows.items()])


def verifier_by_type(c: pd.DataFrame) -> pd.DataFrame:
    v = c[c.filter_reason == "to_verifier"].copy()
    v["would_be_tp"] = v.would_be_tp.astype(bool)
    g = v.groupby("event_type")
    return pd.DataFrame(
        {
            "candidates": g.size(),
            "correct": g.would_be_tp.sum(),
            "accepted": g.added.sum(),
            "accepted_correct": g.apply(lambda d: int((d.added & d.would_be_tp).sum()), include_groups=False),
            "rejected_correct": g.apply(lambda d: int((~d.added & d.would_be_tp).sum()), include_groups=False),
        }
    ).reset_index()


def union_oracle(root: Path, dataset: Any, ev: Any) -> pd.DataFrame:
    """Naive union and oracle upper bound (diagnostics reading the Dev labels), recomputed from the pinned inputs."""
    audit = ext.bx01_audit(root, dataset, ev)
    rows = []
    for name, r in audit["_results"].items():
        m = r["metrics"]
        t = m["typed_event_micro"]
        ci = m.get("bootstrap", {}).get("typed_event_micro_f1", {}).get("ci95") or [None, None]
        rows.append(
            {
                "system": name,
                "typed_precision": t["precision"],
                "typed_recall": t["recall"],
                "typed_f1": t["f1"],
                "typed_f1_ci_lo": ci[0],
                "typed_f1_ci_hi": ci[1],
                "tp": t["tp"],
                "fp": t["fp"],
                "fn": t["fn"],
                "zero_event_fp_rate": m.get("zero_event_false_positive_rate"),
            }
        )
    return pd.DataFrame(rows), audit


# ----------------------------------------------------------------------------------------- BX02


def bx02_type_predictions(bx02: System) -> dict[str, dict[str, dict[str, Any]]]:
    return {
        t: {p["article_id"]: p for p in _jsonl(bx02.run_dir / f"predictions/dev_type_{t}_predictions.jsonl")}
        for t in ext.TYPES
    }


def negative_prompt_fp(bx02: System, dataset: Any) -> pd.DataFrame:
    """Per prompt type: (article, type) prompts whose article has no reference event of that type (negative
    prompts), and how many of them produced events (any event there cannot match a reference of that type)."""
    per = bx02_type_predictions(bx02)
    rows = []
    for t in ext.TYPES:
        neg = pos = neg_with = pos_with = neg_events = 0
        for aid in dataset.ids("dev"):
            has = any(e.event_type == t for e in dataset.references[aid].events)
            n = len(per[t][aid]["events"])
            if has:
                pos += 1
                pos_with += n > 0
            else:
                neg += 1
                neg_with += n > 0
                neg_events += n
        rows.append(
            {
                "prompt_type": t,
                "positive_prompts": pos,
                "positive_with_output": pos_with,
                "negative_prompts": neg,
                "negative_with_output": neg_with,
                "negative_rate_with_output": round(neg_with / neg, 4) if neg else None,
                "events_on_negative_prompts": neg_events,
            }
        )
    return pd.DataFrame(rows)


def merge_summary(bx02: System) -> tuple[pd.DataFrame, pd.DataFrame]:
    log = pd.DataFrame(_jsonl(bx02.run_dir / "predictions/dev_merge_log.jsonl"))
    if log.empty:
        return log, log
    log["cross_type_near_duplicate"] = log.get("cross_type_near_duplicate_of", pd.Series(dtype=object)).notna()
    by_type = (
        log.groupby("prompt_type")
        .agg(
            events=("fate", "size"),
            kept=("fate", lambda s: int((s == "kept").sum())),
            duplicate_dropped=("fate", lambda s: int((s == "duplicate_dropped").sum())),
            type_mismatch=("type_mismatch", "sum"),
            cross_type_near_duplicates_kept=("cross_type_near_duplicate", "sum"),
        )
        .reset_index()
    )
    return log, by_type


def same_type_multi(refs: pd.DataFrame, ids: Sequence[str]) -> pd.DataFrame:
    """Recall on reference events whose article has >= 2 reference events of the same type, vs the others."""
    r = refs[refs.experiment_id.isin(ids)].copy()
    k = r.groupby(["experiment_id", "article_id", "event_type"]).event_id.transform("size")
    r["same_type_group"] = k.map(lambda n: ">=2 of its type in the article" if n >= 2 else "only one of its type")
    g = r.groupby(["experiment_id", "same_type_group"]).typed_match.agg(["size", "sum"]).reset_index()
    g.columns = ["experiment_id", "group", "support", "tp"]
    g["recall"] = (g.tp / g.support).round(4)
    return g


def error_decomposition(refs: pd.DataFrame, preds: pd.DataFrame, ids: Sequence[str]) -> pd.DataFrame:
    """Reference side (FN) and prediction side (FP) by primary label: detection (missing / spurious),
    classification (wrong_type), evidence matching (evidence_mismatch, duplicate); participants from the metrics."""
    out = []
    for side, frame in (("reference (FN side)", refs), ("prediction (FP side)", preds)):
        f = frame[frame.experiment_id.isin(ids)]
        t = f.groupby(["experiment_id", "label"]).size().unstack(fill_value=0)
        for eid, row in t.iterrows():
            out.append({"side": side, "experiment_id": eid, **{k: int(v) for k, v in row.items()}})
    return pd.DataFrame(out).fillna(0)


def cost_record(root: Path) -> dict[str, Any] | None:
    p = Path(root) / COST_RECORD
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def efficiency(systems: Mapping[str, System]) -> pd.DataFrame:
    s6 = systems["B06"].summary["generation"]["refit"]["splits"]["dev"]
    rows = [
        {
            "experiment_id": "B06",
            "requests": 117,
            "dev_generation_seconds": s6["timing"]["pass1"]["seconds"],
            "prompt_tokens": None,
            "completion_tokens": None,
            "training_seconds": None,
        }
    ]
    s1 = systems["BX01"].summary
    rows.append(
        {
            "experiment_id": "BX01 (verifier only)",
            "requests": s1["requests"]["sent"],
            "dev_generation_seconds": s1["timing"]["seconds"],
            "prompt_tokens": s1["requests"]["tokens"]["prompt"],
            "completion_tokens": s1["requests"]["tokens"]["completion"],
            "training_seconds": 0,
        }
    )
    s2 = systems["BX02"].summary
    g = s2["generation"]
    rows.append(
        {
            "experiment_id": "BX02",
            "requests": g["requests"],
            "dev_generation_seconds": g["timing"]["seconds"],
            "prompt_tokens": g["tokens"]["prompt"],
            "completion_tokens": g["tokens"]["completion"],
            "training_seconds": s2["training_inner"].get("training_seconds_measured"),
        }
    )
    t = pd.DataFrame(rows)
    t["seconds_per_article"] = (t.dev_generation_seconds / 115).round(4)
    t["vs_b06_generation"] = (t.dev_generation_seconds / t.dev_generation_seconds.iloc[0]).round(2)
    return t
