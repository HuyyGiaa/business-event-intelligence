"""Train-only calibration of the B0 matching policy and of the slicing bins (no Dev, no Test).

Usage:
  uv run --locked python scripts/calibrate_matching.py --config configs/baseline_v1_vllm.toml \
      --out ../../data/phase3/initial_baseline/evaluation_calibration_train.json

What it measures on the Train reference annotations:
1. Slicing bins: tertiles of article length and of reference entity density.
2. Evidence ambiguity: evidence_score between *different* reference events of the same article.
3. Repeated excerpts: reference excerpts that occur more than once in their article.
4. Perturbation recovery: each reference event is turned into a pseudo-prediction whose evidence is a
   verbatim sub-span ("trim") or a verbatim extension ("extend") of its first excerpt, with participant
   noise; negatives use a sentence of the article that overlaps none of the event's evidence. For each
   (threshold, participant weight) the matcher must pair every positive with its own source event and
   leave negatives unmatched. The selection rule is fixed here, before looking at any result:
   maximise (identity accuracy - false-match rate); ties -> threshold closest to 0.5, then the smaller
   participant weight.
5. Sanity check on the 5 Train smoke predictions (if present).
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import re
import statistics
import subprocess
from pathlib import Path

from se363_nlp_core.evidence import ground_excerpt, ground_excerpt_all
from se363_nlp_core.io import iter_jsonl, load_annotations, load_articles

from se363_baseline.config import load_config
from se363_baseline.evaluation import EventItem, event_item, evidence_score, match_events
from se363_baseline.guard import load_split_ids

THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
PARTICIPANT_WEIGHTS = (0.0, 0.1, 0.2, 0.3, 0.5)
SEED = 318
SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def tertiles(values: list[float]) -> list[float]:
    ordered = sorted(values)
    return [ordered[len(ordered) // 3], ordered[2 * len(ordered) // 3]]


def quantiles(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"n": 0}
    q = statistics.quantiles(values, n=20, method="inclusive") if len(values) > 1 else [values[0]] * 19
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 4),
        "p50": round(q[9], 4),
        "p90": round(q[17], 4),
        "p95": round(q[18], 4),
        "max": round(max(values), 4),
    }


def perturb(article, event, rng: random.Random, mode: str) -> EventItem | None:  # noqa: ANN001
    span = ground_excerpt(article, event.evidence[0]) if event.evidence else None
    if span is None:
        return None
    text = article.text(span.field)
    if mode == "trim":
        tokens = [m for m in re.finditer(r"\S+", text[span.start : span.end])]
        if len(tokens) < 4:
            return None
        k = max(2, int(len(tokens) * 0.6))
        first = rng.randint(0, len(tokens) - k)
        start = span.start + tokens[first].start()
        end = span.start + tokens[first + k - 1].end()
    else:  # extend with the following text up to the end of the next sentence
        tail = SENTENCE.search(text, span.end)
        if tail is None:
            return None
        start, end = span.start, tail.end()
    participants = list(event.participants)
    if participants and rng.random() < 0.3:
        participants = participants[:-1]
    if rng.random() < 0.3:
        participants.append("Công ty Không Liên Quan")
    return event_item(article, event.event_type, participants, [text[start:end]])


def negative(article, event, rng: random.Random) -> EventItem | None:  # noqa: ANN001
    spans = [s for e in event.evidence for s in ground_excerpt_all(article, e)]
    options = []
    for m in SENTENCE.finditer(article.clean_content):
        if len(m.group().split()) < 6:
            continue
        if any(s.field == "clean_content" and m.start() < s.end and m.end() > s.start for s in spans):
            continue
        options.append(m.group().strip())
    if not options:
        return None
    return event_item(article, event.event_type, list(event.participants), [rng.choice(options)])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke-dir", type=Path, default=None)
    args = parser.parse_args()
    root = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    config = load_config(args.config.resolve(), root)
    source = config.source_articles or config.articles
    articles = load_articles(source)
    references = load_annotations(config.annotations)
    train = load_split_ids(config.splits_dir, "train")  # Train only
    rng = random.Random(SEED)

    lengths = [len(articles[i].clean_content) for i in train]
    density = [1000 * len(references[i].entities) / max(1, len(articles[i].clean_content)) for i in train]
    events_per_article = [len(references[i].events) for i in train]

    ambiguity, same_type_ambiguity = [], []
    repeated = excerpts = 0
    cases = []
    for article_id in train:
        article, events = articles[article_id], references[article_id].events
        items = [event_item(article, e.event_type, e.participants, e.evidence) for e in events]
        for e in events:
            for x in e.evidence:
                excerpts += 1
                repeated += int(len(ground_excerpt_all(article, x)) > 1)
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                score = evidence_score(items[i].spans, items[j].spans)
                ambiguity.append(score)
                if items[i].event_type == items[j].event_type:
                    same_type_ambiguity.append(score)
        if not events:
            continue
        mode = "trim" if rng.random() < 0.5 else "extend"
        positives = [perturb(article, e, rng, mode) for e in events]
        negatives = [negative(article, e, rng) for e in events[:1]]
        cases.append((items, positives, [n for n in negatives if n is not None]))

    grid = []
    for thr in THRESHOLDS:
        for w in PARTICIPANT_WEIGHTS:
            correct = total_pos = false_match = total_neg = 0
            for gold, positives, negatives in cases:
                pred = [p for p in positives if p is not None] + negatives
                source_index = [i for i, p in enumerate(positives) if p is not None]
                n_pos = len(source_index)
                matches = dict((pi, gi) for gi, pi in match_events(gold, pred, thr, w, typed=False))
                total_pos += n_pos
                correct += sum(1 for k, gi in enumerate(source_index) if matches.get(k) == gi)
                total_neg += len(negatives)
                false_match += sum(1 for k in range(n_pos, len(pred)) if k in matches)
            accuracy = correct / total_pos if total_pos else 0.0
            fmr = false_match / total_neg if total_neg else 0.0
            grid.append(
                {
                    "threshold": thr,
                    "participant_weight": w,
                    "identity_accuracy": round(accuracy, 4),
                    "false_match_rate": round(fmr, 4),
                    "objective": round(accuracy - fmr, 4),
                    "positives": total_pos,
                    "negatives": total_neg,
                }
            )
    best = max(grid, key=lambda g: (g["objective"], -abs(g["threshold"] - 0.5), -g["participant_weight"]))

    smoke = None
    smoke_dir = args.smoke_dir or config.smoke_output_dir
    pred_path = smoke_dir / "b0_predictions.jsonl"
    if pred_path.exists():
        smoke = {
            "source": str(pred_path.relative_to(root)) if pred_path.is_relative_to(root) else str(pred_path)
        }
        rows = list(iter_jsonl(pred_path))
        for g in (best,):
            matched = typed = n_pred = n_gold = 0
            for row in rows:
                article = articles[row["article_id"]]
                gold = [
                    event_item(article, e.event_type, e.participants, e.evidence)
                    for e in references[row["article_id"]].events
                ]
                pred = [
                    event_item(article, e["event_type"], e["participants"], e["evidence"])
                    for e in row["events"]
                ]
                n_pred += len(pred)
                n_gold += len(gold)
                matched += len(match_events(gold, pred, g["threshold"], g["participant_weight"], typed=False))
                typed += len(match_events(gold, pred, g["threshold"], g["participant_weight"], typed=True))
            smoke.update(
                reference_events=n_gold,
                predicted_events=n_pred,
                detection_matches=matched,
                typed_matches=typed,
            )

    report = {
        "split": "train",
        "articles": len(train),
        "seed": SEED,
        "bins": {
            "length_chars_tertile_edges": tertiles([float(x) for x in lengths]),
            "entity_density_per_1k_chars_tertile_edges": [round(x, 3) for x in tertiles(density)],
            "event_count_edges": [1, 2, 3],
            "event_count_distribution": {
                str(k): events_per_article.count(k) for k in sorted(set(events_per_article))
            },
        },
        "evidence_ambiguity_between_distinct_reference_events": quantiles(ambiguity),
        "evidence_ambiguity_same_type": quantiles(same_type_ambiguity),
        "share_distinct_event_pairs_at_or_above": {
            str(t): round(sum(s >= t for s in ambiguity) / len(ambiguity), 4) for t in THRESHOLDS
        }
        if ambiguity
        else {},
        "reference_excerpts": excerpts,
        "reference_excerpts_with_multiple_occurrences": repeated,
        "perturbation_grid": grid,
        "selection_rule": "max(identity_accuracy - false_match_rate); ties: threshold closest to 0.5, "
        "then smaller participant weight",
        "selected": best,
        "smoke_sanity_check": smoke,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("calibrate").info(
        json.dumps(
            {k: report[k] for k in ("bins", "selected", "share_distinct_event_pairs_at_or_above")},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
