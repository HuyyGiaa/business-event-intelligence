"""CafeF RSS metadata adapter and verified full-text extraction profile."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

ADAPTER = SourceAdapter(
    source="cafef",
    categories={
        "doanh-nghiep": "https://cafef.vn/doanh-nghiep.rss",
        "tai-chinh-ngan-hang": "https://cafef.vn/tai-chinh-ngan-hang.rss",
    },
    title_selectors=("h1.title", "h1.detail-title"),
    content_selectors=(".contentdetail", ".detail-content"),
    author_selectors=(".author", ".author-info"),
)

FULLTEXT = FullTextProfile(
    source="cafef",
    allowed_hosts=("cafef.vn",),
    # Server-rendered category timelines: doanh-nghiep, tai-chinh-ngan-hang,
    # vi-mo-dau-tu and thi-truong-chung-khoan zones (15 articles per page).
    listing_templates=(
        "https://cafef.vn/timelinelist/18836/{page}.chn",
        "https://cafef.vn/timelinelist/18834/{page}.chn",
        "https://cafef.vn/timelinelist/18833/{page}.chn",
        "https://cafef.vn/timelinelist/18831/{page}.chn",
    ),
    listing_link_selector="a[href]",
    article_url_pattern=r"^https://cafef\.vn/[a-z0-9-]+-188\d{11,}\.chn$",
    title_selectors=("h1.title", "h1.detail-title"),
    body_selector="div.detail-content",
    block_selector="p, h2, h3",
    excluded_ancestor_classes=(
        "VCSortableInPreviewMode",
        "relate-container",
        "link-source-wrapper",
    ),
    published_meta_selectors=("meta[property='article:published_time']",),
)
