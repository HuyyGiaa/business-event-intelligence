"""Descriptive statistics and the change report for the v0.4 pilot re-annotation.

Run from experiments/annotation:

    uv run python -m annotation_tools.v04_report --out-dir ../../data/phase3/annotations/pilot-v0.4

All figures are counts over LLM-assisted prelabels. They are not F1, accuracy or agreement scores.
Inputs: pilot-v0.4/annotations.jsonl, record_manifest.jsonl, timing.jsonl, build_log.jsonl,
validation_report.json and the v0.3 baseline. Outputs go to pilot-v0.4/reports/.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

LABELS = ("COMPANY", "PERSON", "LOCATION", "MONEY")
EVENT_TYPES = ("earnings", "business_deal", "corporate_change", "legal_regulatory", "product_operations", "other")
BASELINE = Path("data/phase3/annotations/pilot-v0.3-final/effective_final_annotations_100.jsonl")


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _span(e: dict[str, Any]) -> tuple[str, int, int]:
    s = e.get("span", e)
    return s["field"], s["start"], s["end"]


def _overlap(a: tuple[str, int, int], b: tuple[str, int, int]) -> bool:
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def _flag_kind(flag: str) -> str:
    head = flag.split(":", 1)[0].strip().lower()
    if head == "auto":
        return "auto_validator_warning"
    return head if head in {"data_quality", "ambiguity"} else "other"


def entity_stats(records: list[dict], sources: dict[str, str]) -> dict[str, Any]:
    per_label = Counter(e["label"] for r in records for e in r["entities"])
    articles_with = {lab: sum(1 for r in records if any(e["label"] == lab for e in r["entities"])) for lab in LABELS}
    per_article = [len(r["entities"]) for r in records]
    by_source: dict[str, Counter] = defaultdict(Counter)
    articles_by_source = Counter(sources[r["article_id"]] for r in records)
    for r in records:
        for e in r["entities"]:
            by_source[sources[r["article_id"]]][e["label"]] += 1
    return {
        "total_entities": sum(per_label.values()),
        "entities_per_label": {lab: per_label.get(lab, 0) for lab in LABELS},
        "articles_with_label": articles_with,
        "entities_by_source": {s: {lab: by_source[s].get(lab, 0) for lab in LABELS} | {"articles": articles_by_source[s]}
                               for s in sorted(by_source)},
        "entities_per_article": {"mean": round(statistics.mean(per_article), 2),
                                 "median": statistics.median(per_article), "max": max(per_article),
                                 "min": min(per_article)},
        "articles_with_zero_entities": sum(1 for n in per_article if n == 0),
        "unique_surface_forms_per_label": {lab: len({e["text"] for r in records for e in r["entities"] if e["label"] == lab})
                                           for lab in LABELS},
    }


def event_stats(records: list[dict], sources: dict[str, str]) -> dict[str, Any]:
    events = [e for r in records for e in r["events"]]
    per_article = Counter(len(r["events"]) for r in records)
    participants = Counter(len(e["participants"]) for e in events)
    by_source: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        for e in r["events"]:
            by_source[sources[r["article_id"]]][e["event_type"]] += 1
    return {
        "total_events": len(events),
        "events_per_type": {t: sum(1 for e in events if e["event_type"] == t) for t in EVENT_TYPES},
        "articles_with_zero_events": sum(1 for r in records if not r["events"]),
        "articles_with_one_event": sum(1 for r in records if len(r["events"]) == 1),
        "articles_with_multiple_events": sum(1 for r in records if len(r["events"]) > 1),
        "events_per_article_distribution": {str(k): per_article[k] for k in sorted(per_article)},
        "participants_per_event_distribution": {str(k): participants[k] for k in sorted(participants)},
        "events_without_participants": participants.get(0, 0),
        "evidence_excerpts_per_event": {"mean": round(statistics.mean(len(e["evidence"]) for e in events), 2) if events else 0,
                                        "max": max((len(e["evidence"]) for e in events), default=0)},
        "events_by_source": {s: {t: by_source[s].get(t, 0) for t in EVENT_TYPES} for s in sorted(by_source)},
    }


def process_stats(out: Path, manifests: list[dict]) -> dict[str, Any]:
    timing = _jsonl(out / "timing.jsonl") if (out / "timing.jsonl").exists() else []
    builds = _jsonl(out / "build_log.jsonl") if (out / "build_log.jsonl").exists() else []
    validation = json.loads((out / "validation_report.json").read_text(encoding="utf-8"))
    flags = Counter(_flag_kind(f) for m in manifests for f in m.get("review_flags", []))
    ts = [t["t"] for t in timing]
    return {
        "timing_log_events": dict(Counter(t["event"] for t in timing)),
        "timing_log_span_seconds": round(max(ts) - min(ts), 1) if ts else None,
        "timing_note": ("timing.jsonl timestamps come from the sandbox clock of an interactive session that spanned "
                        "several context resets; the recorded span is far shorter than the real work, so per-article "
                        "durations are not reported."),
        "build_attempts": len(builds),
        "build_failures": sum(1 for b in builds if not b.get("built")),
        "final_validation": {k: validation[k] for k in ("passed", "records", "warnings", "preserved_artifacts_checked")},
        "final_validation_errors": len(validation["records_with_errors"]),
        "manifest_flags": dict(flags),
        "articles_with_data_quality_flag": sum(1 for m in manifests if any(_flag_kind(f) == "data_quality" for f in m.get("review_flags", []))),
        "articles_with_ambiguity_flag": sum(1 for m in manifests if any(_flag_kind(f) == "ambiguity" for f in m.get("review_flags", []))),
    }


def _locate(excerpt: str, article: dict[str, Any]) -> list[tuple[str, int, int]]:
    """Every position of a verbatim evidence excerpt in the source article."""
    found = []
    for field in ("title", "clean_content"):
        text, i = article.get(field) or "", 0
        while (i := text.find(excerpt, i)) != -1:
            found.append((field, i, i + len(excerpt)))
            i += 1
    return found


def change_report(records: list[dict], baseline: dict[str, dict], articles: dict[str, dict]) -> dict[str, Any]:
    comp = Counter()
    ev = Counter()
    per_article = []
    for r in records:
        aid = r["article_id"]
        b = baseline[aid]
        old = {_span(e): e["span"]["text"] for e in b["entities"] if e["label"] == "COMPANY"}
        new = {_span(e): e["text"] for e in r["entities"] if e["label"] == "COMPANY"}
        same = old.keys() & new.keys()
        boundary = [(o, n) for o in old.keys() - same for n in new.keys() - same if _overlap(o, n)]
        b_old = {o for o, _ in boundary}
        b_new = {n for _, n in boundary}
        removed = [old[o] for o in old.keys() - same - b_old]
        added = [new[n] for n in new.keys() - same - b_new]
        relabelled = [old[o] for o in old.keys() - same - b_old
                      if any(_span(e) == o and e["label"] != "COMPANY" for e in r["entities"])]
        comp.update(unchanged=len(same), boundary_changed=len(boundary), added=len(added), removed=len(removed),
                    removed_relabelled_other=len(relabelled))

        # events: match by type plus overlapping evidence, then by overlapping evidence only
        names = defaultdict(set)
        for e in b["entities"]:
            names[e.get("company_id")].add(e["span"]["text"])
        old_ev = [(e["event_type"], [_span(x) for x in e["evidence"]], [names[p["company_id"]] for p in e["participants"]])
                  for e in b["events"]]
        new_ev = [(e["event_type"], [sp for x in e["evidence"] for sp in _locate(x, articles[aid])], set(e["participants"]))
                  for e in r["events"]]
        used_old, used_new, matches = set(), set(), []
        for same_type in (True, False):
            for i, (nt, nsp, _) in enumerate(new_ev):
                if i in used_new:
                    continue
                for j, (ot, osp, _) in enumerate(old_ev):
                    if j in used_old or (same_type and ot != nt):
                        continue
                    if any(_overlap(a, c) for a in nsp for c in osp):
                        used_new.add(i); used_old.add(j); matches.append((j, i)); break
        type_changed = sum(1 for j, i in matches if old_ev[j][0] != new_ev[i][0])
        def _parts_differ(old_sets: list[set[str]], new: set[str]) -> bool:
            # same companies: every new text belongs to some baseline company and every baseline company is named
            return (len(old_sets) != len(new) or any(not any(t in s for s in old_sets) for t in new)
                    or any(not (s & new) for s in old_sets))
        part_changed = sum(1 for j, i in matches if _parts_differ(old_ev[j][2], new_ev[i][2]))
        ev_added, ev_removed = len(new_ev) - len(used_new), len(old_ev) - len(used_old)
        evid_changed = sum(1 for j, i in matches if sorted(old_ev[j][1]) != sorted(set(new_ev[i][1])))
        ev.update(matched=len(matches), type_changed=type_changed, participants_changed=part_changed,
                  evidence_changed=evid_changed,
                  added=ev_added, removed=ev_removed)
        if added or removed or boundary or ev_added or ev_removed or type_changed or evid_changed:
            per_article.append({
                "article_id": aid,
                "company_added": sorted(added), "company_removed": sorted(removed),
                "company_boundary_changed": sorted(f"{old[o]} -> {new[n]}" for o, n in boundary),
                "events_baseline": len(old_ev), "events_v04": len(new_ev),
                "events_added": ev_added, "events_removed": ev_removed, "event_type_changed": type_changed,
                "event_evidence_changed": evid_changed,
            })
    return {
        "baseline": str(BASELINE),
        "method": ("COMPANY spans compared by (field,start,end); an unmatched pair that overlaps counts as a boundary "
                   "change. Events matched first by same type plus overlapping evidence, then by overlapping evidence "
                   "alone (type change). Participants compared as mention-text sets; baseline participant company_ids "
                   "map to all mention texts of that company."),
        "baseline_totals": {"company_mentions": sum(1 for b in baseline.values() for e in b["entities"] if e["label"] == "COMPANY"),
                            "events": sum(len(b["events"]) for b in baseline.values())},
        "v04_totals": {"company_mentions": sum(1 for r in records for e in r["entities"] if e["label"] == "COMPANY"),
                       "events": sum(len(r["events"]) for r in records)},
        "company_mentions": dict(comp),
        "events": dict(ev),
        "articles_changed": len(per_article),
        "per_article": per_article,
    }


def revision_diff(records: list[dict], previous: dict[str, dict], prev_label: str) -> dict[str, Any]:
    """Per-label additions, removals and corrections against an earlier v0.4 annotation file.

    Identical (field, start, end, label) entities are unchanged. Remaining old/new entities that overlap are
    corrections: a boundary correction when the label is the same, a relabel otherwise (counted under the new
    label, with the old label recorded). What is left is an addition or a removal.
    """
    per_label = {lab: Counter() for lab in LABELS}
    examples: dict[str, list[str]] = defaultdict(list)
    articles_changed, event_changes = [], []
    for r in records:
        aid = r["article_id"]
        old = previous[aid]
        key = lambda e: (e["field"], e["start"], e["end"], e["label"])
        o = {key(e): e for e in old["entities"]}
        n = {key(e): e for e in r["entities"]}
        same = o.keys() & n.keys()
        orest, nrest = [o[k] for k in o.keys() - same], [n[k] for k in n.keys() - same]
        used_o = set()
        for e in sorted(nrest, key=lambda e: (e["field"], e["start"])):
            hits = [x for x in orest if _overlap(_span(x), _span(e))]
            if hits:
                kind = "boundary_corrected" if all(h["label"] == e["label"] for h in hits) else "relabelled_to"
                per_label[e["label"]][kind] += 1
                for h in hits:
                    used_o.add(id(h))
                    if h["label"] != e["label"]:
                        per_label[h["label"]]["relabelled_from"] += 1
                examples[f"{e['label']}:{kind}"].append(f"{aid[:8]}: " + " + ".join(f"{h['label']}:{h['text']}" for h in hits) + f" -> {e['label']}:{e['text']}")
            else:
                per_label[e["label"]]["added"] += 1
                examples[f"{e['label']}:added"].append(f"{aid[:8]}: {e['text']}")
        for x in orest:
            if id(x) not in used_o:
                per_label[x["label"]]["removed"] += 1
                examples[f"{x['label']}:removed"].append(f"{aid[:8]}: {x['text']}")
        if orest or nrest:
            articles_changed.append(aid)
        if json.dumps(old["events"], sort_keys=True, ensure_ascii=False) != json.dumps(r["events"], sort_keys=True, ensure_ascii=False):
            event_changes.append(aid)
    return {
        "previous": prev_label,
        "method": revision_diff.__doc__.strip(),
        "per_label": {lab: dict(per_label[lab]) for lab in LABELS},
        "examples": {k: v for k, v in sorted(examples.items())},
        "articles_with_entity_changes": sorted(articles_changed),
        "articles_with_event_changes": sorted(event_changes),
        "records_identical_to_previous": sum(1 for r in records if json.dumps(previous[r["article_id"]], sort_keys=True) == json.dumps(r, sort_keys=True)),
    }


def _write_csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--repo-root", type=Path, default=Path("../.."))
    ap.add_argument("--previous", type=Path, help="earlier v0.4 annotations.jsonl to diff against (targeted revisions)")
    args = ap.parse_args(argv)
    out, root = args.out_dir, args.repo_root
    records = _jsonl(out / "annotations.jsonl")
    manifests = _jsonl(out / "record_manifest.jsonl")
    sources = {m["article_id"]: m["source"] for m in manifests}
    baseline = {b["article_id"]: b for b in _jsonl(root / BASELINE)}
    rep = out / "reports"
    rep.mkdir(exist_ok=True)

    stats = {"disclaimer": "Counts over LLM-assisted prelabels, not human-verified ground truth. No F1/accuracy.",
             "experiment_a": entity_stats(records, sources),
             "experiment_b": event_stats(records, sources),
             "process": process_stats(out, manifests)}
    (rep / "statistics.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ids = {r["article_id"] for r in records}
    articles = {}
    with (root / "data/phase3/dataset/articles.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            a = json.loads(line)
            if a["article_id"] in ids:
                articles[a["article_id"]] = a
    ch = change_report(records, baseline, articles)
    (rep / "change_report.json").write_text(json.dumps(ch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.previous:
        prev = {p["article_id"]: p for p in _jsonl(args.previous)}
        rd = revision_diff(records, prev, str(args.previous))
        (rep / "revision_diff.json").write_text(json.dumps(rd, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _write_csv(rep / "revision_diff_by_label.csv",
                   ["label", "added", "removed", "boundary_corrected", "relabelled_to", "relabelled_from"],
                   [[lab, *(rd["per_label"][lab].get(k, 0) for k in ("added", "removed", "boundary_corrected", "relabelled_to", "relabelled_from"))]
                    for lab in LABELS])
        print(json.dumps(rd["per_label"], ensure_ascii=False))
    a, b = stats["experiment_a"], stats["experiment_b"]
    _write_csv(rep / "entities_by_label.csv", ["label", "mentions", "articles_with_label", "unique_surface_forms"],
               [[lab, a["entities_per_label"][lab], a["articles_with_label"][lab], a["unique_surface_forms_per_label"][lab]] for lab in LABELS])
    _write_csv(rep / "entities_by_source.csv", ["source", "articles", *LABELS],
               [[s, v["articles"], *(v[lab] for lab in LABELS)] for s, v in a["entities_by_source"].items()])
    _write_csv(rep / "events_by_type.csv", ["event_type", "events"], [[t, b["events_per_type"][t]] for t in EVENT_TYPES])
    _write_csv(rep / "events_by_source.csv", ["source", *EVENT_TYPES],
               [[s, *(v[t] for t in EVENT_TYPES)] for s, v in b["events_by_source"].items()])
    rows = []
    for r in records:
        c = Counter(e["label"] for e in r["entities"])
        m = next(x for x in manifests if x["article_id"] == r["article_id"])
        rows.append([r["article_id"], sources[r["article_id"]], *(c.get(lab, 0) for lab in LABELS), len(r["events"]),
                     ";".join(sorted({e["event_type"] for e in r["events"]})),
                     sum(1 for f in m.get("review_flags", []) if _flag_kind(f) == "data_quality"),
                     sum(1 for f in m.get("review_flags", []) if _flag_kind(f) == "ambiguity")])
    _write_csv(rep / "per_article.csv", ["article_id", "source", *LABELS, "events", "event_types", "data_quality_flags", "ambiguity_flags"], rows)
    _write_csv(rep / "change_report_per_article.csv",
               ["article_id", "company_added", "company_removed", "company_boundary_changed", "events_baseline",
                "events_v04", "events_added", "events_removed", "event_type_changed", "event_evidence_changed"],
               [[p["article_id"], " | ".join(p["company_added"]), " | ".join(p["company_removed"]),
                 " | ".join(p["company_boundary_changed"]), p["events_baseline"], p["events_v04"], p["events_added"],
                 p["events_removed"], p["event_type_changed"], p["event_evidence_changed"]] for p in ch["per_article"]])
    print(json.dumps({"experiment_a_total": a["total_entities"], "events": b["total_events"],
                      "company": ch["company_mentions"], "event_changes": ch["events"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
