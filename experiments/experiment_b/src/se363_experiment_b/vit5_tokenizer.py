"""ViT5-base tokenizer for B05, extended with the characters it cannot represent (decision D2).

The released tokenizer maps ``{ }`` (needed for the JSON target), Vietnamese typographic quotes and dashes,
and a few currency signs to ``<unk>``. We add exactly the characters of the Train text and Train targets
that encode to ``<unk>`` as new tokens (embedding rows initialised to the mean embedding) and use the
Metaspace ``prepend_scheme="first"`` pre-tokenizer/decoder, so that text after an added token is not given an
extra leading space (with the released ``always`` scheme, ``“ABC”`` decodes as ``“ ABC”``). Text without added
characters tokenises exactly as with the released tokenizer (checked in the audit).

The normaliser of the released tokenizer is kept: it rewrites some characters (``…`` -> ``...``, newline ->
space). Such excerpts cannot round-trip; they are counted by :func:`roundtrip_audit` and are **not** repaired
after generation (no rewriting of evidence from the source article)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import Article, ArticleAnnotation
from se363_nlp_core.evidence import ground_excerpt
from tokenizers import AddedToken, Tokenizer, decoders, pre_tokenizers

PAD_ID, EOS_ID, UNK_ID = 0, 1, 2
SPECIAL = ["<pad>", "</s>", "<unk>"]


def released(path: Path) -> Tokenizer:
    return Tokenizer.from_file(str(Path(path) / "tokenizer.json"))


def unk_characters(tokenizer: Tokenizer, texts: Iterable[str]) -> Counter:
    """Characters whose own encoding contains ``<unk>``, with their frequency in ``texts``."""
    freq = Counter(ch for text in texts for ch in text if not ch.isspace())
    out = Counter()
    for ch, n in freq.items():
        if UNK_ID in tokenizer.encode(ch, add_special_tokens=False).ids:
            out[ch] = n
    return out


def extended(path: Path, added: Sequence[str]) -> Tokenizer:
    tok = released(path)
    tok.pre_tokenizer = pre_tokenizers.Metaspace(replacement="▁", prepend_scheme="first")
    tok.decoder = decoders.Metaspace(replacement="▁", prepend_scheme="first")
    tok.add_special_tokens(SPECIAL)
    tok.add_tokens([AddedToken(ch, normalized=True) for ch in added])
    return tok


BASE_VOCAB = 36096  # released ViT5 vocabulary (ids 36000-36095 are the pretrained <extra_id_95..0> sentinels)
ID_MAP_FILE = "token_id_map.json"


def sentinel_id(k: int) -> int:
    return BASE_VOCAB - 1 - k  # <extra_id_k>


class _Ids:
    def __init__(self, ids: list[int]) -> None:
        self.ids = ids


class SentinelTokenizer:
    """B05-R repair of D2 (post-hoc, after the B05 Dev result): the added characters keep their text and their
    segmentation (the extended tokenizer above), but the model sees each one as a distinct **pretrained**
    sentinel token ``<extra_id_k>`` instead of a new embedding row (B05: 22 identical mean rows that AdamW at lr
    1e-4 cannot separate, so ``{`` was never generated). The map is a bijection on ids; the model vocabulary stays
    the released 36,096 (no resize). Sentinels never come from text (the literal string does not encode to them).
    """

    def __init__(self, tok: Tokenizer, n_added: int) -> None:
        if n_added > 96:
            raise ValueError("more added characters than ViT5 sentinels")
        self.tok = tok
        self.to_model = {BASE_VOCAB + j: sentinel_id(j) for j in range(n_added)}
        self.to_text = {v: k for k, v in self.to_model.items()}
        for k in self.to_model:
            if tok.id_to_token(k) is None:
                raise ValueError(f"extended tokenizer has no id {k}")

    def encode(self, text: str, add_special_tokens: bool = True) -> _Ids:
        ids = self.tok.encode(text, add_special_tokens=add_special_tokens).ids
        if any(BASE_VOCAB - 96 <= i < BASE_VOCAB for i in ids):
            raise ValueError("text encoded to a sentinel id: cannot be distinguished from an added character")
        return _Ids([self.to_model.get(i, i) for i in ids])

    def decode(self, ids: Sequence[int], skip_special_tokens: bool = True) -> str:
        return self.tok.decode([self.to_text.get(i, i) for i in ids], skip_special_tokens=skip_special_tokens)

    def get_vocab_size(self) -> int:
        return BASE_VOCAB

    def token_to_id(self, token: str) -> int | None:
        i = self.tok.token_to_id(token)
        return None if i is None else self.to_model.get(i, i)

    def id_to_token(self, i: int) -> str | None:
        return self.tok.id_to_token(self.to_text.get(i, i))

    def get_added_tokens_decoder(self) -> Any:
        return self.tok.get_added_tokens_decoder()

    def id_map(self) -> dict[str, Any]:
        return {
            "kind": "se363-vit5-sentinel-map",
            "base_vocab": BASE_VOCAB,
            "map": {
                self.tok.id_to_token(k): {
                    "tokenizer_id": k,
                    "model_id": v,
                    "sentinel": f"<extra_id_{BASE_VOCAB - 1 - v}>",
                }
                for k, v in self.to_model.items()
            },
        }

    def save(self, path: str) -> None:
        self.tok.save(path)
        (Path(path).parent / ID_MAP_FILE).write_text(
            json.dumps(self.id_map(), ensure_ascii=False, indent=1) + "\n", "utf-8"
        )


def for_model(path: Path, added: Sequence[str], added_token_ids: str = "new_rows") -> Any:
    """Tokenizer of a B05 configuration: ``new_rows`` (D2, B05) or ``sentinel`` (D2-R, B05-R)."""
    tok = extended(path, added)
    if added_token_ids == "new_rows":
        return tok
    if added_token_ids == "sentinel":
        return SentinelTokenizer(tok, len(added))
    raise ValueError(f"unknown added_token_ids {added_token_ids!r}")


def load_saved(directory: Path) -> Any:
    """Tokenizer of an exported B05/B05-R artifact (``tokenizer.json`` [+ ``token_id_map.json``])."""
    directory = Path(directory)
    tok = Tokenizer.from_file(str(directory / "tokenizer.json"))
    if not (directory / ID_MAP_FILE).exists():
        return tok
    rec = json.loads((directory / ID_MAP_FILE).read_text(encoding="utf-8"))
    wrapped = SentinelTokenizer(tok, len(rec["map"]))
    want = {v["tokenizer_id"]: v["model_id"] for v in rec["map"].values()}
    if wrapped.to_model != want:
        raise ValueError("token_id_map.json does not match the sentinel map")
    return wrapped


def encode(tok: Tokenizer, text: str) -> list[int]:
    return tok.encode(text).ids  # ends with </s>


def decode(tok: Tokenizer, ids: Sequence[int]) -> str:
    return tok.decode([i for i in ids if i not in (PAD_ID, EOS_ID)], skip_special_tokens=True)


def roundtrip_audit(
    base: Tokenizer,
    tok: Tokenizer,
    articles: Mapping[str, Article],
    references: Mapping[str, ArticleAnnotation],
    ids: Sequence[str],
    target_fn: Any,
) -> dict[str, Any]:
    """Encode/decode every Train input and target: exact round trip, JSON validity, participants and
    evidence equality, and whether decoded evidence still grounds in the article."""
    c = Counter()
    examples: list[dict[str, Any]] = []
    for aid in ids:
        art, ref = articles[aid], references[aid]
        text = f"{art.title}\n{art.clean_content}"
        c["inputs"] += 1
        ids_ext = tok.encode(text).ids
        c["input_unk_tokens"] += ids_ext.count(UNK_ID)
        c["input_unk_tokens_released"] += base.encode(text).ids.count(UNK_ID)
        c["input_exact_roundtrip"] += decode(tok, ids_ext) == text
        c["input_roundtrip_equal_up_to_whitespace"] += " ".join(decode(tok, ids_ext).split()) == " ".join(text.split())
        target = target_fn(ref)
        c["targets"] += 1
        t_ids = tok.encode(target).ids
        c["target_unk_tokens"] += t_ids.count(UNK_ID)
        back = decode(tok, t_ids)
        c["target_exact_roundtrip"] += back == target
        try:
            parsed = json.loads(back)
            c["target_json_valid"] += 1
        except json.JSONDecodeError:
            examples.append({"article_id": aid, "problem": "invalid JSON after round trip"})
            continue
        events_back = parsed.get("events", [])
        c["target_event_count_equal"] += len(events_back) == len(ref.events)
        for e_ref, e_back in zip(ref.events, events_back, strict=False):
            c["events"] += 1
            c["event_type_equal"] += e_back.get("event_type") == e_ref.event_type
            c["participants_equal"] += list(e_back.get("participants", [])) == list(e_ref.participants)
            for x_ref, x_back in zip(e_ref.evidence, e_back.get("evidence", []), strict=False):
                c["excerpts"] += 1
                c["excerpt_equal"] += x_back == x_ref
                grounded = ground_excerpt(art, x_back) is not None
                c["excerpt_grounded_after_roundtrip"] += grounded
                c["excerpt_grounded_reference"] += ground_excerpt(art, x_ref) is not None
                if x_back != x_ref and len(examples) < 40:
                    examples.append(
                        {
                            "article_id": aid,
                            "problem": "excerpt changed",
                            "grounded_after": grounded,
                            "changed_chars": sorted(set(x_ref) ^ set(x_back)),
                        }
                    )
            for p_ref, p_back in zip(e_ref.participants, e_back.get("participants", []), strict=False):
                c["participants"] += 1
                c["participant_equal"] += p_back == p_ref
    plain_same = 0
    plain_total = 0
    added = added_set(tok)
    for aid in ids:
        art = articles[aid]
        for para in art.clean_content.split("\n"):
            if para and not any(ch in para for ch in added):
                plain_total += 1
                plain_same += base.encode(para).ids == tok.encode(para).ids
    c["paragraphs_without_added_chars"] = plain_total
    c["paragraphs_tokenised_identically_to_released"] = plain_same
    return {"counts": dict(sorted(c.items())), "problem_examples_without_text": examples}


def added_set(tok: Tokenizer) -> set[str]:
    return {t.content for t in tok.get_added_tokens_decoder().values() if t.content not in SPECIAL}
