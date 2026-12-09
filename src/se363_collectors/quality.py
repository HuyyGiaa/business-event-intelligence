"""Compact, deterministic data-quality reporting for local Bronze/Silver exports."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from se363_contracts.semantics import article_id_for


def build_quality_report(
    bronze_path: Path, *, silver_path: Path | None = None
) -> dict[str, Any]:
    rows = _read_jsonl(bronze_path)
    counts = Counter(str(row.get("source", "")) for row in rows)
    missing = {
        field: sum(not row.get(field) for row in rows)
        for field in ("published_at_raw", "raw_content", "raw_title")
    }
    seen: set[tuple[str, str, str]] = set()
    duplicates = 0
    for row in rows:
        key = (
            str(row.get("source", "")),
            article_id_for(
                str(row.get("source", "")), str(row.get("original_url", ""))
            ),
            str(row.get("content_hash", "")),
        )
        if key in seen:
            duplicates += 1
        seen.add(key)
    lengths = [len(str(row.get("raw_content") or "")) for row in rows]
    content_lengths = {
        "min": min(lengths, default=0),
        "median": statistics.median(lengths) if lengths else 0,
        "mean": statistics.mean(lengths) if lengths else 0,
        "max": max(lengths, default=0),
    }
    languages: Counter[str] = Counter()
    if silver_path is not None:
        silver_records = _read_jsonl(silver_path)
        if len(silver_records) == 1 and isinstance(silver_records[0].get("rows"), list):
            silver_records = [
                row for row in silver_records[0]["rows"] if isinstance(row, dict)
            ]
        languages.update(str(row.get("language") or "und") for row in silver_records)
    return {
        "article_count": len(rows),
        "source_distribution": dict(sorted(counts.items())),
        "missing_fields": missing,
        "duplicate_observation_count": duplicates,
        "duplicate_observation_rate": duplicates / len(rows) if rows else 0.0,
        "content_lengths": content_lengths,
        "language_distribution": dict(sorted(languages.items())),
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"invalid JSON at {path}:{line_number}") from error
        if not isinstance(record, dict):
            raise TypeError(f"JSON record at {path}:{line_number} is not an object")
        records.append(record)
    return records
