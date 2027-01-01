"""Reproducible V2 sample: 150 main articles (stratified group-based random sampling) and 15 pilot articles.

Run from ``experiments/annotation``::

    uv run python -m human_annotation.sampling --repo-root ../.. \\
        --out-dir ../../data/phase3/annotation_v2/sampling_seed42 \\
        --public-dir ../outputs/annotation_v2/sampling_seed42

Main sample (no labels, no predictions, no review flags are read):

1. Units are the Phase 3.17 leakage groups (``splits/v1/article_group_mapping.jsonl``); a group is
   taken whole or not at all.
2. Group ids are sorted, then shuffled once with ``random.Random(seed)``.
3. Groups are visited in that order. A group is added when every source it touches stays within its quota
   (``per_source`` articles). Visiting stops when the total reaches ``per_source × sources``.
4. Articles linked to a selected article by an ``uncertain`` leakage pair, but not selected themselves, are
   quarantined: they must stay out of any future Train/Dev that is evaluated on the V2 sample.

Pilot (purposive, allowed by the task): 15 articles from singleton groups that share no group and no
uncertain pair with the main sample. Old V1 labels are read **only** to pick situations (zero events,
earnings, business_deal, three or more events, an event with no participant), never written to the
annotation datasets. Candidates are ordered by ``sha256("pilot-v2|<seed>|" + article_id)``. Each source
receives three situation slots and, when possible, three different length tertiles.

Outputs under ``--out-dir`` (local, git-ignored, holds full text):
``main_articles.jsonl``, ``pilot_articles.jsonl``, ``dataset_manifest.json``,
``internal_audit_old_labels.json``, ``pilot_selection_internal.json`` and a copy of the public files.
``--public-dir`` receives only ids, sources, lengths, dates, group ids and the leakage audit (no text, no
labels).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SAMPLER_VERSION = "v2-sampling-1"
ARTICLE_FIELDS = (
    "article_id",
    "article_version",
    "content_hash",
    "source",
    "published_at",
    "published_date",
    "canonical_url",
    "title",
    "clean_content",
    "word_count",
)
PILOT_KINDS = ("zero_event", "earnings", "business_deal", "multi_event", "empty_participant")
LINKING = {"exact_duplicate", "near_duplicate", "same_event"}

DEFAULT_PATHS = {
    "articles": "data/phase3/dataset/articles.jsonl",
    "dataset_manifest": "data/phase3/dataset/manifest.json",
    "group_mapping": "data/phase3/splits/v1/article_group_mapping.jsonl",
    "leakage_groups": "data/phase3/splits/v1/leakage_groups.jsonl",
    "leakage_decisions": "data/phase3/splits/v1/leakage_review_decisions.jsonl",
    "split_manifest": "data/phase3/splits/v1/split_manifest.json",
    "annotations_v1": "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl",
    "guideline": "experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def tertile_edges(lengths: list[int]) -> tuple[int, int]:
    ordered = sorted(lengths)
    n = len(ordered)
    return ordered[n // 3], ordered[(2 * n) // 3]


def length_bin(length: int, edges: tuple[int, int]) -> str:
    return "short" if length < edges[0] else ("medium" if length < edges[1] else "long")


def select_main(
    groups: dict[str, list[str]], source_of: dict[str, str], per_source: int, seed: int
) -> tuple[list[str], list[str], list[str]]:
    """Return (selected group ids in visit order, selected article ids, skipped multi-article group ids)."""

    sources = sorted(set(source_of.values()))
    order = sorted(groups)
    random.Random(seed).shuffle(order)
    counts = dict.fromkeys(sources, 0)
    target = per_source * len(sources)
    chosen: list[str] = []
    skipped: list[str] = []
    for gid in order:
        if sum(counts.values()) >= target:
            break
        need = Counter(source_of[a] for a in groups[gid])
        if all(counts[s] + c <= per_source for s, c in need.items()):
            chosen.append(gid)
            for s, c in need.items():
                counts[s] += c
        elif len(groups[gid]) > 1:
            skipped.append(gid)
    articles = [a for gid in chosen for a in sorted(groups[gid])]
    return chosen, articles, skipped


def pilot_kinds(record: dict[str, Any]) -> set[str]:
    events = record.get("events", [])
    kinds = set()
    if not events:
        kinds.add("zero_event")
    types = {e["event_type"] for e in events}
    if "earnings" in types:
        kinds.add("earnings")
    if "business_deal" in types:
        kinds.add("business_deal")
    if len(events) >= 3:
        kinds.add("multi_event")
    if any(not e["participants"] for e in events):
        kinds.add("empty_participant")
    return kinds


def select_pilot(
    candidates: list[str],
    source_of: dict[str, str],
    kinds_of: dict[str, set[str]],
    bin_of: dict[str, str],
    seed: int,
    per_source: int = 3,
) -> list[dict[str, Any]]:
    sources = sorted({source_of[a] for a in candidates})
    key = {a: hashlib.sha256(f"pilot-v2|{seed}|{a}".encode()).hexdigest() for a in candidates}
    picked: list[dict[str, Any]] = []
    for si, source in enumerate(sources):
        pool = sorted((a for a in candidates if source_of[a] == source), key=key.get)
        used: set[str] = set()
        bins_used: set[str] = set()
        for j in range(per_source):
            kind = PILOT_KINDS[(si + j) % len(PILOT_KINDS)]
            matching = [a for a in pool if a not in used and kind in kinds_of[a]]
            fresh = [a for a in matching if bin_of[a] not in bins_used]
            choice = (fresh or matching or [a for a in pool if a not in used])[0]
            used.add(choice)
            bins_used.add(bin_of[choice])
            picked.append(
                {
                    "article_id": choice,
                    "source": source,
                    "slot": kind,
                    "slot_satisfied": kind in kinds_of[choice],
                    "length_bin": bin_of[choice],
                }
            )
    return picked


def leakage_audit(
    articles: dict[str, dict],
    group_of: dict[str, str],
    groups: dict[str, list[str]],
    decisions: list[dict],
    selected: set[str],
) -> dict[str, Any]:
    by_hash: dict[str, list[str]] = defaultdict(list)
    by_title: dict[str, list[str]] = defaultdict(list)
    for aid, art in articles.items():
        by_hash[art["content_hash"]].append(aid)
        by_title[" ".join(art["title"].lower().split())].append(aid)
    linking = [d for d in decisions if d["relation"] in LINKING]
    split_links = [d["pair_id"] for d in linking if group_of[d["article_a"]] != group_of[d["article_b"]]]
    cross_source = [
        d for d in linking if articles[d["article_a"]]["source"] != articles[d["article_b"]]["source"]
    ]
    uncertain = []
    for d in decisions:
        if d["relation"] != "uncertain":
            continue
        a, b = d["article_a"], d["article_b"]
        uncertain.append(
            {
                "pair_id": d["pair_id"],
                "same_v1_group": group_of[a] == group_of[b],
                "a_selected": a in selected,
                "b_selected": b in selected,
            }
        )
    related = [
        d
        for d in decisions
        if d["relation"] == "related_distinct"
        and (d["article_a"] in selected) != (d["article_b"] in selected)
    ]
    return {
        "duplicate_article_ids": len(articles) - len(set(articles)),
        "duplicate_content_hash_groups": sum(1 for v in by_hash.values() if len(v) > 1),
        "duplicate_normalised_title_groups": [
            {"article_ids": sorted(v), "same_v1_group": len({group_of[a] for a in v}) == 1}
            for v in by_title.values()
            if len(v) > 1
        ],
        "linking_pairs": len(linking),
        "linking_pairs_split_across_v1_groups": split_links,
        "cross_source_linking_pairs": len(cross_source),
        "cross_source_linking_pairs_in_same_group": sum(
            1 for d in cross_source if group_of[d["article_a"]] == group_of[d["article_b"]]
        ),
        "cross_source_groups": sum(1 for v in groups.values() if len({articles[a]["source"] for a in v}) > 1),
        "largest_group_size": max(len(v) for v in groups.values()),
        "uncertain_pairs": uncertain,
        "related_distinct_pairs_crossing_sample_boundary": len(related),
        "note": (
            "Groups are connected components of reviewed exact/near-duplicate and same_event pairs "
            "(Phase 3.17). A multi-event article joins two groups only through such a pair, so components "
            "already merge them. "
            "Only TF-IDF candidate pairs were reviewed; unreviewed pairs cannot be judged here."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo-root", type=Path, default=Path("../.."))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--per-source", type=int, default=30)
    parser.add_argument("--pilot-per-source", type=int, default=3)
    args = parser.parse_args(argv)
    root = args.repo_root.resolve()
    paths = {k: root / v for k, v in DEFAULT_PATHS.items()}

    articles = {r["article_id"]: r for r in read_jsonl(paths["articles"])}
    mapping = read_jsonl(paths["group_mapping"])
    decisions = read_jsonl(paths["leakage_decisions"])
    source_of = {a: r["source"] for a, r in articles.items()}
    group_of = {m["article_id"]: m["group_id"] for m in mapping}
    v1_split = {m["article_id"]: m["split"] for m in mapping}
    groups: dict[str, list[str]] = defaultdict(list)
    for m in mapping:
        groups[m["group_id"]].append(m["article_id"])
    if set(group_of) != set(articles):
        raise SystemExit("group mapping does not cover exactly the article snapshot")

    chosen, main_ids, skipped = select_main(groups, source_of, args.per_source, args.seed)
    selected = set(main_ids)
    quarantine = sorted(
        {
            x
            for d in decisions
            if d["relation"] == "uncertain"
            for a, x in ((d["article_a"], d["article_b"]), (d["article_b"], d["article_a"]))
            if a in selected and x not in selected
        }
    )

    lengths = {a: len(r["clean_content"]) for a, r in articles.items()}
    edges = tertile_edges(list(lengths.values()))
    bin_of = {a: length_bin(n, edges) for a, n in lengths.items()}

    touched_by_uncertain = {
        x for d in decisions if d["relation"] == "uncertain" for x in (d["article_a"], d["article_b"])
    }
    pilot_pool = sorted(
        a
        for a in articles
        if len(groups[group_of[a]]) == 1 and a not in selected and a not in touched_by_uncertain
    )
    v1 = {r["article_id"]: r for r in read_jsonl(paths["annotations_v1"])}
    kinds_of = {a: pilot_kinds(v1[a]) for a in articles}
    pilot = select_pilot(pilot_pool, source_of, kinds_of, bin_of, args.seed, args.pilot_per_source)
    pilot_ids = [p["article_id"] for p in pilot]
    if set(pilot_ids) & selected or {group_of[a] for a in pilot_ids} & set(chosen):
        raise SystemExit("pilot overlaps the main sample")

    def dataset_rows(ids: list[str]) -> list[dict[str, Any]]:
        return [{k: articles[a].get(k) for k in ARTICLE_FIELDS} for a in ids]

    out, pub = args.out_dir, args.public_dir
    main_rows, pilot_rows = dataset_rows(main_ids), dataset_rows(pilot_ids)
    write_jsonl(out / "main_articles.jsonl", main_rows)
    write_jsonl(out / "pilot_articles.jsonl", pilot_rows)

    def month(a: str) -> str:
        return (articles[a].get("published_date") or articles[a]["published_at"])[:7]

    def distribution(ids: list[str]) -> dict[str, Any]:
        ls = sorted(lengths[a] for a in ids)
        return {
            "articles": len(ids),
            "by_source": dict(sorted(Counter(source_of[a] for a in ids).items())),
            "by_length_bin": dict(sorted(Counter(bin_of[a] for a in ids).items())),
            "by_month": dict(sorted(Counter(month(a) for a in ids).items())),
            "by_v1_split": dict(sorted(Counter(v1_split[a] for a in ids).items())),
            "clean_content_chars": {"min": ls[0], "median": ls[len(ls) // 2], "max": ls[-1]} if ls else {},
            "multi_article_groups": sum(1 for g in {group_of[a] for a in ids} if len(groups[g]) > 1),
        }

    config = {
        "sampler_version": SAMPLER_VERSION,
        "seed": args.seed,
        "per_source": args.per_source,
        "pilot_per_source": args.pilot_per_source,
        "pilot_kinds": list(PILOT_KINDS),
        "length_tertile_edges_chars": list(edges),
        "unit": "Phase 3.17 leakage group (whole groups only)",
        "inputs": {k: {"path": DEFAULT_PATHS[k], "sha256": sha256_file(p)} for k, p in paths.items()},
        "main_uses_labels": False,
        "pilot_uses_v1_labels_for_slot_selection_only": True,
    }
    selection = [
        {
            "article_id": a,
            "source": source_of[a],
            "group_id": group_of[a],
            "group_size": len(groups[group_of[a]]),
            "length_bin": bin_of[a],
            "clean_content_chars": lengths[a],
            "published_month": month(a),
            "v1_split": v1_split[a],
            "content_hash": articles[a]["content_hash"],
            "article_version": articles[a]["article_version"],
        }
        for a in main_ids
    ]
    pilot_public = [
        {
            "article_id": p["article_id"],
            "source": p["source"],
            "group_id": group_of[p["article_id"]],
            "length_bin": p["length_bin"],
            "clean_content_chars": lengths[p["article_id"]],
            "published_month": month(p["article_id"]),
            "v1_split": v1_split[p["article_id"]],
        }
        for p in pilot
    ]
    audit = leakage_audit(articles, group_of, groups, decisions, selected)
    public = {
        "sampling_config.json": config,
        "selection_manifest.json": {
            "sampler_version": SAMPLER_VERSION,
            "seed": args.seed,
            "group_visit_order_selected": chosen,
            "skipped_multi_article_groups": skipped,
            "articles": selection,
        },
        "main_article_ids.txt": "\n".join(main_ids) + "\n",
        "pilot_article_ids.txt": "\n".join(pilot_ids) + "\n",
        "pilot_manifest.json": {"articles": pilot_public},
        "group_mapping_selected.jsonl": [
            {"article_id": a, "group_id": group_of[a], "sample": s}
            for s, ids in (("main", main_ids), ("pilot", pilot_ids))
            for a in ids
        ],
        "quarantine_future_train_dev.json": {
            "reason": "linked to a main-sample article by an uncertain Phase 3.17 leakage pair, not selected",
            "article_ids": quarantine,
        },
        "distributions.json": {
            "main": distribution(main_ids),
            "pilot": distribution(pilot_ids),
            "corpus": distribution(sorted(articles)),
        },
        "leakage_audit.json": audit,
    }
    guideline_sha = sha256_file(paths["guideline"])
    dataset_manifest = {
        "dataset_version": f"v2-seed{args.seed}-{SAMPLER_VERSION}",
        "created_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "guideline_version": "v0.5-pilot",
        "guideline_sha256": guideline_sha,
        "source_snapshot_sha256": config["inputs"]["articles"]["sha256"],
        "fields": list(ARTICLE_FIELDS),
        "contains_labels": False,
        "datasets": {
            "pilot": {
                "file": "pilot_articles.jsonl",
                "articles": len(pilot_rows),
                "sha256": sha256_file(out / "pilot_articles.jsonl"),
            },
            "main": {
                "file": "main_articles.jsonl",
                "articles": len(main_rows),
                "sha256": sha256_file(out / "main_articles.jsonl"),
            },
        },
        "articles": {
            r["article_id"]: {"article_version": r["article_version"], "content_hash": r["content_hash"]}
            for r in pilot_rows + main_rows
        },
    }
    write_json(out / "dataset_manifest.json", dataset_manifest)
    internal = {
        "warning": (
            "Uses V1 labels. Internal audit only: never ship with annotation packages or show in the tool."
        ),
        "main_v1_event_types": dict(
            sorted(Counter(e["event_type"] for a in main_ids for e in v1[a]["events"]).items())
        ),
        "main_v1_entity_labels": dict(
            sorted(Counter(e["label"] for a in main_ids for e in v1[a]["entities"]).items())
        ),
        "main_v1_zero_event_articles": sum(1 for a in main_ids if not v1[a]["events"]),
        "corpus_v1_event_types": dict(
            sorted(Counter(e["event_type"] for r in v1.values() for e in r["events"]).items())
        ),
        "pilot_v1_situations": {p["article_id"]: sorted(kinds_of[p["article_id"]]) for p in pilot},
    }
    write_json(out / "internal_audit_old_labels.json", internal)
    write_json(out / "pilot_selection_internal.json", {"articles": pilot})
    for target in (pub, out / "public"):
        target.mkdir(parents=True, exist_ok=True)
        for name, obj in public.items():
            if name.endswith(".txt"):
                (target / name).write_text(obj, encoding="utf-8")
            elif name.endswith(".jsonl"):
                write_jsonl(target / name, obj)
            else:
                write_json(target / name, obj)
        sums = "".join(f"{sha256_file(target / n)}  {n}\n" for n in sorted(public))
        (target / "SHA256SUMS").write_text(sums, encoding="utf-8")
    local_files = sorted(p.name for p in out.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text(
        "".join(f"{sha256_file(out / n)}  {n}\n" for n in local_files), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "main": distribution(main_ids)["by_source"],
                "pilot": len(pilot_ids),
                "quarantine": len(quarantine),
                "skipped_multi_article_groups": len(skipped),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
