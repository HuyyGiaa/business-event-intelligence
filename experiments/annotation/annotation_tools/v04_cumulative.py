"""Cumulative v0.4 dataset: merge accepted parts and describe them.

Run from experiments/annotation:

    uv run python -m annotation_tools.v04_cumulative merge \
        --part ../../data/phase3/annotations/pilot-v0.4-rev1 \
        --part ../../data/phase3/annotations/v0.4-batch-101-200 \
        --out ../../data/phase3/annotations/v0.4-cumulative-200

    uv run python -m annotation_tools.v04_cumulative stats \
        --set pilot=../../data/phase3/annotations/pilot-v0.4-rev1 \
        --set batch=../../data/phase3/annotations/v0.4-batch-101-200 \
        --set cumulative=../../data/phase3/annotations/v0.4-cumulative-200 \
        --out ../../data/phase3/annotations/v0.4-batch-101-200/reports/statistics.json

``merge`` only reads the parts. It writes the parts' records in the given order, refuses overlapping
article ids, and re-validates every record against the frozen dataset snapshot. Its output is
byte-identical for the same inputs. All figures are counts over LLM-assisted prelabels, not quality scores.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from annotation_tools.v04 import validate_record
from annotation_tools.v04_report import _flag_kind, entity_stats, event_stats

SNAPSHOT = Path("data/phase3/dataset/articles.jsonl")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _dump_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def merge(parts: list[Path], out: Path, root: Path) -> dict[str, Any]:
    """Concatenate disjoint parts into ``out`` and return the validation report."""

    articles = {a["article_id"]: a for a in _jsonl(root / SNAPSHOT)}
    records: list[dict[str, Any]] = []
    manifests: list[dict[str, Any]] = []
    owner: dict[str, str] = {}
    overlaps: list[dict[str, str]] = []
    part_info = []
    for part in parts:
        recs, mans = _jsonl(part / "annotations.jsonl"), _jsonl(part / "record_manifest.jsonl")
        if [r["article_id"] for r in recs] != [m["article_id"] for m in mans]:
            raise SystemExit(f"{part}: annotations.jsonl and record_manifest.jsonl list different article ids")
        for r in recs:
            if r["article_id"] in owner:
                overlaps.append({"article_id": r["article_id"], "parts": f"{owner[r['article_id']]} / {part.name}"})
            owner[r["article_id"]] = part.name
        records += recs
        manifests += mans
        part_info.append({"part": _rel(part, root), "records": len(recs),
                          "annotations_sha256": _sha256(part / "annotations.jsonl"),
                          "record_manifest_sha256": _sha256(part / "record_manifest.jsonl"),
                          "annotation_run_ids": sorted({m["annotation_run_id"] for m in mans})})
    if overlaps:
        raise SystemExit(f"overlapping article ids across parts: {overlaps}")

    errors: dict[str, list[str]] = {}
    warnings = 0
    hash_mismatch = []
    for r, m in zip(records, manifests, strict=True):
        article = articles.get(r["article_id"])
        errs, warns = validate_record(r, article)
        warnings += len(warns)
        if errs:
            errors[r["article_id"]] = errs
        if article is not None and m.get("content_hash") != article.get("content_hash"):
            hash_mismatch.append(r["article_id"])

    out.mkdir(parents=True, exist_ok=True)
    _dump_jsonl(out / "annotations.jsonl", records)
    _dump_jsonl(out / "record_manifest.jsonl", manifests)
    report = {
        "parts": part_info,
        "snapshot": str(SNAPSHOT), "snapshot_sha256": _sha256(root / SNAPSHOT),
        "records": len(records),
        "unique_article_ids": len(owner),
        "duplicate_or_overlapping_ids": 0,
        "records_by_source": dict(sorted(Counter(articles[r["article_id"]]["source"] for r in records
                                                 if r["article_id"] in articles).items())),
        "records_with_errors": errors,
        "warnings": warnings,
        "content_hash_mismatches": hash_mismatch,
        "outputs": {"annotations.jsonl": _sha256(out / "annotations.jsonl"),
                    "record_manifest.jsonl": _sha256(out / "record_manifest.jsonl")},
        "note": "Concatenation of accepted parts in the given order; records are copied unchanged. "
                "LLM-assisted prelabels, not independent human ground truth.",
    }
    report["passed"] = not errors and not hash_mismatch and len(owner) == len(records)
    (out / "cumulative_manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
    return report


def describe(path: Path, sources: dict[str, str]) -> dict[str, Any]:
    records = _jsonl(path / "annotations.jsonl")
    manifests = _jsonl(path / "record_manifest.jsonl")
    flags = Counter(_flag_kind(f) for m in manifests for f in m.get("review_flags", []))
    return {
        "records": len(records),
        "articles_by_source": dict(sorted(Counter(sources[r["article_id"]] for r in records).items())),
        "experiment_a": entity_stats(records, sources),
        "experiment_b": event_stats(records, sources),
        "review_flags": dict(sorted(flags.items())),
        "articles_with_data_quality_flag": sum(1 for m in manifests if any(
            _flag_kind(f) == "data_quality" for f in m.get("review_flags", []))),
        "articles_with_ambiguity_flag": sum(1 for m in manifests if any(
            _flag_kind(f) == "ambiguity" for f in m.get("review_flags", []))),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path("../.."))
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("merge")
    m.add_argument("--part", type=Path, action="append", required=True)
    m.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("stats")
    s.add_argument("--set", action="append", required=True, help="name=directory with annotations.jsonl")
    s.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "merge":
        report = merge(args.part, args.out, args.repo_root)
        print(json.dumps({k: report[k] for k in ("records", "unique_article_ids", "warnings", "passed")}))
        return 0 if report["passed"] else 1
    sources = {a["article_id"]: a["source"] for a in _jsonl(args.repo_root / SNAPSHOT)}
    result = {"note": "Counts over LLM-assisted prelabels; not F1, accuracy or agreement scores."}
    for item in args.set:
        name, _, directory = item.partition("=")
        result[name] = describe(Path(directory), sources)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
