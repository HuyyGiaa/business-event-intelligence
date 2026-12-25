"""Pretrained encoder -> dropout -> linear -> softmax or CRF, over word positions (first subword of each word).

The two heads read exactly the same word representations, so A02 (PhoBERT-softmax) and A03 (PhoBERT-CRF)
differ only in the output layer and its objective:

* softmax: per-word cross-entropy over the 9 BIO tags; decoding is an independent argmax per word.
* CRF: negative log-likelihood of the whole tag sequence under a linear-chain CRF (emissions from the linear
  layer + learned tag transitions, ``pytorch-crf``); decoding is Viterbi. Loss is averaged per word
  (``token_mean``) so its scale is comparable with the softmax loss.
"""

from __future__ import annotations

from typing import Any

import torch
from torch import nn
from torchcrf import CRF


class TransformerTagger(nn.Module):
    def __init__(self, backbone: nn.Module, num_tags: int, head: str, dropout: float) -> None:
        super().__init__()
        if head not in {"softmax", "crf"}:
            raise ValueError(f"unknown head {head!r}")
        self.backbone = backbone
        self.head = head
        self.dropout = nn.Dropout(dropout)
        self.classifier = nn.Linear(backbone.config.hidden_size, num_tags)
        self.crf = CRF(num_tags, batch_first=True) if head == "crf" else None

    def head_parameters(self) -> list[nn.Parameter]:
        params = list(self.classifier.parameters())
        if self.crf is not None:
            params += list(self.crf.parameters())
        return params

    def emissions(
        self, input_ids: torch.Tensor, attention_mask: torch.Tensor, first_index: torch.Tensor
    ) -> torch.Tensor:
        hidden = self.backbone(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        index = first_index.unsqueeze(-1).expand(-1, -1, hidden.size(-1))
        words = torch.gather(hidden, 1, index)  # (batch, words, hidden)
        return self.classifier(self.dropout(words)).float()

    def loss(self, batch: dict[str, torch.Tensor]) -> torch.Tensor:
        em = self.emissions(batch["input_ids"], batch["attention_mask"], batch["first_index"])
        labels, mask = batch["labels"], batch["word_mask"].bool()
        if self.crf is None:
            return nn.functional.cross_entropy(em.reshape(-1, em.size(-1)), labels.reshape(-1), ignore_index=-100)
        tags = labels.clamp(min=0)  # padding positions are masked out; any valid index works there
        return -self.crf(em, tags, mask=mask, reduction="token_mean")

    @torch.no_grad()
    def decode(self, batch: dict[str, torch.Tensor]) -> list[list[int]]:
        em = self.emissions(batch["input_ids"], batch["attention_mask"], batch["first_index"])
        mask = batch["word_mask"].bool()
        if self.crf is None:
            best = em.argmax(-1)
            return [row[: int(m.sum())].tolist() for row, m in zip(best, mask, strict=True)]
        return self.crf.decode(em, mask=mask)


def build_backbone(
    name: str, revision: str, pretrained: bool, overrides: dict[str, Any] | None = None, cache_dir: str | None = None
) -> nn.Module:
    """The pinned pretrained encoder, or (smoke tests only) a randomly initialised encoder of the same family
    with ``overrides`` (e.g. 2 layers, hidden 64) and the real vocabulary size."""
    from transformers import AutoConfig, AutoModel

    if pretrained:
        if overrides:
            raise ValueError("config overrides are for random-init smoke models only")
        return AutoModel.from_pretrained(name, revision=revision, cache_dir=cache_dir, add_pooling_layer=False)
    config = AutoConfig.from_pretrained(name, revision=revision, cache_dir=cache_dir)
    for key, value in (overrides or {}).items():
        setattr(config, key, value)
    return AutoModel.from_config(config, add_pooling_layer=False)
