"""Word segmentation with exact character offsets into the original field text.

* ``regex``: GLiNER's own word splitter (``\\w+(?:[-_]\\w+)*|\\S``), used by BiLSTM-CRF, XLM-R and GLiNER so
  that word boundaries are the same across those models.
* ``vncorenlp``: VnCoreNLP RDRSegmenter (the segmenter PhoBERT was pre-trained with). Its output tokens
  join syllables with ``_`` ("Nguyễn_Văn_A"); each token is aligned back to the original text, so a word
  keeps both its model form and its exact ``[start, end)`` offsets. A document whose tokens cannot all be
  aligned falls back to ``regex`` words and is reported (never dropped).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

WORD_PATTERN = re.compile(r"\w+(?:[-_]\w+)*|\S")
DOC_SEPARATOR = "SE363DOCSEPARATORTOKEN"


@dataclass(frozen=True)
class Word:
    """``form`` is what the model reads; ``text[start:end]`` is the surface string in the field."""

    form: str
    start: int
    end: int


class SegmentationError(RuntimeError):
    pass


def regex_words(text: str) -> list[Word]:
    return [Word(m.group(), m.start(), m.end()) for m in WORD_PATTERN.finditer(text)]


def text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fold(text: str) -> str:
    """Lower-case and strip combining marks: "Hòa" and "Hoà" (tone mark on a different vowel) fold equal."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def align_tokens(text: str, tokens: Sequence[str], cursor: int = 0) -> tuple[list[Word], int]:
    """Align segmenter tokens to ``text`` from ``cursor``, syllable by syllable (syllables are separated by
    ``_`` in a token). Between syllables the text may hold a literal ``_``, whitespace or nothing. A syllable matches
    if it equals the text, or folds equal to a text piece of the same length (VnCoreNLP rewrites old-style
    tone placement, "tùy" -> "tuỳ"). Raises :class:`SegmentationError` on the first token that does not match."""
    words: list[Word] = []
    n = len(text)
    for token in tokens:
        while cursor < n and text[cursor].isspace():
            cursor += 1
        start = cursor
        syllables = token.split("_") if token.strip("_") else [token]
        for k, syl in enumerate(syllables):
            if k > 0:
                if cursor < n and text[cursor] == "_":
                    cursor += 1
                else:  # whitespace, or nothing: VnCoreNLP also joins adjacent pieces ("A350" -> "A_350")
                    while cursor < n and text[cursor].isspace():
                        cursor += 1
            piece = text[cursor : cursor + len(syl)]
            if piece != syl and (len(piece) != len(syl) or fold(piece) != fold(syl)):
                raise SegmentationError(
                    f"token {token!r} does not match text {text[start : start + len(token) + 5]!r} at {start}"
                )
            cursor += len(syl)
        if cursor == start:
            raise SegmentationError(f"empty token at {start}")
        words.append(Word(token, start, cursor))
    return words, cursor


def check_words(text: str, words: Sequence[Word]) -> None:
    """Words are ordered, non-overlapping, inside the text, and cover every non-space character."""
    previous_end = 0
    for w in words:
        if not (previous_end <= w.start < w.end <= len(text)):
            raise SegmentationError(f"bad word offsets {w}")
        if text[previous_end : w.start].strip():
            raise SegmentationError(f"non-space text skipped before {w.start}")
        previous_end = w.end
    if text[previous_end:].strip():
        raise SegmentationError("non-space text skipped at the end")


