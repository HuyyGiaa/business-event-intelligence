"""Data-processing helpers for the Phase 3.1 Silver dataset EDA notebook.

Everything here is pure pandas/NumPy/scikit-learn logic: loading the frozen JSONL
snapshot, missing-value profiling, text-length metrics, duplicate and near-duplicate
detection, heuristic content-quality flags and economic-keyword scoring. Plotting stays
in the notebook so these functions can be reused and tested without matplotlib.

Word counts here are whitespace-delimited tokens. In Vietnamese a whitespace token is
roughly one syllable, not one lexical word, and it is *not* a Qwen or GLiNER token.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

VN_TZ = "Asia/Ho_Chi_Minh"
SILVER_COLUMNS = (
    "article_id", "article_version", "source", "canonical_url", "title", "clean_content",
    "published_at", "collected_at", "language", "author", "content_hash", "word_count",
    "published_date", "processing_status",
)
SOURCE_LABELS = {
    "cafef": "CafeF",
    "vnexpress": "VnExpress",
    "tuoitre": "Tuổi Trẻ",
    "baodautu": "Báo Đầu tư",
    "thoibaonganhang": "Thời báo Ngân hàng",
}


def repo_root(start: Path | None = None) -> Path:
    """Find the repository root by walking up to the directory that holds ``.git``."""

    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".git").exists():
            return candidate
    raise FileNotFoundError("repository root (.git) not found above the working directory")


def load_articles(path: Path) -> pd.DataFrame:
    """Load the JSONL snapshot, keeping raw string columns and adding parsed timestamps."""

    frame = pd.read_json(path, lines=True, dtype=False, convert_dates=False)
    frame["published_ts"] = pd.to_datetime(frame["published_at"], utc=True, errors="coerce")
    frame["collected_ts"] = pd.to_datetime(frame["collected_at"], utc=True, errors="coerce")
    frame["published_vn"] = frame["published_ts"].dt.tz_convert(VN_TZ)
    frame["source_label"] = frame["source"].map(SOURCE_LABELS).fillna(frame["source"])
    return frame


_FORMAT_CHECKS = {
    "article_id": lambda s: s.str.fullmatch(r"[0-9a-f]{64}"),
    "content_hash": lambda s: s.str.fullmatch(r"[0-9a-f]{64}"),
    "canonical_url": lambda s: s.str.match(r"https?://[^\s/]+\.[^\s/]+/\S*$"),
    "published_at": lambda s: pd.to_datetime(s, utc=True, errors="coerce").notna(),
    "collected_at": lambda s: pd.to_datetime(s, utc=True, errors="coerce").notna(),
    "published_date": lambda s: pd.to_datetime(s, format="%Y-%m-%d", errors="coerce").notna(),
    "language": lambda s: s.str.fullmatch(r"[a-z]{2}"),
}


def missing_report(frame: pd.DataFrame, columns: tuple[str, ...] = SILVER_COLUMNS) -> pd.DataFrame:
    """Count null, empty, whitespace-only and malformed values for every column."""

    rows = []
    total = len(frame)
    for column in columns:
        series = frame[column] if column in frame else pd.Series([None] * total)
        null = series.isna()
        as_text = series.where(~null).astype("string")
        empty = as_text.eq("").fillna(False)
        blank = (as_text.str.strip().eq("") & ~empty).fillna(False)
        present = ~(null | empty | blank)
        check = _FORMAT_CHECKS.get(column)
        malformed = 0
        if check is not None and present.any():
            malformed = int((~check(as_text[present]).fillna(False).astype(bool)).sum())
        rows.append({
            "column": column,
            "null": int(null.sum()),
            "empty": int(empty.sum()),
            "whitespace_only": int(blank.sum()),
            "malformed": malformed,
        })
    report = pd.DataFrame(rows)
    report["missing_total"] = report[["null", "empty", "whitespace_only"]].sum(axis=1)
    report["missing_pct"] = (100 * report["missing_total"] / max(total, 1)).round(2)
    report["malformed_pct"] = (100 * report["malformed"] / max(total, 1)).round(2)
    return report


def whitespace_tokens(text: str | None) -> int:
    """Count whitespace-delimited tokens (≈ Vietnamese syllables), the project's word rule."""

    return len(text.split()) if isinstance(text, str) else 0


