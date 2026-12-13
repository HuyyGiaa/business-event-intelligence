"""Tuổi Trẻ RSS metadata adapter and verified full-text extraction profile."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

ADAPTER = SourceAdapter(
    source="tuoitre",
    categories={"kinh-doanh": "https://tuoitre.vn/rss/kinh-doanh.rss"},
    title_selectors=("h1.detail-title", "h1.article-title"),
    content_selectors=(".detail-content", ".article-content"),
    author_selectors=(".author-info", ".author"),
)

FULLTEXT = FullTextProfile(
    source="tuoitre",
    allowed_hosts=("tuoitre.vn",),
    # Zone 11 is the Kinh doanh timeline (20 articles per server-rendered page).
    listing_templates=("https://tuoitre.vn/timeline/11/trang-{page}.htm",),
    listing_link_selector="a[href]",
    article_url_pattern=r"^https://tuoitre\.vn/[a-z0-9-]+-\d{14,20}\.htm$",
    title_selectors=("h1.detail-title", "h1.article-title"),
    body_selector="div.detail-content",
    block_selector="p, h2, h3",
    excluded_ancestor_classes=("VCSortableInPreviewMode", "relate-container", "kbwscwl-relatedbox"),
    published_meta_selectors=("meta[property='article:published_time']",),
)
