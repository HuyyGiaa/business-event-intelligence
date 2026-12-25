"""Assemble the Phase 3.19 deliverables after the four notebooks ran: issue-candidate tables, the
reproducibility manifest and SHA256SUMS of ``data/phase3/eda/advanced``.

Run: ``uv run --locked --project experiments/eda python -m advanced_eda.finalize`` (from ``experiments/eda``).
"""

from __future__ import annotations

import pandas as pd

from advanced_eda import SEED, data, reporting

NOTEBOOKS = (
    "02_annotated_dataset_eda",
    "03_ner_baseline_error_analysis",
    "04_event_baseline_error_analysis",
    "05_baseline_system_analysis",
)


def main() -> None:
    paths = data.default_paths()
    integrity = data.verify_integrity(paths)
    out = paths.out_dir
    for name in NOTEBOOKS:
        if not (out / "notebooks" / f"{name}.ipynb").exists() or not (out / "summaries" / f"{name}.json").exists():
            raise SystemExit(f"notebook {name} has not been executed into {paths.rel(out)}")

    issues = pd.read_csv(out / "tables/02_annotated_dataset_eda/D_annotation_issue_summary.csv")
    issues.to_csv(out / "annotation_issue_candidates.csv", index=False, lineterminator="\n")
    evaluator = pd.concat(
        [
            pd.read_csv(out / "cases/ner_evaluator_pipeline_issue_candidates.csv").assign(task="A0"),
            pd.read_csv(out / "cases/event_evaluator_issue_candidates.csv").assign(task="B0"),
        ],
        ignore_index=True,
    )
    evaluator.to_csv(out / "evaluator_issue_candidates.csv", index=False, lineterminator="\n")

    source_nb = paths.root / "experiments/notebooks/eda_error_analysis/advanced"
    manifest = {
        "phase": "3.19 advanced EDA and error analysis",
        "seed": SEED,
        "splits_used": list(data.ANALYSIS_SPLITS),
        "test_split": "not read (rows skipped before parsing; guard asserted)",
        "inputs": {k: v for k, v in integrity.items() if k != "ok"},
        "source_notebooks": reporting.file_hashes(source_nb.glob("*.ipynb"), paths.root),
        "review_files": reporting.file_hashes((source_nb / "reviews").glob("*.csv"), paths.root),
        "helpers": reporting.file_hashes((paths.root / "experiments/eda/advanced_eda").glob("*.py"), paths.root),
        "environment": {
            "lockfile": reporting.file_hashes([paths.root / "experiments/eda/uv.lock"], paths.root),
            "versions": reporting.versions(),
        },
        "execute_command": "uv run --locked --project experiments/eda jupyter nbconvert --to notebook --execute "
        "--output-dir data/phase3/eda/advanced/notebooks experiments/notebooks/eda_error_analysis/advanced/<nb>.ipynb",
        "no_inference": True,
        "qualitative_judgments": "written by an LLM agent (Claude), not by a human annotator",
    }
    data.dump_json(out / "reproducibility_manifest.json", manifest)
    reporting.write_checksums(out)
    print(f"wrote deliverables and SHA256SUMS in {paths.rel(out)}")


if __name__ == "__main__":
    main()
