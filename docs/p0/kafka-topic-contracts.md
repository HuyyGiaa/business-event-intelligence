# Kafka Topic Contracts V1

Status: implemented P0 draft, 06/12/2026. The only approved topics are `news.raw`, `news.clean`, and `event.updates`. Schemas are in `contracts/kafka/`; this document defines keys, delivery, ordering, and replay behavior.

## Common rules

- Transport is at-least-once. Producers and consumers must be retry-safe.
- The executable JSON Schema identified by `$id` is the authoritative contract version. A
  `schema_version = "1.0.0"` field is present in `news.raw` because its value is the complete
  Bronze observation. `news.clean` has no payload `schema_version`: its value is the exact
  14-field `silver.articles` record. `event.updates` carries its schema version in the committed
  envelope. Incompatible changes still require a versioned contract and a planned compatibility
  window.
- Timestamps are RFC 3339 UTC. Payload schemas reject unknown fields.
- Historical replay and live delivery use the same message schemas. A producer mode is not encoded as a different payload shape.
- These topics are contracts, not authorization to collect or store source full text.

## `news.raw`

- Purpose: Collector to Bronze ingestion.
- Key: stable `article_id`, computed by `se363_contracts.semantics.article_id_for`
  from normalized `source` and canonical URL. All observations and revisions of one
  logical article therefore share a partition key.
- Value: one complete `bronze.news_articles` observation, including its required
  `schema_version` field.
- Identity: the key identifies the logical article. A new source observation gets a new
  `ingestion_id`; retries of that same observation reuse it. `ingestion_id` and
  `source_item_id` are never used as the Kafka key.
- Delivery: duplicate physical deliveries are allowed. Downstream Bronze writes treat a repeated
  `ingestion_id` idempotently; a distinct observation of the same article is retained even when
  content is unchanged.
- Ordering: no cross-observation ordering guarantee is required. Bronze uses `collected_at` and `ingestion_id` for deterministic processing.
- Rights gate: `raw_content`/`raw_html` may be populated only for sources and uses with verified permission.

## `news.clean`

- Purpose: Silver to NLP Worker handoff.
- Key: `article_id` so revisions for one logical article share a partition.
- Value: one complete 14-field `silver.articles` revision. There is no additional envelope and no
  `schema_version` field in the value.
- Logical identity: `(article_id, article_version)`.
- Eligibility: publish only `processing_status = VALID` or `VALID_REVISED`.
- Idempotency: consumers upsert or de-duplicate on `(article_id, article_version)`; a replay must not produce a second analysis for the same model/target grain.
- Ordering: within a key, consumers expect increasing `article_version`, but must tolerate replay and reject or reconcile gaps instead of inventing a revision.
- Compatibility: bounded historical Spark output and live Spark output serialize the identical contract.

## `event.updates`

- Purpose: Event Engine to PostgreSQL and Gold Delta current/history consumers.
- Key: `event_id`.
- Value: `schema_version` plus an envelope containing `update_id`, monotonic `event_version`, action, full current event snapshot, full history snapshot, and the analyses/memberships/evidence associated with the update.
- Identity: `update_id` is globally unique. `(event_id, event_version)` is also unique.
- Idempotency: a previously applied `update_id` is a replay and has no effect.
- Monotonicity: a consumer applies only `current_version + 1`. A version less than or equal to current is stale/replay and cannot overwrite state. A version gap is rejected and sent to reconciliation; it is never silently skipped.
- Snapshot rule: the envelope version, history version, and embedded business-event version must agree. History stores a full state snapshot, not a delta.
- Persistence: one transaction should atomically record the update/history and replace current event state. The exact storage transaction is a P1+ implementation concern, but these invariants are binding.
- Evidence and membership reference exact `(article_id, article_version)` revisions. `article_count` counts distinct `article_id` values, not revisions.

## Compatibility policy

- Additive optional fields require evidence that old consumers ignore them; current V1 schemas intentionally reject unknown fields, so such a change still requires coordinated schema rollout.
- Removing fields, changing types, enum meanings, keys, identity, or hash rules is incompatible.
- A producer must validate before publish. A consumer must validate before side effects.
- Malformed, unauthorized-content, version-gap, or contract-unknown messages are quarantined by the future pipeline; no DLQ or production component is introduced in P0.

## Open implementation decisions

- Retention, partition count, replication, compression, and broker ACLs require environment/load data and are intentionally not guessed in P0.
- The concrete schema-registry serialization (JSON Schema versus another compatible wire encoding) is not selected here. The committed JSON Schemas define logical V1 behavior.
- The operational reconciliation channel for version gaps is a later implementation decision and must not become a fourth business topic without owner approval.
