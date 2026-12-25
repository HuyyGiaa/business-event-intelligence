"""Word embedding -> BiLSTM -> linear -> CRF (no pretrained Transformer).

* Embeddings: trained from scratch, initialised U(-sqrt(3/d), sqrt(3/d)); index 0 = <pad> (zero, not
  updated), index 1 = <unk>.
* Masking: sequences are packed (``pack_padded_sequence``), so padding never enters the LSTM; the CRF
  receives the same mask.
* Objective: CRF negative log-likelihood averaged per word; decoding is Viterbi.
"""

from __future__ import annotations

import math

import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence
from torchcrf import CRF


class BiLSTMCRF(nn.Module):
    def __init__(
        self, vocab_size: int, num_tags: int, embedding_dim: int, hidden_size: int, num_layers: int, dropout: float
    ) -> None:
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=0)
        bound = math.sqrt(3.0 / embedding_dim)
        nn.init.uniform_(self.embedding.weight, -bound, bound)
        with torch.no_grad():
            self.embedding.weight[0].zero_()
        self.dropout = nn.Dropout(dropout)
        self.lstm = nn.LSTM(
            embedding_dim,
            hidden_size,
            num_layers=num_layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.classifier = nn.Linear(2 * hidden_size, num_tags)
        self.crf = CRF(num_tags, batch_first=True)

    def emissions(self, word_ids: torch.Tensor, lengths: torch.Tensor) -> torch.Tensor:
        x = self.dropout(self.embedding(word_ids))
        packed = pack_padded_sequence(x, lengths.cpu(), batch_first=True, enforce_sorted=False)
        out, _ = self.lstm(packed)
        out, _ = pad_packed_sequence(out, batch_first=True, total_length=word_ids.size(1))
        return self.classifier(self.dropout(out)).float()

    def loss(self, batch: dict[str, torch.Tensor]) -> torch.Tensor:
        em = self.emissions(batch["word_ids"], batch["lengths"])
        return -self.crf(em, batch["labels"].clamp(min=0), mask=batch["word_mask"].bool(), reduction="token_mean")

    @torch.no_grad()
    def decode(self, batch: dict[str, torch.Tensor]) -> list[list[int]]:
        em = self.emissions(batch["word_ids"], batch["lengths"])
        return self.crf.decode(em, mask=batch["word_mask"].bool())
