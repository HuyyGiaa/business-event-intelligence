# Data Contracts V1

Status: implemented P0 draft, 06/12/2026. Binding source: [SE363 implementation plan](https://docs.google.com/document/d/1CUv9bBLFa_uBW2kgT3Z8VAFRJk_kTOdjCAGsPihWqIE/edit), especially sections 17-21. Executable schemas under `contracts/` are authoritative for machine validation; this document explains semantics and provenance.

## Global conventions

- Storage timestamps are RFC 3339 UTC with `Z`. `published_date` is the calendar date of `published_at` in `Asia/Ho_Chi_Minh`; it is not event occurrence time.
- Confidence and matching scores are numbers in `[0,1]`. They are model/algorithm scores, not ground-truth labels or calibrated probabilities.
- Nullable columns are still present in serialized records with JSON `null`.
- Historical and live processing use the same Silver and downstream schemas and identity algorithms.
- All schemas reject unspecified fields. Aspect Classification is absent by design.

## Identity and hashing V1

### Canonical URL

1. Trim surrounding whitespace; accept absolute HTTP(S) URLs only.
2. Lowercase scheme and host; remove default ports `:80`/`:443` and fragments.
3. Collapse repeated path slashes and remove a non-root trailing slash. Preserve path case.
4. Remove `utm_*`, `fbclid`, `gclid`, `mc_cid`, and `mc_eid` query parameters.
5. Preserve all other query parameters and sort them by key/value.

`article_id = lowercase_hex(SHA-256(lower(trim(source)) + "\n" + canonical_url))`.

### Normalized content

Normalize title and clean content independently using Unicode NFC, CRLF/CR to LF, collapsed horizontal whitespace, trimmed lines, at most one blank line between text blocks, and trimmed outer whitespace.

`content_hash = lowercase_hex(SHA-256(normalized_title + "\n\n" + normalized_clean_content))`.

Within one `article_id`, the first distinct normalized content hash is version 1; each newly observed distinct hash increments the version. Repeated content keeps the existing version. A retry of one observation preserves `ingestion_id`; a separate observation receives a new `ingestion_id` even if its content is a duplicate.

## Bronze: `bronze.news_articles`

Grain: one collector observation. Identity: `ingestion_id`. At-least-once delivery and duplicate observations are valid.

| Field | Type | Null | Provenance | Semantics |
|---|---|---:|---|---|
| `ingestion_id` | STRING | no | Collector | Stable across delivery retries of the same observation |
| `source` | STRING | no | Collector/source registry | Stable source key |
| `source_item_id` | STRING | yes | Source | RSS/API ID when available |
| `original_url` | STRING URI | no | Source | URL observed by collector |
| `raw_title` | STRING | yes | Source | Unnormalized title |
| `raw_content` | STRING | yes | Source | Collected text only when rights permit |
| `raw_html` | STRING | yes | Source | Collected HTML only when rights permit |
| `raw_object_uri` | STRING URI | yes | Collector/storage | Optional pointer; not a Raw layer |
| `published_at_raw` | STRING | yes | Source | Original timestamp representation |
| `collected_at` | TIMESTAMP UTC | no | Collector | Observation time |
| `content_hash` | SHA-256 STRING | yes | Collector | Optional pre-normalization transport hash |
| `collector_version` | STRING | no | Collector | Parser/retrieval implementation version |
| `schema_version` | STRING | no | Collector | `1.0.0` |
| `ingestion_timestamp` | TIMESTAMP UTC | no | Collector | Platform ingestion time |

At least one of `raw_content`, `raw_html`, or `raw_object_uri` must be non-empty. Bronze never silently deduplicates.

## Silver: `silver.articles`

Grain and logical identity: `(article_id, article_version)`.

| Field | Type | Null | Provenance | Semantics |
|---|---|---:|---|---|
| `article_id` | SHA-256 STRING | no | Spark | Stable source + canonical URL identity |
| `article_version` | INT >= 1 | no | Spark | Increments only for distinct normalized content |
| `source` | STRING | no | Bronze | Source key |
| `canonical_url` | STRING URI | no | Spark | V1 URL algorithm |
| `title` | STRING | no | Spark | Non-empty normalized title |
| `clean_content` | STRING | no | Spark | Non-empty normalized content for NLP-valid records |
| `published_at` | TIMESTAMP UTC | yes | Source/Spark | Never replaced by `collected_at` |
| `collected_at` | TIMESTAMP UTC | no | Bronze | Earliest observation represented by this record |
| `language` | STRING | no | Spark | Detected/validated language code |
| `author` | STRING | yes | Source/Spark | Normalized source author |
| `content_hash` | SHA-256 STRING | no | Spark | V1 normalized content hash |
| `word_count` | INT >= 0 | no | Spark | Count over normalized content |
| `published_date` | DATE | yes | Spark | Asia/Ho_Chi_Minh date derived from `published_at` |
| `processing_status` | ENUM | no | Spark | `VALID`, `VALID_REVISED`, `INVALID`, `DUPLICATE`, `LATE` |

`news.clean` publishes only `VALID` and `VALID_REVISED` records. Other dispositions remain auditable and are not silently dropped. Cross-source articles are not merged in Silver.

## Gold contracts

### `gold.article_analysis`

Grain: `(article_id, article_version, target_company_id, model_version)`.

| Field | Type | Null | Provenance |
|---|---|---:|---|
| `article_id` | SHA-256 STRING | no | Silver reference |
| `article_version` | INT | no | Silver reference |
| `target_company_id` | STRING | no | NLP target resolution |
| `target_company_name` | STRING | no | NLP target resolution |
| `event_type` | EventType | no | NLP Event Type model |
| `impact` | Impact | yes | NLP target-aware Impact model |
| `event_confidence` | DOUBLE `[0,1]` | no | NLP score |
| `impact_confidence` | DOUBLE `[0,1]` | yes | NLP score |
| `prediction_status` | PredictionStatus | no | NLP worker |
| `model_version` | STRING | no | NLP model registry/release |
| `analyzed_at` | TIMESTAMP UTC | no | NLP worker |

`PREDICTED` requires non-null impact and impact score. `NEEDS_REVIEW` requires `impact = null`; it must never be converted to `neutral`. Event Type is predicted once per article revision and may be denormalized across target rows. There is no Aspect field.

### `gold.event_membership`

Grain: `(article_id, article_version, event_id, matching_version)`; all fields are required.

| Field | Type | Provenance |
|---|---|---|
| `article_id` | SHA-256 STRING | Silver/NLP revision reference |
| `article_version` | INT >= 1 | Silver/NLP revision reference |
| `event_id` | STRING | Event Engine |
| `matching_score` | DOUBLE `[0,1]` | Event Matching |
| `matching_version` | STRING | Event Matching model/rules version |
| `assigned_at` | TIMESTAMP UTC | Event Engine |

Reprocessing the same revision/matching version upserts the same logical membership. A newer article revision may have its own membership row, but `article_count` counts distinct `article_id`, not membership rows or revisions.

### `gold.business_events`

Grain: one current logical event state by `event_id`; all fields are required.

| Field | Type | Null | Provenance |
|---|---|---:|---|
| `event_id` | STRING | no | Event Engine |
| `event_type` | EventType | no | Fused NLP analyses/Event Engine |
| `companies` | ARRAY of `{company_id, impact}` | no | Target-aware analyses/Event Engine |
| `first_seen` | TIMESTAMP UTC | yes | Event Engine aggregate over evidence publication time |
| `last_seen` | TIMESTAMP UTC | yes | Event Engine aggregate over evidence publication time |
| `article_count` | INT >= 1 | no | Event Engine distinct `article_id` count |
| `source_count` | INT >= 1 | no | Event Engine distinct source count |
| `lifecycle_status` | LifecycleStatus | no | Event Engine |
| `event_version` | INT >= 1 | no | Event Engine monotonic version |
| `updated_at` | TIMESTAMP UTC | no | Event Engine |

`first_seen` and `last_seen` are the min/max publication times of linked evidence with known `published_at`, never crawler times. If no linked evidence has a known publication time, both aggregates remain null; unknown values are never replaced by crawler time. Companies carry target-specific impact; no global impact is inferred.

### `gold.event_state_history`

Grain: one `(event_id, event_version)` update, uniquely identified by `update_id`.

| Field | Type | Null | Provenance |
|---|---|---:|---|
| `update_id` | STRING | no | Event Engine |
| `event_id` | STRING | no | Event Engine |
| `event_version` | INT >= 1 | no | Event Engine |
| `action` | EventAction | no | Event Engine |
| `previous_status` | LifecycleStatus | yes | Prior event state/Event Engine |
| `new_status` | LifecycleStatus | no | New event state/Event Engine |
| `state_snapshot` | `gold.business_events` object | no | Event Engine full snapshot |
| `updated_at` | TIMESTAMP UTC | no | Event Engine |

Consumers record each `update_id` once. Only the next monotonic version applies; replay and stale versions cannot overwrite current state; a version gap is rejected for reconciliation.

### `gold.event_evidence`

Grain: one evidence reference by `evidence_id`.

| Field | Type | Null | Provenance |
|---|---|---:|---|
| `evidence_id` | STRING | no | Event Engine |
| `event_id` | STRING | no | Event Engine |
| `article_id` | SHA-256 STRING | no | Silver revision reference |
| `article_version` | INT >= 1 | no | Silver revision reference |
| `source` | STRING | no | Silver/source |
| `original_url` | STRING URI | no | Bronze/source |
| `evidence_excerpt` | STRING | yes | NLP/Event Engine, rights-gated |
| `published_at` | TIMESTAMP UTC | yes | Source via Silver |

The exact article revision is retained. Replaying the same `evidence_id` is idempotent; implementations must also prevent the same event/article revision from being counted twice under different delivery attempts. `evidence_excerpt` remains null when rights do not permit storage. Evidence records provenance; it does not independently certify a claim as true.

## Enums V1

- EventType: `earnings`, `business_deal`, `legal_regulatory`, `product_operations`, `corporate_change`, `other`.
- Impact: `positive`, `negative`, `neutral`.
- PredictionStatus: `PREDICTED`, `NEEDS_REVIEW`.
- LifecycleStatus: `NEW`, `DEVELOPING`, `CONFIRMED`, `CONFLICTING`, `STALE`, `CLOSED`.
- EventAction: `CREATED`, `ARTICLE_ATTACHED`, `EVIDENCE_ADDED`, `STATUS_CHANGED`, `EVENT_REOPENED`.
- AnnotationStatus: `PENDING`, `IN_PROGRESS`, `COMPLETED`.
- ReviewStatus: `NOT_REVIEWED`, `AGREED`, `NEEDS_ADJUDICATION`, `ADJUDICATED`.

The Event Type and Impact taxonomies remain draft business taxonomies pending the annotation pilot. Changing label meaning requires a new guideline/model/contract version, not an in-place reinterpretation.
