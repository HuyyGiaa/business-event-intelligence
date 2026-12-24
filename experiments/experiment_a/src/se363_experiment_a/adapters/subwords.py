"""Word sequences -> subword windows for a Hugging Face tokenizer, labelled on the first subword of each
word (PhoBERT and XLM-R). Special tokens (<s> ... </s>) wrap every window; padding is added by the collator.

PhoBERT reads VnCoreNLP word forms ("Nguyễn_Văn_A"); XLM-R reads regex words. Each word is tokenized on
its own (equivalent to ``is_split_into_words``), so subword i always belongs to exactly one word and a
prediction on the first subword maps back to that word's exact character offsets."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from se363_experiment_a.adapters.word_tagging import FieldDoc
from se363_experiment_a.bio import TAG2ID
from se363_experiment_a.windows import Window, plan_windows

IGNORE = -100


@dataclass
class EncodedWindow:
    doc_index: int
    window: Window
    input_ids: list[int]
    first_index: list[int]  # position in input_ids of the first subword of each word of the window
    labels: list[int]  # word-level tag ids, or IGNORE when the document has no tags


class SubwordEncoder:
    def __init__(self, tokenizer: Any, max_length: int, overlap_words: int) -> None:
        self.tokenizer = tokenizer
        self.max_length = int(max_length)
        self.overlap = int(overlap_words)
        self.cls_id = tokenizer.cls_token_id
        self.sep_id = tokenizer.sep_token_id
        self.pad_id = tokenizer.pad_token_id
        self.unk_id = tokenizer.unk_token_id
        if None in (self.cls_id, self.sep_id, self.pad_id, self.unk_id):
            raise ValueError("tokenizer lacks cls/sep/pad/unk tokens")
        self.budget = self.max_length - 2
        self._cache: dict[str, list[int]] = {}
        self.stats = {
            "words": 0,
            "subwords": 0,
            "unk_subwords": 0,
            "words_without_subword": 0,
            "windows": 0,
            "documents": 0,
            "multi_window_documents": 0,
        }

    def pieces(self, form: str) -> list[int]:
        ids = self._cache.get(form)
        if ids is None:
            ids = list(self.tokenizer(form, add_special_tokens=False)["input_ids"])
            if not ids:  # e.g. a zero-width space: keep the word, read as <unk>
                ids = [self.unk_id]
                self.stats["words_without_subword"] += 1
            self._cache[form] = ids
        return ids

    def encode(self, docs: Sequence[FieldDoc]) -> list[EncodedWindow]:
        out: list[EncodedWindow] = []
        for d, doc in enumerate(docs):
            pieces = [self.pieces(w.form) for w in doc.words]
            self.stats["documents"] += 1
            self.stats["words"] += len(pieces)
            self.stats["subwords"] += sum(len(p) for p in pieces)
            self.stats["unk_subwords"] += sum(1 for p in pieces for i in p if i == self.unk_id)
            windows = plan_windows([len(p) for p in pieces], self.budget, self.overlap)
            if len(windows) > 1:
                self.stats["multi_window_documents"] += 1
            for w in windows:
                ids = [self.cls_id]
                first = []
                for p in pieces[w.start : w.end]:
                    first.append(len(ids))
                    ids.extend(p)
                ids.append(self.sep_id)
                assert len(ids) <= self.max_length, "window exceeds the encoder length"
                labels = [TAG2ID[t] for t in doc.tags[w.start : w.end]] if doc.tags is not None else [IGNORE] * len(w)
                out.append(EncodedWindow(d, w, ids, first, labels))
            self.stats["windows"] += len(windows)
        return out

    def report(self) -> dict[str, Any]:
        s = dict(self.stats)
        s["unk_subword_rate"] = round(s["unk_subwords"] / s["subwords"], 6) if s["subwords"] else None
        s["max_length"] = self.max_length
        s["overlap_words"] = self.overlap
        return s


def collate(windows: Sequence[EncodedWindow], pad_id: int) -> dict[str, Any]:
    """Pad a batch. Word-level tensors: ``first_index`` (0 at padding), ``word_mask``, ``labels`` (IGNORE at
    padding). Returns plain lists of lists; :func:`to_tensors` converts them."""
    max_tok = max(len(w.input_ids) for w in windows)
    max_w = max(len(w.first_index) for w in windows)
    return {
        "input_ids": [w.input_ids + [pad_id] * (max_tok - len(w.input_ids)) for w in windows],
        "attention_mask": [[1] * len(w.input_ids) + [0] * (max_tok - len(w.input_ids)) for w in windows],
        "first_index": [w.first_index + [0] * (max_w - len(w.first_index)) for w in windows],
        "word_mask": [[1] * len(w.first_index) + [0] * (max_w - len(w.first_index)) for w in windows],
        "labels": [w.labels + [IGNORE] * (max_w - len(w.labels)) for w in windows],
    }
