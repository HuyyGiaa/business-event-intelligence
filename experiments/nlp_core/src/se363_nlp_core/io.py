"""UTF-8 JSONL/JSON helpers, SHA-256 hashing and typed loaders for the frozen inputs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import Article, ArticleAnnotation, ContractError


def sha256_file(path: Path) -> str:
    """SHA-256 hex digest of a file, read in blocks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Yield JSON objects from a UTF-8 JSONL file, skipping blank lines."""
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ContractError(f"{path}:{number}: invalid JSON: {exc}") from exc


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return list(iter_jsonl(path))


def dumps_line(value: Any) -> str:
    """Canonical one-line JSON (sorted keys, non-ASCII kept) for deterministic artifacts."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    """Write rows as canonical UTF-8 JSONL (creates parent directories)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(dumps_line(row) + "\n")


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    """Append one canonical row and flush it to disk (used for resumable checkpoints)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps_line(row) + "\n")
        handle.flush()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_articles(path: Path) -> dict[str, Article]:
    """Load Silver articles keyed by article_id; duplicate ids are a contract error."""
    articles: dict[str, Article] = {}
    for row in iter_jsonl(path):
        article = Article.from_row(row)
        if article.article_id in articles:
            raise ContractError(f"duplicate article_id {article.article_id}")
        articles[article.article_id] = article
    return articles


def load_annotations(path: Path) -> dict[str, ArticleAnnotation]:
    """Load reference annotations keyed by article_id; duplicate ids are a contract error."""
    annotations: dict[str, ArticleAnnotation] = {}
    for row in iter_jsonl(path):
        record = ArticleAnnotation.from_dict(row)
        if record.article_id in annotations:
            raise ContractError(f"duplicate annotation for {record.article_id}")
        annotations[record.article_id] = record
    return annotations
