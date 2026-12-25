"""GLiNER (A05 zero-shot, A06 fine-tuned): span-based NER with natural-language entity-type prompts.

Inference runs per window of the GLiNER word splitter: at most ``max_len`` words and at most the encoder's
subword limit (prompt tokens included); GLiNER's own truncation warning is turned into an error, so no text
is ever cut. Window predictions are shifted back to field offsets; each predicted span is kept only from the
window that owns its first word (most context), then exact duplicates and overlaps are resolved with the
nlp_core merge (longest span first)."""

from __future__ import annotations

import random
import warnings
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import torch
from se363_nlp_core.alignment import merge_mentions
from se363_nlp_core.contracts import FIELDS, EntityMention

from se363_experiment_a.adapters.gliner_spans import window_examples
from se363_experiment_a.adapters.word_tagging import FieldDoc
from se363_experiment_a.data import Dataset
from se363_experiment_a.training import TrainConfig
from se363_experiment_a.windows import Window, owner_windows, plan_windows

GLINER_FILES = ["gliner_config.json", "model.safetensors"]
# SHA-256 of the released checkpoint files at the pinned revision (verified at every load). A05 therefore
# always scores with the original pretrained weights: A06 keeps its fine-tuned weights in its own run
# directory (checkpoints/best.pt) and never writes to the Hugging Face cache.
PINNED_FILES = {
    "443d26d654e0324125a96bebd8e796c14ff2efe6": {
        "gliner_config.json": "e25f61d91620df84aae8076811ee592e926e94d341b82e7bc1be359718f83017",
        "model.safetensors": "2100142f31627531497850659dcb3821c99d5e71c08a8e01a98e4b11ef32a199",
    }
}


class CheckpointMismatch(RuntimeError):
    pass


def verify_snapshot(local: Path, revision: str) -> dict[str, str]:
    from se363_nlp_core.io import sha256_file

    pins = PINNED_FILES.get(revision)
    if pins is None:
        raise CheckpointMismatch(f"no pinned file digests for GLiNER revision {revision}")
    got = {name: sha256_file(local / name) for name in pins}
    bad = sorted(n for n in pins if got[n] != pins[n])
    if bad:
        raise CheckpointMismatch(f"GLiNER files differ from the released checkpoint: {bad}")
    return got


def load_gliner(repo: str, revision: str, device: torch.device, cache_dir: str | None = None) -> Any:
    """The pinned GLiNER snapshot (safetensors weights only). Its encoder tokenizer comes from the backbone
    named in ``gliner_config.json`` (``microsoft/mdeberta-v3-base``), resolved through the same HF cache."""
    from gliner import GLiNER
    from huggingface_hub import snapshot_download

    local = snapshot_download(repo, revision=revision, allow_patterns=GLINER_FILES, cache_dir=cache_dir)
    digests = verify_snapshot(Path(local), revision)
    model = GLiNER.from_pretrained(local, map_location=str(device), local_files_only=False)
    model.se363_checkpoint = {"repo": repo, "revision": revision, "files_sha256": digests, "verified": True}
    return model.to(device)


