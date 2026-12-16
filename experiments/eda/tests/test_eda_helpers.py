"""Unit tests for the pure data-processing helpers used by the EDA notebook."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eda_helpers as eh


def _frame() -> pd.DataFrame:
    return pd.DataFrame({
        "article_id": ["a" * 64, "b" * 64, "bad"],
        "source": ["cafef", "tuoitre", "cafef"],
        "title": ["Lợi nhuận tăng", "  ", None],
        "author": [None, "", "Lan"],
        "published_at": ["2026-12-01T01:00:00Z", "not-a-date", None],
    })


def test_missing_report_separates_null_empty_blank_and_malformed() -> None:
    report = eh.missing_report(_frame(), ("article_id", "title", "author", "published_at"))
    rows = report.set_index("column")
    assert rows.loc["title", ["null", "empty", "whitespace_only"]].tolist() == [1, 0, 1]
    assert rows.loc["author", ["null", "empty", "whitespace_only"]].tolist() == [1, 1, 0]
    assert rows.loc["article_id", "malformed"] == 1
    assert rows.loc["published_at", "malformed"] == 1


def test_whitespace_tokens_and_normalize_text() -> None:
    assert eh.whitespace_tokens("Ngân hàng  Nhà nước\nViệt Nam") == 6
    assert eh.whitespace_tokens(None) == 0
    assert eh.normalize_text("  VN-Index TĂNG, 12%!  ") == "vn index tăng 12"


def test_duplicate_table_counts_cross_source_groups() -> None:
    frame = pd.DataFrame({
        "article_id": ["1", "2", "3"], "article_version": [1, 1, 1],
        "canonical_url": ["u1", "u2", "u3"], "content_hash": ["h1", "h1", "h3"],
        "norm_title": ["x", "x", "y"], "norm_content": ["c1", "c2", "c3"],
        "source": ["cafef", "tuoitre", "cafef"],
    })
    rows = eh.duplicate_table(frame).set_index("key")
    assert rows.loc["content_hash", "extra_copies"] == 1
    assert rows.loc["normalized_title", "cross_source_groups"] == 1
    assert rows.loc["article_id", "extra_copies"] == 0


def test_gini_is_zero_for_balanced_counts() -> None:
    assert eh.gini([5, 5, 5]) == 0.0
    assert eh.gini([0, 0, 9]) > 0.6


def test_company_marker_and_trailing_byline_heuristics() -> None:
    import re

    text = "Công ty CP Chứng khoán SSI (HOSE: SSI) và Tập đoàn Vingroup. Ngân hàng Nhà nước"
    assert re.findall(eh.COMPANY_MARKER, text)[:2] == ["Công ty CP Chứng khoán SSI", "Tập đoàn Vingroup"]
    assert re.search(eh.TICKER, text)
    assert eh._has_trailing_byline("Doanh thu tăng 10%.\nPhương Dung")
    assert not eh._has_trailing_byline("Doanh thu tăng 10%.\nLợi nhuận cũng tăng mạnh.")
