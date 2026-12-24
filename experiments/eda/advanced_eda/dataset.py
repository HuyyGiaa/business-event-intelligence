"""Article-, entity- and event-level tables of the annotated dataset, distribution statistics and
annotation-quality diagnostics. Diagnostics return *candidates*; whether a candidate is an error is
decided by reading it (see the notebooks), except for rule checks against the frozen guideline."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, Article, ArticleAnnotation
from se363_nlp_core.evidence import ground_excerpt

from advanced_eda.data import Context

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
LABELS = tuple(ENTITY_LABELS)
TYPES = tuple(EVENT_TYPES)

TokenCounter = Callable[[str], int]


def normalize_form(text: str) -> str:
    """Surface-form key: NFC, case-folded, single spaces, outer punctuation stripped.

    Two different keys are not claimed to be different entities (aliases, tickers and legal names of one
    company get different keys), and one key is not claimed to be one entity (homonyms)."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split()).strip(" .,;:()\"'")


def word_count(text: str) -> int:
    return len(text.split())


def qwen_token_counter(tokenizer_dir) -> TokenCounter | None:
    """Token counter of the pinned Qwen3 tokenizer (local files only), or None when unavailable."""
    try:
        from transformers import AutoTokenizer
    except ImportError:
        return None
    if not (tokenizer_dir / "tokenizer.json").exists():
        return None
    tok = AutoTokenizer.from_pretrained(str(tokenizer_dir), local_files_only=True)
    return lambda text: len(tok.encode(text, add_special_tokens=False))


def _published(value: str) -> pd.Timestamp | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:  # split files store naive local times
        parsed = parsed.replace(tzinfo=VN_TZ)
    return pd.Timestamp(parsed.astimezone(VN_TZ))


def article_frame(ctx: Context, count_tokens: TokenCounter | None = None) -> pd.DataFrame:
    rows = []
    for article_id, split in ctx.split_of.items():
        art = ctx.articles[article_id]
        ref = ctx.references[article_id]
        labels = Counter(m.label for m in ref.entities)
        types = Counter(e.event_type for e in ref.events)
        chars = len(art.clean_content)
        row = {
            "article_id": article_id,
            "split": split,
            "source": art.source,
            "group_id": ctx.meta[article_id].get("group_id"),
            "published_at": _published(art.published_at or ctx.meta[article_id].get("published_at", "")),
            "title_chars": len(art.title),
            "content_chars": chars,
            "content_words": word_count(art.clean_content),
            "tokens": count_tokens(f"{art.title}\n{art.clean_content}") if count_tokens else np.nan,
            "n_entities": len(ref.entities),
            "n_distinct_forms": len({(normalize_form(m.text), m.label) for m in ref.entities}),
            "n_events": len(ref.events),
            "entity_density": 1000 * len(ref.entities) / max(chars, 1),
            "event_density": 1000 * len(ref.events) / max(chars, 1),
        }
        row.update({f"n_{label}": labels.get(label, 0) for label in LABELS})
        row.update({f"ev_{t}": types.get(t, 0) for t in TYPES})
        rows.append(row)
    frame = pd.DataFrame(rows)
    frame["event_bucket"] = pd.cut(frame["n_events"], [-1, 0, 1, np.inf], labels=["0", "1", "≥2"])
    return frame


def entity_frame(ctx: Context) -> pd.DataFrame:
    rows = []
    for article_id, split in ctx.split_of.items():
        art = ctx.articles[article_id]
        for m in ctx.references[article_id].entities:
            rows.append(
                {
                    "article_id": article_id,
                    "split": split,
                    "source": art.source,
                    "field": m.field,
                    "start": m.start,
                    "end": m.end,
                    "label": m.label,
                    "text": m.text,
                    "form": normalize_form(m.text),
                    "span_chars": m.end - m.start,
                    "span_words": word_count(m.text),
                }
            )
    return pd.DataFrame(rows)


