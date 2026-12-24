"""Character spans <-> word-level BIO tags, with an explicit report of every span that does not fall on word
boundaries. Nothing is dropped silently: a conflicting span is still tagged on the words it overlaps (so the
model sees it in training) and is listed in the report with its cause."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from se363_nlp_core.contracts import ENTITY_LABELS

from se363_experiment_a.segmentation import Word

OUTSIDE = "O"
TAGS: tuple[str, ...] = (OUTSIDE,) + tuple(f"{p}-{label}" for label in ENTITY_LABELS for p in ("B", "I"))
TAG2ID = {t: i for i, t in enumerate(TAGS)}

Span = tuple[int, int, str]  # (start, end, label), half-open character offsets


@dataclass
class BioReport:
    spans: int = 0
    exact: int = 0
    conflicts: Counter = field(default_factory=Counter)
    examples: list[dict] = field(default_factory=list)

    def add(self, other: BioReport) -> None:
        self.spans += other.spans
        self.exact += other.exact
        self.conflicts.update(other.conflicts)
        self.examples.extend(other.examples)

    def to_dict(self, max_examples: int = 50) -> dict:
        return {
            "spans": self.spans,
            "word_aligned": self.exact,
            "word_aligned_rate": round(self.exact / self.spans, 6) if self.spans else None,
            "conflicts": dict(sorted(self.conflicts.items())),
            "examples": self.examples[:max_examples],
        }


def spans_to_bio(text: str, words: Sequence[Word], spans: Sequence[Span]) -> tuple[list[str], BioReport]:
    """Tag ``words`` from gold ``spans``. Conflict causes: ``start_inside_word``, ``end_inside_word``,
    ``no_word`` (span covers no word), ``overlaps_other_span`` (word already tagged by an earlier span)."""
    tags = [OUTSIDE] * len(words)
    report = BioReport()
    for start, end, label in sorted(spans):
        report.spans += 1
        idx = [i for i, w in enumerate(words) if w.start < end and start < w.end]
        if not idx:
            report.conflicts["no_word"] += 1
            report.examples.append({"cause": "no_word", "span": text[start:end], "label": label})
            continue
        causes = []
        if words[idx[0]].start != start:
            causes.append("start_inside_word")
        if words[idx[-1]].end != end:
            causes.append("end_inside_word")
        if any(tags[i] != OUTSIDE for i in idx):
            causes.append("overlaps_other_span")
            idx = [i for i in idx if tags[i] == OUTSIDE]
        if not causes:
            report.exact += 1
        for cause in causes:
            report.conflicts[cause] += 1
        if causes:
            w0, w1 = words[idx[0]] if idx else None, words[idx[-1]] if idx else None
            report.examples.append(
                {
                    "cause": "+".join(causes),
                    "span": text[start:end],
                    "label": label,
                    "words": text[w0.start : w1.end] if w0 and w1 else "",
                }
            )
        for k, i in enumerate(idx):
            tags[i] = f"{'B' if k == 0 else 'I'}-{label}"
    return tags, report


def bio_to_spans(words: Sequence[Word], tags: Sequence[str]) -> list[Span]:
    """Decode BIO leniently: ``I-X`` that does not continue an ``X`` entity starts a new one (this occurs
    with softmax heads and at window seams). Offsets run from the first word's start to the last word's end."""
    if len(words) != len(tags):
        raise ValueError("words and tags differ in length")
    spans: list[Span] = []
    current: list[int] | None = None  # [start, end] of the open entity
    label: str | None = None
    for w, tag in zip(words, tags, strict=True):
        if tag == OUTSIDE:
            if current is not None:
                spans.append((current[0], current[1], label))  # type: ignore[arg-type]
            current, label = None, None
            continue
        prefix, _, tag_label = tag.partition("-")
        if prefix not in {"B", "I"} or tag_label not in ENTITY_LABELS:
            raise ValueError(f"invalid tag {tag!r}")
        if prefix == "I" and current is not None and tag_label == label:
            current[1] = w.end
            continue
        if current is not None:
            spans.append((current[0], current[1], label))  # type: ignore[arg-type]
        current, label = [w.start, w.end], tag_label
    if current is not None:
        spans.append((current[0], current[1], label))  # type: ignore[arg-type]
    return spans


def round_trip(text: str, words: Sequence[Word], spans: Sequence[Span]) -> dict:
    """Spans -> BIO -> spans: how many gold spans come back exactly (the ceiling for a word-level tagger)."""
    tags, report = spans_to_bio(text, words, spans)
    back = set(bio_to_spans(words, tags))
    gold = set(spans)
    return {
        "gold": len(gold),
        "recovered": len(gold & back),
        "lost": sorted(gold - back),
        "extra": sorted(back - gold),
        "report": report,
    }
