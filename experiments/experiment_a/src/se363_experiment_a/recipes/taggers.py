"""Recipes for the word-level BIO taggers: BiLSTM-CRF (A01) and PhoBERT/XLM-R with softmax or CRF heads
(A02, A03, A04)."""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any

import torch

from se363_experiment_a.adapters.subwords import IGNORE, EncodedWindow, SubwordEncoder, collate
from se363_experiment_a.adapters.word_tagging import FieldDoc, assemble_predictions
from se363_experiment_a.bio import TAG2ID, TAGS
from se363_experiment_a.models.bilstm_crf import BiLSTMCRF
from se363_experiment_a.models.transformer_tagger import TransformerTagger
from se363_experiment_a.training import TrainConfig
from se363_experiment_a.vocab import Vocabulary
from se363_experiment_a.windows import merge_window_tags

NO_DECAY = ("bias", "LayerNorm.weight", "layer_norm.weight", "LayerNorm.bias")


def _length_batches(items: list[Any], size: int, length: Any, rng: random.Random | None) -> list[list[Any]]:
    """Shuffle (if ``rng``), sort by length inside pools of 50 batches to limit padding, then shuffle batches."""
    order = list(items)
    if rng is not None:
        rng.shuffle(order)
    pools = [order[i : i + 50 * size] for i in range(0, len(order), 50 * size)]
    batches = []
    for pool in pools:
        pool.sort(key=length)
        batches.extend(pool[i : i + size] for i in range(0, len(pool), size))
    if rng is not None:
        rng.shuffle(batches)
    return batches


