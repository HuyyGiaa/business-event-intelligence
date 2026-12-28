"""Model comparison tables of Experiment B, every value read from the official run files (``None`` = not
measured / not applicable; nothing is filled in)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from se363_experiment_b.analysis.systems import System

HEADLINE = (
    ("typed_event_micro", "precision", "typed_p"),
    ("typed_event_micro", "recall", "typed_r"),
    ("typed_event_micro", "f1", "typed_f1"),
    ("typed_event_micro", "tp", "typed_tp"),
    ("typed_event_micro", "fp", "typed_fp"),
    ("typed_event_micro", "fn", "typed_fn"),
    ("event_detection_micro", "precision", "detect_p"),
    ("event_detection_micro", "recall", "detect_r"),
    ("event_detection_micro", "f1", "detect_f1"),
    ("participants_on_detection_matches", "f1", "part_matched_f1"),
    ("participants_end_to_end", "f1", "part_e2e_f1"),
    ("evidence_tokens_on_detection_matches", "f1", "evidence_token_f1"),
)
SCALARS = (
    "typed_event_macro_f1",
    "matched_event_type_accuracy",
    "exact_verbatim_grounding_rate",
    "normalized_grounding_rate",
    "ungrounded_evidence_rate",
    "zero_event_false_positive_rate",
    "event_count_mae",
    "article_failure_rate",
    "article_any_failure_rate",
)


def metrics_table(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for eid, s in systems.items():
        m = s.metrics
        row: dict[str, Any] = {
            "experiment_id": eid,
            "experiment": s.display,
            "family": s.family,
            "kind": s.kind,
            "variant": s.variant,
            "post_hoc": s.post_hoc,
            "run_id": s.run_id,
        }
        for block, k, name in HEADLINE:
            row[name] = m[block][k]
        for k in SCALARS:
            row[k] = m.get(k)
        for name, key in (("typed_f1", "typed_event_micro_f1"), ("detect_f1", "event_detection_micro_f1")):
            ci = m["bootstrap"][key]["ci95"]
            row[f"{name}_ci_low"], row[f"{name}_ci_high"] = ci
        status = m.get("article_status", {})
        row["articles_ok"] = status.get("ok", 0)
        row["articles_partial"] = status.get("partial", 0)
        row["articles_failed"] = status.get("failed", 0) + status.get("missing", 0)
        rows.append(row)
    t = pd.DataFrame(rows)
    base = t.loc[t.experiment_id == "B00", "typed_f1"].iloc[0]
    t["delta_f1_vs_b00"] = (t.typed_f1 - base).round(4)
    t["relative_f1_vs_b00_pct"] = ((t.typed_f1 - base) / base * 100).round(1)
    return t


def _baseline_generation(root: Path) -> dict[str, Any]:
    m = json.loads((Path(root) / "data/phase3/initial_baseline/dev_vllm_bf16/run_manifest.json").read_text())
    g = m["config"]["generation"]
    return {k: g[k] for k in ("temperature", "top_p", "top_k", "presence_penalty")} | {
        "max_tokens": g["max_tokens"]["b0"]
    }


def hyperparameters(systems: Mapping[str, System], root: Path) -> pd.DataFrame:
    base = _baseline_generation(root)
    rows = []
    for eid, s in systems.items():
        c = s.config
        row: dict[str, Any] = {"experiment_id": eid, "approach": s.approach}
        if s.family in ("baseline", "prompting"):
            gen = dict(base) | (c.get("baseline_overrides", {}).get("generation", {}) if c else {})
            row.update(
                {
                    "model": "Qwen/Qwen3-4B",
                    "decoding": "sampling (vLLM, constrained JSON)",
                    **gen,
                    "sampling_seed": c.get("inference", {}).get("seed") if c else 318,
                }
            )
        else:
            tr, gen = c.get("training", {}), c.get("generation", {})
            row.update(
                {
                    "model": c.get("model", {}).get("repo"),
                    "quantization": c.get("model", {}).get("quantization"),
                    "epochs_max": tr.get("epochs"),
                    "patience": tr.get("patience"),
                    "lr": tr.get("lr"),
                    "weight_decay": tr.get("weight_decay"),
                    "warmup_ratio": tr.get("warmup_ratio"),
                    "grad_accum": tr.get("grad_accum"),
                    "batch_tokens": tr.get("batch_tokens"),
                    "training_seed": tr.get("seed"),
                    "selection": tr.get("selection"),
                    "window": c.get("input", {}).get("window"),
                    "max_new_tokens": gen.get("max_new_tokens"),
                    "num_beams": gen.get("num_beams"),
                    "added_token_ids": c.get("tokenizer", {}).get(
                        "added_token_ids", "new_rows" if eid == "B05" else None
                    ),
                }
            )
        rows.append(row)
    return pd.DataFrame(rows)


def training_table(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for eid, s in systems.items():
        if s.family not in ("sft", "repair"):
            continue
        for phase in ("inner", "refit"):
            t = s.summary.get(f"training_{phase}") or {}
            rows.append(
                {
                    "experiment_id": eid,
                    "phase": phase,
                    "official_variant": s.variant == phase,
                    "epochs_run": t.get("epochs_run"),
                    "epochs_planned": t.get("epochs_planned"),
                    "best_epoch": t.get("best_epoch"),
                    "best_inner_val_loss": -t["best_score"]
                    if phase == "inner" and t.get("best_score") is not None
                    else None,
                    "stopped_early": (t.get("early_stopping") or {}).get("stopped_early"),
                    "training_seconds": t.get("training_seconds_measured"),
                    "peak_gpu_reserved_gib": t.get("peak_gpu_reserved_gib"),
                    "trainable_parameters": t.get("trainable_parameters"),
                    "total_parameters": t.get("total_parameters"),
                }
            )
    return pd.DataFrame(rows)


def history(system: System) -> pd.DataFrame:
    from se363_nlp_core.io import iter_jsonl

    return pd.DataFrame(list(iter_jsonl(system.run_dir / "metrics/training_history.jsonl")))


def efficiency(systems: Mapping[str, System], root: Path) -> pd.DataFrame:
    """Measured Dev generation time, tokens and cost at the configured price (as Experiment A's A09); training
    time and cost for SFT. Billed instance costs are campaign-level and reported in the Dev results doc."""
    rows = []
    for eid, s in systems.items():
        row: dict[str, Any] = {
            "experiment_id": eid,
            "dev_generation_seconds": None,
            "dev_articles_per_second": None,
            "dev_prompt_tokens": None,
            "dev_completion_tokens": None,
            "dev_generation_cost_usd": None,
            "training_seconds": None,
            "training_cost_usd": None,
            "peak_gpu_reserved_gib": None,
            "timing_basis": None,
        }
        if eid == "B00":
            r = json.loads((Path(root) / "data/phase3/initial_baseline/dev_vllm_bf16/runtime_metrics.json").read_text())
            b = r["tasks"]["b0"]
            row.update(
                dev_generation_seconds=b["generation_wall_seconds"],
                dev_articles_per_second=b["articles_per_second"],
                dev_prompt_tokens=b.get("input_tokens_total"),
                dev_completion_tokens=b.get("output_tokens_total"),
                dev_generation_cost_usd=round(b["generation_wall_seconds"] / 3600 * r["cost"]["gpu_hourly_usd"], 4),
                peak_gpu_reserved_gib=round(r["resources"]["peak_vram_used_mib"] / 1024, 2),
                timing_basis="vLLM batch wall time (Phase 3.18)",
            )
        elif s.family == "prompting":
            d = s.summary["splits"]["dev"]
            sec = sum(v["seconds"] for v in d["timing"].values())
            row.update(
                dev_generation_seconds=round(sec, 3),
                dev_articles_per_second=round(d["articles"] / sec, 3),
                dev_prompt_tokens=d["tokens"]["prompt"],
                dev_completion_tokens=d["tokens"]["completion"],
                dev_generation_cost_usd=d.get("generation_cost_usd"),
                timing_basis="vLLM pass wall time" + (" (pass 1 + pass 2)" if len(d["timing"]) > 1 else ""),
            )
        else:
            ti, tr = s.summary.get("training_inner") or {}, s.summary.get("training_refit") or {}
            secs = [t.get("training_seconds_measured") for t in (ti, tr) if t.get("training_seconds_measured")]
            row.update(
                training_seconds=round(sum(secs), 1) if secs else None,
                training_cost_usd=s.summary.get("training_cost_usd"),
                peak_gpu_reserved_gib=max([t.get("peak_gpu_reserved_gib") or 0 for t in (ti, tr)]) or None,
            )
            gen = ((s.summary.get("generation") or {}).get(s.variant) or {}).get("splits", {}).get("dev")
            if gen:
                sec = sum(v["seconds"] for v in gen["timing"].values())
                row.update(
                    dev_generation_seconds=round(sec, 3),
                    dev_articles_per_second=round(gen["articles"] / sec, 3),
                    dev_generation_cost_usd=round(sec / 3600 * 0.461, 4),
                    timing_basis="vLLM LoRA pass wall time",
                )
            else:
                row["timing_basis"] = "Dev generation time not recorded in the run summary (HF generate)"
        rows.append(row)
    return pd.DataFrame(rows)
