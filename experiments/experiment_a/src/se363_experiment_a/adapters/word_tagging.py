"""Fields as word sequences with BIO tags (BiLSTM-CRF, PhoBERT, XLM-R), and the alignment report.

A *document* here is one field (title or clean_content) of one article: the whole field, never a prefix.
Encoders with a length limit see it through sliding windows (:mod:`se363_experiment_a.windows`)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import FIELDS

from se363_experiment_a.bio import BioReport, bio_to_spans, spans_to_bio
from se363_experiment_a.data import Dataset, gold_mentions
from se363_experiment_a.segmentation import (
    SegmentationCache,
    SegmentationError,
    VnCoreNLP,
    Word,
    check_words,
    regex_words,
    split_edge_punctuation,
)


@dataclass
class FieldDoc:
    article_id: str
    field: str
    text: str
    words: list[Word]
    tags: list[str] | None = None  # None at inference


class RegexSegmenter:
    name = "regex-gliner-v1"

    def segment(self, items: Sequence[tuple[str, str, str]]) -> list[list[Word]]:
        return [regex_words(text) for _, _, text in items]

    def report(self) -> dict[str, Any]:
        return {"segmenter": self.name, "pattern": r"\w+(?:[-_]\w+)*|\S"}


class VnCoreNLPSegmenter:
    """RDRSegmenter output + :func:`split_edge_punctuation`, cached by text hash. On a machine without Java
    every document must already be in the cache (shipped in the data bundle); otherwise this fails fast."""

    name = "vncorenlp-1.2-wseg+edge-punct-v1"

    def __init__(self, jar: Path | None, cache_path: Path) -> None:
        self.tool = VnCoreNLP(jar) if jar is not None else None
        self.cache = SegmentationCache(cache_path, self.name)
        self.fallbacks: list[dict[str, str]] = []
        self.cache_hits = 0
        self.segmented = 0

    def cache_digest(self) -> str | None:
        from se363_nlp_core.io import sha256_file

        return sha256_file(self.cache.path) if self.cache.path.exists() else None

    def segment(self, items: Sequence[tuple[str, str, str]]) -> list[list[Word]]:
        out: list[list[Word] | None] = []
        missing: list[int] = []
        for k, (aid, fld, text) in enumerate(items):
            hit = self.cache.get(aid, fld, text)
            if hit is None:
                out.append(None)
                missing.append(k)
            else:
                self.cache_hits += 1
                out.append(hit[0])
                if hit[1]:
                    self.fallbacks.append({"article_id": aid, "field": fld, "reason": hit[1]})
        if missing:
            if self.tool is None:
                raise SegmentationError(
                    f"{len(missing)} documents are not in the segmentation cache and no VnCoreNLP jar is configured"
                )
            results = self.tool.segment_many([items[k][2] for k in missing])
            new = []
            for k, (words, reason) in zip(missing, results, strict=True):
                aid, fld, text = items[k]
                words = split_edge_punctuation(text, words)
                out[k] = words
                new.append((aid, fld, text, words, reason))
                if reason:
                    self.fallbacks.append({"article_id": aid, "field": fld, "reason": reason})
            self.cache.put_many(new)
            self.segmented += len(missing)
        return [w for w in out if w is not None]

    def report(self) -> dict[str, Any]:
        return {
            "segmenter": self.name,
            "cache": self.cache.path.name,  # file name only: no machine-specific path in reports
            "cache_sha256": self.cache_digest(),
            "cache_hits": self.cache_hits,
            "segmented_now": self.segmented,
            "regex_fallback_documents": len(self.fallbacks),
            "fallbacks": self.fallbacks[:50],
        }


Segmenter = RegexSegmenter | VnCoreNLPSegmenter


def build_docs(
    dataset: Dataset, ids: Sequence[str], segmenter: Segmenter, with_tags: bool = True
) -> tuple[list[FieldDoc], dict[str, Any]]:
    """Both fields of every article, segmented; with gold BIO tags when ``with_tags``. The report counts
    gold spans that fall on word boundaries (exactly recoverable) and lists every conflict with its cause."""
    items = [(aid, fld, dataset.articles[aid].text(fld)) for aid in ids for fld in FIELDS]
    segmented = segmenter.segment(items)
    docs: list[FieldDoc] = []
    report = BioReport()
    recovered = 0
    lost: list[dict[str, Any]] = []
    for (aid, fld, text), words in zip(items, segmented, strict=True):
        check_words(text, words)
        doc = FieldDoc(aid, fld, text, list(words))
        if with_tags:
            gold = gold_mentions(dataset, aid, fld)
            tags, rep = spans_to_bio(text, words, gold)
            for example in rep.examples:
                example.update(article_id=aid, field=fld)
            report.add(rep)
            back = set(bio_to_spans(words, tags))
            recovered += len(set(gold) & back)
            lost.extend(
                {"article_id": aid, "field": fld, "start": s, "end": e, "label": lab, "text": text[s:e]}
                for s, e, lab in sorted(set(gold) - back)
            )
            doc.tags = tags
        docs.append(doc)
    summary: dict[str, Any] = {
        "articles": len(ids),
        "documents": len(docs),
        "words": sum(len(d.words) for d in docs),
        "segmentation": segmenter.report(),
    }
    if with_tags:
        summary.update(
            bio=report.to_dict(max_examples=100),
            round_trip={
                "gold_spans": report.spans,
                "recovered_exactly": recovered,
                "recovered_rate": round(recovered / report.spans, 6) if report.spans else None,
                "lost": len(lost),
                "lost_by_label": dict(sorted(Counter(x["label"] for x in lost).items())),
            },
        )
        summary["lost_spans"] = lost
    return docs, summary


def tags_to_entities(doc: FieldDoc, tags: Sequence[str]) -> list[dict[str, Any]]:
    """Canonical entity dicts of one field from predicted word tags."""
    return [
        {"field": doc.field, "start": s, "end": e, "label": lab, "text": doc.text[s:e]}
        for s, e, lab in bio_to_spans(doc.words, tags)
    ]


def assemble_predictions(
    ids: Sequence[str], docs: Sequence[FieldDoc], tags_of: Callable[[FieldDoc], Sequence[str]]
) -> dict[str, dict[str, Any]]:
    """Prediction rows in the evaluator's format (``status``/``entities``/``alignment``), one per article."""
    by_article: dict[str, list[dict[str, Any]]] = {aid: [] for aid in ids}
    for doc in docs:
        by_article[doc.article_id].extend(tags_to_entities(doc, tags_of(doc)))
    return {
        aid: {
            "article_id": aid,
            "status": "ok",
            "entities": sorted(ents, key=lambda m: (FIELDS.index(m["field"]), m["start"], m["end"])),
            "alignment": {"returned": len(ents)},
        }
        for aid, ents in by_article.items()
    }
