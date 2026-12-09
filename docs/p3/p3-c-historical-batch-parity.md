# P3-C Historical Batch and Batch/Streaming Parity Runbook

## Architecture and execution boundary

```text
Bronze-compatible JSONL -> Spark batch validation/filtering
  -> shared P3-A Bronze Delta MERGE
  -> shared P3-B bounded Delta stream (Trigger.AvailableNow)
  -> Silver Delta
```

`historical_app.py` is only an input and orchestration boundary. It does not implement a second
canonicalization or versioning path. Bronze validation and persistence call
`validate_bronze_batch`/`merge_bronze_batch`; Silver calls the existing `silver_app.run`, which in
turn calls `commit_silver_batch`. Identity, URL/text normalization and SHA-256 hashing continue to
come from `se363_contracts.semantics`.

The bounded Silver run uses the same checkpoint as the continuous writer for the selected target.
It advances that checkpoint with `Trigger.AvailableNow`, but sets `publish_news_clean=False`.
Historical revisions therefore do not create an uncontrolled bulk publication. There is no second
Kafka publisher, topic, table, state store, or Medallion layer.

Only one Silver writer may use a target/checkpoint. Before a backfill on the live local target:

1. Stop collectors and let P3-A/P3-B drain existing live work.
2. Stop both `spark-processing` and `silver-processing`.
3. Run the bounded historical command with the live Bronze/Silver/checkpoint paths.
4. Verify Delta readback, then restart both streaming services.

This is an operational cutover boundary, not a new cutover controller. Do not run the historical
job while `silver-processing` is active. Do not allow new live Bronze commits between draining the
live pipeline and the bounded process-only run: any commit consumed in that window would also be
intentionally omitted from `news.clean` publication.

## Input contract and bounds

Input is UTF-8 JSON Lines with one exact P0 `bronze.news_articles` payload per line. The maintained
synthetic examples are:

- `tests/fixtures/historical_batch_initial.jsonl`
- `tests/fixtures/historical_batch_incremental.jsonl`
- `tests/fixtures/historical_batch_invalid.jsonl`
- `tests/fixtures/historical_batch_late.jsonl`

Every line is validated through the existing P0 `news.raw` payload/key validator. The key is
derived only for validation from normalized source and canonical URL; `article_id` is not added to
Bronze. Invalid input fails before the Delta merge and reports input URI, synthetic partition and
row offset evidence. It is never silently dropped.

Supported bounds are `--input`, optional normalized `--source`, optional inclusive
`--published-from`/`--published-to`, required positive `--max-records`, and `--execution-mode`
(`bronze-silver` or `bronze-only`). Ordering before the limit is deterministic by
`(collected_at, ingestion_id)`. Publication dates use the shared P3-B timestamp parser and
`Asia/Ho_Chi_Minh`. When a date bound is requested, a matching record with missing, invalid or
timezone-naive `published_at_raw` fails explicitly; ingestion time is never substituted.

`bronze-only` is intended for isolated diagnostics. On a live target it leaves work for the normal
Silver stream and can consequently publish it, so the controlled historical cutover uses the
default `bronze-silver` mode.

## Local bounded backfill

The runtime and lock remain `infra/docker/spark-processing`; no separate historical project exists.
Build the current image, stop the two writers and run a fixture from the repository root:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  build spark-processing

docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  stop spark-processing silver-processing

docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  run --rm --no-deps \
  -v "$PWD/tests/fixtures:/data/input:ro" \
  spark-processing \
  --master 'local[2]' \
  --packages io.delta:delta-spark_2.12:3.3.2 \
  --conf spark.jars.ivy=/opt/spark/ivy \
  /opt/se363/src/se363_data_platform/streaming/historical_app.py \
  --input /data/input/historical_batch_initial.jsonl \
  --source synthetic-history \
  --max-records 100 \
  --bronze-path /data/bronze/news_articles \
  --silver-path /data/silver/articles \
  --checkpoint-path /data/checkpoints/bronze_to_silver \
  --publication-state-path /data/state/news_clean_publications
