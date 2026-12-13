"""Deterministic collection, coverage and lakehouse evidence for one campaign."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from se363_contracts.semantics import article_id_for


def build_campaign_report(
    bronze_rows: Sequence[Mapping[str, Any]],
    silver_rows: Sequence[Mapping[str, Any]],
    batch_manifest: Mapping[str, Any],
    *,
    delta_versions: Mapping[str, int],
    batch_ingestion_ids: set[str] | None = None,
    batch_article_revisions: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Build exact observation/revision counts without inferring NLP categories."""

    if batch_ingestion_ids is not None:
        bronze_rows = [
            row for row in bronze_rows if str(row.get("ingestion_id")) in batch_ingestion_ids
        ]
    if batch_article_revisions is not None:
        silver_rows = [
            row
            for row in silver_rows
            if (str(row.get("article_id")), str(row.get("content_hash")))
            in batch_article_revisions
        ]
    sources = Counter(str(row.get("source") or "unknown") for row in bronze_rows)
    years: Counter[str] = Counter()
    publications: list[datetime] = []
    missing_publication = 0
    for row in bronze_rows:
        published = _publication_timestamp(row.get("published_at_raw"))
        if published is None:
            missing_publication += 1
        else:
            publications.append(published)
            years[str(published.year)] += 1
    languages = Counter(str(row.get("language") or "und") for row in silver_rows)
    lengths = [len(str(row.get("raw_content") or "")) for row in bronze_rows]
    article_ids = {str(row["article_id"]) for row in silver_rows if row.get("article_id")}
    discovered_urls = {str(row["original_url"]) for row in bronze_rows if row.get("original_url")}
    revisions = {
        (str(row["article_id"]), int(row["article_version"]))
        for row in silver_rows
        if row.get("article_id") and row.get("article_version") is not None
    }
    return {
        "collection": {
            "blocked_or_rejected_items": int(batch_manifest["rejected_records"]),
            "discovered_urls": len(discovered_urls),
            "duplicate_observations": int(batch_manifest["duplicate_records"]),
            "fetched_pages": None,
            "http_or_extraction_errors": None,
            "measurement_note": (
                "bounded campaign reused an existing approved full-text artifact"
            ),
            "metadata_only_discoveries": 0,
            "successfully_extracted_articles": len(bronze_rows),
        },
        "collection_quality": {
            "missing_content": sum(not row.get("raw_content") for row in bronze_rows),
            "missing_or_ambiguous_publication_timestamp": missing_publication,
            "missing_title": sum(not row.get("raw_title") for row in bronze_rows),
        },
        "historical_coverage": {
            "article_count_by_source": dict(sorted(sources.items())),
            "article_count_by_year": dict(sorted(years.items())),
            "article_count_by_language": dict(sorted(languages.items())),
            "content_length": {
                "max": max(lengths, default=0),
                "mean": statistics.mean(lengths) if lengths else 0,
                "median": statistics.median(lengths) if lengths else 0,
                "min": min(lengths, default=0),
            },
            "earliest_publication": min(publications).isoformat() if publications else None,
            "latest_publication": max(publications).isoformat() if publications else None,
            "source_count": len(sources),
        },
        "lakehouse": {
            "bronze_observations": len({str(row.get("ingestion_id")) for row in bronze_rows}),
            "delta_versions": dict(sorted(delta_versions.items())),
            "duplicate_records": int(batch_manifest["duplicate_records"]),
            "input_records": int(batch_manifest["input_records"]),
            "merged_records": int(batch_manifest["valid_records"]),
            "rejected_records": int(batch_manifest["rejected_records"]),
            "silver_logical_articles": len(article_ids),
            "silver_revisions": len(revisions),
        },
    }


def _publication_timestamp(value: Any) -> datetime | None:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    return parsed if parsed.utcoffset() is not None else None


def main(arguments: Sequence[str] | None = None) -> int:
    """Build a machine-readable report from Spark readbacks and a batch manifest."""

    parser = argparse.ArgumentParser(prog="se363-historical-report")
    parser.add_argument("--bronze-readback", type=Path, required=True)
    parser.add_argument("--silver-readback", type=Path, required=True)
    parser.add_argument("--batch-manifest", type=Path, required=True)
    parser.add_argument("--batch-jsonl", type=Path, required=True)
    parser.add_argument("--bronze-version", type=int, required=True)
    parser.add_argument("--silver-version", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args(arguments)
    bronze = json.loads(options.bronze_readback.read_text(encoding="utf-8"))
    silver = json.loads(options.silver_readback.read_text(encoding="utf-8"))
    manifest = json.loads(options.batch_manifest.read_text(encoding="utf-8"))
    batch_records = [
        json.loads(line)
        for line in options.batch_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    batch_ingestion_ids = {str(row["ingestion_id"]) for row in batch_records}
    batch_article_revisions = {
        (
            article_id_for(str(row["source"]), str(row["original_url"])),
            str(row["content_hash"]),
        )
        for row in batch_records
    }
    report = build_campaign_report(
        bronze["rows"],
        silver["rows"],
        manifest,
        delta_versions={
            "bronze": options.bronze_version,
            "silver": options.silver_version,
        },
        batch_ingestion_ids=batch_ingestion_ids,
        batch_article_revisions=batch_article_revisions,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