def event_frame(ctx: Context) -> pd.DataFrame:
    rows = []
    for article_id, split in ctx.split_of.items():
        art = ctx.articles[article_id]
        ref = ctx.references[article_id]
        company_forms = {m.text for m in ref.entities if m.label == "COMPANY"}
        for i, ev in enumerate(ref.events):
            grounding = [ground_excerpt(art, e) for e in ev.evidence]
            rows.append(
                {
                    "article_id": article_id,
                    "split": split,
                    "source": art.source,
                    "event_index": i,
                    "event_type": ev.event_type,
                    "n_participants": len(ev.participants),
                    "n_evidence": len(ev.evidence),
                    "evidence_chars": sum(len(e) for e in ev.evidence),
                    "evidence_words": sum(word_count(e) for e in ev.evidence),
                    "participants_not_company_mention": sum(p not in company_forms for p in ev.participants),
                    "evidence_exact": sum(g is not None and g.method == "exact" for g in grounding),
                    "evidence_normalized": sum(g is not None and g.method != "exact" for g in grounding),
                    "evidence_ungrounded": sum(g is None for g in grounding),
                    "evidence_in_title": sum(g is not None and g.field == "title" for g in grounding),
                    "first_evidence_offset": min(
                        (g.start for g in grounding if g is not None and g.field == "clean_content"),
                        default=np.nan,
                    ),
                    "evidence_text": " ‖ ".join(ev.evidence),
                    "participants": " ; ".join(ev.participants),
                }
            )
    frame = pd.DataFrame(rows)
    chars = {i: len(ctx.articles[i].clean_content) for i in ctx.split_of}
    frame["evidence_position"] = frame["first_evidence_offset"] / frame["article_id"].map(chars)
    return frame


def cooccurrence(presence: pd.DataFrame) -> pd.DataFrame:
    """Number of rows (articles) in which both columns are > 0; the diagonal counts single columns."""
    binary = (presence > 0).astype(int)
    return binary.T @ binary


def share_table(frame: pd.DataFrame, by: str, column: str) -> pd.DataFrame:
    """Counts and row shares of ``column`` values within each ``by`` group."""
    counts = frame.groupby([by, column], observed=True).size().unstack(fill_value=0)
    shares = counts.div(counts.sum(axis=1), axis=0)
    return counts, shares


def long_tail(forms: pd.Series) -> dict[str, float]:
    """Concentration of mention frequency over surface forms."""
    counts = forms.value_counts()
    n = len(counts)
    total = counts.sum()
    if n == 0:
        return {"forms": 0, "mentions": 0}
    sorted_counts = np.sort(counts.to_numpy())
    cum = np.cumsum(sorted_counts)
    gini = float((n + 1 - 2 * (cum / cum[-1]).sum()) / n) if n > 1 else 0.0
    top = max(1, int(round(0.1 * n)))
    return {
        "forms": int(n),
        "mentions": int(total),
        "singleton_forms_share": round(float((counts == 1).mean()), 4),
        "top10pct_forms_mention_share": round(float(counts.iloc[:top].sum() / total), 4),
        "gini": round(gini, 4),
    }


def surface_overlap(entities: pd.DataFrame, train: str = "train", target: str = "dev") -> pd.DataFrame:
    """Per label: how many target-split forms (and mentions) also appear as a Train form of that label."""
    rows = []
    for label in (*LABELS, "ALL"):
        sub = entities if label == "ALL" else entities[entities["label"] == label]
        train_forms = set(sub.loc[sub["split"] == train, "form"])
        tgt = sub[sub["split"] == target]
        tgt_forms = set(tgt["form"])
        seen_mentions = tgt["form"].isin(train_forms)
        rows.append(
            {
                "label": label,
                f"{target}_forms": len(tgt_forms),
                f"{target}_forms_seen_in_{train}": len(tgt_forms & train_forms),
                "form_seen_rate": round(len(tgt_forms & train_forms) / max(len(tgt_forms), 1), 4),
                f"{target}_mentions": len(tgt),
                "mention_seen_rate": round(float(seen_mentions.mean()) if len(tgt) else 0.0, 4),
                "unseen_form_rate": round(1 - len(tgt_forms & train_forms) / max(len(tgt_forms), 1), 4),
            }
        )
    return pd.DataFrame(rows)


def train_frequency(entities: pd.DataFrame) -> dict[tuple[str, str], int]:
    """Number of Train mentions per (form, label)."""
    train = entities[entities["split"] == "train"]
    return Counter(zip(train["form"], train["label"], strict=True))


def frequency_bucket(n: int) -> str:
    if n == 0:
        return "unseen"
    if n <= 2:
        return "1-2"
    if n <= 10:
        return "3-10"
    return ">10"


# ------------------------------------------------------------------------------------- annotation QA

# Rule checks against the frozen guideline (A0 prompt, sections 3.2-3.4). A hit violates the written rule.
BOUNDARY_RULES: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "LOCATION": [
        (
            "lowercase administrative prefix kept",
            re.compile(r"^(tỉnh|thành phố|huyện|quận|xã|phường|đường) "),
        ),
    ],
    "PERSON": [
        ("honorific or title kept", re.compile(r"^(ông|bà|anh|chị|TS\.?|Chủ tịch|Tổng Giám đốc) ", re.I)),
    ],
    "MONEY": [
        ("approximator kept", re.compile(r"^(khoảng|hơn|gần|trên|dưới|tối đa|xấp xỉ) ", re.I)),
        ("per-unit denominator kept", re.compile(r"/\s*\w")),
        (
            "no digit or numeral word",
            re.compile(r"^(?!.*(\d|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)).*$", re.I),
        ),
    ],
    "COMPANY": [
        ("surrounding punctuation", re.compile(r"^[\(\"'“]|[\)\"'”,.;:]$")),
    ],
}


