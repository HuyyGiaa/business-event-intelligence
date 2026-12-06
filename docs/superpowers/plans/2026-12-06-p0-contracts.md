# P0 Data Contracts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement executable P0 schemas, fixtures, semantics tests, and acceptance documentation without building a production pipeline.

**Architecture:** JSON Schema defines every approved boundary. Pure Python reference functions pin identity, revision, membership-count, and event-update replay semantics; synthetic fixtures exercise both historical and live paths.

**Tech Stack:** JSON Schema Draft 2020-12, Python 3.11+, `unittest`, `jsonschema` test dependency.

**Spec:** `docs/superpowers/specs/2026-12-06-p0-contracts-design.md`

## Global Constraints

- Keep exactly seven logical tables, five of them Gold, and exactly three Kafka topics.
- Do not add Raw, Aspect, Spark/Airflow jobs, collectors, services, or production pipeline scaffolding.
- Do not crawl full text or weaken the source-rights gate.
- Do not push or mutate cloud resources.

## Review Focus

- Tracking parameters must not split one article identity, while business query parameters remain identity-significant.
- Duplicate observations and retry deliveries must not create article versions.
- Impact abstention must remain null/`NEEDS_REVIEW`, never neutral.
- Replayed, stale, and gapped event versions must not corrupt current state.
- Multiple revisions in membership must count as one logical article.

---

### Task 1: Contract schemas and validation fixtures

**Files:**
- Create: `contracts/common.schema.json`
- Create: `contracts/medallion/*.schema.json`
- Create: `contracts/kafka/*.schema.json`
- Create: `contracts/nlp/*.schema.json`
- Create: `contracts/annotation.schema.json`
- Create: `tests/fixtures/*.json`
- Create: `tests/test_schema_contracts.py`

**Interfaces:**
- Consumes: owner-approved P0 decisions and source-of-truth fields.
- Produces: Draft 2020-12 schemas addressed by relative `$ref` paths.

- [ ] Write schema tests for valid fixtures and prohibited Aspect/invalid abstention payloads.
- [ ] Run tests and observe failure because schemas/fixtures do not exist.
- [ ] Add the minimal schemas and fixtures.
- [ ] Run schema tests and require all cases to pass.

### Task 2: Identity, revision, and replay semantics

**Files:**
- Create: `src/se363_contracts/__init__.py`
- Create: `src/se363_contracts/semantics.py`
- Create: `tests/test_semantics.py`

**Interfaces:**
- Consumes: Bronze/Silver identity fields, membership records, and event update envelopes from Task 1.
- Produces: `canonicalize_url`, `article_id_for`, `content_hash_for`, `assign_article_versions`, `count_logical_articles`, and `apply_event_update`.

- [ ] Write tests for canonical identity, duplicate observations, revisions, unique membership counts, replay, stale versions, and gaps.
- [ ] Run tests and observe missing-module/function failures.
- [ ] Implement minimal pure functions.
- [ ] Run all tests and require all cases to pass.

### Task 3: P0 documentation and acceptance evidence

**Files:**
- Create: `README.md`
- Create: `docs/p0/data-contracts-v1.md`
- Create: `docs/p0/kafka-topic-contracts.md`
- Create: `docs/p0/source-feasibility-matrix.md`
- Create: `docs/p0/de-ai-integration-contracts.md`
- Create: `docs/p0/p0-acceptance-checklist.md`
- Create: `pyproject.toml`

**Interfaces:**
- Consumes: schemas and tested semantics from Tasks 1-2.
- Produces: human-readable ownership, provenance, open rights gates, test command, and P1.2 entry conditions.

- [ ] Document exact algorithms, types/nullability, provenance, identities, compatibility, and idempotency.
- [ ] Retain VERIFIED/NOT VERIFIED/BLOCKED source results and rights restrictions.
- [ ] Run the full test suite and schema self-check.
- [ ] Review the complete diff against the acceptance checklist and commit locally.

