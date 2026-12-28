"""B05: ViT5-base full fine-tuning (encoder-decoder, all weights trained) on document -> JSON.

* Inputs up to 4,096 tokens (full document) with dynamic padding: batches are formed from examples of similar
  length under a token budget (``batch_tokens``: padded source + target tokens), batch order shuffled per
  epoch; no fixed padding to 4,096.
* Extended tokenizer (D2): embedding rows of the added characters start at the mean embedding.
* Loss: token cross-entropy on the target (padding labelled -100). Greedy decoding at inference."""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch

from se363_experiment_b.vit5_tokenizer import EOS_ID, PAD_ID


def load_model(
    path: str | Path, vocab_size: int, gradient_checkpointing: bool, random_init_overrides: dict[str, Any] | None = None
) -> Any:
    from transformers import AutoConfig, T5ForConditionalGeneration

    if random_init_overrides is not None:  # CPU smoke test: random weights of a tiny T5 of the same family
        cfg = AutoConfig.from_pretrained(path)
        for k, v in random_init_overrides.items():
            setattr(cfg, k, v)
        model = T5ForConditionalGeneration(cfg)
    else:
        model = T5ForConditionalGeneration.from_pretrained(path, dtype=torch.float32)
    old = model.get_input_embeddings().weight.shape[0]
    if vocab_size > old:
        mean = model.get_input_embeddings().weight.detach().mean(0)
        model.resize_token_embeddings(vocab_size)
        with torch.no_grad():
            model.get_input_embeddings().weight[old:] = mean
            out = model.get_output_embeddings()
            if out is not None and out.weight.data_ptr() != model.get_input_embeddings().weight.data_ptr():
                out.weight[old:] = out.weight[:old].mean(0)
    if gradient_checkpointing:
        model.gradient_checkpointing_enable()
    model.config.use_cache = False
    return model


def length_batches(examples: Sequence[dict[str, Any]], batch_tokens: int, rng: random.Random | None) -> list[list[int]]:
    """Indices grouped by length under ``batch_tokens`` = batch size x (longest source + longest target)."""
    order = list(range(len(examples)))
    if rng is not None:
        rng.shuffle(order)  # random tie order between equal lengths
    order.sort(key=lambda i: len(examples[i]["source_ids"]))
    batches, current, s_max, t_max = [], [], 0, 0
    for i in order:
        s = len(examples[i]["source_ids"])
        t = len(examples[i].get("target_ids", ()))
        ns, nt = max(s_max, s), max(t_max, t)
        if current and (len(current) + 1) * (ns + nt) > batch_tokens:
            batches.append(current)
            current, ns, nt = [], s, t
        current.append(i)
        s_max, t_max = ns, nt
    if current:
        batches.append(current)
    if rng is not None:
        rng.shuffle(batches)
    return batches


