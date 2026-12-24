"""Runtime analysis of the stored baseline raw outputs (no new measurement).

Latency kinds are kept apart:

- request (= chunk) latency: vLLM per-request time from queueing to the last token (``latency_s``), with TTFT
  and decode time from ``timing``; requests of one batch run concurrently;
- article latency: sum of its requests' latencies (a work measure, *not* the wall time a user would wait,
  because chunks of one article may run concurrently in the same batch);
- batch wall time: one ``LLM.generate`` call, measured once per batch.

Percentiles are computed only from request-level values; none is derived from batch wall time.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from se363_baseline.system_metrics import chunk_quality, percentile

QUANTILES = (0.5, 0.9, 0.95, 0.99)


def request_frame(raw: Mapping[str, Sequence[Mapping[str, Any]]]) -> pd.DataFrame:
    rows = []
    for task, records in raw.items():
        for r in records:
            timing = r.get("timing") or {}
            quality = chunk_quality(r)
            rows.append(
                {
                    "task": task,
                    "article_id": r["article_id"],
                    "chunk_index": r["chunk_index"],
                    "n_chunks": r["n_chunks"],
                    "chunk_chars": r["chunk_end"] - r["chunk_start"],
                    "content_tokens": r.get("content_tokens"),
                    "prompt_tokens": r.get("prompt_tokens"),
                    "completion_tokens": r.get("completion_tokens"),
                    "latency_s": r.get("latency_s"),
                    "ttft_s": timing.get("first_token_latency_s"),
                    "decode_s": timing.get("decode_s"),
                    "preemptions": timing.get("num_preemptions"),
                    "batch_index": r.get("batch_index"),
                    "batch_requests": r.get("batch_requests"),
                    "batch_wall_s": r.get("batch_wall_s"),
                    "finish_reason": r.get("finish_reason"),
                    "error": bool(r.get("error")),
                    **quality,
                }
            )
    frame = pd.DataFrame(rows)
    frame["decode_tokens_per_s"] = frame["completion_tokens"] / frame["decode_s"].where(frame["decode_s"] > 0)
    return frame


def latency_table(values: Sequence[float], name: str) -> dict[str, Any]:
    clean = [float(v) for v in values if v is not None and not np.isnan(v)]
    row: dict[str, Any] = {"measure": name, "n": len(clean)}
    row["mean"] = round(float(np.mean(clean)), 3) if clean else None
    for q in QUANTILES:
        value = percentile(clean, q)
        row[f"p{int(q * 100)}"] = round(value, 3) if value is not None else None
    row["max"] = round(max(clean), 3) if clean else None
    return row


def batch_frame(requests: pd.DataFrame) -> pd.DataFrame:
    """One row per batch (its wall time is recorded on every request of the batch)."""
    return (
        requests.groupby(["task", "batch_index"])
        .agg(
            requests=("article_id", "size"),
            batch_wall_s=("batch_wall_s", "first"),
            max_request_latency_s=("latency_s", "max"),
            prompt_tokens=("prompt_tokens", "sum"),
            completion_tokens=("completion_tokens", "sum"),
        )
        .reset_index()
    )


def article_frame(requests: pd.DataFrame) -> pd.DataFrame:
    return (
        requests.groupby(["task", "article_id"])
        .agg(
            n_chunks=("n_chunks", "first"),
            request_latency_sum_s=("latency_s", "sum"),
            request_latency_max_s=("latency_s", "max"),
            prompt_tokens=("prompt_tokens", "sum"),
            completion_tokens=("completion_tokens", "sum"),
            content_tokens=("content_tokens", "max"),
            truncated=("truncated", "any"),
            usable_all=("usable", "all"),
        )
        .reset_index()
    )


def spearman(frame: pd.DataFrame, x: str, y: str) -> dict[str, Any]:
    from scipy import stats

    sub = frame[[x, y]].dropna()
    if len(sub) < 3:
        return {"x": x, "y": y, "n": len(sub), "rho": None, "pvalue": None}
    rho, p = stats.spearmanr(sub[x], sub[y])
    return {"x": x, "y": y, "n": len(sub), "rho": round(float(rho), 3), "pvalue": round(float(p), 4)}
