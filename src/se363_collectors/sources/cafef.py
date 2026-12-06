"""CafeF category and fixture extraction adapter."""

from se363_collectors.extraction import SourceAdapter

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
