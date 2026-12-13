"""Báo Đầu tư RSS metadata adapter and verified full-text extraction profile."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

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

FULLTEXT = FullTextProfile(
    source="baodautu",
    allowed_hosts=("baodautu.vn",),
    # Category pagination replaces the broken monthly sitemaps
    # ("Not found act function sitemap_month"). Sponsored categories are excluded.
    listing_templates=(
        "https://baodautu.vn/kinh-doanh-d3/p{page}",
        "https://baodautu.vn/ngan-hang--bao-hiem-d5/p{page}",
        "https://baodautu.vn/dau-tu-tai-chinh-d6/p{page}",
        "https://baodautu.vn/toan-canh-dau-tu-d2/p{page}",
    ),
    listing_link_selector="ul.list_news_home a[href], div.news_focus a[href]",
    article_url_pattern=r"^https://baodautu\.vn/[a-z0-9-]+-d\d{5,7}\.html$",
    title_selectors=("div.title-detail", "h1"),
    body_selector="#content_detail_news",
    block_selector="p, h2, h3",
    published_text_selector="span.post-time",
    published_text_pattern=r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}",
    published_text_format="%d/%m/%Y %H:%M",
)
