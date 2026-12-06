# P0 Data Contracts Design

## Intent

Freeze the SE363 P0 data boundaries before any crawler or production pipeline is built. The contracts must let Data Engineering and AI Engineering work independently while preserving replay, revision, and event-lifecycle correctness.

## Goals

- Define the seven Bronze/Silver/Gold logical tables and the three approved Kafka topics.
- Define NLP Event Type, target-aware Impact, internal embedding handoff, and annotation contracts.
- Make owner-approved identity, hashing, timestamp, revision, snapshot, replay, and abstention decisions executable through synthetic fixtures and tests.
- Preserve the P1.1 rights gate without collecting article full text.

## Non-goals and anti-goals

- No Spark jobs, Airflow DAGs, collectors, NLP models, event engine, PostgreSQL projector, cloud resources, or P1-P10 implementation.
- No Raw medallion layer, Aspect Classification, extra Gold tables, or extra Kafka topics.
- No full-text crawling or training-data acquisition.

## Constraints

- Architecture remains News Sources -> Collectors -> Redpanda -> Spark -> Bronze -> Silver -> NLP -> Event Matching/Fusion -> event.updates -> PostgreSQL + Gold Delta.
- Historical and live paths share the same Silver and downstream contracts.
- All timestamps are UTC; `published_date` is derived in `Asia/Ho_Chi_Minh`.
- Gold contains exactly five logical tables. Kafka contains exactly three topics.

## Approaches considered

1. **JSON Schema plus small reference semantics (selected).** Language-neutral contracts, real validation, and a few pure functions that pin identity/replay rules without becoming a pipeline.
2. **Documentation-only contracts.** Smaller, but cannot prove required replay, revision, or abstention behavior.
3. **Avro/Protobuf and generated code.** Strong, but adds tooling and schema-registry decisions outside P0.

## Design

Schemas use JSON Schema Draft 2020-12 with `additionalProperties: false`. Shared definitions hold enums and primitive formats. Each logical table/topic has its own schema. NLP contracts remain separate from persistence: embeddings are present only in the internal NLP handoff contract.

Canonical article identity is SHA-256 over lowercase normalized source, a newline, and canonical URL. URL canonicalization lowercases scheme/host, removes fragments/default ports and known tracking parameters, preserves business query parameters, sorts remaining query parameters, and preserves path case. Content hashing is SHA-256 over NFC-normalized title, two newlines, and NFC-normalized clean content after deterministic whitespace normalization.

Distinct normalized content hashes for one article receive monotonically increasing versions in first-observed order. Delivery retries preserve `ingestion_id`; separate observations may duplicate content without creating another logical article or version.

Event updates contain a full current-state snapshot. An update is applied once by unique `update_id`, only when `event_version` is the next version. Replays and stale versions are no-ops; gaps are rejected for reconciliation. Event article counts use distinct `article_id`, not revision rows.

## Builder calls

- Use Python 3.11+ and the existing `jsonschema` validator only for tests; production contracts remain plain JSON.
- Annotation rows reference immutable Silver `(article_id, article_version)` rather than copying licensed article text.
- Confidence fields are numeric model scores in `[0, 1]`; documentation explicitly states they are not calibrated truth probabilities.

