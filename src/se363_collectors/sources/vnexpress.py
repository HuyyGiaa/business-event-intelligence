"""VnExpress RSS metadata adapter and verified full-text extraction profile."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

ADAPTER = SourceAdapter(
    source="vnexpress",
    categories={"kinh-doanh": "https://vnexpress.net/rss/kinh-doanh.rss"},
    title_selectors=("h1.title-detail",),
    content_selectors=("article.fck_detail", ".fck_detail"),
    author_selectors=(".author_mail", ".author"),
)

_FOLDERS = ("kinh-doanh", "kinh-doanh/vi-mo", "kinh-doanh/doanh-nghiep",
            "kinh-doanh/ngan-hang", "kinh-doanh/chung-khoan")

FULLTEXT = FullTextProfile(
    source="vnexpress",
    allowed_hosts=("vnexpress.net",),
    listing_templates=tuple(f"https://vnexpress.net/{folder}-p{{page}}" for folder in _FOLDERS),
    first_page_overrides=tuple(
        (f"https://vnexpress.net/{folder}-p{{page}}", f"https://vnexpress.net/{folder}")
        for folder in _FOLDERS
    ),
    listing_link_selector="article.item-news .title-news a[href]",
    article_url_pattern=r"^https://vnexpress\.net/[a-z0-9-]+-\d{7}\.html$",
    title_selectors=("h1.title-detail",),
    body_selector="article.fck_detail",
    block_selector="p, h2",
    excluded_ancestor_classes=("Image", "box-tinlienquanv2", "item-news", "tplCaption"),
    published_meta_selectors=("meta[name='pubdate']", "meta[itemprop='datePublished']"),
)
