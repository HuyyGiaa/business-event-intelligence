# P2 Redpanda and Live News Ingestion

## Architecture and scope

P2 extends the existing Collector runtime; it does not create a second Python runtime:

```text
RSS metadata -> metadata-only poller -> discovery cursor/state

synthetic or rights-approved article payload
  -> source adapter/extraction
  -> P0 Bronze observation
  -> news.raw validation
  -> acknowledgement-aware Kafka producer
  -> Redpanda news.raw
  -> publication acknowledgement state
```

The live collector is independent of Airflow and user prompts. It supports continuous polling,
bounded retry, source/category selection, restart from atomic local state, and SIGINT/SIGTERM
shutdown. P2 does not add Spark, Delta, NLP, event processing, or any P3-P10 component.

## `news.raw` wire contract

- Kafka topic: `news.raw`.
- Kafka key: stable `article_id` returned by
  `se363_contracts.semantics.article_id_for(source, canonical_url)`.
- Kafka value: one complete `bronze.news_articles` JSON object.
- Pre-publish validation: the logical `{key, value}` envelope is validated against
  `contracts/kafka/news.raw.schema.json` before the value is serialized.
- `ingestion_id`: identifies an observation. It is stable across retry of the same observation,
  while a content revision receives a new observation ID.
- Delivery: at least once. An acknowledgement may reach the broker immediately before a process
  failure, so restart can create a duplicate physical message. Downstream P3 must deduplicate by
  the committed P0 identity/revision semantics.

No exactly-once end-to-end guarantee is claimed.

## Local Redpanda

The Compose file pins the official Redpanda `v26.3.1` image, runs one development broker, mounts a
persistent named volume, exposes Kafka on `localhost:19092`, and creates only the P2 business topic
`news.raw`. No Console or monitoring stack is included.

Start and verify:

```bash
docker compose -f infra/docker/redpanda/docker-compose.yml up -d
docker compose -f infra/docker/redpanda/docker-compose.yml ps -a
docker compose -f infra/docker/redpanda/docker-compose.yml exec -T redpanda \
  rpk cluster info -X brokers=redpanda:9092
docker compose -f infra/docker/redpanda/docker-compose.yml exec -T redpanda \
  rpk topic list -X brokers=redpanda:9092
```

Stop while preserving broker data:

```bash
docker compose -f infra/docker/redpanda/docker-compose.yml down
```

Delete the local broker and its data explicitly:

```bash
docker compose -f infra/docker/redpanda/docker-compose.yml down -v
```

## Collector commands

Continuous source polling is metadata-only. It never follows article links and never publishes a
metadata record into `news.raw` because such a record cannot satisfy the P0 Bronze payload
contract:

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli poll-live \
  --source vnexpress --category kinh-doanh \
  --max-articles 100 --poll-interval 300 \
  --state var/collectors/live-state.json
```

`--rss-file` can replace the network feed for a controlled run. `--max-cycles` bounds a diagnostic
run; omit it for the always-on process.

Publish local synthetic fixtures through the contract-valid Kafka path:

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli publish-fixtures \
  --source vnexpress --category kinh-doanh --max-articles 10 \
  --state var/collectors/live-state.json \
  --rss-file path/to/feed.rss --article-dir path/to/article-fixtures \
  --brokers localhost:19092
```

The fixture naming rule remains `<article_id>.html`.

## State, retry, and restart

- Discovery metadata records `rights_scope=METADATA_DISCOVERY_ONLY` and a processing disposition.
- Discovery cursor, observation reservation, and per-topic publication acknowledgement are
  separate state branches.
- Reading an RSS item never marks its content as published.
- The observation is reserved before publish, retaining `ingestion_id` and `collected_at` across
  retry/restart.
- Producer attempts are bounded. Broker errors leave publication state unacknowledged.
- Publication state and its per-topic cursor advance only after the delivery callback confirms a
  broker acknowledgement.
- Atomic state writes continue to use same-directory temporary files, `fsync`, and `os.replace`.

## Rights boundary

CafeF, VnExpress, and Tuổi Trẻ remain metadata-discovery candidates only. Their metadata is not
converted into fake full text, and `rights_scope` is not smuggled through unapproved payload fields
or Kafka headers. Live full-text publication remains unavailable until the source-specific rights
gate is approved. Anti-bot controls, paywalls, robots restrictions, and rate limits are never
bypassed.

## Integration smoke

With local Redpanda running:

```bash
SE363_RUN_REDPANDA_INTEGRATION=1 \
SE363_KAFKA_BROKERS=localhost:19092 \
uv run --project infra/docker/collectors --locked \
  pytest -c infra/docker/collectors/pyproject.toml \
  tests/integration/test_redpanda_live.py -v
```

The smoke test publishes a synthetic observation, restarts the collector, verifies an acknowledged
replay is skipped, publishes a changed revision with the same article key, deliberately replays the
first observation as a physical duplicate, consumes all records, and validates every reconstructed
P0 envelope. The expected evidence is three physical messages, two distinct `ingestion_id` values,
and one logical `article_id` key.

References: [Redpanda single-broker Docker example](https://docs.redpanda.com/labs/docker-compose/single-broker/),
[Redpanda topic management](https://docs.redpanda.com/streaming/current/develop/manage-topics/config-topics/),
and [Confluent Python producer delivery callbacks](https://docs.confluent.io/kafka-clients/python/current/index.html).
