"""Writing tables and building the reproducibility manifest and checksums of the advanced EDA outputs."""

from __future__ import annotations

import hashlib
import platform
from collections.abc import Iterable, Mapping
from importlib import metadata
from pathlib import Path
from typing import Any

import pandas as pd
from se363_nlp_core.io import sha256_file

from advanced_eda.data import dump_json

PACKAGES = (
    "pandas",
    "numpy",
    "scipy",
    "matplotlib",
    "seaborn",
    "transformers",
    "se363-initial-baseline",
    "se363-nlp-core",
    "nbconvert",
)


class Outputs:
    """Output directory of one notebook: ``tables/``, ``figures/``, ``cases/`` under ``data/phase3/eda/advanced``."""

    def __init__(self, base: Path, notebook: str) -> None:
        self.base = base
        self.notebook = notebook
        self.tables = base / "tables" / notebook
        self.figures = base / "figures" / notebook
        self.cases = base / "cases"
        self.summary: dict[str, Any] = {}
        for d in (self.tables, self.figures, self.cases):
            d.mkdir(parents=True, exist_ok=True)

    def table(self, frame: pd.DataFrame, name: str, index: bool = False) -> Path:
        path = self.tables / f"{name}.csv"
        frame.to_csv(path, index=index, float_format="%.4f", lineterminator="\n")
        return path

    def case_table(self, frame: pd.DataFrame, name: str) -> Path:
        path = self.cases / f"{name}.csv"
        frame.to_csv(path, index=False, float_format="%.4f", lineterminator="\n")
        return path

    def write_summary(self) -> Path:
        path = self.base / "summaries" / f"{self.notebook}.json"
        dump_json(path, self.summary)
        return path


def versions() -> dict[str, str]:
    found = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "not installed"
    return found


def file_hashes(paths: Iterable[Path], root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): sha256_file(p) for p in sorted(paths)}


def write_checksums(directory: Path, exclude: Iterable[str] = ("SHA256SUMS",)) -> Path:
    skip = set(exclude)
    lines = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        rel = path.relative_to(directory).as_posix()
        if rel in skip:
            continue
        lines.append(f"{sha256_file(path)}  {rel}")
    target = directory / "SHA256SUMS"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def text_digest(values: Mapping[str, Any]) -> str:
    return hashlib.sha256(repr(sorted(values.items())).encode()).hexdigest()