@dataclass(frozen=True)
class VnCoreNLP:
    """The VnCoreNLP 1.2 jar with its ``models/wordsegmenter`` directory next to it."""

    jar: Path
    java: str = "java"
    max_heap: str = "2g"

    def check(self) -> None:
        if not self.jar.exists() or not (self.jar.parent / "models/wordsegmenter/wordsegmenter.rdr").exists():
            raise FileNotFoundError(f"VnCoreNLP jar or word-segmenter model missing next to {self.jar}")
        if shutil.which(self.java) is None:
            raise FileNotFoundError("java not found (VnCoreNLP needs a Java 8+ runtime)")

    def segment_stream(self, text: str) -> list[str]:
        """Run the ``wseg`` annotator on one text file; return the token forms in order."""
        self.check()
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.txt", Path(tmp) / "out.txt"
            src.write_text(text, encoding="utf-8")
            proc = subprocess.run(
                [
                    self.java,
                    f"-Xmx{self.max_heap}",
                    "-jar",
                    str(self.jar.resolve()),
                    "-fin",
                    str(src),
                    "-fout",
                    str(dst),
                    "-annotators",
                    "wseg",
                ],
                cwd=self.jar.parent,
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0 or not dst.exists():
                raise SegmentationError(f"VnCoreNLP failed ({proc.returncode}): {proc.stderr[-500:]}")
            tokens = []
            for line in dst.read_text(encoding="utf-8").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and parts[0].isdigit():
                    tokens.append(parts[1])
            return tokens

    def segment_many(self, texts: Sequence[str]) -> list[tuple[list[Word], str | None]]:
        """Segment many documents in one JVM run. Returns (words, failure reason or None) per document;
        a failed document gets regex words."""
        for t in texts:
            if DOC_SEPARATOR in t:
                raise SegmentationError("document contains the separator token")
        joined = ("\n" + DOC_SEPARATOR + "\n").join(texts)
        tokens = self.segment_stream(joined)
        # Split the token stream at separator tokens (a separator is its own line, hence its own token).
        docs: list[list[str]] = [[]]
        for tok in tokens:
            if tok == DOC_SEPARATOR:
                docs.append([])
            else:
                docs[-1].append(tok)
        if len(docs) != len(texts):
            raise SegmentationError(f"{len(docs)} segmented documents for {len(texts)} inputs")
        out: list[tuple[list[Word], str | None]] = []
        for text, toks in zip(texts, docs, strict=True):
            try:
                words, cursor = align_tokens(text, toks)
                if text[cursor:].strip():
                    raise SegmentationError("segmenter output ends before the text")
                check_words(text, words)
                out.append((words, None))
            except SegmentationError as exc:
                out.append((regex_words(text), str(exc)[:200]))
        return out


def words_to_json(words: Iterable[Word]) -> list[list[Any]]:
    return [[w.start, w.end, w.form] for w in words]


def words_from_json(rows: Iterable[Sequence[Any]]) -> list[Word]:
    return [Word(str(form), int(s), int(e)) for s, e, form in rows]


class SegmentationCache:
    """JSONL cache: one row per (article_id, field) with the text hash, the words and any fallback reason.
    A cached row is used only if the text hash still matches."""

    def __init__(self, path: Path, segmenter: str) -> None:
        self.path = Path(path)
        self.segmenter = segmenter
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if row["segmenter"] != segmenter:
                    raise SegmentationError(f"cache {self.path} was written by {row['segmenter']}")
                self.rows[(row["article_id"], row["field"])] = row

    def get(self, article_id: str, field_name: str, text: str) -> tuple[list[Word], str | None] | None:
        row = self.rows.get((article_id, field_name))
        if row is None or row["text_sha256"] != text_sha(text):
            return None
        return words_from_json(row["words"]), row.get("fallback")

    def put_many(self, items: Sequence[tuple[str, str, str, list[Word], str | None]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            for article_id, field_name, text, words, fallback in items:
                row = {
                    "article_id": article_id,
                    "field": field_name,
                    "segmenter": self.segmenter,
                    "text_sha256": text_sha(text),
                    "fallback": fallback,
                    "words": words_to_json(words),
                }
                self.rows[(article_id, field_name)] = row
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")


_EDGE_PUNCT_END = re.compile(r"[^\w\s]+$")
_EDGE_PUNCT_START = re.compile(r"^[^\w\s]+")


def split_edge_punctuation(text: str, words: Sequence[Word]) -> list[Word]:
    """Split punctuation glued to the start or end of a segmented word into one word per character
    ("TP.HCM." -> "TP.HCM" + "."; "Corp." -> "Corp" + "."). Inner punctuation ("TP.HCM", "8.269,23") is
    kept. A deterministic rule that does not look at labels, applied identically in training and inference."""
    out: list[Word] = []
    for w in words:
        surface = text[w.start : w.end]
        head = _EDGE_PUNCT_START.search(surface)
        tail = _EDGE_PUNCT_END.search(surface)
        h = head.end() if head and head.end() < len(surface) else 0
        t = len(surface) - tail.start() if tail and tail.start() > h else 0
        if not h and not t:
            out.append(w)
            continue
        out.extend(Word(text[w.start + k], w.start + k, w.start + k + 1) for k in range(h))
        core_start, core_end = w.start + h, w.end - t
        # Whitespace may separate the core from its punctuation ("duy ." segmented as "duy_.").
        while text[core_end - 1].isspace():
            core_end -= 1
        while text[core_start].isspace():
            core_start += 1
        form = w.form[h : len(w.form) - t if t else None].strip("_")
        out.append(Word(form or text[core_start:core_end], core_start, core_end))
        out.extend(Word(text[w.end - t + k], w.end - t + k, w.end - t + k + 1) for k in range(t))
    check_words(text, out)
    return out
