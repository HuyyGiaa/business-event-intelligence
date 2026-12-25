"""Command line for the annotation pilot.

    select    write the stratified selection manifest (metadata only)
    show      print full articles (title + every paragraph, offsets, END character counts); --wrap N
    build     resolve drafts into records, checkpointing valid ones and logging failures
    validate  re-validate all records of a run and write the report and review queue
    build-v04     v0.4 drafts -> per-article target + manifest checkpoints (rebuilds replace that article)
    validate-v04  assemble and validate a complete v0.4 pilot (ids, hashes, spans, preserved artifacts)

Paths default to the repository layout; no absolute user paths are stored.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from annotation_tools.build import build_record
from annotation_tools.selection import coverage, select_batch, select_pilot
from annotation_tools import v04
from annotation_tools.validator import validate_article_record


def repo_root() -> Path:
    here = Path(__file__).resolve()
    return next(p for p in here.parents if (p / ".git").exists())


ROOT = repo_root()
SNAPSHOT = ROOT / "data/phase3/dataset/articles.jsonl"
MANIFEST = ROOT / "data/phase3/dataset/manifest.json"
PILOT_DIR = ROOT / "data/phase3/annotations/pilot-v0.3"


def load_snapshot() -> tuple[dict[str, dict], dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    payload = SNAPSHOT.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    if digest != manifest["sha256"]:
        raise SystemExit(f"snapshot sha256 {digest} != manifest {manifest['sha256']}")
    rows = [json.loads(line) for line in payload.decode("utf-8").splitlines()]
    return {row["article_id"]: row for row in rows}, manifest


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_select(args: argparse.Namespace) -> int:
    articles, manifest = load_snapshot()
    rows = list(articles.values())
    selected = select_pilot(rows, per_source=args.per_source, seed=args.seed)
    if len({s["article_id"] for s in selected}) != len(selected):
        raise SystemExit("selection produced duplicate articles")
    write_json(args.out_dir / "selection_manifest.json", {
        "pilot": "pilot-v0.1",
        "snapshot_sha256": manifest["sha256"],
        "snapshot_git_commit": manifest["git_commit"],
        "seed": args.seed,
        "per_source": args.per_source,
        "algorithm": (
            "annotation_tools.selection.select_pilot: per source, strata = Vietnam-time ISO week x "
            "source-internal word-count tertile; quota allocated to weeks proportionally "
            "(largest remainder, seeded tie-break); within a week the least-represented length "
            "bin is picked; selection shuffled with the same RNG; rank 1 = smoke test"
        ),
        "challenge_set": "not selected in this run",
        "coverage": coverage(selected, rows),
        "articles": selected,
    })
    print(json.dumps({s: c["selected"] for s, c in coverage(selected, rows).items()}))
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    """Write the next batch manifest from the existing selection (metadata only, no text read)."""

    _, manifest = load_snapshot()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    if selection["snapshot_sha256"] != manifest["sha256"]:
        raise SystemExit("selection manifest was built from another snapshot")
    annotated = {r["article_id"] for path in args.annotations for r in read_jsonl(path)}
    batch = select_batch(selection["articles"], annotated, size=args.size)
    write_json(args.out, {
        "batch_id": args.batch_id,
        "selection_manifest_sha256": hashlib.sha256(args.selection.read_bytes()).hexdigest(),
        "snapshot_sha256": manifest["sha256"],
        "excluded_already_annotated": sorted(annotated),
        "algorithm": "annotation_tools.selection.select_batch: per source size/5 unannotated articles; "
                     "lowest seeded rank per length bin first, remaining slots to the globally least "
                     "represented bin (ties short, medium, long); no reselection, no new RNG",
        "counts": {"by_source": dict(Counter(a["source"] for a in batch)),
                   "by_length_bin": dict(Counter(a["length_bin"] for a in batch))},
        "articles": batch,
    })
    print(json.dumps({"batch": len(batch), **Counter(a["source"] for a in batch)}))
    return 0


def render_article(row: dict, wrap: int = 0) -> list[str]:
    """Return every character of title and clean_content as numbered lines, never dropping text.

    ``wrap`` > 0 splits long paragraphs into chunks of at most ``wrap`` characters (characters, not
    bytes), each tagged ``[L<n>.<k> @<offset>]`` with its offset in clean_content, so readers or terminals
    that cut long lines cannot silently lose text. The last line states the character counts, so a
    truncated view is detectable: the printed content characters must equal ``content_chars``.
    """
    if wrap < 0:
        raise ValueError("wrap must be >= 0")
    out = [f"article_id: {row['article_id']}  source: {row['source']}  published_at(UTC): "
           f"{row['published_at']}  words: {row['word_count']}",
           f"TITLE: {row['title']}"]
    offset = printed = 0
    for number, line in enumerate(row["clean_content"].split("\n"), start=1):
        if wrap and len(line) > wrap:
            for k, start in enumerate(range(0, len(line), wrap), start=1):
                chunk = line[start:start + wrap]
                out.append(f"[L{number}.{k} @{offset + start}] {chunk}")
                printed += len(chunk)
        else:
            out.append(f"[L{number} @{offset}] {line}")
            printed += len(line)
        offset += len(line) + 1
    paragraphs = row["clean_content"].count("\n") + 1
    out.append(f"END {row['article_id']} title_chars={len(row['title'])} "
               f"content_chars={len(row['clean_content'])} paragraphs={paragraphs} "
               f"printed_content_chars={printed + paragraphs - 1}")
    return out


def resolve_article_id(articles: dict[str, dict], key: str) -> str:
    """Accept a full article id or a unique prefix of at least 8 hex characters."""
    if key in articles:
        return key
    hits = [a for a in articles if a.startswith(key)] if len(key) >= 8 else []
    if len(hits) != 1:
        raise SystemExit(f"article id {key!r}: {len(hits)} matches (need a full id or a unique prefix of >= 8 chars)")
    return hits[0]


def cmd_show(args: argparse.Namespace) -> int:
    articles, _ = load_snapshot()
    for key in args.article_id:
        print("\n".join(render_article(articles[resolve_article_id(articles, key)], args.wrap)))
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    articles, _ = load_snapshot()
    run = json.loads(args.run_config.read_text(encoding="utf-8"))
    for path_key, hash_key in (("prompt_path", "prompt_sha256"), ("guideline_path", "guideline_sha256"),
                               ("decision_log_path", "decision_log_sha256")):
        if path_key in run:
            actual = hashlib.sha256((ROOT / run[path_key]).read_bytes()).hexdigest()
            if actual != run[hash_key]:
                raise SystemExit(f"{run[path_key]} sha256 {actual} != run config {hash_key}")
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    records_path, failures_path = out / "article_annotations.jsonl", out / "failures.jsonl"
    existing = {(r["article_id"], r["metadata"]["annotation_run_id"]) for r in read_jsonl(records_path)}
    ok = failed = skipped = 0
    for draft_path in args.drafts:
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        key = (draft.get("article_id"), run["annotation_run_id"])
        if key in existing:
            skipped += 1
            continue
        article = articles.get(draft.get("article_id"))
        if article is None:
            record, outcome = None, {"article_id": draft.get("article_id"), "errors": ["not in snapshot"]}
        else:
            record, outcome = build_record(draft, article, run)
        if record is None:
            failed += 1
            with failures_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"draft": draft_path.name, "run": run["annotation_run_id"],
                                         **outcome}, ensure_ascii=False) + "\n")
            print(f"FAILED {draft_path.name}: {outcome['errors'][:3]}", file=sys.stderr)
            continue
        with records_path.open("a", encoding="utf-8") as handle:  # checkpoint per record
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=False) + "\n")
        existing.add(key)
        ok += 1
    print(json.dumps({"built": ok, "failed": failed, "skipped_existing": skipped}))
    return 1 if failed else 0


def cmd_validate(args: argparse.Namespace) -> int:
    articles, manifest = load_snapshot()
    out = args.out_dir
    selection = json.loads((out / "selection_manifest.json").read_text(encoding="utf-8"))
    selected = {a["article_id"]: a for a in selection["articles"]}
    expected = {a for a, s in selected.items() if s["smoke_test"]} if args.smoke_only else set(selected)
    records = read_jsonl(out / "article_annotations.jsonl")
    failures = read_jsonl(out / "failures.jsonl")
    results, queue = [], []
    def revision(r: dict) -> tuple:
        return r["article_id"], r["article_version"], r["metadata"]["annotation_run_id"]

    seen = Counter(revision(r) for r in records)
    for record in records:
        errors, warnings = validate_article_record(record, articles.get(record["article_id"]))
        if record["article_id"] not in selected:
            errors.append("article not in selection manifest")
        if seen[revision(record)] > 1:
            errors.append("more than one record for this article revision in the run")
        results.append({"article_id": record["article_id"], "valid": not errors,
                        "errors": errors, "warnings": warnings})
        flags = record["metadata"]["review_flags"]
        impacts = record.get("target_impacts", [])
        needs_review = [i["company_id"] for i in impacts if i["status"] == "NEEDS_REVIEW"]
        if flags or needs_review or errors or warnings:
            entry = {"article_id": record["article_id"],
                     "source": selected.get(record["article_id"], {}).get("source"),
                     "guideline_version": record["metadata"]["guideline_version"],
                     "review_flags": flags, "validation_warnings": warnings,
                     "validation_errors": errors}
            if "target_impacts" in record:
                entry["needs_review_impacts"] = needs_review
            queue.append(entry)
    annotated = {r["article_id"] for r in records}
    failed_ids = {f["article_id"] for f in failures} - annotated
    missing = sorted(expected - annotated - failed_ids)
    by_source = Counter(selected[a]["source"] for a in annotated if a in selected)
    labels = {
        "entities": sum(len(r["entities"]) for r in records),
        "companies": sum(len(r["companies"]) for r in records),
        "events": dict(Counter(e["event_type"] for r in records for e in r["events"])),
        "event_status": dict(Counter(e["status"] for r in records for e in r["events"])),
        "articles_without_event": sum(not r["events"] for r in records),
        "events_per_article": dict(Counter(str(len(r["events"])) for r in records)),
        "industry_unknown_rate": round(
            sum(c["industry"] == "unknown" for r in records for c in r["companies"])
            / max(1, sum(len(r["companies"]) for r in records)), 3),
        "industry": dict(Counter(c["industry"] for r in records for c in r["companies"])),
    }
    if any("target_impacts" in r for r in records):
        labels["impacts"] = dict(Counter(i["impact"] or "NEEDS_REVIEW"
                                         for r in records for i in r.get("target_impacts", [])))
    report = {
        "pilot": selection["pilot"],
        "annotation_dir": out.name,
        "guideline_versions": sorted({r["metadata"]["guideline_version"] for r in records}),
        "snapshot_sha256": manifest["sha256"],
        "scope": "smoke_test" if args.smoke_only else "full_pilot",
        "expected_articles": len(expected),
        "records": len(records),
        "valid_records": sum(r["valid"] for r in results),
        "invalid_records": sum(not r["valid"] for r in results),
        "failed_articles": sorted(failed_ids),
        "missing_articles": missing,
        "records_by_source": dict(by_source),
        "failed_by_source": dict(Counter(selected[a]["source"] for a in failed_ids if a in selected)),
        "preliminary_label_counts_pilot_only": labels,
        "review_queue_size": len(queue),
        "independent_review": "PENDING_HUMAN_REVIEW",
        "results": results,
    }
    if not args.dry_run:
        write_json(out / "validation_report.json", report)
        (out / "review_queue.jsonl").write_text(
            "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in queue), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("records", "valid_records", "invalid_records",
                                             "failed_articles", "missing_articles", "review_queue_size")}))
    return 0 if report["invalid_records"] == 0 and not missing else 1


def _check_run_hashes(run: dict) -> None:
    for path_key, hash_key in (("prompt_path", "prompt_sha256"), ("guideline_path", "guideline_sha256")):
        actual = hashlib.sha256((ROOT / run[path_key]).read_bytes()).hexdigest()
        if actual != run[hash_key]:
            raise SystemExit(f"{run[path_key]} sha256 {actual} != run config {hash_key}")


def cmd_build_v04(args: argparse.Namespace) -> int:
    """Build v0.4 drafts. Each article has one target + manifest file in ``records/``; a rebuild of the
    same article within the run replaces only that run's own file and is logged in ``build_log.jsonl``."""

    articles, _ = load_snapshot()
    run = json.loads(args.run_config.read_text(encoding="utf-8"))
    if run.get("guideline_version") != v04.V04:
        raise SystemExit("run config is not a v0.4-pilot run")
    _check_run_hashes(run)
    allowed = set(run.get("authorized_article_ids", []))
    records = args.out_dir / "records"
    records.mkdir(parents=True, exist_ok=True)
    ok = failed = 0
    for draft_path in args.drafts:
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        aid = draft.get("article_id")
        article = articles.get(aid)
        if aid not in allowed or article is None:
            target, entry, outcome = None, None, {"article_id": aid, "errors": ["not authorized for this run or not in snapshot"], "warnings": []}
        else:
            target, entry, outcome = v04.build_record(draft, article, run)
        log = {"draft": draft_path.name, "run": run["annotation_run_id"], "built": target is not None,
               "errors": outcome["errors"], "warnings": len(outcome["warnings"]),
               "at": v04.datetime.now(v04.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
        with (args.out_dir / "build_log.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(log, ensure_ascii=False) + "\n")
        if target is None:
            failed += 1
            print(f"FAILED {draft_path.name}: {outcome['errors'][:3]}", file=sys.stderr)
            continue
        entry["review_flags"] += [f"auto: {w}" for w in outcome["warnings"]]
        write_json(records / f"{aid}.json", target)
        write_json(records / f"{aid}.manifest.json", entry)
        ok += 1
    print(json.dumps({"built": ok, "failed": failed}))
    return 1 if failed else 0


def cmd_validate_v04(args: argparse.Namespace) -> int:
    articles, _ = load_snapshot()
    run = json.loads(args.run_config.read_text(encoding="utf-8"))
    expected = run["authorized_article_ids"]
    records = args.out_dir / "records"
    targets = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(records.glob("*.json"))
               if not p.name.endswith(".manifest.json")]
    manifest = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(records.glob("*.manifest.json"))]
    preserved = None
    if args.preserved:
        preserved = {}
        for line in args.preserved.read_text(encoding="utf-8").splitlines():
            digest, rel = line.split(maxsplit=1)
            preserved[rel] = digest
    report = v04.validate_dataset(targets, manifest, expected, articles, preserved, ROOT)
    order = {a: i for i, a in enumerate(expected)}
    targets.sort(key=lambda t: order.get(t["article_id"], 10**9))
    manifest.sort(key=lambda m: order.get(m["article_id"], 10**9))
    if not args.dry_run:
        (args.out_dir / "annotations.jsonl").write_text(
            "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in targets), encoding="utf-8")
        (args.out_dir / "record_manifest.jsonl").write_text(
            "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in manifest), encoding="utf-8")
        write_json(args.out_dir / "validation_report.json", report)
    print(json.dumps({k: report[k] for k in ("records", "missing_ids", "unexpected_ids", "duplicate_ids",
                                             "warnings", "passed")} | {"records_with_errors": len(report["records_with_errors"]),
                                                                        "manifest_problems": len(report["manifest_problems"]),
                                                                        "preserved_artifact_problems": len(report["preserved_artifact_problems"])}))
    return 0 if report["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="annotation")
    sub = parser.add_subparsers(dest="command", required=True)
    select = sub.add_parser("select")
    select.add_argument("--seed", type=int, default=42)
    select.add_argument("--per-source", type=int, default=20)
    select.add_argument("--out-dir", type=Path, default=PILOT_DIR)
    batch = sub.add_parser("batch")
    batch.add_argument("--selection", type=Path, required=True)
    batch.add_argument("--annotations", type=Path, nargs="+", required=True,
                       help="article_annotations.jsonl files whose articles are already annotated")
    batch.add_argument("--size", type=int, default=20)
    batch.add_argument("--batch-id", required=True)
    batch.add_argument("--out", type=Path, required=True)
    show = sub.add_parser("show", help="print full articles; no text is ever dropped")
    show.add_argument("article_id", nargs="+", help="full article id or unique prefix (>= 8 chars)")
    show.add_argument("--wrap", type=int, default=0,
                      help="split paragraphs longer than N characters into offset-tagged chunks (0 = off)")
    build = sub.add_parser("build")
    build.add_argument("--run-config", type=Path, required=True)
    build.add_argument("--out-dir", type=Path, default=PILOT_DIR)
    build.add_argument("drafts", type=Path, nargs="+")
    validate = sub.add_parser("validate")
    validate.add_argument("--out-dir", type=Path, default=PILOT_DIR)
    validate.add_argument("--smoke-only", action="store_true")
    validate.add_argument("--dry-run", action="store_true", help="print the summary, write nothing")
    build4 = sub.add_parser("build-v04")
    build4.add_argument("--run-config", type=Path, required=True)
    build4.add_argument("--out-dir", type=Path, required=True)
    build4.add_argument("drafts", type=Path, nargs="+")
    validate4 = sub.add_parser("validate-v04")
    validate4.add_argument("--run-config", type=Path, required=True)
    validate4.add_argument("--out-dir", type=Path, required=True)
    validate4.add_argument("--preserved", type=Path, help="sha256sum file of artifacts that must stay unchanged")
    validate4.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return {"select": cmd_select, "batch": cmd_batch, "show": cmd_show, "build": cmd_build,
            "validate": cmd_validate, "build-v04": cmd_build_v04,
            "validate-v04": cmd_validate_v04}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