def boundary_rule_violations(entities: pd.DataFrame) -> pd.DataFrame:
    hits = []
    for label, rules in BOUNDARY_RULES.items():
        sub = entities[entities["label"] == label]
        for rule, pattern in rules:
            mask = sub["text"].map(lambda t, p=pattern: bool(p.search(t)))
            for _, r in sub[mask].iterrows():
                hits.append({**r[["article_id", "split", "field", "start", "end", "label", "text"]], "rule": rule})
    return pd.DataFrame(hits, columns=["article_id", "split", "field", "start", "end", "label", "text", "rule"])


def overlapping_spans(ctx: Context) -> pd.DataFrame:
    """Reference spans that overlap another span of the same article field (the guideline forbids overlaps)."""
    rows = []
    for article_id in ctx.split_of:
        by_field = defaultdict(list)
        for m in ctx.references[article_id].entities:
            by_field[m.field].append(m)
        for field, items in by_field.items():
            items = sorted(items, key=lambda m: (m.start, m.end))
            for a, b in zip(items, items[1:], strict=False):
                if b.start < a.end:
                    rows.append(
                        {
                            "article_id": article_id,
                            "field": field,
                            "a": f"{a.text} [{a.label}]",
                            "b": f"{b.text} [{b.label}]",
                            "identical_span": (a.start, a.end) == (b.start, b.end),
                        }
                    )
    return pd.DataFrame(rows, columns=["article_id", "field", "a", "b", "identical_span"])


def _occurrences(text: str, needle: str) -> list[int]:
    found, i = [], text.find(needle)
    while i != -1:
        found.append(i)
        i = text.find(needle, i + 1)
    return found


