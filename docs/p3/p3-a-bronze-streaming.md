# P3-A Redpanda to Bronze Delta Runbook

## Implemented architecture

```text
P2 NewsRawProducer -> Redpanda news.raw -> Spark Structured Streaming
  -> P0 envelope validation -> foreachBatch Delta MERGE
  -> /data/bronze/news_articles
```

The Kafka key remains the stable `article_id`. The Delta table contains only the 14 fields in the
P0 `bronze.news_articles` contract, and its observation identity is `ingestion_id`. Spark validates
the complete key/value envelope before a micro-batch can write. It does not derive Silver fields or
interpret `published_at_raw`.

`foreachBatch` uses a Delta `MERGE` keyed only by `ingestion_id`. A replay of the same observation
is a no-op, while a new observation of the same article remains a separate Bronze row. Reusing an
`ingestion_id` with a different payload fails as a conflict instead of overwriting committed data.
This provides idempotent Bronze writes for the documented replay cases; it is not an exactly-once
end-to-end claim.

## Pinned runtime

- Apache Spark / PySpark: 3.5.10, Scala 2.12, Java 17, Python 3.10.
- Delta Lake: 3.3.2 (`io.delta:delta-spark_2.12:3.3.2`).
- Spark Kafka connector: `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.10`.
- Redpanda: 26.3.1, reused unchanged from P2.
- uv: 0.13.13; the independent lock is `infra/docker/spark-processing/uv.lock`.

The Docker build resolves and caches the pinned JVM packages. Python dependencies are isolated in
`infra/docker/spark-processing`; the Collector project and lockfile are unchanged.

## Start the local pipeline

From the repository root:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  up -d --build

docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  ps -a
```

The named `bronze-data` and `checkpoint-data` volumes persist the table and streaming checkpoint
across a normal `down`/`up` or container restart.

## Publish synthetic observations

The integration smoke is the maintained bounded publisher. It calls the existing P2
`NewsRawProducer`, publishes only synthetic contract-valid observations, and verifies Delta:

```bash
SE363_RUN_SPARK_INTEGRATION=1 \
uv run --project infra/docker/collectors --locked \
  pytest -c infra/docker/collectors/pyproject.toml \
  tests/integration/test_spark_bronze.py -v -s
```

Run this smoke against fresh test volumes. It publishes a physical duplicate, a second observation
with the same article key, and an observation after Spark restart. It then publishes one intentionally
invalid synthetic payload at the wire boundary. The negative case must stop the streaming process,
leave Bronze unchanged, and fail again at the same uncommitted input after restart.

## Delta readback

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  run --rm --no-deps \
  --entrypoint /opt/spark/bin/spark-submit spark-processing \
  --master 'local[1]' \
  --packages io.delta:delta-spark_2.12:3.3.2 \
  --conf spark.jars.ivy=/opt/spark/ivy \
  /opt/se363/src/se363_data_platform/streaming/delta_readback.py \
  --table-path /data/bronze/news_articles
```

The JSON result includes the exact table schema, record count, distinct `ingestion_id` count, and
rows ordered by observation identity. Timestamps are stored and displayed in UTC.

## Checkpoint, restart, and failure semantics

- New checkpoints start at Kafka `earliest`; an existing checkpoint resumes its recorded offsets.
- Delta and checkpoint paths are stable and use different named volumes.
- A successfully committed Delta batch is safe to replay because the merge is idempotent by
  `ingestion_id`.
- Invalid envelopes and conflicting uses of one `ingestion_id` raise with topic/partition/offset
  evidence. The batch does not write and its checkpoint does not advance.
- Restart Spark without deleting state:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  restart spark-processing
```

## Stop and clean up

Stop containers but retain local data:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  down
```

Delete the local Redpanda, Bronze, and checkpoint test volumes:

```bash
docker compose \
  -f infra/docker/redpanda/docker-compose.yml \
  -f infra/docker/spark-processing/docker-compose.yml \
  down -v --remove-orphans
```

## Limitations

- Local single-broker Redpanda and local Spark are development-only.
- Invalid input is fail-fast and replayable; P3-A does not add a DLQ or a new topic.
- CafeF, VnExpress, and Tuổi Trẻ remain rights-gated. This pipeline does not enable live full-text
  crawling, and the smoke uses synthetic content only.
- Silver processing, historical batch integration, `news.clean`, NLP, Gold, Airflow, cloud storage,
  monitoring, and deployment remain outside P3-A.
