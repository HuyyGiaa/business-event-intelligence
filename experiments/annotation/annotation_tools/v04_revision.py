"""Targeted revision of an accepted v0.4 dataset: apply documented corrections, keep everything else.

Run from experiments/annotation:

    uv run python -m annotation_tools.v04_revision apply \
        --base ../../data/phase3/annotations/v0.4-cumulative-300 \
        --corrections ../../data/phase3/annotations/v0.4-cumulative-300-rev1/corrections.json \
        --out ../../data/phase3/annotations/v0.4-cumulative-300-rev1

``corrections.json`` lists, per article, operations that refer to the *original* record:

* ``remove_event`` / ``set_event_type`` / ``set_participants`` with ``event`` (original index);
* ``merge_events`` with ``events`` (original indices; the first keeps its type, evidence and participants
  of the others are appended in order without duplicates);
* ``add_event`` with ``value`` (an event object, appended after the kept events);
* ``add_entity`` with ``value`` (a full span) and ``remove_entity`` with ``field``/``start``/``end``.

Every operation carries ``category``, ``reason`` and ``guideline``. The base directory is only read.
Records without corrections are copied byte for byte (annotations and manifest lines); corrected records
are re-validated against the frozen snapshot, get a new ``target_sha256`` and a ``revision`` block in
their manifest entry, and appear in ``revision_diff.jsonl`` with their original and revised targets.
Deterministic validation proves the records are well formed and grounded, not that they are correct.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from annotation_tools.v04 import EVENT_TYPES, validate_record

SNAPSHOT = Path("data/phase3/dataset/articles.jsonl")
EVENT_OPS = {"remove_event", "set_event_type", "set_participants", "merge_events", "add_event"}
ENTITY_OPS = {"add_entity", "remove_entity"}


class RevisionError(ValueError):
    pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def target_sha256(record: dict[str, Any]) -> str:
    return _sha(json.dumps(record, ensure_ascii=False, sort_keys=True).encode())


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def apply_operations(record: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a corrected copy of ``record``; indices in ``ops`` refer to the original record."""

    events = copy.deepcopy(record["events"])
    entities = copy.deepcopy(record["entities"])
    n = len(events)
    removed: set[int] = set()
    added: list[dict[str, Any]] = []

    def index(op: dict[str, Any], value: Any) -> int:
        if not isinstance(value, int) or not 0 <= value < n:
            raise RevisionError(f"{op['op']}: event index {value!r} outside 0..{n - 1}")
        if value in removed:
            raise RevisionError(f"{op['op']}: event {value} already removed or merged")
        return value

    for op in ops:
        kind = op.get("op")
        if kind not in EVENT_OPS | ENTITY_OPS:
            raise RevisionError(f"unknown operation {kind!r}")
        for key in ("category", "reason", "guideline"):
            if not op.get(key):
                raise RevisionError(f"{kind}: missing {key}")
        if kind == "remove_event":
            removed.add(index(op, op["event"]))
        elif kind == "set_event_type":
            if op["event_type"] not in EVENT_TYPES:
                raise RevisionError(f"unknown event type {op['event_type']!r}")
            events[index(op, op["event"])]["event_type"] = op["event_type"]
        elif kind == "set_participants":
            events[index(op, op["event"])]["participants"] = list(op["participants"])
        elif kind == "merge_events":
            ids = [index(op, i) for i in op["events"]]
            if len(ids) < 2 or len(set(ids)) != len(ids):
                raise RevisionError("merge_events needs at least two distinct events")
            keep = events[ids[0]]
            for i in ids[1:]:
                keep["participants"] += [p for p in events[i]["participants"] if p not in keep["participants"]]
                keep["evidence"] += [x for x in events[i]["evidence"] if x not in keep["evidence"]]
                removed.add(i)
        elif kind == "add_event":
            added.append(copy.deepcopy(op["value"]))
        elif kind == "add_entity":
            entities.append(copy.deepcopy(op["value"]))
        elif kind == "remove_entity":
            hit = [e for e in entities if (e["field"], e["start"], e["end"]) == (op["field"], op["start"], op["end"])]
            if len(hit) != 1:
                raise RevisionError(f"remove_entity: no unique span {op['field']}[{op['start']},{op['end']})")
            entities.remove(hit[0])
    entities.sort(key=lambda e: (e["field"] != "title", e["start"], e["end"]))
    kept = [e for i, e in enumerate(events) if i not in removed]
    return {"article_id": record["article_id"], "entities": entities, "events": kept + added}


def _entity_key(e: dict[str, Any]) -> tuple:
    return (e["field"], e["start"], e["end"], e["label"])


