# P1.1 Lawful Annotation Dataset Plan

This is a rights and dataset-feasibility plan, not a crawler or P1.2 implementation. It preserves the P0 architecture and the two MVP tasks only: Article → Event Type and Article + Target Company → Impact.

## Corpus admission gate

No item enters a downloaded or annotated corpus unless an owner-approved rights record says **yes** to all applicable actions:

1. collect the named content through the named access method;
2. store it for a stated duration and in the stated locations;
3. show it to authorized annotators and create labels/derived records;
4. use it for model training, validation and evaluation;
5. retain or delete originals, labels and derived artifacts under explicit rules.

An RSS URL or crawl permission cannot satisfy this gate.

## Minimum rights manifest

The future pilot should maintain a reviewed manifest alongside, but not inside, the P0 article contracts:

| Field | Purpose |
|---|---|
| `source_id`, `item_url`, `source_item_id` | Tie the decision to an exact item and publisher. |
| `content_owner`, `third_party_content` | Prevent publisher permission from leaking onto syndicated content. |
| `license_or_permission_id`, `evidence_url`, `evidence_captured_at` | Preserve the controlling evidence and its review date. |
| `may_collect`, `may_store`, `may_annotate`, `may_train`, `may_redistribute` | Machine-checkable action gates; no implied rights. |
| `allowed_purpose`, `allowed_users`, `allowed_locations` | Constrain academic/internal/commercial and annotator access. |
| `attribution_text` | Make required credit reproducible. |
| `retention_until`, `takedown_sla` | Enforce expiration and withdrawal. |
| `reviewer`, `approved_at` | Record accountable approval. |

This manifest is audit metadata, not a new platform layer, Kafka topic, Gold table or production service.

## Proposed dataset path

### Stage 0 — rights acquisition

- Ask CafeF, VnExpress and Tuổi Trẻ for written research/data terms using the owner/legal questions in the evidence report.
- In parallel, seek approved exchange access for HNX/HOSE disclosures and explicit annotation/ML confirmation from Báo Điện tử Chính phủ.
- VOA-exclusive Vietnamese text may be evaluated without waiting for publisher negotiation, but every item must be manually screened for third-party credits before download.

### Stage 1 — rights-safe feasibility sample

After an owner approves a source, select 50–100 candidate items using titles/metadata first. Download full text only for items whose rights manifest passes. Stratify by event type, company, date and source; do not sample solely from high-volume companies.

The sample must answer:

- Does the text name a usable target company?
- Is one approved Event Type supported by evidence?
- Can Impact be judged for that target, including valid `NEEDS_REVIEW` abstention?
- Are timestamps/canonical URLs stable enough for historical and live identity?
- Are enough independent sources covering the same event to test matching/fusion?

### Stage 2 — annotation pilot

- Use the existing P0 annotation schema; do not add Aspect.
- Annotators receive plain articles/target company and guidelines, not Spark, Airflow or Delta responsibilities.
- Use dual annotation plus adjudication for ambiguous Event Type/Impact cases.
- Split train/validation/test by event cluster and company/time where practical so revisions and syndicated copies cannot cross splits.
- Count multiple revisions of one article as one article for coverage metrics; retain revision provenance.
- Preserve `NEEDS_REVIEW`; never convert abstention to neutral.

### Stage 3 — corpus acceptance

Owner acceptance requires both rights sufficiency and dataset sufficiency:

- zero items without a passing rights manifest;
- all third-party exclusions enforced and attribution generated;
- retention/takedown drill succeeds;
- event taxonomy and target-aware Impact achieve acceptable inter-annotator agreement;
- event/source/company distributions are not dominated by one publisher or issuer;
- enough multi-source event clusters exist to test event matching;
- event-level leakage checks pass.

## Lawful starting mix

- **Rights-cleared seed:** only VOA-exclusive Vietnamese text that passes item-level ownership review. Treat this as a feasibility seed, not the representative training set.
- **Primary evidence:** HNX/HOSE disclosures only after an approved access/license agreement.
- **Policy evidence:** government/MOIT content only after written clarification covers annotation and ML.
- **Editorial corpus:** at least one representative Vietnamese business publisher under written license, preferably supplemented by a second independent publisher.
- **Synthetic data:** retain existing P0 fixtures for contract tests only; do not treat them as model-training evidence.

## Retention and takedown

The future corpus process must be able to locate every copy/label by source item, stop new use at license expiry, remove originals within the agreed SLA, record tombstones, and decide contractually whether labels, embeddings and model weights must also be deleted. Until those answers are written, use no indefinite retention default.

## P1.2 entry conditions

P1.2 may start only after:

1. owner/legal approves the exact source and item-level inclusion policy;
2. at least one representative Vietnamese business source and sufficient complementary sources pass all collection/storage/annotation/training rights;
3. access method, attribution, retention, takedown, user-agent and rate are written;
4. the 50–100-item rights-safe sample is approved;
5. taxonomy/guideline owners authorize the annotation pilot.

Current verdict: **`P1_1_BLOCKED`**. Do not start P1.2 or a production crawler.
