"""Freeze the verified Silver export into a JSONL dataset snapshot plus a manifest.

Reads ``data/phase2/local/silver.json`` (written by ``local.sh check``), keeps only the
five Phase 3 news sources, and writes ``articles.jsonl`` and ``manifest.json`` with record
counts, the publication window, the Silver Delta version, the landing runs and merge
batches found in object storage, the Git commit and the SHA-256 of the snapshot file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from se363_collectors.historical.storage import S3ObjectStore

SOURCES = ("cafef", "vnexpress", "tuoitre", "baodautu", "thoibaonganhang")
_DELTA_COMMIT = re.compile(r"_delta_log/(\d{20})\.json$")


def delta_version(store: S3ObjectStore, table_prefix: str) -> int:
    """Return the latest committed version of the Delta table under ``table_prefix``."""

    versions = [
        int(match.group(1))
        for key in store.list_prefix(f"{table_prefix}/_delta_log/")
        if (match := _DELTA_COMMIT.search(key))
    ]
    if not versions:
        raise RuntimeError(f"no Delta commits under {table_prefix}")
    return max(versions)


def campaign_inventory(store: S3ObjectStore) -> dict[str, list[str]]:
    """List the completed landing runs and merge batches present in storage."""

    runs = sorted(
        key.split("/")[2]
        for key in store.list_prefix("landing/")
        if key.endswith("/manifest.json")
    )
    batches = sorted({key.split("/")[1] for key in store.list_prefix("merged/")})
    return {"landing_runs": runs, "merge_batches": batches}


def main() -> int:
    parser = argparse.ArgumentParser(prog="se363-snapshot")
    parser.add_argument("--silver-export", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--git-commit", required=True)
    options = parser.parse_args()

    export = json.loads(options.silver_export.read_text(encoding="utf-8"))
    rows = [row for row in export["rows"] if row["source"] in SOURCES]
    excluded = Counter(row["source"] for row in export["rows"] if row["source"] not in SOURCES)
    rows.sort(key=lambda row: (row["article_id"], row["article_version"]))
    if len({(row["article_id"], row["article_version"]) for row in rows}) != len(rows):
        raise RuntimeError("duplicate logical revision in Silver export")

    options.output_dir.mkdir(parents=True, exist_ok=True)
    articles = options.output_dir / "articles.jsonl"
    payload = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    articles.write_text(payload, encoding="utf-8")

    store = S3ObjectStore(endpoint_url=options.endpoint, bucket=options.bucket)
    published = sorted(str(row["published_at"]) for row in rows)
    manifest = {
        "dataset": "se363-phase3-silver-articles",
        "file": articles.name,
        "format": "jsonl",
        "record_count": len(rows),
        "records_by_source": dict(sorted(Counter(row["source"] for row in rows).items())),
        "excluded_sources": dict(excluded),
        "published_at_min": published[0] if published else None,
        "published_at_max": published[-1] if published else None,
        "timestamp_timezone": "UTC (Spark session time zone; strings carry no offset)",
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": options.git_commit,
        "silver_table": f"s3a://{options.bucket}/silver/articles",
        "silver_delta_version": delta_version(store, "silver/articles"),
        "bronze_delta_version": delta_version(store, "bronze/news_articles"),
        "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "size_bytes": len(payload.encode("utf-8")),
        **campaign_inventory(store),
    }
    (options.output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: manifest[k] for k in ("record_count", "records_by_source", "sha256")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
