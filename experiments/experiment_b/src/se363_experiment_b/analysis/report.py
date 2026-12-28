"""Read-only report of one Experiment B run, for the per-experiment notebooks in experiments/notebooks/experiment_b.

The Experiment B runs were executed with ``se363-exp-b run <ID> --profile full`` (GPU, Vast.ai), not from notebooks.
These notebooks therefore *read* the recorded official run (the same one :mod:`systems` selects by rule) and never
train, generate or write into the run directory. Charts are drawn inline only."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from se363_experiment_b.analysis import compare, figures
from se363_experiment_b.analysis.systems import DIRS, FAMILY, SFT, System, load_systems, outputs

CONFIG_FILES = {
    "B00": "b00_reuse.toml",
    "B01": "b01_zero_shot_low_temp.toml",
    "B02": "b02_fewshot_fixed.toml",
    "B03": "b03_fewshot_retrieval.toml",
    "B04": "b04_ner_assisted.toml",
    "B05": "b05_vit5_sft.toml",
    "B05R": "b05r_vit5_sft_repair.toml",
    "B06": "b06_qwen3_qlora.toml",
    "B07": "b07_evidence_first.toml",
    "B08": "b08_chunk_based_qlora.toml",
    "B09": "b09_missing_event_recovery.toml",
    "BX01": "bx01_hybrid_event_verification.toml",
    "BX02": "bx02_event_type_conditioned_qlora.toml",
}


def run_dir(system: System, root: Path) -> Path:
    """The run directory, or for B00 (no run of its own) the Phase 3.18 B0 directory its import record points to."""
    if system.run_dir is not None:
        return Path(system.run_dir)
    return Path(root) / Path(system.sources["metrics"]).parent


def load(root: Path, eid: str) -> tuple[System, dict[str, Any]]:
    system = load_systems(root, (eid,))[eid]
    cfg = tomllib.loads((Path(root) / "experiments/experiment_b/configs" / CONFIG_FILES[eid]).read_text("utf-8"))
    return system, cfg


def describe(system: System, cfg: dict[str, Any], root: Path) -> pd.DataFrame:
    e = cfg.get("experiment", {})
    rows = {
        "experiment": e.get("display_name", system.display),
        "approach": e.get("approach", system.approach),
        "architecture": e.get("architecture"),
        "research_question": e.get("research_question"),
        "parent": e.get("parent"),
        "post_hoc": bool(e.get("post_hoc", False)),
        "official run": run_label(system),
        "run directory": str(run_dir(system, root).resolve().relative_to(Path(root).resolve())),
        "variant scored on Dev": system.variant,
        "selection rule": "fixed rule in se363_experiment_b.analysis.systems (never by score)",
    }
    return pd.Series(rows, dtype=object).to_frame("value")


def configuration(cfg: dict[str, Any]) -> pd.DataFrame:
    rows = []
    for table, values in cfg.items():
        if table in ("experiment", "_meta") or not isinstance(values, dict):
            continue
        for k, v in values.items():
            rows.append({"table": table, "key": k, "value": str(v)})
    return pd.DataFrame(rows)


def dataset(system: System) -> pd.DataFrame:
    d = (system.manifest or {}).get("dataset") or {}
    keep = {k: v for k, v in d.items() if k not in ("file_sha256", "notes")}
    keep.update({f"sha256 {k}": v for k, v in (d.get("file_sha256") or {}).items()})
    return pd.Series(keep, dtype=object).to_frame("value")


def headline(system: System) -> pd.DataFrame:
    m = system.metrics
    rows = [
        ("typed event micro P / R / F1", m["typed_event_micro"]),
        ("event detection micro P / R / F1", m["event_detection_micro"]),
        ("participants on detection matches", m["participants_on_detection_matches"]),
        ("participants end-to-end", m["participants_end_to_end"]),
        ("evidence tokens on detection matches", m["evidence_tokens_on_detection_matches"]),
    ]
    out = [
        {
            "metric": k,
            "precision": v["precision"],
            "recall": v["recall"],
            "f1": v["f1"],
            **({"tp": v["tp"], "fp": v["fp"], "fn": v["fn"]} if "tp" in v else {}),
        }
        for k, v in rows
    ]
    t = pd.DataFrame(out)
    ci = m.get("bootstrap", {}).get("typed_event_micro_f1", {}).get("ci95")
    extra = pd.DataFrame(
        [
            {"metric": "typed F1 CI95 (bootstrap, leakage group)", "f1": f"[{ci[0]:.4f}; {ci[1]:.4f}]" if ci else None},
            {"metric": "typed event macro F1", "f1": m.get("typed_event_macro_f1")},
            {"metric": "zero-event false positive rate", "f1": m.get("zero_event_false_positive_rate")},
            {"metric": "event count MAE", "f1": m.get("event_count_mae")},
            {"metric": "exact verbatim grounding rate", "f1": m.get("exact_verbatim_grounding_rate")},
            {"metric": "article failure rate", "f1": m.get("article_failure_rate")},
        ]
    )
    return pd.concat([t, extra], ignore_index=True)


def per_type(system: System) -> pd.DataFrame:
    rows = [
        {"event_type": t, **{k: v[k] for k in ("precision", "recall", "f1", "tp", "fp", "fn", "support") if k in v}}
        for t, v in system.metrics["typed_per_type"].items()
    ]
    return pd.DataFrame(rows)


def per_type_chart(system: System) -> plt.Figure:
    t = per_type(system)
    figures.setup()
    fig, ax = plt.subplots(figsize=(9, 3.6))
    w = 0.26
    xs = np.arange(len(t))
    for k, m in enumerate(("precision", "recall", "f1")):
        bars = ax.bar(xs + (k - 1) * w, t[m], w - 0.03, color=figures.PAIR.get(m, figures.PALETTE[k]), label=m)
        for b in bars:
            ax.annotate(
                f"{b.get_height():.2f}",
                (b.get_x() + b.get_width() / 2, b.get_height()),
                xytext=(0, 2),
                textcoords="offset points",
                ha="center",
                fontsize=6,
            )
    ax.set_xticks(xs, [f"{e}\n(n={int(s)})" for e, s in zip(t.event_type, t.support, strict=True)], fontsize=7)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Dev score")
    ax.set_title(f"{system.eid}: typed P / R / F1 theo event type (Dev; n = sự kiện tham chiếu)")
    ax.legend(fontsize=8, ncol=3)
    return fig


def training(system: System) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    if system.eid == "BX02":
        run = system.run_dir
        hist = pd.read_json(run / "metrics/training_history.jsonl", lines=True)
        e0 = json.loads((run / "metrics/initial_val_loss.json").read_text(encoding="utf-8"))
        hist = pd.concat(
            [pd.DataFrame([{"epoch": 0, "phase": "inner", "val_loss": e0["val_loss"]}]), hist], ignore_index=True
        )
        s = system.summary["training_inner"]
        keys = (
            "best_epoch",
            "best_score",
            "selection_metric",
            "epochs_planned",
            "epochs_run",
            "completed",
            "stopped_by_budget",
            "global_steps",
            "trainable_parameters",
            "training_seconds_measured",
        )
        return pd.DataFrame([{"item": k, "value": str(s.get(k))} for k in keys]), hist
    if system.eid not in SFT:
        return None, None
    tab = compare.training_table({system.eid: system})
    return tab, compare.history(system)


def training_chart(system: System, hist: pd.DataFrame) -> plt.Figure:
    figures.setup()
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    for col, colour, label in (
        ("train_loss", figures.PALETTE[0], "train loss"),
        ("val_loss", figures.PALETTE[1], "inner-val loss"),
    ):
        if col in hist:
            ax.plot(hist.epoch, hist[col], marker="o", color=colour, linewidth=2, label=label)
    ax.set_yscale("log")
    ax.set_xlabel("epoch (inner-train)")
    ax.set_ylabel("token cross-entropy (log)")
    ax.set_title(f"{system.eid}: loss theo epoch (inner phase)")
    ax.legend(fontsize=8)
    return fig


def artifacts(system: System, root: Path) -> pd.DataFrame:
    run = run_dir(system, root)
    rows = [{"file": str(p.relative_to(run)), "bytes": p.stat().st_size} for p in sorted(run.rglob("*")) if p.is_file()]
    model_dir = Path(root) / "experiments/model_artifacts/experiment_b" / DIRS[system.eid]
    if model_dir.exists():
        for p in sorted(model_dir.iterdir()):
            if p.is_dir() and system.run_id and system.run_id.replace("run_", "") in p.name:
                rows.append(
                    {
                        "file": f"model_artifacts/…/{p.name}/ (local only, git-ignored)",
                        "bytes": sum(f.stat().st_size for f in p.rglob("*") if f.is_file()),
                    }
                )
    return pd.DataFrame(rows)


def run_label(system: System) -> str:
    if system.run_id:
        return system.run_id
    src = Path(system.sources.get("metrics", "")).parent.name
    return f"Phase 3.18 B0 run reused ({src}, see B00_zero_shot_reuse/import_record.json)"


def summary(system: System) -> str:
    m = system.metrics
    t = m["typed_event_micro"]
    ci = m.get("bootstrap", {}).get("typed_event_micro_f1", {}).get("ci95") or [float("nan"), float("nan")]
    fam = FAMILY[system.eid]
    lines = [
        f"**{system.display}**, run `{run_label(system)}`"
        + (f", variant `{system.variant}`" if system.variant else "")
        + ".",
        "",
        f"- Dev typed event micro P / R / F1 = {t['precision']:.4f} / {t['recall']:.4f} / **{t['f1']:.4f}** "
        f"(CI95 [{ci[0]:.4f}; {ci[1]:.4f}]); TP/FP/FN = {t['tp']}/{t['fp']}/{t['fn']}.",
        f"- Detection F1 {m['event_detection_micro']['f1']:.4f}; participants (matched) F1 "
        f"{m['participants_on_detection_matches']['f1']:.4f}; "
        f"article failure rate {m.get('article_failure_rate', 0):.3f}.",
        "- So sánh giữa các hệ thống, paired bootstrap và phân tích lỗi: "
        "`experiments/notebooks/error_analysis/experiment_b/`.",
    ]
    if fam == "repair":
        lines.append("- **Post-hoc repair** sau khi đã thấy kết quả Dev của B05; B05 gốc vẫn được giữ trong mọi bảng.")
    if fam == "posthoc":
        lines.append(
            "- **Thực nghiệm khám phá post-hoc**, đề xuất sau khi đã phân tích kết quả Dev; một cấu hình, dùng lại "
            "adapter B06 refit. Không thuộc ma trận B00–B07 đăng ký trước."
        )
    return "\n".join(lines)


def output_root(root: Path) -> Path:
    return outputs(root)
