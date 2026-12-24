"""Reproducible group-aware Train/Dev/Test assignment.

Whole leakage groups are assigned to splits, so a confirmed group can never cross splits.
Assignment minimises a weighted cost by seeded hill climbing:

``cost = W_SIZE * Σ_s (size_s/target_s - 1)²``
``     + Σ_f W_f * Σ_s ((x_{f,s} - expected_{f,s}) / (expected_{f,s} + 1))²``
``     + W_COVERAGE * (#(split, label) pairs with zero support)``

where ``x_{f,s}`` sums feature ``f`` (source counts, entity-label mentions, event-type counts,
zero-/multi-event articles, length tertiles, publication months) over the split and
``expected_{f,s} = total_f * target_s / Σ target``. Pinned groups (the owner-reviewed pilot
articles) are fixed to Train. The result is fully determined by the inputs and the seed.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from se363_dataset_split.config import SPLITS

W_SIZE = 400.0
W_COVERAGE = 1000.0


class SplitError(ValueError):
    """The split cannot satisfy its hard constraints."""


@dataclass(frozen=True)
class FeatureBlock:
    """A named block of per-group feature columns with a cost weight; ``coverage`` marks label
    columns that must have non-zero support in every split."""

    name: str
    columns: tuple[str, ...]
    weight: float
    coverage: bool = False


@dataclass
class SplitResult:
    assignment: dict[str, str]  # group_id -> split
    cost: float
    size_by_split: dict[str, int]
    missing_coverage: list[str]


def _cost(
    totals_by_split: np.ndarray,
    sizes: np.ndarray,
    targets: np.ndarray,
    expected: np.ndarray,
    weights: np.ndarray,
    coverage_mask: np.ndarray,
) -> float:
    size_term = W_SIZE * float(np.sum((sizes / targets - 1.0) ** 2))
    rel = (totals_by_split - expected) / (expected + 1.0)
    feature_term = float(np.sum(weights[None, :] * rel**2))
    missing = int(np.sum(totals_by_split[:, coverage_mask] == 0))
    return size_term + feature_term + W_COVERAGE * missing


def assign_groups(
    group_ids: Sequence[str],
    group_sizes: Mapping[str, int],
    features: np.ndarray,
    blocks: Sequence[FeatureBlock],
    targets: Mapping[str, int],
    pinned: Mapping[str, str],
    seed: int,
    iterations: int,
) -> SplitResult:
    """Assign each group to a split (see module docstring). ``features`` rows follow ``group_ids``."""
    n_groups = len(group_ids)
    if features.shape[0] != n_groups:
        raise SplitError("feature rows do not match groups")
    split_index = {name: i for i, name in enumerate(SPLITS)}
    target_vec = np.array([targets[s] for s in SPLITS], dtype=float)
    weights = np.concatenate([np.full(len(b.columns), b.weight) for b in blocks])
    coverage_mask = np.concatenate([np.full(len(b.columns), b.coverage) for b in blocks])
    if weights.shape[0] != features.shape[1]:
        raise SplitError("feature columns do not match blocks")
    sizes_vec = np.array([group_sizes[g] for g in group_ids], dtype=float)
    expected = np.outer(target_vec / target_vec.sum(), features.sum(axis=0))
    rng = random.Random(seed)

    # Greedy start: pinned groups first, then groups by descending size (seeded tie order),
    # each to the split with the largest relative remaining capacity.
    assignment = np.full(n_groups, -1, dtype=int)
    for i, gid in enumerate(group_ids):
        if gid in pinned:
            assignment[i] = split_index[pinned[gid]]
    order = [i for i in range(n_groups) if assignment[i] == -1]
    rng.shuffle(order)
    order.sort(key=lambda i: -sizes_vec[i])
    filled = np.array([sizes_vec[assignment == k].sum() for k in range(len(SPLITS))])
    for i in order:
        k = int(np.argmax((target_vec - filled) / target_vec))
        assignment[i] = k
        filled[k] += sizes_vec[i]

    totals = np.stack([features[assignment == k].sum(axis=0) for k in range(len(SPLITS))])
    sizes = np.array([sizes_vec[assignment == k].sum() for k in range(len(SPLITS))])
    cost = _cost(totals, sizes, target_vec, expected, weights, coverage_mask)
    movable = [i for i in range(n_groups) if group_ids[i] not in pinned]
    for _ in range(iterations):
        i = rng.choice(movable)
        if rng.random() < 0.5:  # move one group
            src, dst = assignment[i], rng.randrange(len(SPLITS))
            if dst == src:
                continue
            totals[src] -= features[i]
            totals[dst] += features[i]
            sizes[src] -= sizes_vec[i]
            sizes[dst] += sizes_vec[i]
            new_cost = _cost(totals, sizes, target_vec, expected, weights, coverage_mask)
            if new_cost < cost:
                assignment[i], cost = dst, new_cost
            else:
                totals[src] += features[i]
                totals[dst] -= features[i]
                sizes[src] += sizes_vec[i]
                sizes[dst] -= sizes_vec[i]
        else:  # swap two groups in different splits
            j = rng.choice(movable)
            a, b = assignment[i], assignment[j]
            if a == b:
                continue
            delta = features[i] - features[j]
            dsize = sizes_vec[i] - sizes_vec[j]
            totals[a] -= delta
            totals[b] += delta
            sizes[a] -= dsize
            sizes[b] += dsize
            new_cost = _cost(totals, sizes, target_vec, expected, weights, coverage_mask)
            if new_cost < cost:
                assignment[i], assignment[j], cost = b, a, new_cost
            else:
                totals[a] += delta
                totals[b] -= delta
                sizes[a] += dsize
                sizes[b] -= dsize

    columns = [f"{b.name}:{c}" for b in blocks for c in b.columns]
    missing = [
        f"{SPLITS[k]}:{columns[c]}"
        for k in range(len(SPLITS))
        for c in np.flatnonzero(coverage_mask)
        if totals[k, c] == 0
    ]
    return SplitResult(
        assignment={gid: SPLITS[int(assignment[i])] for i, gid in enumerate(group_ids)},
        cost=round(float(cost), 6),
        size_by_split={SPLITS[k]: int(sizes[k]) for k in range(len(SPLITS))},
        missing_coverage=missing,
    )
