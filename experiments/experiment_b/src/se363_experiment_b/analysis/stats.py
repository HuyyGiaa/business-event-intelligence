"""Paired bootstrap of a micro-F1 difference between two systems on the same Dev articles, resampling the
evaluator's bootstrap unit (leakage groups) with its resample count and seed. Both systems see the same
resampled groups in every replicate, so the interval reflects Dev sampling uncertainty of the *difference*
(not seed variance: each system has one training / sampling seed)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np


def _matrix(rows: Sequence[Mapping[str, Any]], unit: str, keys: tuple[str, str, str], order: list[str]) -> np.ndarray:
    acc: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in rows:
        a = acc[str(r[unit])]
        for k, key in enumerate(keys):
            a[k] += float(r[key])
    return np.array([acc[u] for u in order])


def _f1(sums: np.ndarray) -> np.ndarray:
    tp, fp, fn = sums[..., 0], sums[..., 1], sums[..., 2]
    den = 2 * tp + fp + fn
    return np.divide(2 * tp, den, out=np.zeros_like(tp), where=den > 0)


def paired_bootstrap(
    rows_a: Sequence[Mapping[str, Any]],
    rows_b: Sequence[Mapping[str, Any]],
    resamples: int,
    seed: int,
    unit: str = "leakage_group",
    keys: tuple[str, str, str] = ("typed_tp", "typed_fp", "typed_fn"),
) -> dict[str, Any]:
    """F1(a) - F1(b): point estimate, percentile 95% CI and the share of replicates with a difference <= 0."""
    ids_a = sorted(r["article_id"] for r in rows_a)
    if ids_a != sorted(r["article_id"] for r in rows_b):
        raise ValueError("paired bootstrap needs the same articles for both systems")
    units = sorted({str(r[unit]) for r in rows_a})
    ma, mb = _matrix(rows_a, unit, keys, units), _matrix(rows_b, unit, keys, units)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(units), size=(resamples, len(units)))
    diff = _f1(ma[picks].sum(axis=1)) - _f1(mb[picks].sum(axis=1))
    point = float(_f1(ma.sum(axis=0)) - _f1(mb.sum(axis=0)))
    return {
        "difference": round(point, 4),
        "ci95": [round(float(np.percentile(diff, 2.5)), 4), round(float(np.percentile(diff, 97.5)), 4)],
        "share_le_0": round(float((diff <= 0).mean()), 4),
        "units": len(units),
        "resamples": resamples,
        "seed": seed,
        "unit": unit,
    }