def summarise_change(before: dict[str, Any], after: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    b = {_entity_key(e): e for e in before["entities"]}
    a = {_entity_key(e): e for e in after["entities"]}
    span_b = {k[:3]: k for k in b}
    span_a = {k[:3]: k for k in a}
    relabelled = sorted(s for s in span_b.keys() & span_a.keys() if span_b[s] != span_a[s])
    return {
        "entities_added": sum(1 for s in span_a.keys() - span_b.keys()),
        "entities_removed": sum(1 for s in span_b.keys() - span_a.keys()),
        "entities_relabelled": len(relabelled),
        "events_removed": sum(1 for o in ops if o["op"] == "remove_event"),
        "events_merged_away": sum(len(o["events"]) - 1 for o in ops if o["op"] == "merge_events"),
        "events_added": sum(1 for o in ops if o["op"] == "add_event"),
        "events_retyped": sum(1 for o in ops if o["op"] == "set_event_type"),
        "events_participants_changed": sum(1 for o in ops if o["op"] == "set_participants"),
        "events_before": len(before["events"]), "events_after": len(after["events"]),
    }


def revise(base: Path, corrections_path: Path, out: Path, root: Path) -> dict[str, Any]:
    spec = json.loads(corrections_path.read_text(encoding="utf-8"))
    revision_id = spec["revision_id"]
    articles = {}
    for line in _lines(root / SNAPSHOT):
        row = json.loads(line)
        articles[row["article_id"]] = row
    rec_lines, man_lines = _lines(base / "annotations.jsonl"), _lines(base / "record_manifest.jsonl")
    records = [json.loads(x) for x in rec_lines]
    manifests = [json.loads(x) for x in man_lines]
    ids = [r["article_id"] for r in records]
    if ids != [m["article_id"] for m in manifests]:
        raise SystemExit("base annotations.jsonl and record_manifest.jsonl list different article ids")
    if len(set(ids)) != len(ids):
        raise SystemExit("base contains duplicate article ids")
    by_id = {c["article_id"]: c for c in spec["corrections"]}
    if len(by_id) != len(spec["corrections"]):
        raise SystemExit("corrections list an article more than once")
    unknown = sorted(set(by_id) - set(ids))
    if unknown:
        raise SystemExit(f"corrections for articles not in the base: {unknown}")

    out_rec, out_man, diffs, problems = [], [], [], {}
    warnings = 0
    totals: Counter = Counter()
    for rec_line, man_line, record, entry in zip(rec_lines, man_lines, records, manifests, strict=True):
        aid = record["article_id"]
        article = articles.get(aid)
        if aid not in by_id:
            errs, warns = validate_record(record, article)
            warnings += len(warns)
            if errs:
                problems[aid] = errs
            out_rec.append(rec_line)
            out_man.append(man_line)
            continue
        ops = by_id[aid]["ops"]
        try:
            revised = apply_operations(record, ops)
        except (RevisionError, KeyError) as error:
            problems[aid] = [f"revision: {error}"]
            continue
        errs, warns = validate_record(revised, article)
        warnings += len(warns)
        if errs:
            problems[aid] = errs
            continue
        change = summarise_change(record, revised, ops)
        totals.update({k: v for k, v in change.items() if not k.startswith("events_before")
                       and not k.startswith("events_after")})
        new_entry = dict(entry)
        new_entry["target_sha256"] = target_sha256(revised)
        new_entry["revision"] = {
            "revision_id": revision_id,
            "revised_at": spec["revised_at"],
            "effective_guideline_version": spec["effective_guideline_version"],
            "effective_prompt_version": spec["effective_prompt_version"],
            "addendum_sha256": spec["addendum_sha256"],
            "previous_target_sha256": entry["target_sha256"],
            "categories": sorted({o["category"] for o in ops}),
            "note": "Targeted correction of an existing prelabel; the original annotation run is kept in "
                    "annotation_run_id. LLM-assisted prelabel, not independent human ground truth.",
        }
        out_rec.append(json.dumps(revised, ensure_ascii=False))
        out_man.append(json.dumps(new_entry, ensure_ascii=False))
        diffs.append({"article_id": aid, "source": entry.get("source"),
                      "original_annotation_run_id": entry.get("annotation_run_id"),
                      "categories": sorted({o["category"] for o in ops}), "change": change,
                      "operations": ops, "original": record, "revised": revised,
                      "original_target_sha256": entry["target_sha256"],
                      "revised_target_sha256": new_entry["target_sha256"]})
    if problems:
        raise SystemExit(f"revision rejected, nothing written: {json.dumps(problems, ensure_ascii=False)[:2000]}")

    out.mkdir(parents=True, exist_ok=True)
    (out / "annotations.jsonl").write_text("".join(x + "\n" for x in out_rec), encoding="utf-8")
    (out / "record_manifest.jsonl").write_text("".join(x + "\n" for x in out_man), encoding="utf-8")
    (out / "revision_diff.jsonl").write_text(
        "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in diffs), encoding="utf-8")
    unchanged_identical = sum(1 for a, b in zip(rec_lines, out_rec, strict=True) if a == b)
    category_counts = Counter(o["category"] for c in spec["corrections"] for o in c["ops"])
    report = {
        "revision_id": revision_id,
        "base": str(base), "base_annotations_sha256": _sha((base / "annotations.jsonl").read_bytes()),
        "base_record_manifest_sha256": _sha((base / "record_manifest.jsonl").read_bytes()),
        "corrections_sha256": _sha(corrections_path.read_bytes()),
        "snapshot_sha256": _sha((root / SNAPSHOT).read_bytes()),
        "records": len(out_rec), "unique_article_ids": len(set(ids)),
        "records_changed": len(diffs), "records_unchanged": len(out_rec) - len(diffs),
        "unchanged_records_byte_identical": unchanged_identical == len(out_rec) - len(diffs),
        "operations_by_category": dict(sorted(category_counts.items())),
        "totals": dict(sorted(totals.items())),
        "records_by_source": dict(sorted(Counter(articles[i]["source"] for i in ids).items())),
        "records_with_errors": {}, "warnings": warnings,
        "outputs": {name: _sha((out / name).read_bytes())
                    for name in ("annotations.jsonl", "record_manifest.jsonl", "revision_diff.jsonl")},
        "note": "Targeted semantic corrections of LLM-assisted prelabels; deterministic checks only.",
    }
    report["passed"] = report["unchanged_records_byte_identical"] and len(set(ids)) == len(out_rec)
    (out / "revision_manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path("../.."))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--base", type=Path, required=True)
    a.add_argument("--corrections", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    report = revise(args.base, args.corrections, args.out, args.repo_root)
    print(json.dumps({k: report[k] for k in ("records", "records_changed", "warnings", "passed")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
