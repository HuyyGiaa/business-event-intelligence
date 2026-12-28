"""Cross-system overlap of typed true positives per reference event. Every system is matched against the same
reference events (``event_id`` = article id + index in the reference list) with the same evaluator protocol,
so a reference event is counted once per system. Union / oracle numbers are reference-based diagnostics of
complementarity, not the performance of any system."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd


def tp_matrix(refs: pd.DataFrame, ids: Sequence[str]) -> pd.DataFrame:
    m = refs[refs.experiment_id.isin(ids)].pivot_table(
        index="event_id", columns="experiment_id", values="typed_match", aggfunc="first"
    )
    return m[list(ids)].astype(bool)


def overlap_summary(matrix: pd.DataFrame) -> dict[str, int | float]:
    n_found = matrix.sum(axis=1)
    return {
        "reference_events": len(matrix),
        "found_by_none": int((n_found == 0).sum()),
        "found_by_all": int((n_found == matrix.shape[1]).sum()),
        "found_by_exactly_one": int((n_found == 1).sum()),
        "union_tp": int((n_found > 0).sum()),
        "oracle_union_recall": round(float((n_found > 0).mean()), 4),
    }


def unique_shared(matrix: pd.DataFrame) -> pd.DataFrame:
    n_found = matrix.sum(axis=1)
    rows = []
    for eid in matrix.columns:
        col = matrix[eid]
        rows.append(
            {
                "experiment_id": eid,
                "tp": int(col.sum()),
                "unique_tp": int((col & (n_found == 1)).sum()),
                "shared_with_all_others": int((col & (n_found == matrix.shape[1])).sum()),
            }
        )
    return pd.DataFrame(rows)


def recoverable(matrix: pd.DataFrame, anchor: str, others: Sequence[str]) -> pd.DataFrame:
    """FN of ``anchor`` that another system finds (each one, and any of them)."""
    fn = ~matrix[anchor]
    rows = [{"recovered_by": o, "anchor_fn": int(fn.sum()), "recovered": int((fn & matrix[o]).sum())} for o in others]
    any_other = matrix[list(others)].any(axis=1)
    rows.append(
        {
            "recovered_by": "any of " + "+".join(others),
            "anchor_fn": int(fn.sum()),
            "recovered": int((fn & any_other).sum()),
        }
    )
    out = pd.DataFrame(rows)
    out["share_of_anchor_fn"] = (out.recovered / out.anchor_fn).round(4)
    return out


def pairwise_jaccard(matrix: pd.DataFrame) -> pd.DataFrame:
    ids = list(matrix.columns)
    data = []
    for a in ids:
        row = []
        for b in ids:
            inter = int((matrix[a] & matrix[b]).sum())
            union = int((matrix[a] | matrix[b]).sum())
            row.append(round(inter / union, 3) if union else None)
        data.append(row)
    return pd.DataFrame(data, index=ids, columns=ids)