class GlinerRecipe:
    def __init__(
        self,
        model: Any,
        dataset: Dataset,
        train_docs: list[FieldDoc],
        dev_docs: list[FieldDoc],
        dev_ids: Sequence[str],
        prompt_labels: Mapping[str, str],
        threshold: float,
        device: torch.device,
        batch_size: int,
        eval_batch_size: int,
        overlap_words: int,
        max_words: int | None = None,
        subword_limit: int | None = None,
    ) -> None:
        self.model = model
        self.dataset = dataset
        self.device = device
        self.prompt_labels = dict(prompt_labels)
        self.label_of = {v: k for k, v in self.prompt_labels.items()}
        self.threshold = float(threshold)
        self.batch_size, self.eval_batch_size = batch_size, eval_batch_size
        cfg = model.config
        self.max_width = int(cfg.max_width)
        self.max_words = int(max_words or cfg.max_len)
        tok = model.data_processor.transformer_tokenizer
        self.tokenizer = tok
        limit = int(subword_limit or min(int(getattr(tok, "model_max_length", 512)), 512))
        prompt = sum(len(tok(x, add_special_tokens=False)["input_ids"]) + 1 for x in self.prompt_labels.values()) + 1
        self.subword_budget = limit - prompt - 2  # [CLS] ... [SEP]
        self.overlap = int(overlap_words)
        self._cost: dict[str, int] = {}
        self.train_docs, self.dev_docs, self.dev_ids = train_docs, dev_docs, list(dev_ids)
        self.stats: Counter = Counter()

    # ------------------------------------------------------------------ windows
    def cost(self, form: str) -> int:
        c = self._cost.get(form)
        if c is None:
            c = max(1, len(self.tokenizer(form, add_special_tokens=False)["input_ids"]))
            self._cost[form] = c
        return c

    def windows(self, doc: FieldDoc) -> list[Window]:
        return plan_windows([self.cost(w.form) for w in doc.words], self.subword_budget, self.overlap, self.max_words)

    def window_report(self, docs: Sequence[FieldDoc]) -> dict[str, Any]:
        ws = [self.windows(d) for d in docs]
        return {
            "documents": len(docs),
            "windows": sum(len(w) for w in ws),
            "multi_window_documents": sum(1 for w in ws if len(w) > 1),
            "max_words_per_window": self.max_words,
            "subword_budget_per_window": self.subword_budget,
            "overlap_words": self.overlap,
        }

    # ------------------------------------------------------------------ inference
    def predict(
        self, ids: Sequence[str], docs: Sequence[FieldDoc], threshold: float | None = None
    ) -> dict[str, dict[str, Any]]:
        threshold = self.threshold if threshold is None else threshold
        self.model.eval()
        jobs: list[tuple[int, int, Window, str]] = []  # (doc, window index, window, text)
        plans: dict[int, list[Window]] = {}
        for d, doc in enumerate(docs):
            if not doc.words:
                continue
            plans[d] = self.windows(doc)
            for k, w in enumerate(plans[d]):
                a, b = doc.words[w.start].start, doc.words[w.end - 1].end
                jobs.append((d, k, w, doc.text[a:b]))
        labels = list(self.prompt_labels.values())
        results: list[list[dict[str, Any]]] = []
        with warnings.catch_warnings():
            warnings.filterwarnings("error", message=".*truncated.*")
            for i in range(0, len(jobs), self.eval_batch_size):
                batch = jobs[i : i + self.eval_batch_size]
                results.extend(
                    self.model.inference(
                        [t for *_, t in batch],
                        labels,
                        flat_ner=True,
                        threshold=threshold,
                        batch_size=self.eval_batch_size,
                    )
                )
        owners = {d: owner_windows(ws, len(docs[d].words)) for d, ws in plans.items()}
        mentions: dict[str, list[EntityMention]] = {aid: [] for aid in ids}
        counts = Counter()
        for (d, k, w, _), ents in zip(jobs, results, strict=True):
            doc = docs[d]
            base = doc.words[w.start].start
            starts = {x.start: i for i, x in enumerate(doc.words)}
            for ent in ents:
                counts["returned"] += 1
                s, e = base + int(ent["start"]), base + int(ent["end"])
                i = starts.get(s)
                if i is None or doc.text[s:e] != ent["text"]:
                    counts["off_word_boundary"] += 1
                    continue
                if owners[d][i] != k:
                    counts["dropped_not_owner_window"] += 1
                    continue
                mentions[doc.article_id].append(
                    EntityMention(doc.field, s, e, self.label_of[ent["label"]], doc.text[s:e])
                )
        out = {}
        for aid in ids:
            merged, dropped = merge_mentions(mentions[aid])
            counts["overlap_dropped_in_merge"] += dropped
            out[aid] = {
                "article_id": aid,
                "status": "ok",
                "entities": [
                    m.to_dict() for m in sorted(merged, key=lambda m: (FIELDS.index(m.field), m.start, m.end))
                ],
                "alignment": {"returned": len(mentions[aid])},
            }
        self.stats = counts
        return out

    def predict_dev(self) -> dict[str, dict[str, Any]]:
        return self.predict(self.dev_ids, self.dev_docs)

    # ------------------------------------------------------------------ training (A06)
    def prepare_training(self) -> dict[str, Any]:
        tw = {d: self.windows(doc) for d, doc in enumerate(self.train_docs)}
        dw = {d: self.windows(doc) for d, doc in enumerate(self.dev_docs)}
        self.train_examples, train_rep = window_examples(
            self.dataset, self.train_docs, tw, self.prompt_labels, self.max_width
        )
        self.dev_examples, dev_rep = window_examples(
            self.dataset, self.dev_docs, dw, self.prompt_labels, self.max_width
        )
        self.train_examples = [x for x in self.train_examples if x["tokenized_text"]]
        self.dev_examples = [x for x in self.dev_examples if x["tokenized_text"]]
        self.collator = self.model._create_data_collator()
        return {"train": train_rep, "dev": dev_rep}

    def _batch(self, examples: Sequence[dict[str, Any]]) -> dict[str, Any]:
        clean = [{k: v for k, v in x.items() if not k.startswith("_")} for x in examples]
        batch = self.collator(clean)
        return {k: (v.to(self.device) if torch.is_tensor(v) else v) for k, v in batch.items()}

    def param_groups(self, cfg: TrainConfig) -> list[dict[str, Any]]:
        encoder, others = [], []
        for name, p in self.model.named_parameters():
            if p.requires_grad:
                (encoder if "token_rep_layer" in name else others).append(p)
        return [
            {"params": encoder, "lr": cfg.lr, "name": "encoder"},
            {"params": others, "lr": cfg.head_lr or cfg.lr, "name": "span_and_prompt_layers"},
        ]

    def train_batches(self, epoch: int, rng: random.Random) -> list[list[dict[str, Any]]]:
        order = list(self.train_examples)
        rng.shuffle(order)
        return [order[i : i + self.batch_size] for i in range(0, len(order), self.batch_size)]

    def loss(self, batch: Sequence[dict[str, Any]]) -> torch.Tensor:
        out = self.model(**self._batch(batch))
        return out.loss if hasattr(out, "loss") else out["loss"]

    def val_batches(self) -> list[list[dict[str, Any]]]:
        ex = self.dev_examples
        return [ex[i : i + self.eval_batch_size] for i in range(0, len(ex), self.eval_batch_size)]

    def preflight_step(self) -> Any:
        longest = sorted(self.train_examples, key=lambda x: -sum(self.cost(t) for t in x["tokenized_text"]))[
            : self.batch_size
        ]

        def step() -> None:
            self.model.train()
            self.model.zero_grad(set_to_none=True)
            self.loss(longest).backward()
            self.model.zero_grad(set_to_none=True)

        return step