def add_length_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Add character and whitespace-token lengths for title and clean_content."""

    out = frame.copy()
    out["title_chars"] = out["title"].fillna("").str.len()
    out["title_words"] = out["title"].map(whitespace_tokens)
    out["content_chars"] = out["clean_content"].fillna("").str.len()
    out["content_words"] = out["clean_content"].map(whitespace_tokens)
    out["paragraphs"] = out["clean_content"].fillna("").map(
        lambda text: len([part for part in re.split(r"\n\s*\n|\n", text) if part.strip()])
    )
    return out


PERCENTILES = (0.25, 0.5, 0.75, 0.9, 0.95, 0.99)


def length_summary(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Mean/median/std/min/max and percentiles for the given numeric columns."""

    rows = {}
    for column in columns:
        series = frame[column].astype(float)
        stats = {
            "mean": series.mean(), "median": series.median(), "std": series.std(),
            "min": series.min(), "max": series.max(),
        }
        stats.update({f"p{int(q * 100)}": series.quantile(q) for q in PERCENTILES})
        rows[column] = stats
    return pd.DataFrame(rows).T.round(1)


def normalize_text(text: str | None) -> str:
    """Lower-case, NFC-normalise, strip punctuation and collapse whitespace for matching."""

    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFC", text).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def duplicate_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Count exact duplicates per identity key: duplicated rows and affected groups."""

    keys = {
        "article_id": ["article_id"],
        "(article_id, article_version)": ["article_id", "article_version"],
        "canonical_url": ["canonical_url"],
        "content_hash": ["content_hash"],
        "normalized_title": ["norm_title"],
        "normalized_content": ["norm_content"],
    }
    rows = []
    for name, columns in keys.items():
        dup_mask = frame.duplicated(columns, keep=False)
        groups = frame[dup_mask].groupby(columns).ngroups if dup_mask.any() else 0
        cross = 0
        if dup_mask.any():
            cross = int(
                frame[dup_mask].groupby(columns)["source"].nunique().gt(1).sum()
            )
        rows.append({
            "key": name,
            "rows_in_duplicate_groups": int(dup_mask.sum()),
            "duplicate_groups": int(groups),
            "cross_source_groups": cross,
            "extra_copies": int(frame.duplicated(columns, keep="first").sum()),
        })
    return pd.DataFrame(rows)


def near_duplicate_pairs(
    frame: pd.DataFrame, text_column: str, threshold: float, max_features: int = 50000
) -> pd.DataFrame:
    """Return article pairs whose TF-IDF (word 1-2 gram) cosine similarity ≥ threshold."""

    texts = frame[text_column].fillna("").tolist()
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=max_features,
                                 sublinear_tf=True)
    matrix = vectorizer.fit_transform(texts)
    similarity = (matrix @ matrix.T).tocoo()
    keep = (similarity.row < similarity.col) & (similarity.data >= threshold)
    pairs = pd.DataFrame({
        "i": similarity.row[keep], "j": similarity.col[keep],
        "similarity": similarity.data[keep],
    })
    index = frame.reset_index(drop=True)
    for side in ("i", "j"):
        pairs[f"source_{side}"] = index.loc[pairs[side], "source"].to_numpy()
        pairs[f"title_{side}"] = index.loc[pairs[side], "title"].to_numpy()
        pairs[f"published_{side}"] = index.loc[pairs[side], "published_vn"].to_numpy()
    pairs["cross_source"] = pairs["source_i"] != pairs["source_j"]
    pairs["hours_apart"] = (
        (pd.to_datetime(pairs["published_i"]) - pd.to_datetime(pairs["published_j"]))
        .abs().dt.total_seconds() / 3600
    ).round(1)
    return pairs.sort_values("similarity", ascending=False).reset_index(drop=True)