class BiLSTMRecipe:
    """Whole fields as sequences (no window: an LSTM has no length limit), regex words, Train vocabulary."""

    def __init__(
        self,
        model_cfg: dict[str, Any],
        train_docs: list[FieldDoc],
        dev_docs: list[FieldDoc],
        dev_ids: Sequence[str],
        device: torch.device,
        batch_size: int,
    ) -> None:
        self.device = device
        self.batch_size = batch_size
        self.word_dropout = float(model_cfg.get("word_dropout", 0.0))
        self.vocab, self.vocab_stats = Vocabulary.build(
            (w.form for d in train_docs for w in d.words), int(model_cfg["min_freq"])
        )
        self.vocab_stats["dev_oov_rate"] = self.vocab.oov_rate([w.form for d in dev_docs for w in d.words])
        self.train_docs = [d for d in train_docs if d.words]
        self.dev_docs, self.dev_ids = dev_docs, list(dev_ids)
        self.model = BiLSTMCRF(
            len(self.vocab),
            len(TAGS),
            int(model_cfg["embedding_dim"]),
            int(model_cfg["hidden_size"]),
            int(model_cfg["num_layers"]),
            float(model_cfg["dropout"]),
        ).to(device)

    @classmethod
    def for_inference(
        cls, model_cfg: dict[str, Any], vocab: Vocabulary, device: torch.device, batch_size: int
    ) -> BiLSTMRecipe:
        """The same model around a saved Train vocabulary, without training data (model artifact reload)."""
        self = cls.__new__(cls)
        self.device, self.batch_size, self.word_dropout = device, batch_size, 0.0
        self.vocab, self.vocab_stats = vocab, {"vocab_size": len(vocab), "source": "saved vocabulary"}
        self.train_docs, self.dev_docs, self.dev_ids = [], [], []
        self.model = BiLSTMCRF(
            len(vocab),
            len(TAGS),
            int(model_cfg["embedding_dim"]),
            int(model_cfg["hidden_size"]),
            int(model_cfg["num_layers"]),
            float(model_cfg["dropout"]),
        ).to(device)
        return self

    def _tensors(self, docs: Sequence[FieldDoc], rng: random.Random | None) -> dict[str, torch.Tensor]:
        n = max(len(d.words) for d in docs)
        ids, labels, mask, lengths = [], [], [], []
        for d in docs:
            row = self.vocab.encode(w.form for w in d.words)
            if rng is not None and self.word_dropout:
                row = [1 if i > 1 and rng.random() < self.word_dropout else i for i in row]
            k = len(row)
            ids.append(row + [0] * (n - k))
            tags = [TAG2ID[t] for t in d.tags] if d.tags is not None else [0] * k
            labels.append(tags + [IGNORE] * (n - k))
            mask.append([1] * k + [0] * (n - k))
            lengths.append(k)
        return {
            "word_ids": torch.tensor(ids),
            "labels": torch.tensor(labels),
            "word_mask": torch.tensor(mask),
            "lengths": torch.tensor(lengths),
        }

    def _to(self, batch: dict[str, torch.Tensor]) -> dict[str, torch.Tensor]:
        return {k: (v if k == "lengths" else v.to(self.device)) for k, v in batch.items()}

    def param_groups(self, cfg: TrainConfig) -> list[dict[str, Any]]:
        return [{"params": [p for p in self.model.parameters() if p.requires_grad], "lr": cfg.lr}]

    def train_batches(self, epoch: int, rng: random.Random) -> list[dict[str, torch.Tensor]]:
        groups = _length_batches(self.train_docs, self.batch_size, lambda d: len(d.words), rng)
        return [self._tensors(g, rng) for g in groups]

    def loss(self, batch: dict[str, torch.Tensor]) -> torch.Tensor:
        return self.model.loss(self._to(batch))

    def val_batches(self) -> list[dict[str, torch.Tensor]]:
        docs = [d for d in self.dev_docs if d.words]
        return [self._tensors(g, None) for g in _length_batches(docs, self.batch_size, lambda d: len(d.words), None)]

    def predict_docs(self, docs: Sequence[FieldDoc]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {}
        indexed = [(i, d) for i, d in enumerate(docs) if d.words]
        for group in _length_batches(indexed, self.batch_size, lambda x: len(x[1].words), None):
            paths = self.model.decode(self._to(self._tensors([d for _, d in group], None)))
            for (i, _), path in zip(group, paths, strict=True):
                out[i] = [TAGS[t] for t in path]
        return out

    def predict(self, ids: Sequence[str], docs: Sequence[FieldDoc]) -> dict[str, dict[str, Any]]:
        self.model.eval()
        tags = self.predict_docs(docs)
        index = {id(doc): d for d, doc in enumerate(docs)}
        return assemble_predictions(ids, docs, lambda doc: tags.get(index[id(doc)], []))

    def predict_dev(self) -> dict[str, dict[str, Any]]:
        return self.predict(self.dev_ids, self.dev_docs)

    def preflight_step(self) -> Any:
        longest = sorted(self.train_docs, key=lambda d: -len(d.words))[: self.batch_size]
        batch = self._tensors(longest, None)

        def step() -> None:
            self.model.train()
            self.model.zero_grad(set_to_none=True)
            self.model.loss(self._to(batch)).backward()
            self.model.zero_grad(set_to_none=True)

        return step


class TaggerRecipe:
    """PhoBERT / XLM-R + softmax or CRF head over first-subword word positions, sliding windows."""

    def __init__(
        self,
        model: TransformerTagger,
        encoder: SubwordEncoder,
        train_docs: list[FieldDoc],
        dev_docs: list[FieldDoc],
        dev_ids: Sequence[str],
        device: torch.device,
        batch_size: int,
        eval_batch_size: int,
    ) -> None:
        self.model = model.to(device)
        self.encoder = encoder
        self.device = device
        self.batch_size, self.eval_batch_size = batch_size, eval_batch_size
        self.train_docs = train_docs
        self.train_windows = [w for w in encoder.encode(train_docs) if w.first_index]
        self.dev_docs, self.dev_ids = dev_docs, list(dev_ids)
        self.dev_windows = encoder.encode(dev_docs)

    def _to(self, windows: Sequence[EncodedWindow]) -> dict[str, torch.Tensor]:
        return {k: torch.tensor(v, device=self.device) for k, v in collate(windows, self.encoder.pad_id).items()}

    def param_groups(self, cfg: TrainConfig) -> list[dict[str, Any]]:
        head = {id(p) for p in self.model.head_parameters()}
        groups: dict[tuple[bool, bool], list[torch.nn.Parameter]] = {}
        for name, p in self.model.named_parameters():
            if not p.requires_grad:
                continue
            key = (id(p) in head, any(nd in name for nd in NO_DECAY))
            groups.setdefault(key, []).append(p)
        out = []
        for (is_head, no_decay), params in sorted(groups.items()):
            out.append(
                {
                    "params": params,
                    "lr": cfg.head_lr if is_head and cfg.head_lr else cfg.lr,
                    "weight_decay": 0.0 if no_decay else cfg.weight_decay,
                    "name": f"{'head' if is_head else 'encoder'}{'-nodecay' if no_decay else ''}",
                }
            )
        return out

    def train_batches(self, epoch: int, rng: random.Random) -> list[list[EncodedWindow]]:
        return _length_batches(self.train_windows, self.batch_size, lambda w: len(w.input_ids), rng)

    def loss(self, batch: Sequence[EncodedWindow]) -> torch.Tensor:
        return self.model.loss(self._to(batch))

    def val_batches(self) -> list[list[EncodedWindow]]:
        windows = [w for w in self.dev_windows if w.first_index]
        return _length_batches(windows, self.eval_batch_size, lambda w: len(w.input_ids), None)

    def predict(
        self, ids: Sequence[str], docs: Sequence[FieldDoc], windows: Sequence[EncodedWindow] | None = None
    ) -> dict[str, dict[str, Any]]:
        self.model.eval()
        windows = list(windows if windows is not None else self.encoder.encode(docs))
        decoded: dict[int, list[str]] = {}
        nonempty = [k for k, w in enumerate(windows) if w.first_index]
        for group in _length_batches(nonempty, self.eval_batch_size, lambda k: len(windows[k].input_ids), None):
            paths = self.model.decode(self._to([windows[k] for k in group]))
            for k, path in zip(group, paths, strict=True):
                decoded[k] = [TAGS[t] for t in path]
        per_doc: dict[int, list[tuple[Any, list[str]]]] = {}
        for k, w in enumerate(windows):
            per_doc.setdefault(w.doc_index, []).append((w.window, decoded.get(k, [])))
        tags: dict[int, list[str]] = {}
        for d, doc in enumerate(docs):
            if not doc.words:
                tags[d] = []
                continue
            ws = per_doc[d]
            tags[d] = merge_window_tags([w for w, _ in ws], [t for _, t in ws], len(doc.words))
        index = {id(doc): d for d, doc in enumerate(docs)}
        return assemble_predictions(ids, docs, lambda doc: tags[index[id(doc)]])

    def predict_dev(self) -> dict[str, dict[str, Any]]:
        return self.predict(self.dev_ids, self.dev_docs, self.dev_windows)

    def preflight_step(self) -> Any:
        longest = sorted(self.train_windows, key=lambda w: -len(w.input_ids))[: self.batch_size]

        def step() -> None:
            self.model.train()
            self.model.zero_grad(set_to_none=True)
            self.model.loss(self._to(longest)).backward()
            self.model.zero_grad(set_to_none=True)

        return step
