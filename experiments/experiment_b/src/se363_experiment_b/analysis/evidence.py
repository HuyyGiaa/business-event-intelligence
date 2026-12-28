"""Evidence diagnostics: the evaluator's grounding and token-overlap metrics, excerpt length distributions of
predictions and references (characters), and the share of FN that are evidence mismatches (see
:mod:`events`). Lengths only: no excerpt text leaves this module."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from se363_experiment_b.analysis.systems import System


def grounding_table(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for eid, s in systems.items():
        m = s.metrics
        rows.append(
            {
                "experiment_id": eid,
                "predicted_excerpts": m.get("predicted_evidence_excerpts"),
                "exact_grounding_rate": m.get("exact_verbatim_grounding_rate"),
                "normalized_grounding_rate": m.get("normalized_grounding_rate"),
                "ungrounded_rate": m.get("ungrounded_evidence_rate"),
                "events_without_grounded_evidence": m.get("predicted_events_without_grounded_evidence"),
                "evidence_token_precision": m["evidence_tokens_on_detection_matches"]["precision"],
                "evidence_token_recall": m["evidence_tokens_on_detection_matches"]["recall"],
                "evidence_token_f1": m["evidence_tokens_on_detection_matches"]["f1"],
            }
        )
    return pd.DataFrame(rows)


def excerpt_lengths(systems: Mapping[str, System], dataset: Any) -> pd.DataFrame:
    """Characters per evidence excerpt: one row per excerpt (``reference`` rows once, then each system)."""
    rows = []
    for aid in dataset.ids("dev"):
        for e in dataset.references[aid].events:
            rows += [{"experiment_id": "reference", "event_type": e.event_type, "chars": len(x)} for x in e.evidence]
    for eid, s in systems.items():
        for p in s.predictions.values():
            if p.get("status") == "failed":
                continue
            for e in p.get("events", []):
                rows += [{"experiment_id": eid, "event_type": e["event_type"], "chars": len(x)} for x in e["evidence"]]
    return pd.DataFrame(rows)


def length_summary(lengths: pd.DataFrame) -> pd.DataFrame:
    g = lengths.groupby("experiment_id").chars
    return pd.DataFrame(
        {
            "excerpts": g.size(),
            "median_chars": g.median(),
            "p25": g.quantile(0.25),
            "p75": g.quantile(0.75),
            "p90": g.quantile(0.9),
            "mean_chars": g.mean().round(1),
        }
    ).reset_index()
