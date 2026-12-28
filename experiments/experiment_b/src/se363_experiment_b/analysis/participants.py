"""Participant diagnostics, in particular the A06 COMPANY candidates of B04 (RQ3). Names are compared after the
evaluator's ``normalize_name`` (NFC, casefold, whitespace, edge punctuation); a reference participant is
*covered* when a candidate has the same normalised form. Article-level sets are used for the candidate
questions (which names a system chose at all), the evaluator's matched / end-to-end metrics for quality."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd
from se363_baseline.evaluation import normalize_name

from se363_experiment_b.analysis.systems import System


def _names(values: Any) -> set[str]:
    return {n for n in (normalize_name(v) for v in values) if n}


def candidate_table(
    systems: Mapping[str, System], dataset: Any, candidates: Mapping[str, Any], ids: tuple[str, ...] = ("B01", "B04")
) -> pd.DataFrame:
    """One row per Dev article and system: reference participants, candidates, chosen participants and the
    overlaps between them (sizes only, no names)."""
    rows = []
    for aid in dataset.ids("dev"):
        ref = (
            set().union(*[_names(e.participants) for e in dataset.references[aid].events])
            if dataset.references[aid].events
            else set()
        )
        cand = _names(c["text"] for c in candidates["articles"].get(aid, []))
        for eid in ids:
            p = systems[eid].predictions.get(aid) or {}
            chosen = set()
            if p.get("status") != "failed":
                for e in p.get("events", []):
                    chosen |= _names(e.get("participants", []))
            rows.append(
                {
                    "experiment_id": eid,
                    "article_id": aid,
                    "reference_participants": len(ref),
                    "candidates": len(cand),
                    "reference_covered_by_candidates": len(ref & cand),
                    "chosen": len(chosen),
                    "chosen_in_candidates": len(chosen & cand),
                    "chosen_correct": len(chosen & ref),
                    "candidate_correct_chosen": len(chosen & ref & cand),
                    "candidate_correct_not_chosen": len((ref & cand) - chosen),
                    "candidate_wrong_chosen": len((chosen & cand) - ref),
                    "chosen_outside_candidates_correct": len((chosen - cand) & ref),
                    "chosen_outside_candidates_wrong": len((chosen - cand) - ref),
                    "reference_missing_from_candidates": len(ref - cand),
                }
            )
    return pd.DataFrame(rows)


def candidate_summary(table: pd.DataFrame) -> pd.DataFrame:
    s = table.groupby("experiment_id").sum(numeric_only=True)
    out = pd.DataFrame(index=s.index)
    out["articles"] = table.groupby("experiment_id").size()
    out["reference_participants"] = s.reference_participants
    out["candidates"] = s.candidates
    out["candidate_coverage_of_reference"] = (s.reference_covered_by_candidates / s.reference_participants).round(4)
    out["candidate_precision_vs_reference"] = (s.reference_covered_by_candidates / s.candidates).round(4)
    out["chosen"] = s.chosen
    out["chosen_precision_article_level"] = (s.chosen_correct / s.chosen).round(4)
    out["chosen_recall_article_level"] = (s.chosen_correct / s.reference_participants).round(4)
    out["share_of_chosen_in_candidates"] = (s.chosen_in_candidates / s.chosen).round(4)
    out["covered_reference_chosen_rate"] = (s.candidate_correct_chosen / s.reference_covered_by_candidates).round(4)
    out["candidate_correct_not_chosen"] = s.candidate_correct_not_chosen
    out["candidate_wrong_chosen"] = s.candidate_wrong_chosen
    out["share_of_candidates_chosen"] = (s.chosen_in_candidates / s.candidates).round(4)
    out["reference_share_of_candidates"] = (s.reference_covered_by_candidates / s.candidates).round(4)
    out["chosen_outside_candidates_correct"] = s.chosen_outside_candidates_correct
    out["chosen_outside_candidates_wrong"] = s.chosen_outside_candidates_wrong
    out["reference_missing_from_candidates"] = s.reference_missing_from_candidates
    return out.reset_index()


def participant_metrics(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for eid, s in systems.items():
        m = s.metrics
        row = {"experiment_id": eid}
        for block, tag in (("participants_on_detection_matches", "matched"), ("participants_end_to_end", "e2e")):
            for k in ("precision", "recall", "f1", "tp", "fp", "fn"):
                row[f"{tag}_{k}"] = m[block][k]
        row["exact_set_match_on_detections"] = m.get("participant_exact_set_match")
        row["predicted_participants"] = m.get("predicted_participants")
        row["ungrounded_participants"] = m.get("ungrounded_participants")
        rows.append(row)
    return pd.DataFrame(rows)
