from __future__ import annotations

from PIL import Image

from se363_experiment_a import figures


def metrics():
    per = {
        lab: {"precision": 0.5, "recall": 0.4, "f1": 0.44, "tp": 4, "fp": 4, "fn": 6}
        for lab in ("COMPANY", "PERSON", "LOCATION", "MONEY")
    }
    return {
        "strict_per_label": per,
        "overlap_per_label": per,
        "strict_micro": {"f1": 0.44},
        "overlap_micro": {"f1": 0.5},
        "strict_macro_f1": 0.44,
        "overlap_macro_f1": 0.5,
    }


def test_figure_export_png_300dpi_svg_and_csv(tmp_path):
    figures.setup()
    out = figures.per_label_prf(metrics(), "t", tmp_path)
    assert set(out) == {"png", "svg", "csv"}
    dpi = Image.open(out["png"]).info.get("dpi")
    assert dpi and round(dpi[0]) == 300
    assert "<svg" in open(out["svg"]).read()[:400]
    figures.strict_vs_overlap(metrics(), "t", tmp_path)
    assert figures.latency_distribution([], "article", "t", tmp_path) is None  # no data -> no figure


def test_training_curves(tmp_path):
    hist = [
        {
            "epoch": e,
            "global_step": e * 3,
            "train_loss": 1 / e,
            "val_loss": 1.2 / e,
            "val_strict_micro_f1": 0.1 * e,
            "val_overlap_micro_f1": 0.12 * e,
            "val_strict_micro_precision": 0.1,
            "val_strict_micro_recall": 0.1,
        }
        for e in (1, 2)
    ]
    steps = [{"epoch": 1, "global_step": s, "train_loss": 1.0, "lr": [1e-3, 1e-4]} for s in (1, 2, 3)]
    out = figures.training_curves(hist, steps, "t", tmp_path)
    assert set(out) == {"loss", "val_f1", "lr"}
