"""Deterministic alignment of model-returned entity texts to exact Unicode offsets.

Models return entity *texts* (plus label and field), not offsets. Alignment converts them to
spans without consulting any reference annotation:

1. Every exact, case-sensitive occurrence of the text in the named field is a candidate.
   (Reference annotations label every mention of an entity, so each returned text is expanded
   to all of its occurrences.)
2. Occurrences glued to a letter or digit on either side are rejected (``"Nam"`` inside
   ``"Namibia"``), using Unicode ``str.isalnum``.
3. If the text is not found in the named field, the other field is tried; the prediction is
   counted as *field-corrected* in the alignment report.
4. Overlaps are resolved longest-span-first; among equal lengths the earlier start and then
   the first-returned prediction win. Dropped spans are reported, not silently lost.
5. The same text returned with several labels in one field is a *label conflict*: the first
   returned label is kept and the conflict is reported.

Texts that cannot be found are reported as ``unaligned``. No fuzzy matching is attempted, so a
paraphrased or re-cased entity is an unaligned prediction, not a repaired one.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from se363_nlp_core.contracts import ENTITY_LABELS, FIELDS, Article, EntityMention


@dataclass(frozen=True)
class EntityCandidate:
    """An entity as returned by a model: verbatim text, label and (claimed) source field."""

    text: str
    label: str
    field: str = "clean_content"


@dataclass
class AlignmentReport:
    """Counts and details of one alignment call; serialisable for error analysis."""

    returned: int = 0
    invalid: list[dict[str, str]] = field(default_factory=list)
    unaligned: list[dict[str, str]] = field(default_factory=list)
    field_corrected: int = 0
    label_conflicts: list[dict[str, str]] = field(default_factory=list)
    duplicates: int = 0
    overlap_dropped: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "returned": self.returned,
            "invalid": self.invalid,
            "unaligned": self.unaligned,
            "field_corrected": self.field_corrected,
            "label_conflicts": self.label_conflicts,
            "duplicates": self.duplicates,
            "overlap_dropped": self.overlap_dropped,
        }


def find_occurrences(haystack: str, needle: str) -> list[int]:
    """Start offsets of ``needle`` in ``haystack`` that are not glued to a letter or digit."""
    if not needle:
        return []
    starts: list[int] = []
    index = haystack.find(needle)
    while index != -1:
        end = index + len(needle)
        left_ok = index == 0 or not (haystack[index - 1].isalnum() and needle[0].isalnum())
        right_ok = end == len(haystack) or not (haystack[end].isalnum() and needle[-1].isalnum())
        if left_ok and right_ok:
            starts.append(index)
        index = haystack.find(needle, index + 1)
    return starts


def resolve_overlaps(mentions: Iterable[EntityMention]) -> tuple[list[EntityMention], int]:
    """Keep non-overlapping spans per field, longest first; return (kept sorted, dropped count)."""
    indexed = list(enumerate(mentions))
    order = sorted(indexed, key=lambda item: (-(item[1].end - item[1].start), item[1].start, item[0]))
    kept: list[EntityMention] = []
    occupied: dict[str, list[tuple[int, int]]] = {}
    dropped = 0
    for _, mention in order:
        spans = occupied.setdefault(mention.field, [])
        if any(mention.start < end and start < mention.end for start, end in spans):
            dropped += 1
            continue
        spans.append((mention.start, mention.end))
        kept.append(mention)
    kept.sort(key=lambda m: (FIELDS.index(m.field), m.start, m.end))
    return kept, dropped


def _window_occurrences(
    article: Article, field_name: str, text: str, window: tuple[int, int] | None
) -> list[int]:
    source = article.text(field_name)
    if window is None:
        return find_occurrences(source, text)
    start, end = window
    # Search the window only, but judge word boundaries against the full field text.
    return [s for s in find_occurrences(source, text) if start <= s and s + len(text) <= end]


def align_entities(
    article: Article,
    candidates: Sequence[EntityCandidate],
    windows: dict[str, tuple[int, int]] | None = None,
) -> tuple[list[EntityMention], AlignmentReport]:
    """Align model candidates to exact spans of ``article`` (see module docstring).

    ``windows`` optionally restricts each field to a ``[start, end)`` character range (the chunk
    the model actually saw); offsets stay relative to the full field text.
    """
    report = AlignmentReport(returned=len(candidates))
    first_label: dict[tuple[str, str], str] = {}
    spans: list[EntityMention] = []
    seen: set[tuple[str, str, str]] = set()
    for candidate in candidates:
        text = candidate.text
        if candidate.label not in ENTITY_LABELS:
            report.invalid.append({"text": text, "label": candidate.label, "reason": "unknown label"})
            continue
        if not text or text != text.strip():
            report.invalid.append({"text": text, "label": candidate.label, "reason": "empty or padded text"})
            continue
        claimed = candidate.field if candidate.field in FIELDS else "clean_content"
        fields = [claimed] + [f for f in FIELDS if f != claimed]
        located_field: str | None = None
        starts: list[int] = []
        for field_name in fields:
            starts = _window_occurrences(article, field_name, text, (windows or {}).get(field_name))
            if starts:
                located_field = field_name
                break
        if located_field is None:
            report.unaligned.append({"text": text, "label": candidate.label, "field": candidate.field})
            continue
        if located_field != claimed or candidate.field not in FIELDS:
            report.field_corrected += 1
        key = (located_field, text, candidate.label)
        if key in seen:
            report.duplicates += 1
            continue
        seen.add(key)
        previous = first_label.get((located_field, text))
        if previous is not None and previous != candidate.label:
            report.label_conflicts.append({"text": text, "kept": previous, "dropped": candidate.label})
            continue
        first_label[(located_field, text)] = candidate.label
        spans.extend(EntityMention(located_field, s, s + len(text), candidate.label, text) for s in starts)
    kept, dropped = resolve_overlaps(spans)
    report.overlap_dropped = dropped
    return kept, report


def merge_mentions(mentions: Iterable[EntityMention]) -> tuple[list[EntityMention], int]:
    """Deduplicate exact (field, start, end, label) spans and resolve overlaps (chunk merging)."""
    unique: dict[tuple[str, int, int, str], EntityMention] = {}
    for mention in mentions:
        unique.setdefault(mention.key(), mention)
    return resolve_overlaps(unique.values())