# Heuristic content-quality candidates. A hit means "worth a manual look", not a defect.
QUALITY_PATTERNS: dict[str, str] = {
    "html_tag": r"<\s*/?\s*(?:p|div|span|br|a|img|script|style|table|strong|em)\b[^>]*>",
    "html_entity": r"&(?:nbsp|amp|lt|gt|quot|#\d+);",
    "advertising": r"(?i)(?:liên hệ quảng cáo|nội dung (?:được )?tài trợ|bài viết (?:được )?tài trợ|advertisement|sponsored|\bPR\b\s*$)",
    "navigation": r"(?i)(?:trang chủ\s*[>»/]|xem thêm\s*:|đọc thêm\s*:|chia sẻ\s*(?:facebook|zalo))",
    "related_articles": r"(?i)(?:tin liên quan|bài liên quan|có thể bạn quan tâm|tin cùng chuyên mục)",
    "footer_copyright": r"(?i)(?:©|copyright|bản quyền thuộc|giấy phép số|ghi rõ nguồn)",
    "encoding_artifact": r"(?:Ã[\x80-\xbf]|Â[\x80-\xbf]|á»|Ä‘|â€|\ufffd)",
    "url_in_text": r"https?://\S+",
    "photo_caption_credit": r"(?i)\b(?:ảnh|nguồn)\s*:\s*[A-ZĐ]",
}


def quality_flags(frame: pd.DataFrame, short_words: int = 80) -> pd.DataFrame:
    """Boolean candidate flags per article for each heuristic quality issue."""

    content = frame["clean_content"].fillna("")
    flags = pd.DataFrame(index=frame.index)
    for name, pattern in QUALITY_PATTERNS.items():
        flags[name] = content.str.contains(pattern, regex=True)
    flags["trailing_byline"] = content.map(_has_trailing_byline)
    flags["very_short_content"] = frame["content_words"] < short_words
    flags["title_in_content_only"] = frame["content_words"] <= frame["title_words"] * 2
    flags["repeated_paragraph"] = content.map(_has_repeated_paragraph)
    flags["word_count_mismatch"] = (frame["word_count"] - frame["content_words"]).abs() > 0
    flags["published_after_collected"] = frame["published_ts"] > frame["collected_ts"]
    flags["invalid_published_at"] = frame["published_ts"].isna()
    return flags


def _has_trailing_byline(text: str, max_words: int = 6) -> bool:
    """Last line looks like an author/source byline: short, no sentence punctuation."""

    lines = [line.strip() for line in text.strip().split("\n") if line.strip()]
    if len(lines) < 2:
        return False
    last = lines[-1]
    return len(last.split()) <= max_words and not re.search(r"[.!?:;…]$", last)


def _has_repeated_paragraph(text: str, min_chars: int = 40) -> bool:
    parts = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) >= min_chars]
    if len(parts) > 1:
        return len(parts) != len(set(parts))
    # Content without line breaks: look for a repeated long sentence instead.
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= min_chars]
    return len(sentences) != len(set(sentences))


_UPPER = "A-ZĐÂĂÊÔƠƯÁÀẢÃẠẤẦẨẪẬẮẰẲẴẶÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ"
COMPANY_MARKER = (
    r"(?:Công ty|CTCP|Tập đoàn|Ngân hàng|Tổng công ty|Quỹ)"
    r"(?:\s+(?i:cổ phần|CP|TNHH(?:\s+MTV)?|TMCP|thương mại cổ phần))?"
    # 1-6 capitalised tokens; one lower-case token is allowed between two capitalised ones
    # ("Chứng khoán SSI", "Ngoại thương Việt Nam"). Approximate: a marker, not NER.
    rf"(?:\s+[{_UPPER}0-9][\w&\-]*(?:\.\w+)*(?:\s+[a-zđà-ỹ]+(?=\s+[{_UPPER}]))?){{1,6}}"
)
TICKER = (
    r"\((?:HOSE|HNX|UPCoM|UPCOM|mã(?:\s+CK)?)\s*:\s*[A-Z0-9]{3}\)"
    r"|\b(?:mã|cổ phiếu|mã chứng khoán|mã CK)\s*:?\s*[A-Z][A-Z0-9]{2}\b"
)


def first_match(text: str, pattern: str, width: int = 60) -> str:
    """Return a short window around the first regex hit, for illustrating a flag."""

    match = re.search(pattern, text or "")
    if not match:
        return ""
    start, end = max(match.start() - width, 0), min(match.end() + width, len(text))
    return text[start:end].replace("\n", " ")


