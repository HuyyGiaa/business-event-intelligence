"""A0 error analysis built on the stored eval-v3 outputs (error records and predictions).

Every reference mention and every predicted mention gets exactly one status, taken from the evaluator's own
error records, so mention-level tables reproduce the stored strict TP/FP/FN:

- reference side: ``tp`` or a missing category (``label``, ``boundary``, ``label_and_boundary``, ``no_overlap``);
- prediction side: ``tp`` or a spurious category (same four values).

These categories are mutually exclusive within a side. ``ungrounded`` (model strings that never aligned to the
text) and ``duplicates`` are counted separately: they never become predicted mentions, so they are neither FP
nor part of the four categories. A failed article contributes all its reference mentions as missing.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from se363_baseline.evaluation import prf

from advanced_eda.data import Context
from advanced_eda.dataset import frequency_bucket, normalize_form, word_count

KEY = ("field", "start", "end", "label")
CATEGORIES = ("label", "boundary", "label_and_boundary", "no_overlap")


def _key(item: Mapping[str, Any]) -> tuple[str, int, int, str]:
    return (str(item["field"]), int(item["start"]), int(item["end"]), str(item["label"]))


def mention_tables(
    ctx: Context,
    predictions: Mapping[str, Mapping[str, Any]],
    errors: Sequence[Mapping[str, Any]],
    ids: Sequence[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(reference mentions with status, predicted mentions with status)."""
    missing = {(e["article_id"], *_key(e)): e["category"] for e in errors if e["side"] == "missing"}
    spurious = {(e["article_id"], *_key(e)): e["category"] for e in errors if e["side"] == "spurious"}
    ref_rows, pred_rows = [], []
    for article_id in ids:
        for m in ctx.references[article_id].entities:
            k = (article_id, *m.key())
            ref_rows.append(
                {
                    "article_id": article_id,
                    "field": m.field,
                    "start": m.start,
                    "end": m.end,
                    "label": m.label,
                    "text": m.text,
                    "status": missing.get(k, "tp"),
                }
            )
        pred = predictions[article_id]
        if pred.get("status") != "ok":
            continue  # failed articles: predictions are not scored (references count as missing)
        seen = set()
        for p in pred.get("entities", []):
            k = (article_id, *_key(p))
            if k in seen:
                continue
            seen.add(k)
            pred_rows.append(
                {
                    "article_id": article_id,
                    "field": p["field"],
                    "start": int(p["start"]),
                    "end": int(p["end"]),
                    "label": p["label"],
                    "text": p["text"],
                    "status": spurious.get(k, "tp"),
                }
            )
    columns = ["article_id", "field", "start", "end", "label", "text", "status"]
    ref, pred = pd.DataFrame(ref_rows, columns=columns), pd.DataFrame(pred_rows, columns=columns)
    for frame in (ref, pred):
        frame["form"] = frame["text"].map(normalize_form)
        frame["span_chars"] = frame["end"] - frame["start"]
        frame["span_words"] = frame["text"].map(word_count)
    return ref, pred


def add_features(
    mentions: pd.DataFrame,
    articles: pd.DataFrame,
    train_freq: Mapping[tuple[str, str], int],
) -> pd.DataFrame:
    """Join article attributes and Train surface-form frequency (same form and label)."""
    out = mentions.merge(articles, on="article_id", how="left", validate="many_to_one")
    out["train_freq"] = [train_freq.get((f, lab), 0) for f, lab in zip(out["form"], out["label"], strict=True)]
    out["train_freq_bucket"] = out["train_freq"].map(frequency_bucket)
    out["seen_in_train"] = out["train_freq"] > 0
    return out


def slice_prf(ref: pd.DataFrame, pred: pd.DataFrame, by: str, order: Sequence[Any] | None = None) -> pd.DataFrame:
    """Strict P/R/F1 per value of ``by`` (recall from reference rows, precision from predicted rows) with
    support. For a mention attribute (span length, Train frequency) the attribute of a predicted mention is
    computed from the prediction itself, so precision and recall describe different populations."""
    tp_r = ref[ref["status"] == "tp"].groupby(by, observed=True).size()
    fn = ref[ref["status"] != "tp"].groupby(by, observed=True).size()
    tp_p = pred[pred["status"] == "tp"].groupby(by, observed=True).size()
    fp = pred[pred["status"] != "tp"].groupby(by, observed=True).size()
    keys = order if order is not None else sorted(set(ref[by].dropna()) | set(pred[by].dropna()), key=str)
    rows = []
    for k in keys:
        a, b = int(tp_r.get(k, 0)), int(fn.get(k, 0))
        c, d = int(tp_p.get(k, 0)), int(fp.get(k, 0))
        recall = a / (a + b) if a + b else np.nan
        precision = c / (c + d) if c + d else np.nan
        f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else np.nan
        rows.append(
            {
                by: k,
                "reference_support": a + b,
                "predicted": c + d,
                "recall": recall,
                "precision": precision,
                "f1": f1,
            }
        )
    return pd.DataFrame(rows)


