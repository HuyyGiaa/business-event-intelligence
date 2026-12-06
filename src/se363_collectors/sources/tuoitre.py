"""Tuổi Trẻ category and fixture extraction adapter."""

from se363_collectors.extraction import SourceAdapter

ADAPTER = SourceAdapter(
    source="tuoitre",
    categories={"kinh-doanh": "https://tuoitre.vn/rss/kinh-doanh.rss"},
    title_selectors=("h1.detail-title", "h1.article-title"),
    content_selectors=(".detail-content", ".article-content"),
    author_selectors=(".author-info", ".author"),
)