def _is_word_boundary(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    return not before.isalnum() and not after.isalnum()


def unlabeled_occurrences(ctx: Context) -> pd.DataFrame:
    """Occurrences of an already-labelled string in the same article field that carry no label and are
    not covered by another labelled span. Labels apply per mention, so some are legitimate (a brand used as a
    product name, a place inside a facility name); the rest are candidate omissions."""
    rows = []
    for article_id in ctx.split_of:
        art = ctx.articles[article_id]
        ref = ctx.references[article_id]
        for field in ("title", "clean_content"):
            text = art.text(field)
            spans = [m for m in ref.entities if m.field == field]
            covered = [(m.start, m.end) for m in spans]
            for (form, label), count in Counter((m.text, m.label) for m in spans).items():
                for start in _occurrences(text, form):
                    end = start + len(form)
                    if not _is_word_boundary(text, start, end):
                        continue
                    if any(s <= start and end <= e for s, e in covered):
                        continue
                    rows.append(
                        {
                            "article_id": article_id,
                            "split": ctx.split_of[article_id],
                            "field": field,
                            "label": label,
                            "text": form,
                            "start": start,
                            "labelled_occurrences": count,
                            "context": text[max(0, start - 60) : end + 60].replace("\n", " "),
                        }
                    )
    return pd.DataFrame(
        rows,
        columns=["article_id", "split", "field", "label", "text", "start", "labelled_occurrences", "context"],
    )


def label_ambiguity(entities: pd.DataFrame, min_mentions: int = 2) -> pd.DataFrame:
    """Surface forms that carry more than one label across the corpus (homonyms or inconsistency)."""
    counts = entities.groupby(["form", "label"]).size().unstack(fill_value=0)
    multi = counts[(counts > 0).sum(axis=1) > 1]
    multi = multi[multi.sum(axis=1) >= min_mentions]
    out = multi.assign(
        total=multi.sum(axis=1),
        articles=entities[entities["form"].isin(multi.index)].groupby("form")["article_id"].nunique(),
    )
    return out.sort_values("total", ascending=False)


def duplicate_entities(ctx: Context) -> int:
    total = 0
    for article_id in ctx.split_of:
        keys = [m.key() for m in ctx.references[article_id].entities]
        total += len(keys) - len(set(keys))
    return total


def participant_issues(ctx: Context) -> pd.DataFrame:
    """Participants that are not one of the article's COMPANY mention texts (guideline 4.3 requires it)."""
    rows = []
    for article_id in ctx.split_of:
        ref = ctx.references[article_id]
        art = ctx.articles[article_id]
        company = {m.text for m in ref.entities if m.label == "COMPANY"}
        other_labels = {m.text: m.label for m in ref.entities if m.label != "COMPANY"}
        for i, ev in enumerate(ref.events):
            for p in ev.participants:
                if p in company:
                    continue
                rows.append(
                    {
                        "article_id": article_id,
                        "split": ctx.split_of[article_id],
                        "event_index": i,
                        "event_type": ev.event_type,
                        "participant": p,
                        "in_text": p in art.title or p in art.clean_content,
                        "labelled_as": other_labels.get(p, ""),
                        "case_insensitive_company_match": normalize_form(p) in {normalize_form(c) for c in company},
                    }
                )
            if len(set(ev.participants)) != len(ev.participants):
                rows.append(
                    {
                        "article_id": article_id,
                        "split": ctx.split_of[article_id],
                        "event_index": i,
                        "event_type": ev.event_type,
                        "participant": "<duplicate participant in one event>",
                        "in_text": True,
                        "labelled_as": "",
                        "case_insensitive_company_match": True,
                    }
                )
    return pd.DataFrame(rows)


def duplicate_events(
    ctx: Context, score: Callable[[Article, ArticleAnnotation, int, int], float], threshold: float
) -> pd.DataFrame:
    """Pairs of reference events of one article with the same type whose evidence overlap reaches
    ``threshold`` (candidate duplicates; distinct events may legitimately share a sentence)."""
    rows = []
    for article_id in ctx.split_of:
        ref = ctx.references[article_id]
        art = ctx.articles[article_id]
        for i in range(len(ref.events)):
            for j in range(i + 1, len(ref.events)):
                a, b = ref.events[i], ref.events[j]
                s = score(art, ref, i, j)
                if s >= threshold:
                    rows.append(
                        {
                            "article_id": article_id,
                            "split": ctx.split_of[article_id],
                            "i": i,
                            "j": j,
                            "same_type": a.event_type == b.event_type,
                            "type_i": a.event_type,
                            "type_j": b.event_type,
                            "evidence_overlap": round(s, 3),
                            "identical_evidence": set(a.evidence) == set(b.evidence),
                            "same_participants": set(a.participants) == set(b.participants),
                        }
                    )
    return pd.DataFrame(rows)


def robust_outliers(frame: pd.DataFrame, column: str, z: float = 3.5) -> pd.DataFrame:
    """Rows whose modified z-score (median / MAD) exceeds ``z``."""
    values = frame[column].astype(float)
    median = values.median()
    mad = (values - median).abs().median()
    if mad == 0:
        return frame.iloc[0:0].assign(modified_z=[])
    mz = 0.6745 * (values - median) / mad
    return frame.assign(modified_z=mz.round(2))[mz.abs() > z].sort_values("modified_z", ascending=False)


def distribution_shift(train: Iterable[float], dev: Iterable[float]) -> dict[str, float]:
    """Two-sample Kolmogorov-Smirnov and Mann-Whitney tests (descriptive, no correction)."""
    from scipy import stats

    a, b = np.asarray(list(train), float), np.asarray(list(dev), float)
    ks = stats.ks_2samp(a, b)
    mw = stats.mannwhitneyu(a, b)
    return {
        "train_median": float(np.median(a)),
        "dev_median": float(np.median(b)),
        "ks_statistic": round(float(ks.statistic), 4),
        "ks_pvalue": round(float(ks.pvalue), 4),
        "mannwhitney_pvalue": round(float(mw.pvalue), 4),
    }


def chi_square(table: pd.DataFrame) -> dict[str, float]:
    from scipy import stats

    chi2, p, dof, _ = stats.chi2_contingency(table.to_numpy())
    n = table.to_numpy().sum()
    cramers_v = np.sqrt(chi2 / (n * (min(table.shape) - 1))) if min(table.shape) > 1 else 0.0
    return {
        "chi2": round(float(chi2), 3),
        "dof": int(dof),
        "pvalue": round(float(p), 4),
        "cramers_v": round(float(cramers_v), 4),
    }


def summarize_counts(mapping: Mapping[str, int]) -> dict[str, float]:
    total = sum(mapping.values())
    return {k: round(v / total, 4) if total else 0.0 for k, v in mapping.items()}


def unlabeled_sample(unlabeled: pd.DataFrame, seed: int, per_label: int = 12) -> pd.DataFrame:
    """Fixed per-label sample of unlabelled occurrences for manual review (Train and Dev only)."""
    if unlabeled.empty:
        return unlabeled
    sample = pd.concat(
        [g.sample(n=min(per_label, len(g)), random_state=seed) for _, g in unlabeled.groupby("label", sort=True)]
    )
    return sample.assign(
        case_id=[
            f"ANN-unl-{a[:8]}-{f}-{s}-{lab}"
            for a, f, s, lab in zip(
                sample["article_id"], sample["field"], sample["start"], sample["label"], strict=True
            )
        ]
    ).reset_index(drop=True)
