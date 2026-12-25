"""Character spans <-> GLiNER span annotations (word-index spans over GLiNER's own word splitter).

Training example (one window of one field)::

    {"tokenized_text": [w0, w1, ...], "ner": [[first_word, last_word_inclusive, "<prompt label>"], ...],
     "ner_labels": ["company", "person", "location", "money"]}

``ner_labels`` fixes the four entity types of every example (no sampled negative types, no shuffling).
A gold span is representable iff it falls on word boundaries and spans at most ``max_width`` words; every
other span is reported with its cause."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from se363_experiment_a.adapters.word_tagging import FieldDoc
from se363_experiment_a.data import Dataset, gold_mentions
from se363_experiment_a.windows import Window


def word_index(doc: FieldDoc) -> tuple[dict[int, int], dict[int, int]]:
    return {w.start: i for i, w in enumerate(doc.words)}, {w.end: i for i, w in enumerate(doc.words)}


def window_examples(
    dataset: Dataset,
    docs: Sequence[FieldDoc],
    windows: Mapping[int, Sequence[Window]],
    prompt_labels: Mapping[str, str],
    max_width: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """GLiNER training examples for every window, and the representability report (each gold span is
    counted once per document: represented in at least one window, or lost with a cause)."""
    examples: list[dict[str, Any]] = []
    causes: Counter = Counter()
    lost: list[dict[str, Any]] = []
    total = represented = 0
    labels = list(prompt_labels.values())
    for d, doc in enumerate(docs):
        starts, ends = word_index(doc)
        gold = gold_mentions(dataset, doc.article_id, doc.field)
        placed: set[tuple[int, int, str]] = set()
        reasons: dict[tuple[int, int, str], str] = {}
        for span in gold:
            s, e, _ = span
            if s not in starts or e not in ends:
                reasons[span] = "not_on_word_boundaries"
            elif ends[e] - starts[s] + 1 > max_width:
                reasons[span] = f"longer_than_max_width_{max_width}"
        for w in windows[d]:
            ner = []
            for span in gold:
                if span in reasons:
                    continue
                s, e, lab = span
                i, j = starts[s], ends[e]
                if w.start <= i and j < w.end:
                    ner.append([i - w.start, j - w.start, prompt_labels[lab]])
                    placed.add(span)
            examples.append(
                {
                    "tokenized_text": [x.form for x in doc.words[w.start : w.end]],
                    "ner": ner,
                    "ner_labels": labels,
                    "_doc": d,
                    "_window": [w.start, w.end],
                }
            )
        for span in gold:
            total += 1
            if span in placed:
                represented += 1
                continue
            cause = reasons.get(span, "crosses_every_window_boundary")
            causes[cause] += 1
            lost.append(
                {
                    "article_id": doc.article_id,
                    "field": doc.field,
                    "start": span[0],
                    "end": span[1],
                    "label": span[2],
                    "text": doc.text[span[0] : span[1]],
                    "cause": cause,
                }
            )
    report = {
        "gold_spans": total,
        "representable": represented,
        "representable_rate": round(represented / total, 6) if total else None,
        "lost_by_cause": dict(sorted(causes.items())),
        "lost_by_label": dict(sorted(Counter(x["label"] for x in lost).items())),
        "windows": len(examples),
        "max_width": max_width,
    }
    return examples, {**report, "lost_spans": lost}
