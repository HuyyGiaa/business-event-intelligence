"""VnExpress category and fixture extraction adapter."""

from se363_collectors.extraction import SourceAdapter

ADAPTER = SourceAdapter(
    source="vnexpress",
    categories={"kinh-doanh": "https://vnexpress.net/rss/kinh-doanh.rss"},
    title_selectors=("h1.title-detail",),
    content_selectors=("article.fck_detail", ".fck_detail"),
    author_selectors=(".author_mail", ".author"),
)