class Vit5Recipe:
    def __init__(
        self,
        model: Any,
        train: list[dict[str, Any]],
        val: list[dict[str, Any]],
        device: torch.device,
        batch_tokens: int,
    ) -> None:
        self.model, self.train, self.val, self.device, self.batch_tokens = (
            model.to(device),
            train,
            val,
            device,
            batch_tokens,
        )
        longest = max((len(e["source_ids"]) + len(e["target_ids"]) for e in train), default=0)
        if longest > batch_tokens:
            raise ValueError(f"batch_tokens {batch_tokens} < longest example {longest}")

    def _tensors(self, examples: Sequence[dict[str, Any]]) -> dict[str, torch.Tensor]:
        ns = max(len(e["source_ids"]) for e in examples)
        nt = max(len(e["target_ids"]) for e in examples)
        ids = [e["source_ids"] + [PAD_ID] * (ns - len(e["source_ids"])) for e in examples]
        mask = [[1] * len(e["source_ids"]) + [0] * (ns - len(e["source_ids"])) for e in examples]
        labels = [e["target_ids"] + [-100] * (nt - len(e["target_ids"])) for e in examples]
        t = {"input_ids": ids, "attention_mask": mask, "labels": labels}
        return {k: torch.tensor(v, device=self.device) for k, v in t.items()}

    def param_groups(self, cfg: Any) -> list[dict[str, Any]]:
        return [{"params": [p for p in self.model.parameters() if p.requires_grad], "lr": cfg.lr}]

    def train_batches(self, epoch: int, rng: random.Random) -> list[list[dict[str, Any]]]:
        return [[self.train[i] for i in b] for b in length_batches(self.train, self.batch_tokens, rng)]

    def val_batches(self) -> list[list[dict[str, Any]]]:
        return [[self.val[i] for i in b] for b in length_batches(self.val, self.batch_tokens, None)]

    def batch_weight(self, batch: Sequence[dict[str, Any]]) -> int:
        return sum(len(e["target_ids"]) for e in batch)

    def loss(self, batch: Sequence[dict[str, Any]]) -> torch.Tensor:
        return self.model(**self._tensors(batch)).loss

    def checkpoint_state(self) -> dict[str, Any]:
        return {k: v.detach().cpu().clone() for k, v in self.model.state_dict().items()}

    def load_checkpoint_state(self, state: dict[str, Any]) -> None:
        self.model.load_state_dict(state)

    def heaviest_batches(self) -> dict[str, list[dict[str, Any]]]:
        """The batches of an epoch that need the most memory: most padded tokens, longest source (encoder
        attention), longest target (decoder + cross attention)."""
        batches = length_batches(self.train, self.batch_tokens, None)

        def src(b: list[int]) -> int:
            return max(len(self.train[i]["source_ids"]) for i in b)

        def tgt(b: list[int]) -> int:
            return max(len(self.train[i]["target_ids"]) for i in b)

        picks = {
            "max_padded_tokens": max(batches, key=lambda b: len(b) * (src(b) + tgt(b))),
            "longest_source": max(batches, key=lambda b: (src(b), len(b))),
            "longest_target": max(batches, key=lambda b: (tgt(b), len(b))),
        }
        return {k: [self.train[i] for i in b] for k, b in picks.items()}

    def preflight_step(self, bf16: bool = True) -> Any:
        """Forward + backward + AdamW step (bf16 autocast, as in training) on each heaviest batch. The optimizer
        has lr 0 (and is discarded) so the weights do not change, but its two moment buffers are allocated."""
        from se363_experiment_a import gpu

        heavy = self.heaviest_batches()

        def step() -> None:
            self.model.train()
            opt = torch.optim.AdamW(self.model.parameters(), lr=0.0, weight_decay=0.0)
            for batch in heavy.values():
                opt.zero_grad(set_to_none=True)
                with gpu.autocast(self.device, bf16):
                    loss = self.loss(batch)
                if not torch.isfinite(loss):
                    raise FloatingPointError("non-finite loss in the memory preflight")
                loss.backward()
                opt.step()
            opt.zero_grad(set_to_none=True)
            del opt

        return step

    @torch.no_grad()
    def generate(
        self, examples: Sequence[dict[str, Any]], max_new_tokens: int, batch_tokens: int
    ) -> list[dict[str, Any]]:
        """Greedy decoding (``num_beams`` 1); returns token ids and whether the output hit the budget."""
        self.model.eval()
        self.model.config.use_cache = True
        out: list[dict[str, Any]] = [{} for _ in examples]
        for b in length_batches([{**e, "target_ids": [0] * max_new_tokens} for e in examples], batch_tokens, None):
            batch = [examples[i] for i in b]
            ns = max(len(e["source_ids"]) for e in batch)
            ids = torch.tensor(
                [e["source_ids"] + [PAD_ID] * (ns - len(e["source_ids"])) for e in batch], device=self.device
            )
            mask = (ids != PAD_ID).long()
            gen = self.model.generate(
                input_ids=ids,
                attention_mask=mask,
                max_new_tokens=max_new_tokens,
                num_beams=1,
                do_sample=False,
                eos_token_id=EOS_ID,
                pad_token_id=PAD_ID,
                decoder_start_token_id=PAD_ID,
            )
            for i, row in zip(b, gen.tolist(), strict=True):
                toks = row[1:]  # drop the decoder start token
                finished = EOS_ID in toks
                out[i] = {"ids": toks[: toks.index(EOS_ID)] if finished else toks, "finished": finished}
        self.model.config.use_cache = False
        return out
