"""Regression tests for the full-text article reader (Phase 3.14: no silent truncation)."""
import re

import pytest

from annotation_tools.cli import render_article, resolve_article_id

LONG = "Ông Nguyễn Quốc Hiệp nói: “Đề nghị Bộ Xây dựng rà soát định mức chi phí chung”. " * 40
ROW = {"article_id": "ab" * 32, "source": "baodautu", "published_at": "2026-12-01T00:00:00Z",
       "word_count": 1, "title": "Định mức chi phí xây dựng",
       "clean_content": "Đoạn một.\n" + LONG + "\n\nĐoạn cuối có dấu: ệ ữ ỗ."}
TAG = re.compile(r"^\[L(\d+)(?:\.(\d+))? @(\d+)\] ?(.*)$")


def chunks(lines):
    return [TAG.match(x).groups() for x in lines if TAG.match(x)]


@pytest.mark.parametrize("wrap", [0, 1, 7, 450, 1700, 10_000])
def test_every_character_is_printed_at_its_offset(wrap):
    lines = render_article(ROW, wrap)
    text = ROW["clean_content"]
    for _, _, offset, chunk in chunks(lines):
        assert text[int(offset):int(offset) + len(chunk)] == chunk
    rebuilt: dict[int, str] = {}
    for para, _, _, chunk in chunks(lines):
        rebuilt[int(para)] = rebuilt.get(int(para), "") + chunk
    assert "\n".join(rebuilt[i] for i in sorted(rebuilt)) == text
    assert lines[1] == f"TITLE: {ROW['title']}"


def test_wrap_counts_characters_not_bytes():
    lines = render_article(ROW, 450)
    long_chunks = [c for _, k, _, c in chunks(lines) if k]
    assert long_chunks and all(len(c) <= 450 for c in long_chunks)
    assert any(len(c.encode("utf-8")) > 450 for c in long_chunks)  # a byte-based cut would have lost text


def test_end_line_reports_complete_counts():
    end = render_article(ROW, 100)[-1]
    n = len(ROW["clean_content"])
    assert end.endswith(f"content_chars={n} paragraphs=4 printed_content_chars={n}")
    assert f"title_chars={len(ROW['title'])}" in end


def test_negative_wrap_rejected():
    with pytest.raises(ValueError):
        render_article(ROW, -1)


def test_prefix_resolution():
    arts = {"ab" * 32: ROW, "ac" + "0" * 62: ROW}
    assert resolve_article_id(arts, "ab" * 4) == "ab" * 32
    with pytest.raises(SystemExit):
        resolve_article_id(arts, "a")
    with pytest.raises(SystemExit):
        resolve_article_id(arts, "abababzz")
