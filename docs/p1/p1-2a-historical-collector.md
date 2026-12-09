# P1.2A Historical News Collector

## Scope and rights gate

This implementation is fixture-first and rights-gated. It supports:

- bounded RSS/Atom metadata discovery for CafeF, VnExpress, and Tuổi Trẻ;
- extraction from local synthetic HTML fixtures;
- Bronze-compatible JSONL output using the P0 schema and semantics;
- durable local cursor and observation state with retry/replay idempotency.

For the three priority publishers, live article-body fetching remains deliberately disabled. The `discover` command may fetch only
the configured RSS endpoint, emits `rights_scope=METADATA_DISCOVERY_ONLY`, and never follows
article links. Full-text collection remains gated on source-specific permission and belongs to
P1.2B. Permission-approved real collection is a separate workflow documented in
`docs/p1/p1-2b-real-news-collection.md`. The collector does not bypass robots controls, rate
limits, paywalls, or anti-bot systems.

## Runtime layout

- `src/se363_collectors/http.py`: bounded HTTP fetch for RSS/Atom only.
- `src/se363_collectors/rss.py`: feed parsing and timestamp normalization.
- `src/se363_collectors/sources/`: source/category configuration and fixture selectors.
- `src/se363_collectors/extraction.py`: extraction from supplied HTML, with no network access.
- `src/se363_collectors/bronze.py`: P0 Bronze record construction and schema validation.
- `src/se363_collectors/state.py`: atomic local JSON cursor and observation state.
- `src/se363_collectors/output.py`: replay-safe JSONL sink.
- `src/se363_collectors/runner.py`: bounded discovery and fixture collection orchestration.
- `src/se363_collectors/cli.py`: command-line interface.
- `infra/docker/collectors/`: isolated `uv` project and lockfile for this runtime.

The implementation imports `article_id_for`, `canonicalize_url`, `content_hash_for`, and
`normalize_text` from `se363_contracts.semantics`. It does not reimplement P0 identity,
normalization, hashing, or revision rules.

## Commands

Run from the repository root. The examples assume `uv` is on `PATH`.

Check a saved feed without making a network request:

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli discover \
  --source vnexpress --category kinh-doanh \
  --start-date 2026-01-01 --end-date 2026-12-31 --max-articles 100 \
  --state var/collectors/state.json \
  --rss-file tests/collectors/fixtures/sample.rss
```

Omit `--rss-file` only to perform live RSS metadata discovery. This still does not fetch article
pages.

Build Bronze-compatible observations from local fixtures:

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli collect-fixtures \
  --source vnexpress --category kinh-doanh \
  --start-date 2026-01-01 --end-date 2026-12-31 --max-articles 100 \
  --state var/collectors/state.json \
  --rss-file path/to/feed.rss \
  --article-dir path/to/article-fixtures \
  --output var/collectors/bronze.jsonl
```

Each fixture filename must be `<article_id>.html`, where `article_id` is the SHA-256 identity
returned by `se363_contracts.semantics.article_id_for(source, canonical_url)`.

## Bounds, cursor, and replay semantics

- `start-date` and `end-date` are inclusive publication dates in `Asia/Ho_Chi_Minh`.
- `max-articles` is mandatory and positive; selected items are processed oldest first.
- Items without a usable publication timestamp are excluded and reported.
- Cursor state is per `(source, category)` and records the greatest discovered
  `(published_at, article_id)` pair.
- Metadata discovery and full observation state are separate. Discovery never marks content as
  processed.
- An observation key is `(article_id, content_hash)`. Reservation creates one `ingestion_id` and
  keeps it while a pending delivery is retried.
- The JSONL sink rejects a conflicting payload for an existing `ingestion_id`, while an identical
  replay is a no-op. State is marked `COMMITTED` only after the sink accepts the record.
- A changed normalized title or content creates a new P0 content hash and therefore a new Bronze
  observation. Silver remains responsible for assigning `article_version` under the P0 contract.
- State writes use a same-directory temporary file, `fsync`, and atomic `os.replace`. Invalid state
  or output files fail closed instead of being silently reset.

## Source limitations

The three adapters are contract-tested against synthetic fixtures, not asserted as a permanent
description of publisher HTML. Publisher markup and RSS coverage can change without notice. RSS
usually exposes a finite recent window and is not evidence of a complete historical archive.

CafeF, VnExpress, and Tuổi Trẻ remain candidate sources whose full-text collection, retention,
annotation, and ML-training rights are not verified. Selector drift must be revalidated only after
the relevant source-rights gate is approved. Anti-bot or access-denied responses are surfaced as
errors; they are never worked around.

This P1.2A command set does not add Spark, Airflow, Kafka production publishing, crawler
scheduling, or any P2-P10 component.
