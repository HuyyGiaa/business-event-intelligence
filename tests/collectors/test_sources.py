from pathlib import Path

import pytest

from se363_collectors.extraction import ExtractionError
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
