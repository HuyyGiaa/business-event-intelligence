# Data Engineering / AI Integration Contracts V1

These interfaces keep orchestration and persistence with Data Engineering. The AI Engineer receives contract-valid records and returns model artifacts/results; they do not operate Spark, Airflow, Redpanda, or Delta persistence.

## Interface A — Data Engineer → Silver → AI Engineer

### Producer and consumer

- Producer owner: Data Engineer.
- Consumer owner: AI Engineer / NLP Worker.
- Live delivery: `news.clean`.
- Historical delivery: an immutable, versioned Silver snapshot or bounded replay serialized with the same `silver.articles` contract.

### Unit and required behavior

- Unit: one exact article revision, keyed by `(article_id, article_version)`.
- Payload includes normalized title/content, source, canonical URL, publication metadata, language, content hash, word count, and processing status.
- Only `VALID` and `VALID_REVISED` rows are inference-eligible.
- Delivery may repeat. AI consumers de-duplicate by article revision plus model version.
- Revision order is useful but not a correctness dependency: consumers reject/reconcile gaps and never synthesize missing versions.
- The Data Engineer is responsible for schema validation, canonicalization, normalization, rights filtering, Spark/Airflow execution, replay, and Silver persistence.
- The AI Engineer is responsible for input validation, deterministic model invocation by declared model version, and traceable outputs.

Executable schemas: `contracts/medallion/silver.articles.schema.json` and `contracts/kafka/news.clean.schema.json`.

### Definition of Done

- Historical and live fixtures validate against one Silver schema.
- Every accepted record has stable `article_id`, monotonic content-based `article_version`, and V1 `content_hash`.
- Duplicate delivery does not create a second inference result at the same model/target grain.
- Invalid/duplicate disposition rows are not presented as NLP work.
- Rights policy explicitly permits the content fields delivered to NLP.
- AI can run inference using only the message/snapshot plus approved model artifacts; no direct Delta/Spark/Airflow dependency is required.

## Interface B — AI Engineer → predictions/embeddings → Data Engineer and Event Engine

### Event Type prediction

- Input: one `(article_id, article_version)` with title, clean content, and language.
- Output: the same revision identifiers, one `event_type`, score, `model_version`, and UTC `predicted_at`.
- Event Type is article-level and is predicted once per article revision/model version.

Schemas: `contracts/nlp/event_type_input.schema.json`, `contracts/nlp/event_type_output.schema.json`.

### Target-aware Impact prediction

- Input: one article revision plus one resolved target company (`target_company_id`, `target_company_name`).
- Output grain: `(article_id, article_version, target_company_id, model_version)`.
- `PREDICTED` requires a non-null `impact` and `impact_confidence`.
- `NEEDS_REVIEW` requires `impact = null`; abstention is never coerced to `neutral`.
- Confidence remains a model score, not a ground-truth label.

Schemas: `contracts/nlp/target_impact_input.schema.json`, `contracts/nlp/target_impact_output.schema.json`.

### Internal Event Matching handoff

The NLP Worker combines Event Type and target-aware Impact outputs with an embedding in `analysis_handoff`. The embedding contains `model_version`, declared `dimension`, and numeric `vector`. The Event Engine verifies that `dimension == len(vector)` and that its configured matching model accepts that model/dimension.

This is an internal worker-to-engine interface, not a Kafka topic and not a Gold table. It creates no fourth topic. Data Engineering persists the approved analysis fields into `gold.article_analysis`; the embedding is not persisted there under V1.

Schema: `contracts/nlp/analysis_handoff.schema.json`.

### Definition of Done

- Every output validates before any persistence or event-state mutation.
- Output identifiers exactly match the input article revision and target where applicable.
- Event/impact labels are V1 enum values and scores are in `[0,1]`.
- Abstention round-trips as null impact plus `NEEDS_REVIEW`.
- `model_version` and prediction timestamp are present for traceability.
- Replaying an identical output is idempotent at its logical grain.
- Embedding dimension and vector length agree; incompatible models/dimensions are rejected before matching.
- Event Matching receives all needed inference data without the AI Engineer writing Delta/PostgreSQL or managing platform orchestration.
- No output or persisted analysis contains an Aspect field.

## Annotation contract V1

The annotation unit references one exact `(article_id, article_version)` and stores labels rather than copying source full text. It supports one article-level Event Type label and zero or more entries in `target_impacts`, each with a target company and Impact label, plus annotator/reviewer workflow state, guideline version, evidence span, and notes.

Annotation data may only reference source content approved for that purpose. Inter-annotator agreement, adjudication policy, and final label definitions are annotation-pilot decisions; silent relabeling of the V1 taxonomy is not allowed.

Schema: `contracts/annotation.schema.json`.

## Responsibility boundary

| Concern | Data Engineer | AI Engineer / NLP Worker | Event Engine |
|---|---|---|---|
| Canonical URL, revision, Silver quality | owns | consumes | consumes identity |
| Spark/Airflow/Redpanda/Delta | owns | no dependency to operate | no dependency to operate |
| Event Type and Impact inference | transports/persists | owns | consumes |
| Embedding creation | no Gold/topic persistence | owns | consumes internally |
| Event match/fusion/version update | persists outputs | provides features | owns |
| Rights filtering and audit metadata | enforces platform gate | respects approved dataset | preserves evidence provenance |
