"""Thời báo Ngân hàng RSS metadata adapter and verified full-text profile."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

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

_SUBCATEGORIES = (
    "ngan-hang", "ngan-hang/thi-truong-tien-te", "ngan-hang/ngan-hang-xanh-ngan-hang-so",
    "ngan-hang/hoat-dong-cua-cac-tctd", "ngan-hang/phong-chong-rua-tien",
    "kinh-te", "kinh-te/kinh-te-xanh-kinh-te-so", "kinh-te/tai-chinh", "kinh-te/bat-dong-san",
    "kinh-te/chung-khoan", "kinh-te/xuat-nhap-khau", "kinh-te/nong-nghiep-nong-thon",
    "doanh-nghiep-doanh-nhan", "doanh-nghiep-doanh-nhan/doanh-nghiep-hoi-nhap",
    "doanh-nghiep-doanh-nhan/quan-tri-doanh-nghiep", "doanh-nghiep-doanh-nhan/ca-phe-voi-ceo",
    "tai-chinh-quoc-te", "thi-truong", "thi-truong/gia-ca-tieu-dung",
    "tai-chinh-toan-dien", "tai-chinh-toan-dien/tu-van-tai-chinh-ca-nhan",
)

FULLTEXT = FullTextProfile(
    source="thoibaonganhang",
    allowed_hosts=("thoibaonganhang.vn",),
    # Category pages load further items only through a POST widget endpoint, and
    # subcategory RSS feeds all return the same 25 items, so discovery is limited
    # to the server-rendered first page of each economic subcategory.
    listing_templates=tuple(f"https://thoibaonganhang.vn/{path}" for path in _SUBCATEGORIES),
    listing_link_selector=(
        "div.bx-cat-listing h3.article-title a[href], div.bx-cat-hna h3.article-title a[href]"
    ),
    article_url_pattern=r"^https://thoibaonganhang\.vn/[a-z0-9-]+-\d{6}\.html$",
    title_selectors=("h1.article-detail-title",),
    body_selector="div.__MASTERCMS_CONTENT",
    block_selector="p, h2, h3",
    published_meta_selectors=("meta[property='article:published_time']",),
)
