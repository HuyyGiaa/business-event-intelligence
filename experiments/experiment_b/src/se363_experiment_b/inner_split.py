"""Grouped inner split of Train (inner-train / inner-val) for early stopping and preflight checks.

Whole leakage groups stay on one side. The assignment reuses the Phase 3.17 split objective (features,
weights and cost of :mod:`se363_dataset_split`: sources, entity labels, event types, zero-/multi-event
articles, length tertiles, months) with a seeded hill climb over two parts instead of three. No Dev or Test
article is read."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from se363_dataset_split.features import article_features, feature_blocks, group_feature_matrix, length_cuts
from se363_dataset_split.splitter import _cost
from se363_experiment_a.data import Dataset

from se363_experiment_b.data import ids_sha

PARTS = ("inner_train", "inner_val")
SEED = 2
VAL_FRACTION = 0.2
ITERATIONS = 20000


def assign_two(
    group_ids: Sequence[str],
    sizes: Mapping[str, int],
    features: np.ndarray,
    weights: np.ndarray,
    coverage: np.ndarray,
    targets: Sequence[int],
    seed: int,
    iterations: int,
) -> tuple[dict[str, str], float]:
    rng = random.Random(seed)
    n = len(group_ids)
    size_vec = np.array([sizes[g] for g in group_ids], dtype=float)
    target_vec = np.array(targets, dtype=float)
    expected = np.outer(target_vec / target_vec.sum(), features.sum(axis=0))
    order = list(range(n))
    rng.shuffle(order)
    order.sort(key=lambda i: -size_vec[i])
    assignment = np.full(n, -1, dtype=int)
    filled = np.zeros(2)
    for i in order:
        k = int(np.argmax((target_vec - filled) / target_vec))
        assignment[i] = k
        filled[k] += size_vec[i]
    totals = np.stack([features[assignment == k].sum(axis=0) for k in range(2)])
    part_sizes = np.array([size_vec[assignment == k].sum() for k in range(2)])
    cost = _cost(totals, part_sizes, target_vec, expected, weights, coverage)
    for _ in range(iterations):
        i = rng.randrange(n)
        if rng.random() < 0.5:
            src = assignment[i]
            dst = 1 - src
            totals[src] -= features[i]
            totals[dst] += features[i]
            part_sizes[src] -= size_vec[i]
            part_sizes[dst] += size_vec[i]
            new = _cost(totals, part_sizes, target_vec, expected, weights, coverage)
            if new < cost:
                assignment[i], cost = dst, new
            else:
                totals[src] += features[i]
                totals[dst] -= features[i]
                part_sizes[src] += size_vec[i]
                part_sizes[dst] -= size_vec[i]
        else:
            j = rng.randrange(n)
            a, b = assignment[i], assignment[j]
            if a == b:
                continue
            delta, dsize = features[i] - features[j], size_vec[i] - size_vec[j]
            totals[a] -= delta
            totals[b] += delta
            part_sizes[a] -= dsize
            part_sizes[b] += dsize
            new = _cost(totals, part_sizes, target_vec, expected, weights, coverage)
            if new < cost:
                assignment[i], assignment[j], cost = b, a, new
            else:
                totals[a] += delta
                totals[b] -= delta
                part_sizes[a] += dsize
                part_sizes[b] -= dsize
    return {g: PARTS[int(assignment[k])] for k, g in enumerate(group_ids)}, round(float(cost), 6)


def _stats(dataset: Dataset, ids: Sequence[str]) -> dict[str, Any]:
    refs = [dataset.references[i] for i in ids]
    n_events = [len(r.events) for r in refs]
    return {
        "articles": len(ids),
        "events": sum(n_events),
        "zero_event_articles": sum(n == 0 for n in n_events),
        "multi_event_articles": sum(n >= 2 for n in n_events),
        "event_types": dict(sorted(Counter(e.event_type for r in refs for e in r.events).items())),
        "sources": dict(sorted(Counter(dataset.articles[i].source for i in ids).items())),
        "events_with_empty_participants": sum(1 for r in refs for e in r.events if not e.participants),
    }


def build(dataset: Dataset, seed: int = SEED, val_fraction: float = VAL_FRACTION) -> dict[str, Any]:
    train = dataset.ids("train")
    articles = {i: dataset.articles[i] for i in train}
    groups: dict[str, list[str]] = {}
    for i in train:
        groups.setdefault(dataset.groups[i], []).append(i)
    group_ids = sorted(groups)
    cuts = length_cuts(articles)
    per_article = {i: article_features(articles[i], dataset.references[i], cuts) for i in train}
    blocks = feature_blocks(articles)
    features = group_feature_matrix(groups, group_ids, per_article, blocks)
    weights = np.concatenate([np.full(len(b.columns), b.weight) for b in blocks])
    coverage = np.concatenate([np.full(len(b.columns), b.coverage) for b in blocks])
    n_val = round(len(train) * val_fraction)
    assignment, cost = assign_two(
        group_ids,
        {g: len(m) for g, m in groups.items()},
        features,
        weights,
        coverage,
        (len(train) - n_val, n_val),
        seed,
        ITERATIONS,
    )
    inner_train = [i for i in train if assignment[dataset.groups[i]] == "inner_train"]
    inner_val = [i for i in train if assignment[dataset.groups[i]] == "inner_val"]
    return {
        "kind": "se363-experiment-b-inner-split",
        "version": "v1",
        "source_split": "v1 Train only (no Dev or Test article read)",
        "method": "grouped hill climb on the Phase 3.17 split objective, two parts",
        "seed": seed,
        "iterations": ITERATIONS,
        "targets": {"inner_train": len(train) - n_val, "inner_val": n_val},
        "cost": cost,
        "train_ids_sha256": ids_sha(train),
        "groups": {"total": len(group_ids), "multi_article": sum(len(m) > 1 for m in groups.values())},
        "inner_train": inner_train,
        "inner_val": inner_val,
        "inner_train_ids_sha256": ids_sha(inner_train),
        "inner_val_ids_sha256": ids_sha(inner_val),
        "statistics": {"inner_train": _stats(dataset, inner_train), "inner_val": _stats(dataset, inner_val)},
    }
