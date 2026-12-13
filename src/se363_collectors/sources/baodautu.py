"""Báo Đầu tư RSS discovery and fixture extraction adapter."""

from se363_collectors.extraction import SourceAdapter

ADAPTER = SourceAdapter(
    source="baodautu",
    categories={
        "kinh-doanh": "https://baodautu.vn/kinh-doanh.rss",
        "ngan-hang-bao-hiem": "https://baodautu.vn/ngan-hang--bao-hiem.rss",
        "dau-tu-tai-chinh": "https://baodautu.vn/dau-tu-tai-chinh.rss",
    },
    title_selectors=("h1.detail__title", "h1.detail-title", "h1.title"),
    content_selectors=(".detail__content", ".detail-content", ".article-content"),
    author_selectors=(".detail__author", ".detail-author", ".author"),
)
