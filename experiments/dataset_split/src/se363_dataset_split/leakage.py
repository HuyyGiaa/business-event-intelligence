"""Leakage candidate retrieval: cheap signals that propose article pairs for manual review.

Candidates are *not* decisions. A pair is proposed when any of these signals fires:

- ``content_hash``: identical Silver ``content_hash``;
- ``normalized_title``: identical title after NFC, lower-casing and punctuation removal;
- ``title_char``: TF-IDF character 3–5-gram title cosine ≥ ``title_char_cosine``;
- ``content``: TF-IDF word 1–2-gram content cosine ≥ ``content_cosine``;
- ``content_near_date``: content cosine ≥ ``content_cosine_near_date`` and published within
  ``near_date_hours``;
- ``event_signal``: the reference annotations give both articles an event of the same type with a
  shared participant, published within ``event_signal_hours`` and with content cosine ≥
  ``event_signal_content_cosine``. Annotations are a supplementary signal only; sharing a company
  or an industry alone never proposes a pair.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from itertools import combinations

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from se363_dataset_split.config import LeakageConfig
from se363_nlp_core.contracts import Article, ArticleAnnotation


@dataclass
class CandidatePair:
    """A proposed pair (ids in sorted order) with the features used to propose it."""

    article_a: str
    article_b: str
    signals: list[str] = field(default_factory=list)
    title_char_cosine: float = 0.0
    content_cosine: float = 0.0
    hours_apart: float | None = None
    same_source: bool = False
    shared_event_keys: list[str] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str]:
        return (self.article_a, self.article_b)

    def to_dict(self) -> dict[str, object]:
        row = asdict(self)
        row["pair_id"] = f"{self.article_a[:12]}__{self.article_b[:12]}"
        return row


def normalize_title(title: str) -> str:
    """NFC, lower-case, punctuation to space, collapsed whitespace."""
    text = unicodedata.normalize("NFC", title).lower()
    text = "".join(ch if ch.isalnum() else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def _hours_apart(a: Article, b: Article) -> float | None:
    try:
        ta = datetime.fromisoformat(a.published_at)
        tb = datetime.fromisoformat(b.published_at)
    except ValueError:
        return None
    return round(abs((ta - tb).total_seconds()) / 3600, 2)


def _cosine_matrix(texts: list[str], **kwargs: object) -> np.ndarray:
    matrix = TfidfVectorizer(sublinear_tf=True, **kwargs).fit_transform(texts)
    return (matrix @ matrix.T).toarray()


def event_keys(record: ArticleAnnotation | None) -> set[str]:
    """``event_type|participant`` keys (participant lower-cased) of a reference annotation."""
    if record is None:
        return set()
    return {f"{e.event_type}|{p.lower()}" for e in record.events for p in e.participants}


def retrieve_candidates(
    articles: Mapping[str, Article],
    content_hashes: Mapping[str, str],
    annotations: Mapping[str, ArticleAnnotation],
    config: LeakageConfig,
) -> list[CandidatePair]:
    """Return proposed pairs sorted by (max cosine desc, ids). Deterministic for fixed inputs."""
    ids = sorted(articles)
    titles = [articles[i].title for i in ids]
    contents = [articles[i].clean_content for i in ids]
    title_sim = _cosine_matrix(titles, analyzer="char_wb", ngram_range=(3, 5))
    content_sim = _cosine_matrix(contents, ngram_range=(1, 2), min_df=2)
    norm_titles = [normalize_title(t) for t in titles]
    keys = [event_keys(annotations.get(i)) for i in ids]
    pairs: list[CandidatePair] = []
    for x, y in combinations(range(len(ids)), 2):
        a, b = articles[ids[x]], articles[ids[y]]
        hours = _hours_apart(a, b)
        t_cos, c_cos = float(title_sim[x, y]), float(content_sim[x, y])
        shared = sorted(keys[x] & keys[y])
        signals: list[str] = []
        if content_hashes.get(a.article_id) and content_hashes.get(a.article_id) == content_hashes.get(
            b.article_id
        ):
            signals.append("content_hash")
        if norm_titles[x] and norm_titles[x] == norm_titles[y]:
            signals.append("normalized_title")
        if t_cos >= config.title_char_cosine:
            signals.append("title_char")
        if c_cos >= config.content_cosine:
            signals.append("content")
        near = hours is not None and hours <= config.near_date_hours
        if near and c_cos >= config.content_cosine_near_date:
            signals.append("content_near_date")
        if (
            shared
            and hours is not None
            and hours <= config.event_signal_hours
            and c_cos >= config.event_signal_content_cosine
        ):
            signals.append("event_signal")
        if signals:
            pairs.append(
                CandidatePair(
                    article_a=a.article_id,
                    article_b=b.article_id,
                    signals=signals,
                    title_char_cosine=round(t_cos, 4),
                    content_cosine=round(c_cos, 4),
                    hours_apart=hours,
                    same_source=a.source == b.source,
                    shared_event_keys=shared,
                )
            )
    pairs.sort(key=lambda p: (-max(p.title_char_cosine, p.content_cosine), p.key))
    return pairs
