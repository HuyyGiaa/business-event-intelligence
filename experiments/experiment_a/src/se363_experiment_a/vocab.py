"""Word vocabulary for the BiLSTM-CRF, built from Train only.

Normalisation: every digit -> "0" (amounts and dates share embeddings); case is kept (capitalisation is a
strong cue for names). Words seen fewer than ``min_freq`` times in Train map to <unk>; during training a
known word is replaced by <unk> with probability ``word_dropout`` so the <unk> embedding is learned."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path

PAD, UNK = "<pad>", "<unk>"
_DIGIT = re.compile(r"\d")


def normalize(form: str) -> str:
    return _DIGIT.sub("0", form)


class Vocabulary:
    def __init__(self, words: Sequence[str]) -> None:
        if list(words[:2]) != [PAD, UNK]:
            raise ValueError("vocabulary must start with <pad>, <unk>")
        self.words = list(words)
        self.index = {w: i for i, w in enumerate(self.words)}

    @classmethod
    def build(cls, train_forms: Iterable[str], min_freq: int) -> tuple[Vocabulary, dict]:
        counts = Counter(normalize(f) for f in train_forms)
        kept = sorted((w for w, c in counts.items() if c >= min_freq), key=lambda w: (-counts[w], w))
        vocab = cls([PAD, UNK, *kept])
        stats = {
            "train_tokens": sum(counts.values()),
            "train_types": len(counts),
            "min_freq": min_freq,
            "vocab_size": len(vocab),
            "train_token_coverage": round(sum(counts[w] for w in kept) / max(1, sum(counts.values())), 6),
        }
        return vocab, stats

    def __len__(self) -> int:
        return len(self.words)

    def encode(self, forms: Iterable[str]) -> list[int]:
        return [self.index.get(normalize(f), 1) for f in forms]

    def oov_rate(self, forms: Sequence[str]) -> float:
        ids = self.encode(forms)
        return round(sum(1 for i in ids if i == 1) / max(1, len(ids)), 6)

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps(self.words, ensure_ascii=False) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Vocabulary:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))
