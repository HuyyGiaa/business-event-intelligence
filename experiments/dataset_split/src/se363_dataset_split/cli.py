"""Command line for Phase 3.17.

``preflight``  integrity of Silver + reference annotations against the configured expectations
``candidates`` write ``leakage_candidates.jsonl`` (pairs proposed for manual review)
``build``      read ``leakage_review_decisions.jsonl``, build groups and write the split
``verify``     re-run ``build`` in memory and check that every written artifact is byte-identical,
               plus overlap/coverage/group-isolation and input-hash checks

All commands are read-only on the frozen inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from se363_dataset_split.config import SPLITS, SplitConfig, load_config
from se363_dataset_split.features import (
    article_features,
    feature_blocks,
    group_feature_matrix,
    length_cuts,
    split_statistics,
)
from se363_dataset_split.grouping import LINKING_RELATIONS, ReviewDecision, build_groups
from se363_dataset_split.leakage import retrieve_candidates
from se363_dataset_split.splitter import assign_groups
from se363_nlp_core.integrity import DatasetExpectations, check_dataset
from se363_nlp_core.io import (
    dumps_line,
    iter_jsonl,
    load_annotations,
    load_articles,
    read_json,
    read_jsonl,
    sha256_file,
)

LOG = logging.getLogger("se363.split")
CANDIDATES = "leakage_candidates.jsonl"
DECISIONS = "leakage_review_decisions.jsonl"


def repo_root() -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True)
    return Path(out.stdout.strip())


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _git_state(root: Path) -> dict[str, Any]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True
    ).stdout.strip()
    status = subprocess.run(["git", "status", "--short"], cwd=root, capture_output=True, text=True).stdout
    return {"git_revision": head, "git_status": status.splitlines()}


def preflight(config: SplitConfig) -> dict[str, Any]:
    articles = load_articles(config.articles)
    annotations = load_annotations(config.annotations)
    exp = DatasetExpectations(**config.expectations)
    report = check_dataset(
        articles,
        annotations,
        exp,
        snapshot_sha256=sha256_file(config.articles),
        annotations_sha256=sha256_file(config.annotations),
    )
    return report.to_dict()


def _content_hashes(path: Path) -> dict[str, str]:
    return {str(r["article_id"]): str(r.get("content_hash") or "") for r in iter_jsonl(path)}


def cmd_candidates(config: SplitConfig, root: Path) -> int:
    articles = load_articles(config.articles)
    annotations = load_annotations(config.annotations)
    pairs = retrieve_candidates(articles, _content_hashes(config.articles), annotations, config.leakage)
    out = config.output_dir / CANDIDATES
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(dumps_line(p.to_dict()) + "\n" for p in pairs), encoding="utf-8")
    LOG.info("wrote %d candidate pairs to %s", len(pairs), _rel(out, root))
    print(dict(Counter(s for p in pairs for s in p.signals)), len(pairs))
    return 0


def _load_decisions(config: SplitConfig) -> list[ReviewDecision]:
    path = config.output_dir / DECISIONS
    decisions = [ReviewDecision.from_dict(r) for r in read_jsonl(path)]
    keys = [(d.article_a, d.article_b) for d in decisions]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate review decisions")
    candidates = {
        (str(r["article_a"]), str(r["article_b"])) for r in read_jsonl(config.output_dir / CANDIDATES)
    }
    missing = candidates - set(keys)
    if missing:
        raise SystemExit(f"{len(missing)} candidate pairs have no review decision")
    return decisions


def build_artifacts(config: SplitConfig, root: Path) -> dict[str, str]:
    """Compute every split artifact as text (path name -> content). Pure given the inputs."""
    articles = load_articles(config.articles)
    annotations = load_annotations(config.annotations)
    decisions = _load_decisions(config)
    groups = build_groups(articles, decisions)
    oversized = {g: m for g, m in groups.items() if len(m) > config.leakage.max_component_size}
    if oversized:
        raise SystemExit(
            f"leakage components above max size: {sorted((g, len(m)) for g, m in oversized.items())}"
        )
    pinned_articles = list(read_json(config.owner_review_record)["review_set_article_ids"])
    group_of = {a: g for g, members in groups.items() for a in members}
    pinned = {group_of[a]: "train" for a in pinned_articles}
    cuts = length_cuts(articles)
    per_article = {i: article_features(articles[i], annotations[i], cuts) for i in articles}
    blocks = feature_blocks(articles)
    group_ids = sorted(groups)
    matrix = group_feature_matrix(groups, group_ids, per_article, blocks)
    result = assign_groups(
        group_ids,
        {g: len(groups[g]) for g in group_ids},
        matrix,
        blocks,
        config.targets,
        pinned,
        config.seed,
        config.search_iterations,
    )
    split_of = {a: result.assignment[group_of[a]] for a in articles}
    members = {s: sorted(a for a in articles if split_of[a] == s) for s in SPLITS}

    files: dict[str, str] = {}
    for split in SPLITS:
        rows = [
            {
                "article_id": a,
                "source": articles[a].source,
                "published_at": articles[a].published_at,
                "group_id": group_of[a],
                "split": split,
                "owner_reviewed_pilot": a in pinned_articles,
            }
            for a in members[split]
        ]
        files[f"{split}.jsonl"] = "".join(dumps_line(r) + "\n" for r in rows)
    linked = {g: m for g, m in groups.items() if len(m) > 1}
    group_rows = []
    for gid in sorted(linked):
        relations = [
            {"article_a": d.article_a, "article_b": d.article_b, "relation": d.relation}
            for d in decisions
            if d.relation in LINKING_RELATIONS and group_of[d.article_a] == gid
        ]
        group_rows.append(
            {
                "group_id": gid,
                "size": len(linked[gid]),
                "members": linked[gid],
                "split": result.assignment[gid],
                "relations": relations,
            }
        )
    files["leakage_groups.jsonl"] = "".join(dumps_line(r) + "\n" for r in group_rows)
    files["article_group_mapping.jsonl"] = "".join(
        dumps_line(
            {
                "article_id": a,
                "group_id": group_of[a],
                "group_size": len(groups[group_of[a]]),
                "split": split_of[a],
            }
        )
        + "\n"
        for a in sorted(articles)
    )
    stats = {s: split_statistics(members[s], articles, annotations, cuts) for s in SPLITS}
    stats["all"] = split_statistics(sorted(articles), articles, annotations, cuts)
    relation_counts = Counter(d.relation for d in decisions)
    files["split_statistics.json"] = _json(
        {
            "splits": stats,
            "length_tertile_cuts_chars": list(cuts),
            "leakage": {
                "candidate_pairs": len(read_jsonl(config.output_dir / CANDIDATES)),
                "review_decisions_by_relation": dict(sorted(relation_counts.items())),
                "linked_groups": len(linked),
                "articles_in_linked_groups": sum(len(m) for m in linked.values()),
                "largest_group": max((len(m) for m in linked.values()), default=1),
                "uncertain_pairs": relation_counts.get("uncertain", 0),
            },
            "optimizer": {"cost": result.cost, "missing_coverage": result.missing_coverage},
        }
    )
    inputs = {
        "articles": {"path": _rel(config.articles, root), "sha256": sha256_file(config.articles)},
        "annotations": {"path": _rel(config.annotations, root), "sha256": sha256_file(config.annotations)},
        "record_manifest": {
            "path": _rel(config.record_manifest, root),
            "sha256": sha256_file(config.record_manifest),
        },
        "owner_review_record": {
            "path": _rel(config.owner_review_record, root),
            "sha256": sha256_file(config.owner_review_record),
        },
        "leakage_candidates": {"sha256": sha256_file(config.output_dir / CANDIDATES)},
        "leakage_review_decisions": {"sha256": sha256_file(config.output_dir / DECISIONS)},
    }
    manifest = {
        "split_version": config.version,
        "seed": config.seed,
        "targets": config.targets,
        "actual_sizes": result.size_by_split,
        "search_iterations": config.search_iterations,
        "method": "group-aware seeded hill climbing over whole leakage groups (see splitter.py)",
        "inputs": inputs,
        "config": config.raw,
        "pinned_to_train": sorted(pinned_articles),
        "test_policy": "LOCKED: no inference, evaluation or tuning on test during development phases",
        "reference_label_status": "LLM-generated reference annotations (prelabels), not independently "
        "human-verified gold",
        "outputs": {name: _sha_text(text) for name, text in sorted(files.items())},
    }
    files["split_manifest.json"] = _json(manifest)
    return files


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_split_invariants(files: dict[str, str], n_articles: int) -> list[str]:
    """Overlap, coverage and group-isolation checks on built artifacts."""
    problems: list[str] = []
    seen: dict[str, str] = {}
    group_split: dict[str, set[str]] = {}
    for split in SPLITS:
        for line in files[f"{split}.jsonl"].splitlines():
            row = json.loads(line)
            if row["article_id"] in seen:
                problems.append(f"article {row['article_id']} in {seen[row['article_id']]} and {split}")
            seen[row["article_id"]] = split
            group_split.setdefault(row["group_id"], set()).add(split)
            if row["owner_reviewed_pilot"] and split != "train":
                problems.append(f"owner-reviewed article {row['article_id']} not in train")
    if len(seen) != n_articles:
        problems.append(f"{len(seen)} articles assigned, expected {n_articles}")
    crossing = [g for g, s in group_split.items() if len(s) > 1]
    if crossing:
        problems.append(f"{len(crossing)} leakage groups cross splits")
    return problems


def cmd_build(config: SplitConfig, root: Path, force: bool) -> int:
    files = build_artifacts(config, root)
    problems = check_split_invariants(files, len(load_articles(config.articles)))
    if problems:
        raise SystemExit("split invariants failed: " + "; ".join(problems))
    for name, text in files.items():
        path = config.output_dir / name
        if path.exists() and path.read_text(encoding="utf-8") != text and not force:
            raise SystemExit(f"{path} exists with different content; use --force to overwrite")
        path.write_text(text, encoding="utf-8")
    LOG.info("wrote %d split artifacts to %s", len(files), _rel(config.output_dir, root))
    return 0


def cmd_verify(config: SplitConfig, root: Path) -> int:
    pre = preflight(config)
    files = build_artifacts(config, root)
    problems = list(pre["problems"]) + check_split_invariants(files, len(load_articles(config.articles)))
    for name, text in files.items():
        path = config.output_dir / name
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            problems.append(f"{name} is not reproducible from the inputs")
    result = {"passed": not problems, "problems": problems, "preflight": pre, **_git_state(root)}
    print(_json(result))
    return 0 if not problems else 1


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(prog="se363-split", description=__doc__)
    parser.add_argument("command", choices=["preflight", "candidates", "build", "verify"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="overwrite differing artifacts (build only)")
    args = parser.parse_args(argv)
    root = repo_root()
    config = load_config(args.config.resolve(), root)
    if args.command == "preflight":
        report = preflight(config)
        print(_json(report))
        return 0 if report["passed"] else 1
    if args.command == "candidates":
        return cmd_candidates(config, root)
    if args.command == "build":
        return cmd_build(config, root, args.force)
    return cmd_verify(config, root)


if __name__ == "__main__":
    sys.exit(main())
