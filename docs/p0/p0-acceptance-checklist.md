# P0 Acceptance Checklist

Status reflects repository evidence as of 06/12/2026. `[x]` means implemented and locally verifiable; `[ ]` is an explicit gate or later implementation item.

## Architecture and scope

- [x] Baseline path remains News Sources → Collectors → Redpanda → Spark → Bronze → Silver → NLP → Event Matching/Fusion → `event.updates` → PostgreSQL + Gold Delta.
- [x] Historical path remains Airflow + bounded Spark batch.
- [x] No fourth Raw layer, Aspect Classification, crawler, Spark job, production pipeline, or extra technology was added.
- [x] Exactly seven table schemas: Bronze 1, Silver 1, Gold 5.
- [x] Exactly three Kafka topic schemas: `news.raw`, `news.clean`, `event.updates`.

## Contract completeness

- [x] Schema, types, required/nullability, provenance, identity, batch/live compatibility, deduplication, and idempotency are documented.
- [x] V1 enums and unknown-field rejection are executable.
- [x] URL/content normalization and SHA-256 algorithms are documented and have reference implementations.
- [x] Bronze retains duplicate observations; retry keeps the observation's `ingestion_id`.
- [x] Silver logical identity is `(article_id, article_version)` and new content alone increments the version.
- [x] UTC timestamps and Asia/Ho_Chi_Minh `published_date` are explicit.
- [x] Event `first_seen`/`last_seen` use evidence publication time, not crawler time, and remain null when no publication time is known.
- [x] Event history carries a full current-state snapshot.
- [x] `update_id` replay and stale `event_version` cannot overwrite current state; a version gap is rejected.
- [x] Membership and evidence reference exact article revisions while `article_count` counts distinct articles.
- [x] Impact abstention is nullable impact plus `NEEDS_REVIEW`, never forced to neutral.
- [x] Confidence is described as a model score rather than a ground-truth label.
- [x] Embedding remains an internal NLP-to-Event-Matching handoff, not a Kafka topic or Gold table.
- [x] Article analysis has no Aspect field.

## Integration and fixtures

- [x] DE → Silver → AI and AI → DE/Event Engine responsibilities and Definitions of Done are documented.
- [x] AI Engineer is not responsible for Spark, Airflow, Redpanda, Delta, or PostgreSQL persistence.
- [x] Synthetic fixtures cover historical, live, revision, duplicate/replay, Impact abstention, event update, membership, evidence, annotation, and internal embedding handoff.
- [x] Fixtures use synthetic `example.invalid` URLs/content and contain no publisher full text.

## Executable acceptance

The local suite must pass:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

It verifies:

- [x] Every synthetic fixture validates against its intended JSON Schema.
- [x] Required fields and unknown-field rejection are enforced.
- [x] Duplicate ingestion does not produce a duplicate logical article.
- [x] A real normalized-content change increments `article_version`.
- [x] Historical/live records use one Silver contract.
- [x] Impact abstention cannot validate as neutral.
- [x] Stale event version cannot overwrite current state.
- [x] Replay update does not duplicate state/history.
- [x] Multiple revisions of one article count as one logical article.
- [x] Article analysis rejects Aspect.

## Source rights and P1.2 gate

- [x] P1.1 findings are updated from official evidence with separate VERIFIED / NOT VERIFIED / BLOCKED states for technical access and rights.
- [x] RSS and robots availability are not treated as full-text/ML permission.
- [x] No full-text collection or mass scraping was performed.
- [x] CafeF, VnExpress and Tuổi Trẻ were audited for historical/live feasibility, rights, attribution/retention, label fit and cross-source overlap.
- [x] Additional Vietnamese-language candidates were evaluated; the recommendation list is limited to five.
- [x] A lawful annotation-dataset path requires item-level ownership and explicit collect/store/annotate/train permissions.
- [x] P1.1 verdict is `P1_1_BLOCKED`: priority publishers lack a full-text annotation/training grant, and the conditional VOA subset is not yet representative.
- [ ] Owner/legal confirms collection, storage, annotation, and ML-training rights for the exact source/content set.
- [ ] Owner approves user-agent, request rate, attribution, retention, and takedown behavior.
- [ ] A rights-approved 50–100 item pilot validates metadata, canonical identity, timestamp parsing, revisions, and cursor overlap.
- [ ] Event Type/Impact taxonomy and annotation guideline pass the annotation pilot or receive explicit owner approval.

The unchecked source and taxonomy items are conditions for P1.2, not blockers to using synthetic fixtures to complete P0 contracts.

## Explicitly deferred

- Broker partitions/retention/replication/ACLs and final wire/schema-registry format.
- Production quarantine/reconciliation implementation.
- Physical Delta/PostgreSQL DDL and transaction implementation.
- Collectors, Airflow DAGs, Spark jobs, model training, event matching, and all P1–P10 delivery work.
