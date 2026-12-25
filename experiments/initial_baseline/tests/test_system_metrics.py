"""System metrics: request vs batch latency, validity, truncation, coverage, OOM, cost (hand-computed)."""

from __future__ import annotations

from se363_baseline.system_metrics import cost_metrics, percentile, resource_metrics, task_metrics


def row(
    article: str, idx: int, start: int, end: int, text: str = '{"entities": []}', **extra: object
) -> dict:
    base = {
        "task": "a0",
        "article_id": article,
        "chunk_index": idx,
        "chunk_start": start,
        "chunk_end": end,
        "content_chars": 100,
        "raw_text": text,
        "finish_reason": "stop",
        "error": None,
        "prompt_tokens": 1000,
        "completion_tokens": 50,
        "latency_s": 2.0,
        "session_id": "s",
        "batch_index": 0,
        "batch_requests": 3,
        "batch_wall_s": 5.0,
    }
    base.update(extra)
    return base


def test_percentile_linear_interpolation() -> None:
    assert percentile([1, 2, 3, 4], 0.5) == 2.5 and percentile([], 0.5) is None
    assert percentile([10.0], 0.95) == 10.0


def test_task_metrics_quality_coverage_and_latency_kinds() -> None:
    rows = [
        row("a", 0, 0, 60),
        row("a", 1, 50, 100, text='{"entities": [{"text": "x"', finish_reason="length"),  # truncated chunk
        row("b", 0, 0, 100, text="not json", latency_s=4.0),
        row(
            "c",
            0,
            0,
            100,
            text="",
            error="CUDA error: out of memory",
            oom=True,
            latency_s=None,
            batch_index=1,
            batch_requests=1,
            batch_wall_s=1.0,
        ),
    ]
    m = task_metrics(rows, articles_expected=4)
    assert m["json_validity_rate"] == 0.25  # only a[0] parses: truncated, "not json" and the error do not
    assert m["schema_compliance_rate"] == 0.25 and m["truncation_rate"] == 0.25
    assert m["input_coverage_rate"] == round(60 / 300, 4)  # only a[0:60] is usable; d is never run
    assert m["inference_success_rate"] == 0.0 and m["oom_count"] == 1 and m["inference_errors"] == 1
    assert m["request_latency_s"]["n"] == 3 and m["request_latency_s"]["p50"] == 2.0
    assert m["batch_latency_s"]["n"] == 2 and m["generation_wall_seconds"] == 6.0  # one 5 s + one 1 s batch
    assert m["articles_per_second"] == round(3 / 6.0, 4)
    assert m["input_tokens_total"] == 4000 and m["output_tokens_per_second"] == round(200 / 6.0, 4)


def test_unmeasured_values_are_none_not_estimates() -> None:
    m = task_metrics([row("a", 0, 0, 100, latency_s=None, batch_wall_s=None)], 1)
    assert m["request_latency_s"]["p95"] is None and m["generation_wall_seconds"] == 0.0
    assert m["articles_per_second"] is None
    r = resource_metrics([{"model_load_seconds": 3.0}])
    assert r["peak_vram_used_mib"] is None and r["mean_gpu_utilization_pct"] is None
    assert cost_metrics({"a0": m}, None)["per_1000_articles_usd"] is None


def test_cost_per_thousand_articles() -> None:
    stats = {"a0": {"articles": 115, "generation_wall_seconds": 345.0}}
    out = cost_metrics(stats, gpu_hourly_usd=0.4)
    assert out["a0"]["per_1000_articles_usd"] == round(345 / 3600 * 0.4 / 115 * 1000, 4)


def test_truncated_response_with_a_complete_nested_item_is_not_valid_json() -> None:
    """Regression (Dev A0): the first decodable object of a truncated response was an entity."""
    from se363_baseline.system_metrics import chunk_quality, is_whole_json_object

    raw = '{"entities": [{"text": "FPT", "label": "COMPANY", "field": "clean_content"}, {"text": "Ấn'
    q = chunk_quality(row("a", 0, 0, 100, text=raw, finish_reason="length"))
    assert q == {"json_valid": False, "schema_compliant": False, "truncated": True, "usable": False}
    assert is_whole_json_object('```json\n{"entities": []}\n```')
    assert is_whole_json_object('<think>\n\n</think>\n\n{"entities": []}')
