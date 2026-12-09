from pathlib import Path

import pytest

from se363_collectors.extraction import ExtractionError, FullTextPermissionError
from se363_collectors.sources import get_source_adapter

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("source", "fixture", "expected_title", "expected_content", "expected_author"),
    [
        (
            "cafef",
            "cafef_article.html",
            "CafeF: Doanh nghiệp A tăng vốn",
            "Doanh nghiệp A công bố kế hoạch tăng vốn.\nNội dung thứ hai.",
            "Tác giả CafeF",
        ),
        (
            "vnexpress",
            "vnexpress_article.html",
            "VnExpress: Công ty B mở rộng",
            "Công ty B mở rộng nhà máy.\nNội dung thứ hai.",
            "Tác giả VnExpress",
        ),
        (
            "tuoitre",
            "tuoitre_article.html",
            "Tuổi Trẻ: Ngân hàng C thay lãnh đạo",
            "Ngân hàng C công bố lãnh đạo mới.\nNội dung thứ hai.",
            "Tác giả Tuổi Trẻ",
        ),
    ],
)
def test_source_adapter_extracts_synthetic_article(
    source: str,
    fixture: str,
    expected_title: str,
    expected_content: str,
    expected_author: str,
) -> None:
    adapter = get_source_adapter(source)

    extracted = adapter.extract((FIXTURES / fixture).read_text(encoding="utf-8"))

    assert extracted.title == expected_title
    assert extracted.content == expected_content
    assert extracted.author == expected_author


def test_source_adapter_rejects_html_without_article_content() -> None:
    adapter = get_source_adapter("cafef")

    with pytest.raises(ExtractionError, match="cafef.*content"):
        adapter.extract("<html><h1 class='title'>Only title</h1></html>")


def test_source_registry_exposes_only_approved_categories() -> None:
    assert set(get_source_adapter("cafef").categories) == {
        "doanh-nghiep",
        "tai-chinh-ngan-hang",
    }
    assert set(get_source_adapter("vnexpress").categories) == {"kinh-doanh"}
    assert set(get_source_adapter("tuoitre").categories) == {"kinh-doanh"}


@pytest.mark.parametrize("source", ["cafef", "vnexpress", "tuoitre"])
def test_target_publishers_deny_network_full_text_without_permission(
    source: str,
) -> None:
    adapter = get_source_adapter(source)

    with pytest.raises(FullTextPermissionError, match="metadata-only"):
        adapter.extract_network("<html></html>")


def test_worldbank_adapter_combines_real_article_fragments() -> None:
    adapter = get_source_adapter("worldbank")
    html = """
    <html><main><div></div><div>
      <div class="news-metadata"><div><div>jcrtitle</div><div>Ngân hàng Thế giới công bố báo cáo kinh tế Việt Nam</div></div></div>
      <div class="custom-text"><div></div><div>Hà Nội — Kinh tế Việt Nam tiếp tục tăng trưởng nhờ đầu tư và xuất khẩu. Các doanh nghiệp trong nước cần nâng cao năng suất để tạo thêm việc làm bền vững.</div></div>
      <div class="expert-quotes"><div><div>true</div></div><div>
        <div>expert-quote, expert-quote-slider</div><div></div>
        <div>Chất lượng tăng trưởng là nền tảng cho một nền kinh tế có khả năng chống chịu tốt hơn trong dài hạn.</div>
        <div>Chuyên gia Ngân hàng Thế giới</div><div></div><div>Chuyên gia kinh tế trưởng</div><div>false</div>
      </div></div>
      <div class="custom-text"><div></div><div>Báo cáo khuyến nghị phát triển thị trường vốn, nâng cao hiệu quả đầu tư công và củng cố hệ thống ngân hàng.</div></div>
      <div class="custom-text"><div></div><div>Liên quan</div></div>
    </div></main></html>
    """

    extracted = adapter.extract_network(html)

    assert extracted.title == "Ngân hàng Thế giới công bố báo cáo kinh tế Việt Nam"
    assert extracted.content == (
        "Hà Nội — Kinh tế Việt Nam tiếp tục tăng trưởng nhờ đầu tư và xuất khẩu. "
        "Các doanh nghiệp trong nước cần nâng cao năng suất để tạo thêm việc làm bền vững.\n"
        "Chất lượng tăng trưởng là nền tảng cho một nền kinh tế có khả năng chống chịu "
        "tốt hơn trong dài hạn.\n"
        "Báo cáo khuyến nghị phát triển thị trường vốn, nâng cao hiệu quả đầu tư công và "
        "củng cố hệ thống ngân hàng."
    )


def test_voa_network_extraction_rejects_third_party_byline() -> None:
    adapter = get_source_adapter("voa")
    html = """
    <html><h1 class="title">Tin kinh tế Việt Nam</h1>
    <div class="byline">Associated Press</div>
    <div class="wsw">Nội dung tiếng Việt đủ dài để đại diện cho một bài viết, nhưng không phải nội dung do VOA sản xuất độc quyền và vì vậy không được thu thập.</div></html>
    """

    with pytest.raises(FullTextPermissionError, match="provenance"):
        adapter.extract_network(html)


def test_network_extraction_rejects_trivially_short_content() -> None:
    adapter = get_source_adapter("worldbank")
    html = """
    <html><main><div></div><div>
      <div class="news-metadata"><div><div>jcrtitle</div><div>Tin ngắn</div></div></div>
      <div class="custom-text"><div></div><div>Quá ngắn.</div></div>
    </div></main></html>
    """

    with pytest.raises(ExtractionError, match="minimum"):
        adapter.extract_network(html)
