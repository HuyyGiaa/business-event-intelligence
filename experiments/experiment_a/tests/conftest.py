"""Synthetic fixtures (no real articles): a tiny Dataset built from hand-written Vietnamese sentences."""

from __future__ import annotations

import pytest
from se363_nlp_core.contracts import Article, ArticleAnnotation, EntityMention

from se363_experiment_a.data import Dataset


def mention(article: Article, field: str, text: str, label: str, nth: int = 0) -> EntityMention:
    source = article.text(field)
    start = -1
    for _ in range(nth + 1):
        start = source.index(text, start + 1)
    return EntityMention(field, start, start + len(text), label, text)


def make_dataset(n_train: int = 4, n_dev: int = 2) -> Dataset:
    articles, refs = {}, {}
    ids = []
    for i in range(n_train + n_dev):
        aid = f"{i:064x}"
        title = f"FPT lãi {i + 1}.000 tỷ đồng tại Hà Nội"
        content = (
            f"Ông Nguyễn Văn An, Chủ tịch Công ty CP FPT (FPT), cho biết doanh thu đạt {i + 2}.345,5 tỷ đồng. "
            "Tại TP.HCM, Vietcombank tăng lãi suất. FPT mở văn phòng ở Đà Nẵng.\n"
            "Bà Trần Thị Bình nói Ngân hàng Nhà nước bơm ròng 8.269,23 tỷ đồng."
        )
        art = Article(aid, "synthetic", title, content, "2026-01-01")
        ents = [
            mention(art, "title", "FPT", "COMPANY"),
            mention(art, "title", f"{i + 1}.000 tỷ đồng", "MONEY"),
            mention(art, "title", "Hà Nội", "LOCATION"),
            mention(art, "clean_content", "Nguyễn Văn An", "PERSON"),
            mention(art, "clean_content", "Công ty CP FPT", "COMPANY"),
            mention(art, "clean_content", "FPT", "COMPANY", 1),
            mention(art, "clean_content", f"{i + 2}.345,5 tỷ đồng", "MONEY"),
            mention(art, "clean_content", "TP.HCM", "LOCATION"),
            mention(art, "clean_content", "Vietcombank", "COMPANY"),
            mention(art, "clean_content", "FPT", "COMPANY", 2),
            mention(art, "clean_content", "Đà Nẵng", "LOCATION"),
            mention(art, "clean_content", "Trần Thị Bình", "PERSON"),
            mention(art, "clean_content", "8.269,23 tỷ đồng", "MONEY"),
        ]
        articles[aid] = art
        refs[aid] = ArticleAnnotation(aid, tuple(ents))
        ids.append(aid)
    return Dataset(
        source="synthetic",
        train_ids=ids[:n_train],
        dev_ids=ids[n_train:],
        articles=articles,
        references=refs,
        groups={a: f"g{k}" for k, a in enumerate(ids)},
        hashes={},
        location="memory",
    )


@pytest.fixture
def dataset() -> Dataset:
    return make_dataset()