# Lightweight economic lexicon for EDA only (not a topic classifier).
ECON_LEXICON: dict[str, tuple[str, ...]] = {
    "doanh_nghiep": ("doanh nghiệp", "công ty", "tập đoàn", "cổ phần", "tổng công ty", "ctcp"),
    "ket_qua_kinh_doanh": ("doanh thu", "lợi nhuận", "lãi ròng", "lỗ", "kết quả kinh doanh",
                           "biên lợi nhuận", "báo cáo tài chính"),
    "ngan_hang": ("ngân hàng", "tín dụng", "lãi suất", "tiền gửi", "nợ xấu", "nhnn"),
    "chung_khoan": ("chứng khoán", "cổ phiếu", "vn-index", "trái phiếu", "niêm yết", "hose",
                    "cổ đông", "cổ tức"),
    "dau_tu": ("đầu tư", "vốn", "dự án", "fdi", "m&a", "mua lại", "sáp nhập"),
    "hop_tac": ("hợp tác", "ký kết", "thỏa thuận", "biên bản ghi nhớ", "đối tác", "hợp đồng"),
    "chinh_sach": ("chính phủ", "nghị định", "thông tư", "chính sách", "bộ tài chính", "quốc hội",
                   "thuế"),
    "san_xuat_kinh_doanh": ("sản xuất", "xuất khẩu", "nhập khẩu", "thị trường", "giá", "sản phẩm",
                            "tiêu thụ"),
}


def econ_scores(frame: pd.DataFrame) -> pd.DataFrame:
    """Per-article hit counts of each lexicon group (title + content, lower-cased)."""

    text = (frame["title"].fillna("") + " \n " + frame["clean_content"].fillna("")).str.lower()
    scores = pd.DataFrame(index=frame.index)
    for group, terms in ECON_LEXICON.items():
        pattern = r"(?<!\w)(?:" + "|".join(re.escape(term) for term in terms) + r")(?!\w)"
        scores[group] = text.str.count(pattern)
    scores["total_hits"] = scores.sum(axis=1)
    scores["groups_hit"] = (scores[list(ECON_LEXICON)] > 0).sum(axis=1)
    scores["hits_per_100_words"] = (
        100 * scores["total_hits"] / frame["content_words"].clip(lower=1)
    ).round(2)
    return scores


VN_STOPWORDS = frozenset(["và", "của", "là", "có", "các", "cho", "với", "được", "trong", "này", "đã", "những", "một", "không", "người", "khi", "đến", "từ", "về", "theo", "như", "tại", "sẽ", "để", "cũng", "thì", "đó", "năm", "nhiều", "hơn", "ra", "trên", "vào", "lại", "sau", "nên", "bị", "do", "còn", "rằng", "nhưng", "mà", "nếu", "đang", "chỉ", "cùng", "đây", "gì", "vì", "các_", "việc", "qua", "so", "hay", "bởi", "phải", "tới", "vẫn", "rất", "hiện", "vừa", "lên", "mới", "thêm", "nói", "cả", "nay", "ông", "bà", "anh", "chị", "họ", "chúng", "tôi", "ta", "mình", "ngày", "tháng", "quý", "tỷ", "triệu", "đồng", "usd", "nghìn", "số", "mức", "gần", "khoảng", "hết", "thể", "này_", "sự", "cách", "điều", "trước", "đồng_", "thông", "tin"])


def top_ngrams(texts: pd.Series, n: int, top: int = 30) -> pd.DataFrame:
    """Most frequent word n-grams after lower-casing and dropping stopwords and digits."""

    counter: Counter[str] = Counter()
    for text in texts.fillna(""):
        tokens = [
            token for token in normalize_text(text).split()
            if token not in VN_STOPWORDS and not token.isdigit() and len(token) > 1
        ]
        counter.update(" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1))
    return pd.DataFrame(counter.most_common(top), columns=["ngram", "count"])


def gini(values: np.ndarray) -> float:
    """Gini coefficient of a non-negative vector (0 = perfectly balanced)."""

    sorted_values = np.sort(np.asarray(values, dtype=float))
    count = len(sorted_values)
    if count == 0 or sorted_values.sum() == 0:
        return 0.0
    cumulative = np.cumsum(sorted_values)
    return float((count + 1 - 2 * (cumulative / cumulative[-1]).sum()) / count)