```

Run an incremental file with the same targets and checkpoint. The job reads only the bounded input;
the Silver checkpoint reads only unprocessed Bronze commits. It does not rescan the complete JSONL
corpus on each run.

## Replay, restart and cutover semantics

- Same `ingestion_id` and same payload is a Bronze no-op. Conflicting reuse fails.
- A different `ingestion_id` for the same article remains a distinct Bronze observation.
- The same canonical content hash reuses the existing Silver revision; a new later hash receives
  the next deterministic version.
- Duplicates available together when a revision is first created select the earliest
  `(collected_at, ingestion_id)` observation. A same-hash duplicate arriving in a later batch does
  not retroactively mutate the persisted revision, even when its observation timestamp is earlier.
- A crash after Bronze commit and before Silver is safe to retry: Bronze is a no-op and the
  unadvanced Silver checkpoint processes the committed observation once.
- Historical H1 followed by live H1 preserves both Bronze observations and one Silver revision.
  A later live H2 creates the next revision through the same P3-B logic.
- Historical processing itself does not publish `news.clean`. After cutover, the first actual live
  observation of an unpublished historical hash may publish that existing revision once through
  the normal P3-B ACK ledger; a pure historical rerun cannot publish it.

An unseen hash with `collected_at` at or before the latest persisted revision remains an ambiguous
late revision. Bronze keeps the observation, Silver fails without renumbering or overwriting, and
the checkpoint does not advance. Repair requires an owner-approved, correctly ordered bootstrap
into a fresh target or a future reconciliation design; P3-C deliberately does not implement one.

## Readback and parity test

Use the existing `delta_readback.py` and `silver_readback.py` commands from the P3-A/P3-B runbooks.
The maintained E2E test creates isolated Compose volumes, exercises historical initial/replay/
incremental/earlier-duplicate/invalid/crash/late cases, then sends the same seven valid observations
through real Redpanda, P3-A and P3-B. It compares the Silver schema and all 14 contract fields
without ordering or tolerance exceptions. Exact parity applies to equivalent inputs with equivalent
batch/arrival ordering. Different arrival ordering can select a different initial `collected_at`;
neither path retroactively reorders an already persisted revision:

```bash
SE363_RUN_P3C_INTEGRATION=1 PYTHONPATH=src \
uv run --project infra/docker/collectors --locked --group dev \
  pytest -q tests/integration/test_historical_parity.py
```

Verified local remediation evidence on 2026-12-10:

| Scenario | Bronze observations | Silver revisions | Result |
| --- | ---: | ---: | --- |
| Initial A/B/C | 3 | 3 | PASS |
| Same batch replay | 3 | 3 | PASS, no publication |
| Duplicate H1 + later A/H2 | 5 | 4 | PASS, A versions 1 and 2 |
| Earlier H1 duplicate + marker in later batch | 7 | 5 | PASS, A v1 remains immutable |
| Missing/invalid publication timestamp | included | included | Both Silver fields null |
| Invalid required field | unchanged | unchanged | Rejected before commit with evidence |
| Crash after Bronze + retry | 3 | 3 | PASS |
| Ambiguous late new hash | 8 | 5 | Bronze retained; Silver rejected |
| Historical versus live | 7 each | 5 each | Exact schema and 14-field rows equal |

The test passed in 271.41 seconds against Spark 3.5.10, Delta 3.3.2 and Redpanda 26.3.1. Evidence
is synthetic only; P1.2B rights remain unresolved, and this does not authorize collection of
publisher full text.

## Known limitations

- Single-writer safety and drain-before-cutover are operational procedures; there is no lock or
  cutover service.
- Ambiguous late unseen revisions remain fail-fast and can block checkpoint progress.
- Historical process-only mode intentionally does not perform batch NLP inference.
- Local synthetic integration proves functional parity, not production readiness, source rights,
  throughput, cloud deployment or recovery across distributed storage failures.
