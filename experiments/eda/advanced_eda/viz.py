"""Shared figure style: one palette per dimension, used identically by every advanced notebook."""

from __future__ import annotations

from pathlib import Path

SOURCE_LABELS = {  # display names and order of notebook 01 (eda_helpers.SOURCE_LABELS)
    "cafef": "CafeF",
    "vnexpress": "VnExpress",
    "tuoitre": "Tuổi Trẻ",
    "baodautu": "Báo Đầu tư",
    "thoibaonganhang": "Thời báo Ngân hàng",
}
SOURCE_ORDER = list(SOURCE_LABELS)
LABEL_ORDER = ["COMPANY", "PERSON", "LOCATION", "MONEY"]
TYPE_ORDER = [
    "earnings",
    "business_deal",
    "legal_regulatory",
    "product_operations",
    "corporate_change",
    "other",
]
SPLIT_ORDER = ["train", "dev"]
DPI = 160


def palettes() -> dict[str, dict[str, tuple[float, float, float]]]:
    import seaborn as sns

    tab10 = sns.color_palette("tab10", 10)
    set2 = sns.color_palette("Set2", 8)
    dark2 = sns.color_palette("Dark2", 8)
    return {
        "source": dict(zip(SOURCE_ORDER, tab10[:5], strict=True)),
        "label": dict(zip(LABEL_ORDER, set2[:4], strict=True)),
        "type": dict(zip(TYPE_ORDER, dark2[:6], strict=True)),
        "split": {"train": (0.35, 0.35, 0.35), "dev": tab10[3]},
        "status": {"tp": (0.30, 0.65, 0.35), "error": (0.84, 0.35, 0.30), "other": (0.6, 0.6, 0.6)},
    }


def setup() -> dict[str, dict[str, tuple[float, float, float]]]:
    import matplotlib.pyplot as plt
    import seaborn as sns

    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "figure.dpi": 100,
            "savefig.dpi": DPI,
            "axes.titleweight": "bold",
            "axes.titlesize": 11,
        }
    )
    return palettes()


def save(fig, out_dir: Path, name: str) -> Path:
    """Save at 160 DPI and return the path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.png"
    fig.savefig(path, dpi=DPI, bbox_inches="tight", metadata={"Software": None})
    return path
