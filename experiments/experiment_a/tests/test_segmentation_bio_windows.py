from __future__ import annotations

import pytest

from se363_experiment_a.bio import OUTSIDE, bio_to_spans, round_trip, spans_to_bio
from se363_experiment_a.segmentation import (
    SegmentationError,
    Word,
    align_tokens,
    check_words,
    regex_words,
    split_edge_punctuation,
)
from se363_experiment_a.windows import WindowError, merge_window_tags, owner_windows, plan_windows


def test_regex_words_keep_exact_offsets_and_unicode():
    text = "Ông Nguyễn Văn An (FPT) đạt 8.269,23 tỷ đồng."
    words = regex_words(text)
    assert all(text[w.start : w.end] == w.form for w in words)
    assert [w.form for w in words][:4] == ["Ông", "Nguyễn", "Văn", "An"]
    check_words(text, words)


def test_align_vncorenlp_tokens_with_tone_normalisation_and_glued_pieces():
    text = "Chính sách tùy thuộc  vào Airbus A350.\nHòa Xuân"
    tokens = ["Chính_sách", "tuỳ_thuộc", "vào", "Airbus", "A_350", ".", "Hoà_Xuân"]
    words, cursor = align_tokens(text, tokens)
    assert cursor == len(text)
    assert [text[w.start : w.end] for w in words] == [
        "Chính sách",
        "tùy thuộc",
        "vào",
        "Airbus",
        "A350",
        ".",
        "Hòa Xuân",
    ]
    assert words[1].form == "tuỳ_thuộc"  # model form keeps the segmenter's spelling, offsets keep the source


def test_align_rejects_a_different_letter():
    with pytest.raises(SegmentationError):
        align_tokens("doanh thu", ["doanh_chi"])


def test_split_edge_punctuation_keeps_inner_punctuation():
    text = "tại TP.HCM. Corp. (FPT)"
    words = [Word("tại", 0, 3), Word("TP.HCM.", 4, 11), Word("Corp.", 12, 17), Word("(FPT)", 18, 23)]
    out = split_edge_punctuation(text, words)
    assert [text[w.start : w.end] for w in out] == ["tại", "TP.HCM", ".", "Corp", ".", "(", "FPT", ")"]


def test_check_words_detects_skipped_text():
    with pytest.raises(SegmentationError):
        check_words("ab cd", [Word("ab", 0, 2)])


def test_bio_round_trip_and_conflict_report():
    text = "Made-by-FPT và Công ty FPT"
    words = regex_words(text)
    spans = [(8, 11, "COMPANY"), (15, 26, "COMPANY")]
    rt = round_trip(text, words, spans)
    assert rt["recovered"] == 1 and rt["lost"] == [(8, 11, "COMPANY")]
    assert rt["report"].conflicts["start_inside_word"] == 1
    tags, _ = spans_to_bio(text, words, spans)
    assert tags[0] == "B-COMPANY"  # the conflicting span is still tagged on the word it overlaps (reported)


def test_overlapping_gold_spans_are_reported_not_merged():
    text = "Việt Nam Canada"
    words = regex_words(text)
    tags, rep = spans_to_bio(text, words, [(0, 15, "LOCATION"), (9, 15, "LOCATION")])
    assert rep.conflicts["overlaps_other_span"] == 1
    assert tags == ["B-LOCATION", "I-LOCATION", "I-LOCATION"]


def test_lenient_bio_decoding():
    words = regex_words("a b c d")
    assert bio_to_spans(words, ["I-PERSON", "I-PERSON", OUTSIDE, "B-MONEY"]) == [(0, 3, "PERSON"), (6, 7, "MONEY")]
    assert bio_to_spans(words, ["B-PERSON", "I-COMPANY", OUTSIDE, OUTSIDE]) == [(0, 1, "PERSON"), (2, 3, "COMPANY")]
    with pytest.raises(ValueError):
        bio_to_spans(words, ["X-PERSON"] * 4)


def test_windows_cover_everything_within_budget():
    costs = [1, 2, 3, 1, 1, 2, 2, 1, 3, 1]
    ws = plan_windows(costs, budget=5, overlap=1)
    assert ws[0].start == 0 and ws[-1].end == len(costs)
    for w in ws:
        assert sum(costs[w.start : w.end]) <= 5
    for a, b in zip(ws, ws[1:], strict=False):
        assert b.start < a.end  # consecutive windows overlap (or touch with progress)
    owner_windows(ws, len(costs))
    capped = plan_windows([1] * 10, budget=100, overlap=2, max_items=4)
    assert all(len(w) <= 4 for w in capped)


def test_window_errors_and_merge():
    with pytest.raises(WindowError):
        plan_windows([1, 9], budget=5, overlap=0)
    ws = plan_windows([1] * 6, budget=4, overlap=2)
    tags = [[f"t{w.start}"] * len(w) for w in ws]
    merged = merge_window_tags(ws, tags, 6)
    assert len(merged) == 6