def form_omission(ref: pd.DataFrame, pred: pd.DataFrame) -> pd.DataFrame:
    """Per article and reference (form, label): was the form predicted at all with that label?

    ``omitted`` = no predicted mention in the article has the same normalized form and label. Because the
    pipeline labels every occurrence of a listed string, omitting one form costs all its occurrences."""
    predicted = set(zip(pred["article_id"], pred["form"], pred["label"], strict=True))
    grouped = ref.groupby(["article_id", "form", "label"]).agg(
        mentions=("status", "size"), tp=("status", lambda s: int((s == "tp").sum()))
    )
    grouped = grouped.reset_index()
    grouped["omitted"] = [
        (a, f, lab) not in predicted
        for a, f, lab in zip(grouped["article_id"], grouped["form"], grouped["label"], strict=True)
    ]
    return grouped


def recompute_from_tables(ref: pd.DataFrame, pred: pd.DataFrame) -> dict[str, Any]:
    tp = int((ref["status"] == "tp").sum())
    return prf(tp, int((pred["status"] != "tp").sum()), int((ref["status"] != "tp").sum()))


def sample_cases(frame: pd.DataFrame, strata: Sequence[str], per_stratum: int, seed: int) -> pd.DataFrame:
    """Deterministic stratified sample: up to ``per_stratum`` rows from each combination of ``strata``."""
    parts = []
    for _, group in frame.groupby(list(strata), observed=True, sort=True):
        parts.append(group.sample(n=min(per_stratum, len(group)), random_state=seed))
    return pd.concat(parts).reset_index(drop=True) if parts else frame.iloc[0:0]


def excerpt(text: str, start: int, end: int, width: int = 90) -> str:
    """Context window with the span bracketed: ``…left [[span]] right…``."""
    left = max(0, start - width)
    right = min(len(text), end + width)
    return (
        ("…" if left > 0 else "")
        + text[left:start].replace("\n", " ")
        + "[["
        + text[start:end]
        + "]]"
        + text[end:right].replace("\n", " ")
        + ("…" if right < len(text) else "")
    )


def nearest_other_side(row: Mapping[str, Any], others: pd.DataFrame) -> str:
    """Overlapping mentions of the other side in the same article field, as ``text [LABEL]``."""
    sub = others[(others["article_id"] == row["article_id"]) & (others["field"] == row["field"])]
    hits = sub[(sub["start"] < row["end"]) & (row["start"] < sub["end"])]
    return " | ".join(f"{t} [{lab}]" for t, lab in zip(hits["text"], hits["label"], strict=True))


def confusion_counts(ref: pd.DataFrame, pred: pd.DataFrame) -> pd.DataFrame:
    """Reference label x predicted label on identical spans (strict label errors)."""
    left = ref.set_index(["article_id", "field", "start", "end"])["label"]
    right = pred.set_index(["article_id", "field", "start", "end"])["label"]
    joined = pd.concat([left.rename("reference"), right.rename("predicted")], axis=1, join="inner")
    return joined[joined["reference"] != joined["predicted"]].value_counts().rename("count").reset_index()


