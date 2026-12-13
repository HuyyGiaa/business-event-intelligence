"""Thời báo Ngân hàng RSS discovery and fixture extraction adapter."""

from se363_collectors.extraction import SourceAdapter

ADAPTER = SourceAdapter(
    source="thoibaonganhang",
    categories={
        "ngan-hang": "https://thoibaonganhang.vn/rss_feed/ngan-hang",
        "kinh-te": "https://thoibaonganhang.vn/rss_feed/kinh-te",
        "doanh-nghiep-doanh-nhan": (
            "https://thoibaonganhang.vn/rss_feed/doanh-nghiep-doanh-nhan"
        ),
    },
    title_selectors=("h1.article-detail-title", "h1.article-title", "h1.title"),
    content_selectors=(
        ".article-detail-content",
        ".article-content",
        ".detail-content",
    ),
    author_selectors=(".article-detail-author", ".article-author", ".author"),
)
