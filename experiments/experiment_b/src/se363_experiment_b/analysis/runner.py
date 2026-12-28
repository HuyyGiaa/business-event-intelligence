"""Runners: execute notebooks top to bottom in a fresh kernel (Experiment A's nbconvert call), on CPU.

* :func:`run_error_analysis`: one analysis run for the five notebooks; executed copies into ``notebooks/``
  (``04`` into ``notebooks/local/``: it prints article text); then the figure index, the output list, a scan for
  credentials and for article text in every file outside ``local/``, and SHA256SUMS.
* :func:`run_report_notebooks`: the per-experiment notebooks of ``experiments/notebooks/experiment_b`` into
  ``experiments/outputs/experiment_b/_executed/`` (git-ignored, as Experiment A's ``_executed``)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
from se363_experiment_a.runs import find_secrets

from se363_experiment_b.analysis import earun

LOCAL_NOTEBOOKS = {"04_qualitative_error_analysis"}


def _execute(nb: Path, out: Path, env: dict[str, str], timeout: int = 3600) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "jupyter",
            "nbconvert",
            "--to",
            "notebook",
            "--execute",
            "--allow-errors",
            f"--ExecutePreprocessor.timeout={timeout}",
            "--ExecutePreprocessor.kernel_name=python3",
            "--output",
            str(out),
            str(nb),
        ],
        cwd=nb.parent,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode:
        sys.stderr.write(proc.stderr[-4000:])
    return proc.returncode


def _cell_errors(path: Path) -> int:
    nb = json.loads(path.read_text(encoding="utf-8"))
    return sum(
        1
        for c in nb["cells"]
        if c["cell_type"] == "code"
        for o in c.get("outputs", [])
        if o.get("output_type") == "error"
    )


def text_leaks(run_dir: Path, dataset: Any, min_len: int = 40) -> list[str]:
    """Files outside ``local/`` that contain a Dev article sentence: reference evidence excerpts of >= ``min_len``
    characters and the article titles (git-tracked outputs must not carry article text)."""
    needles = set()
    for aid in dataset.ids("dev"):
        a = dataset.articles[aid]
        if len(a.title) >= min_len:
            needles.add(a.title)
        for e in dataset.references[aid].events:
            needles |= {x for x in e.evidence if len(x) >= min_len}
    bad = []
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file() or "local" in p.relative_to(run_dir).parts or p.suffix in (".png",):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        escaped = text.encode().decode("unicode_escape", errors="ignore") if p.suffix in (".json", ".ipynb") else ""
        if any(n in text or n in escaped for n in needles):
            bad.append(str(p.relative_to(run_dir)))
    return bad


def figure_index(run: Any) -> pd.DataFrame:
    figs = earun.reload(run).manifest.get("figures", {})
    rows = [
        {
            "figure": k,
            "png": v["files"].get("png"),
            "svg": v["files"].get("svg"),
            "csv": v["files"].get("csv"),
            "notebook": v["notebook"],
            "content": v["content"],
            "purpose": v["purpose"],
            "finding": v["finding"],
        }
        for k, v in sorted(figs.items())
    ]
    return pd.DataFrame(rows)


def run_error_analysis(root: Path, notebooks: tuple[str, ...] = earun.NOTEBOOKS) -> dict[str, Any]:
    from se363_experiment_a.data import load_repo

    ds = load_repo(root)
    info = {
        "source": ds.source,
        "location": ds.location,
        "train_articles": len(ds.train_ids),
        "dev_articles": len(ds.dev_ids),
        "file_sha256": dict(ds.hashes),
        "split_version": "v1",
    }
    run = earun.create(root, info)
    env = dict(os.environ, SE363_EA_RUN_ID=run.manifest["run_id"], MPLBACKEND="Agg", CUDA_VISIBLE_DEVICES="")
    status = {}
    for name in notebooks:
        nb = Path(root) / earun.NOTEBOOK_DIR / f"{name}.ipynb"
        out = run.dir / ("notebooks/local" if name in LOCAL_NOTEBOOKS else "notebooks") / f"{name}.ipynb"
        t = time.time()
        code = _execute(nb, out, env)
        status[name] = {
            "exit_code": code,
            "seconds": round(time.time() - t, 1),
            "executed_notebook": str(out.relative_to(run.dir)) if out.exists() else None,
            "cell_errors": _cell_errors(out) if out.exists() else None,
            "local_only": name in LOCAL_NOTEBOOKS,
        }
        run = earun.note(
            run, "notebooks", name, {**earun.reload(run).manifest["notebooks"].get(name, {}), **status[name]}
        )
    idx = figure_index(run)
    idx.to_csv(run.path("figures/figure_index.csv"), index=False)
    lines = [
        "# Figure index",
        "",
        "| Figure | Notebook | Nội dung | Mục đích | Phát hiện chính |",
        "|---|---|---|---|---|",
    ]
    lines += [f"| `{r.png}` | {r.notebook} | {r.content} | {r.purpose} | {r.finding} |" for r in idx.itertuples()]
    run.path("figures/FIGURE_INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    leaks, secrets = text_leaks(run.dir, ds), find_secrets(run.dir)
    run = earun.reload(run)
    files = sorted(str(p.relative_to(run.dir)) for p in run.dir.rglob("*") if p.is_file())
    run.manifest["outputs"] = {
        "files": files,
        "figures": len(idx),
        "tables": sum(1 for f in files if f.startswith("tables/")),
        "local_only": [f for f in files if "/local/" in f or f.startswith("local/")],
    }
    run.manifest["checks"] = {
        "article_text_outside_local": leaks,
        "credential_like_strings": secrets,
        "all_notebooks_ok": all(s["exit_code"] == 0 and s["cell_errors"] == 0 for s in status.values()),
    }
    ok = run.manifest["checks"]["all_notebooks_ok"] and not leaks and not secrets
    run.close("completed" if ok else "failed")
    return {
        "run_dir": str(run.dir),
        "status": run.manifest["status"],
        "notebooks": status,
        "leaks": leaks,
        "secrets": secrets,
    }


def run_report_notebooks(root: Path, names: list[str] | None = None) -> dict[str, Any]:
    nb_dir = Path(root) / "experiments/notebooks/experiment_b"
    out_dir = Path(root) / "experiments/outputs/experiment_b/_executed"
    stamp = time.strftime("%Y%m%dT%H%M%S")
    env = dict(os.environ, MPLBACKEND="Agg", CUDA_VISIBLE_DEVICES="")
    result = {}
    for nb in sorted(nb_dir.glob("B*.ipynb")):
        if nb.stem.startswith("B10_"):  # the final comparison runs through `final-report`, into _final/
            continue
        if names and nb.stem.split("_")[0] not in names:
            continue
        out = out_dir / f"{nb.stem}__{stamp}.ipynb"
        code = _execute(nb, out, env)
        result[nb.stem] = {
            "exit_code": code,
            "executed": str(out.relative_to(root)) if out.exists() else None,
            "cell_errors": _cell_errors(out) if out.exists() else None,
        }
    (out_dir / f"report_notebooks__{stamp}.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def test_text_leaks(root: Path, directory: Path, min_len: int = 40) -> list[str]:
    """Files under ``directory`` outside git-ignored ``predictions/`` / ``inputs/`` that contain a Test article
    title or a Test reference evidence excerpt (>= ``min_len`` characters). Labels are read locally only."""
    from se363_experiment_a.final_test import load_test_references

    from se363_experiment_b.final_test import load_frozen

    ds = load_test_references(root, load_frozen(root))
    needles = set()
    for aid, a in ds.articles.items():
        if len(a.title) >= min_len:
            needles.add(a.title)
        for e in ds.references[aid].events:
            needles |= {x for x in e.evidence if len(x) >= min_len}
    bad = []
    for p in sorted(Path(directory).rglob("*")):
        rel = p.relative_to(directory).parts
        if not p.is_file() or {"predictions", "inputs", "_packages"} & set(rel) or p.suffix == ".png":
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if any(n in text for n in needles):
            bad.append(str(p.relative_to(root)))
    return bad


def run_final_report(root: Path) -> dict[str, Any]:
    """Execute ``B10_final_comparison`` into ``_final/notebooks/``, write the figure index, scan ``_final`` for
    credentials and Test article text, then write ``_final/SHA256SUMS`` (every file, predictions included)."""
    import hashlib

    from se363_experiment_b.analysis.final import final_dir

    root = Path(root)
    fdir = final_dir(root)
    nb = root / "experiments/notebooks/experiment_b/B10_final_comparison.ipynb"
    out = fdir / "notebooks/B10_final_comparison.ipynb"
    env = dict(os.environ, MPLBACKEND="Agg", CUDA_VISIBLE_DEVICES="")
    code = _execute(nb, out, env)
    errors = _cell_errors(out) if out.exists() else None
    figs = json.loads((fdir / "comparison/figures_index.json").read_text()) if code == 0 else []
    lines = [
        "# Experiment B: biểu đồ cuối (PNG 300 DPI + SVG + CSV dữ liệu)",
        "",
        "| File | Nội dung | Nhận xét |",
        "|---|---|---|",
    ]
    lines += [f"| `figures/{f['name']}` | {f['content']} | {f['finding']} |" for f in figs]
    (fdir / "comparison/FIGURE_INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    secrets = find_secrets(fdir)
    leaks = test_text_leaks(root, fdir)
    sums = []
    for p in sorted(fdir.rglob("*")):
        if p.is_file() and p.name not in ("SHA256SUMS", "final_report_run.json"):
            sums.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(fdir)}")
    (fdir / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    result = {
        "notebook": str(out.relative_to(root)),
        "exit_code": code,
        "cell_errors": errors,
        "figures": len(figs),
        "secrets": secrets,
        "test_text_leaks": leaks,
        "files_in_sha256sums": len(sums),
        "status": "completed" if code == 0 and errors == 0 and not secrets and not leaks else "failed",
    }
    (fdir / "final_report_run.json").write_text(json.dumps(result, indent=1) + "\n")
    return result