def chunk_window_losses(ref: pd.DataFrame, raw_rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    """Reference clean_content mentions that no successful chunk window fully contains (inference coverage)."""
    windows = defaultdict(list)
    for r in raw_rows:
        if not r.get("error") and r.get("finish_reason") == "stop":
            windows[r["article_id"]].append((int(r["chunk_start"]), int(r["chunk_end"])))
    content = ref[ref["field"] == "clean_content"]
    outside = [
        not any(s <= a and b <= e for s, e in windows.get(art, []))
        for art, a, b in zip(content["article_id"], content["start"], content["end"], strict=True)
    ]
    return content[outside]


def status_counts(frame: pd.DataFrame, by: str) -> pd.DataFrame:
    return frame.groupby([by, "status"], observed=True).size().unstack(fill_value=0)


def counter_table(counter: Counter, name: str) -> pd.DataFrame:
    return pd.DataFrame(counter.most_common(), columns=[name, "count"])


def case_pool(
    ctx: Context,
    ref: pd.DataFrame,
    pred: pd.DataFrame,
    errors: Sequence[Mapping[str, Any]],
    seed: int,
) -> pd.DataFrame:
    """Deterministic qualitative sample covering every (side, label, category) error stratum: two cases from
    each ``no_overlap`` stratum, one from every other stratum, plus one ungrounded string per label.
    ``case_id`` is stable, so manual reviews can be joined back."""
    sources = {i: ctx.articles[i].source for i in ctx.articles}
    miss = ref[ref["status"] != "tp"].assign(side="missing", category=lambda d: d["status"])
    spur = pred[pred["status"] != "tp"].assign(side="spurious", category=lambda d: d["status"])
    parts = []
    for frame, others in ((miss, pred), (spur, ref)):
        for (_label, category), group in frame.groupby(["label", "category"], sort=True):
            n = 2 if category == "no_overlap" else 1
            chosen = group.sample(n=min(n, len(group)), random_state=seed)
            chosen = chosen.assign(other_side=[nearest_other_side(r, others) for _, r in chosen.iterrows()])
            parts.append(chosen)
    cases = pd.concat(parts, ignore_index=True)
    cases["excerpt"] = [
        excerpt(ctx.articles[a].text(f), s, e)
        for a, f, s, e in zip(cases["article_id"], cases["field"], cases["start"], cases["end"], strict=True)
    ]
    ung = pd.DataFrame([e for e in errors if e["side"] == "ungrounded"])
    if not ung.empty:
        ung = pd.concat(
            [g.sample(n=1, random_state=seed) for _, g in ung.groupby("label", sort=True)], ignore_index=True
        )
        ung = ung.assign(
            side="ungrounded",
            category="unaligned",
            start=-1,
            end=-1,
            other_side="",
            excerpt="(string not found in the article field)",
        )
        cases = pd.concat([cases, ung[[c for c in cases.columns if c in ung.columns]]], ignore_index=True)
    cases["source"] = cases["article_id"].map(sources)
    cases["case_id"] = [
        f"A0-{s[:3]}-{a[:8]}-{f}-{st}-{en}-{lab}"
        for s, a, f, st, en, lab in zip(
            cases["side"],
            cases["article_id"],
            cases["field"],
            cases["start"],
            cases["end"],
            cases["label"],
            strict=True,
        )
    ]
    return cases[["case_id", "article_id", "source", "side", "label", "category", "text", "other_side", "excerpt"]]


def alias_recoverable(ref: pd.DataFrame, pred: pd.DataFrame, label: str = "PERSON") -> pd.Series:
    """For each reference mention of ``label``: True when it is missed and its form equals the trailing
    word(s) of a longer form the model predicted with the same label in the same article (e.g. ``buffett`` vs
    ``warren buffett``). Such misses are recoverable by adding name variants of predicted forms."""
    predicted: dict[str, set[tuple[str, ...]]] = defaultdict(set)
    for a, f in zip(
        pred.loc[pred["label"] == label, "article_id"], pred.loc[pred["label"] == label, "form"], strict=True
    ):
        predicted[a].add(tuple(f.split()))
    out = []
    for a, f, lab, status in zip(ref["article_id"], ref["form"], ref["label"], ref["status"], strict=True):
        words = tuple(f.split())
        out.append(
            lab == label
            and status != "tp"
            and any(len(p) > len(words) and p[-len(words) :] == words for p in predicted.get(a, ()))
        )
    return pd.Series(out, index=ref.index, name="alias_recoverable")


MONEY_CURRENCY = re.compile(
    r"đồng|usd|eur|euro|\$|won|yên|yen|vnd|vnđ|ndt|nhân dân tệ|bảng|baht|đô|ringgit|rupee", re.I
)
PUBLIC_BODY = re.compile(
    r"^(bộ|ubnd|ủy ban|uỷ ban|sở|cục|tổng cục|chính phủ|quốc hội|đảng|hđnd|ngân hàng nhà nước|nhnn|fed|ecb|pboc|"
    r"hiệp hội|hội|liên đoàn|vcci|tòa án|viện|kho bạc|thủ tướng)\b|index$|vn-index",
    re.I,
)


def money_kind(text: str) -> str:
    """Coarse kind of a MONEY-labelled string: ``percent``, ``currency_amount`` or ``other_quantity``."""
    if "%" in text or "điểm cơ bản" in text.lower():
        return "percent"
    return "currency_amount" if MONEY_CURRENCY.search(text) else "other_quantity"


def is_public_body_or_index(text: str) -> bool:
    """Heuristic: public bodies, associations and market indices (excluded from COMPANY/LOCATION)."""
    return bool(PUBLIC_BODY.search(text.strip()))
