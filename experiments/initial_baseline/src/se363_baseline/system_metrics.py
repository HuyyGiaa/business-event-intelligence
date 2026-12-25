"""System performance metrics computed from raw-response rows and session records (no model needed).

Per-request latency comes only from engine measurements stored in each row (``latency_s``); batch
latency comes from ``batch_wall_s``. Percentiles are never derived from batch wall time. A metric that
was not measured is reported as None ("N/A" in the report), never estimated.
"""

from __future__ import annotations

import json
import re
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from se363_nlp_core.parsing import ParseError, extract_json_object, parse_entities, parse_events

NA = None


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear-interpolation percentile (q in [0, 1]); None for no data."""
    if not values:
        return NA
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 4)


def _stats(values: Sequence[float]) -> dict[str, float | None]:
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 4) if values else NA,
        "p50": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "max": round(max(values), 4) if values else NA,
    }


_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCES = re.compile(r"^```(?:json)?\s*|\s*```$")


def is_whole_json_object(raw: str) -> bool:
    """True when the response (minus a think block or code fence) is one complete JSON object.

    ``extract_json_object`` returns the first decodable object anywhere in the text, which for a
    truncated response can be a nested item (one entity); that must not count as valid JSON."""
    text = _FENCES.sub("", _THINK_BLOCK.sub("", raw).strip()).strip()
    try:
        return isinstance(json.loads(text), dict)
    except ValueError:
        return False


def chunk_quality(row: Mapping[str, Any]) -> dict[str, bool]:
    """JSON validity and schema compliance of one raw response."""
    if row.get("error"):
        return {"json_valid": False, "schema_compliant": False, "truncated": False, "usable": False}
    truncated = row.get("finish_reason") == "length"
    try:
        payload = extract_json_object(str(row.get("raw_text", "")))
    except ParseError:
        return {"json_valid": False, "schema_compliant": False, "truncated": truncated, "usable": False}
    try:
        parsed = parse_entities(payload) if row["task"] == "a0" else parse_events(payload)
        compliant = not parsed.invalid
        parse_ok = True
    except ParseError:
        compliant = parse_ok = False
    whole = is_whole_json_object(str(row.get("raw_text", "")))
    return {
        "json_valid": whole,
        "schema_compliant": whole and compliant and not truncated,
        "truncated": truncated,
        "usable": parse_ok and not truncated,
    }


def _covered(intervals: list[tuple[int, int]]) -> int:
    total, end = 0, -1
    for start, stop in sorted(intervals):
        if stop <= end:
            continue
        total += stop - max(start, end)
        end = stop
    return total


def task_metrics(rows: Sequence[Mapping[str, Any]], articles_expected: int) -> dict[str, Any]:
    chunks = len(rows)
    quality = [chunk_quality(r) for r in rows]
    by_article: dict[str, list[tuple[Mapping[str, Any], dict[str, bool]]]] = {}
    for row, q in zip(rows, quality, strict=True):
        by_article.setdefault(row["article_id"], []).append((row, q))
    covered = total_chars = 0
    success = 0
    for items in by_article.values():
        chars = int(items[0][0].get("content_chars") or max(int(r["chunk_end"]) for r, _ in items))
        total_chars += chars
        covered += _covered([(int(r["chunk_start"]), int(r["chunk_end"])) for r, q in items if q["usable"]])
        success += int(all(q["usable"] for _, q in items))
    request_latency = [float(r["latency_s"]) for r in rows if r.get("latency_s") is not None]
    ttft = [
        float(r["timing"]["first_token_latency_s"])
        for r in rows
        if isinstance(r.get("timing"), dict) and r["timing"].get("first_token_latency_s")
    ]
    batches: dict[tuple[str, int], tuple[float, int]] = {}
    for r in rows:
        if r.get("batch_wall_s") is not None:
            batches[(str(r.get("session_id", "")), int(r.get("batch_index", 0)))] = (
                float(r["batch_wall_s"]),
                int(r.get("batch_requests", 1)),
            )
    batch_walls = [w for w, _ in batches.values()]
    if batch_walls:
        generation_wall = sum(batch_walls)
        wall_basis = "sum of batch wall times"
    elif request_latency:  # rows written before batching (sequential engine): requests did not overlap
        generation_wall = sum(request_latency)
        wall_basis = "sum of sequential request latencies (no batch records)"
    else:
        generation_wall, wall_basis = 0.0, "not measured"
    prompt_tokens = sum(int(r.get("prompt_tokens") or 0) for r in rows)
    output_tokens = sum(int(r.get("completion_tokens") or 0) for r in rows)
    per_article_request_sum = [
        sum(float(r["latency_s"]) for r, _ in items)
        for items in by_article.values()
        if all(r.get("latency_s") is not None for r, _ in items)
    ]

    def rate(numerator: float, denominator: float) -> float | None:
        return round(numerator / denominator, 4) if denominator else NA

    return {
        "articles": len(by_article),
        "articles_expected": articles_expected,
        "chunks": chunks,
        "chunked_articles": sum(1 for items in by_article.values() if len(items) > 1),
        "max_chunks_per_article": max((len(v) for v in by_article.values()), default=0),
        "inference_success_rate": rate(success, articles_expected),
        "json_validity_rate": rate(sum(q["json_valid"] for q in quality), chunks),
        "schema_compliance_rate": rate(sum(q["schema_compliant"] for q in quality), chunks),
        "truncation_rate": rate(sum(q["truncated"] for q in quality), chunks),
        "input_coverage_rate": rate(covered, total_chars),
        "inference_errors": sum(1 for r in rows if r.get("error")),
        "oom_count": sum(1 for r in rows if r.get("oom")),
        "input_tokens_total": prompt_tokens,
        "output_tokens_total": output_tokens,
        "input_tokens_per_chunk": _stats([float(r.get("prompt_tokens") or 0) for r in rows]),
        "output_tokens_per_chunk": _stats([float(r.get("completion_tokens") or 0) for r in rows]),
        "generation_wall_seconds": round(generation_wall, 3),
        "generation_wall_basis": wall_basis,
        "articles_per_second": rate(len(by_article), generation_wall),
        "input_tokens_per_second": rate(prompt_tokens, generation_wall),
        "output_tokens_per_second": rate(output_tokens, generation_wall),
        "request_latency_s": _stats(request_latency),
        "request_latency_definition": "llama.cpp: wall time of each sequential request; vLLM: engine time "
        "from queueing to the last token (includes waiting behind other requests of the batch)",
        "time_to_first_token_s": _stats(ttft),
        "batch_latency_s": _stats(batch_walls),
        "batch_size_requests": _stats([float(b) for _, b in batches.values()]),
        "article_request_latency_sum_s": _stats(per_article_request_sum),
        "article_request_latency_sum_note": "sum of the article's request latencies; with concurrent "
        "batching this is not the article's wall time",
    }


def resource_metrics(sessions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    gpu = [s.get("gpu_memory") or {} for s in sessions]
    peaks = [g["peak_used_mib"] for g in gpu if g.get("peak_used_mib") is not None]
    utils = [g["mean_utilization_pct"] for g in gpu if g.get("mean_utilization_pct") is not None]
    return {
        "sessions": len(sessions),
        "model_load_seconds": [s.get("model_load_seconds") for s in sessions],
        "peak_rss_mb": max((float(s["peak_rss_mb"]) for s in sessions if s.get("peak_rss_mb")), default=NA),
        "peak_vram_used_mib": max(peaks) if peaks else NA,
        "mean_gpu_utilization_pct": round(statistics.fmean(utils), 1) if utils else NA,
        "gpu_note": "nvidia-smi device-wide sampling during inference sessions; vLLM "
        "preallocates gpu_memory_utilization of the device for weights and KV cache, so peak VRAM reflects "
        "that reservation",
        "engines": sorted({str(s.get("engine")) for s in sessions if s.get("engine")}),
    }


def cost_metrics(task_stats: Mapping[str, Mapping[str, Any]], gpu_hourly_usd: float | None) -> dict[str, Any]:
    """Inference cost per 1,000 articles from generation wall time and an owner-supplied hourly price."""
    if gpu_hourly_usd is None:
        return {
            "gpu_hourly_usd": NA,
            "per_1000_articles_usd": NA,
            "note": "N/A: no hourly price was supplied (finalize --gpu-hourly-usd)",
        }
    out: dict[str, Any] = {
        "gpu_hourly_usd": gpu_hourly_usd,
        "basis": "generation wall time only (excludes instance setup, model download and loading)",
    }
    for task, stats in task_stats.items():
        articles = stats.get("articles") or 0
        hours = float(stats.get("generation_wall_seconds") or 0) / 3600
        out[task] = {
            "per_1000_articles_usd": round(hours * gpu_hourly_usd / articles * 1000, 4) if articles else NA
        }
    return out
