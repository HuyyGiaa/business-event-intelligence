# P3-B Bronze to Silver and `news.clean` Runbook

## Architecture

```text
Redpanda news.raw -> P3-A Spark stream -> Bronze Delta
  -> P3-B Spark stream -> Silver Delta -> Redpanda news.clean
```

P3-B reads `/data/bronze/news_articles`; it never reads `news.raw` directly. The Silver table is
stored at `/data/silver/articles`, its streaming checkpoint at
`/data/checkpoints/bronze_to_silver`, and the technical publication acknowledgement ledger at
`/data/state/news_clean_publications`. The ledger is operational state, not an additional business
or Medallion table.

The runtime remains Apache Spark/PySpark 3.5.10, Scala 2.12, Java 17, Python 3.10, Delta Lake
3.3.2, the Spark Kafka connector 3.5.10, and Redpanda 26.3.1. Dependencies remain pinned by the
unchanged independent `infra/docker/spark-processing/uv.lock`.

## Silver contract

The Delta table has exactly the 14 P0 fields, with logical grain
`(article_id, article_version)`:

| Field | Spark type | Nullable |
| --- | --- | --- |
| `article_id` | string | no |
| `article_version` | integer | no |
| `source` | string | no |
| `canonical_url` | string | no |
| `title` | string | no |
| `clean_content` | string | no |
| `published_at` | timestamp | yes |
| `collected_at` | timestamp | no |
| `language` | string | no |
| `author` | string | yes |
| `content_hash` | string | no |
| `word_count` | integer | no |
| `published_date` | date | yes |
| `processing_status` | string | no |

The publisher validates every `news.clean` key/value envelope against the P0 JSON Schema. The key
is `article_id`. Only `VALID` and `VALID_REVISED` rows are eligible.

## Canonicalization and versioning

- Source is trimmed and lower-cased. Canonical URL, stable article identity, text normalization,
  and SHA-256 content hashing directly reuse `se363_contracts.semantics`.
- `raw_content` is preferred. Inline `raw_html` is reduced to visible text with script/style content
  excluded. P3-B does not fetch or resolve `raw_object_uri`.
- `published_at_raw` accepts timezone-aware ISO-8601 or RFC-style timestamps and is stored in UTC.
  Missing, invalid, or timezone-naive values stay null. There is no ingestion-time fallback.
- `published_date` is derived in `Asia/Ho_Chi_Minh`; it stays null with `published_at`.
- `collected_at` is selected from the earliest `(collected_at, ingestion_id)` observation among
  duplicates present in the batch that first creates the canonical revision. Once the revision is
  persisted, all 14 published fields are immutable. A later observation of the same canonical
  content hash reuses the existing version without moving `collected_at` backward.
- Bronze has no author provenance, so `author` remains null. The deterministic MVP language check
  emits `vi` or `und`; `und` is stored as `INVALID` and is not published.
- Within one batch, `(article_id, content_hash)` is deterministically ranked by
  `(collected_at, ingestion_id)`. Existing hashes reuse their persisted version. New hashes are
  ordered by the same tuple and assigned after the persisted maximum version.
- A new hash whose observation time is not later than the latest stored revision fails the batch as
  an ambiguous late revision. P3-B does not manufacture an arbitrary version. A replay of any
  already-known hash remains idempotent, including an old hash observed after a newer revision.

Delta `MERGE` inserts by `(article_id, article_version)` and never overwrites a persisted revision.
This keeps the Silver row field-for-field consistent with the payload already handed to Kafka/NLP.
The acknowledgement ledger remains keyed by `(article_id, article_version)`, so a technical
duplicate neither creates a logical publication nor changes the payload represented by an existing
acknowledgement.

## Incremental read and failure semantics

P3-A performs insert-only Delta merges by `ingestion_id`. Delta supports streaming reads from an
append-only table, including insert-only merge commits, so P3-B uses a normal Delta Structured
Streaming source with its own persistent checkpoint. Change Data Feed is not enabled. If Bronze is
later changed to update or delete rows, this read strategy must be reviewed before deployment.

An invalid canonicalization fails the micro-batch with ingestion evidence; the streaming checkpoint
does not advance. An empty initial Bronze snapshot is a no-op. Local Silver uses four shuffle
partitions to keep the `local[2]` runtime bounded.

Silver is committed before Kafka publication. Pending eligible revisions are anti-joined against a
Delta acknowledgement ledger, published with Kafka `acks=all`, then acknowledged by
`(article_id, article_version)`. A crash after Silver commit leaves the streaming batch replayable;
on restart, the same Silver version is selected and any unacknowledged revision is published.
This is at-least-once delivery, not an atomic Delta/Kafka transaction. A crash after broker ACK but
before ledger commit can create a physical duplicate; downstream must deduplicate the logical key.
On a crash after Silver commit but before Kafka publication, replay reads the immutable persisted
revision and publishes that same payload before acknowledging it.

This remediation does not rewrite existing Delta tables. If a pre-existing revision was already
mutated by the former earliest-observation update, an owner-approved data assessment is required
before any rebuild or reconciliation; startup does not migrate or republish it automatically.

## Local operation

Start both streams and Redpanda from the repository root:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  up -d --build --wait
```

Restart only the Silver stream without deleting state:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  restart silver-processing
```

Run the bounded synthetic end-to-end smoke against fresh test volumes:

```bash
SE363_RUN_SILVER_INTEGRATION=1 \
uv run --project infra/docker/collectors --locked \
  env PYTHONPATH=src pytest -q tests/integration/test_spark_silver.py -s
```

Stop while retaining volumes with `docker compose ... down`. Remove only the local smoke state with:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  down -v --remove-orphans
```

## Integration evidence

The 2026-12-10 remediation smoke passed in 149.74 seconds with real Redpanda, both Spark streams,
and both Delta tables. Nine Bronze observations produced seven unique Silver article revisions and
six contract-valid `news.clean` messages: four initial eligible revisions, one third revision after
restart, and one revision recovered after the injected post-Silver/pre-Kafka crash. An earlier
same-hash observation delivered after version 1 was published retained version 1's original
`collected_at` in Silver and produced no extra logical Kafka message. One English synthetic article
was persisted as `INVALID` and not published. Missing and invalid publication timestamps remained
null; the offset timestamp normalized to UTC and the correct Ho Chi Minh City publication date.

## Known limitations

- The local single-broker, `local[2]` runtime is verification evidence, not production readiness.
- Language detection is a deterministic lightweight heuristic. It combines Vietnamese diacritics,
  common lexical evidence, minimum text evidence, and explicit English evidence. Clear unaccented
  Vietnamese business prose is accepted, while short, company/number-heavy, or conflicting text
  remains `und`. It is not a general-purpose language model and can still produce false positives
  or false negatives for code-switching, unusual vocabulary, and very short articles.
- Inline HTML cleaning is not publisher-specific boilerplate extraction. `raw_object_uri` resolution
  is unavailable in P3-B.
- Ambiguous late new-content revisions fail for investigation instead of being reordered.
- Version assignment assumes one active Silver writer. Repeated batches are idempotent, while an
  accidental concurrent writer must fail and retry through Delta optimistic concurrency; P3-B does
  not claim deterministic ordering across multiple simultaneous writers.
- Kafka publication is at-least-once; physical duplicates remain possible at the ACK/ledger boundary.
- CafeF, VnExpress, and Tuổi Trẻ full text remains rights-gated. Tests use synthetic content only.
- Historical batch parity, NLP, Gold, Airflow, cloud deployment, and P3-C or later phases are not
  implemented here.
