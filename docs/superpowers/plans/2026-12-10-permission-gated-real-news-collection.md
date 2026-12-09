# Permission-Gated Real News Collection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the existing collector with permission-gated real article fetching, bounded archive/live workflows, and a real Vietnamese full-text pilot through Bronze and Silver.

**Architecture:** Source adapters declare discovery and full-text permissions. A shared bounded HTTP layer enforces host allowlists, robots rules, rate limits, response limits, retries, and extraction validation. CafeF, VnExpress, and Tuổi Trẻ remain metadata-only over the network; World Bank Vietnamese press releases provide the permitted educational pilot because VOA-exclusive discovery is currently empty/unavailable.

**Tech Stack:** Python 3.11/3.12, httpx, selectolax, stdlib concurrency/robots parsing, existing Kafka/Redpanda, Spark 3.5.10, Delta 3.3.2.

**Spec:** User requirements in the 2026-12-10 task conversation.

## Global Constraints

- Preserve all P0 schemas, identity, hashing, versioning, idempotency, and independent uv projects.
- Never fetch full text for a source unless its adapter explicitly authorizes the requested use.
- Do not bypass access controls; keep concurrency, rate, retries, record count, and response size bounded.
- Keep publisher text and generated datasets under ignored local storage.
- Do not add infrastructure or implement NLP, Gold, Event Matching, or P4.
- Commit locally; do not push or merge.

## Review Focus

- Redirects must not escape a source's allowed hosts.
- robots denial and HTML challenges must fail closed without retries that bypass policy.
- A metadata-only source must be rejected before an article-body request is made.
- Archive pagination, date bounds, and record bounds must remain deterministic and finite.
- Replays and partial failures must preserve ingestion IDs and avoid duplicate logical publications.

---

### Task 1: Source permissions and extraction

**Files:**
- Modify: `src/se363_collectors/extraction.py`
- Modify: `src/se363_collectors/sources/__init__.py`
- Create: `src/se363_collectors/sources/worldbank.py`
- Create: `src/se363_collectors/sources/voa.py`
- Test: `tests/collectors/test_sources.py`

**Interfaces:**
- Produces: `SourceAdapter.full_text_policy`, `allowed_article_hosts`, `attribution`, and extraction validation used by all network workflows.

- [ ] Write failing tests for metadata-only denial, World Bank multi-fragment extraction, VOA third-party rejection, and minimum content validation.
- [ ] Run focused tests and confirm failures are caused by missing policy behavior.
- [ ] Add the minimal adapter policy and extraction behavior.
- [ ] Run focused tests to green.

### Task 2: Bounded article HTTP fetching

**Files:**
- Modify: `src/se363_collectors/http.py`
- Test: `tests/collectors/test_http.py`

**Interfaces:**
- Consumes: source permission and host configuration from Task 1.
- Produces: `ArticleFetcher.fetch_many(articles, adapter) -> list[FetchedArticle]`.

- [ ] Write failing tests for permission denial, host/redirect denial, robots denial, bounded concurrency, rate delay, retry/backoff, content type, and byte limits.
- [ ] Run focused tests and confirm RED.
- [ ] Implement the bounded fetcher using httpx and stdlib synchronization/concurrency.
- [ ] Run focused tests to green.

### Task 3: Bounded archive discovery and collection

**Files:**
- Create: `src/se363_collectors/archive.py`
- Modify: `src/se363_collectors/runner.py`
- Test: `tests/collectors/test_archive.py`
- Modify: `tests/collectors/test_runner.py`

**Interfaces:**
- Produces: bounded World Bank search-page discovery and `HistoricalCollector.collect_remote(...)` using the existing state and JSONL sink.

- [ ] Write failing tests for API parsing, paging/date bounds, deterministic ordering, malformed records, remote collection, replay, and partial extraction failure.
- [ ] Run focused tests and confirm RED.
- [ ] Implement archive discovery and remote collection with the existing Bronze builder/state/sink.
- [ ] Run focused tests to green.

### Task 4: Historical/live CLI and quality report

**Files:**
- Modify: `src/se363_collectors/cli.py`
- Create: `src/se363_collectors/quality.py`
- Test: `tests/collectors/test_cli.py`
- Create: `tests/collectors/test_quality.py`

**Interfaces:**
- Produces: bounded `collect-remote`, `publish-remote`, and `quality-report` commands; existing fixture commands remain compatible.

- [ ] Write failing CLI/quality tests covering policy rejection, bounded options, local-only output, live ACK replay, and required report metrics.
- [ ] Run focused tests and confirm RED.
- [ ] Implement commands by composing Tasks 1–3 and the existing Kafka producer.
- [ ] Run focused tests to green.

### Task 5: Documentation and real pilot

**Files:**
- Create: `docs/p1/p1-2b-permission-gated-real-collection.md`
- Modify: `README.md`
- Local ignored outputs: `data/p1-2b/**`

**Interfaces:**
- Consumes: all prior tasks and existing P3-C historical processing.
- Produces: permission matrix, runbook, real-data quality evidence, and verified Bronze/Silver results.

- [ ] Run real RSS metadata discovery for configured publisher targets without article downloads.
- [ ] Evaluate VOA availability and record the exclusive-material limitation.
- [ ] Collect a bounded World Bank Vietnamese press-release pilot into ignored local JSONL.
- [ ] Replay the collection to verify idempotency, then process through isolated Bronze/Silver Delta.
- [ ] Generate and inspect the data-quality report.
- [ ] Run collector, P0, Spark, and real integration regressions; Ruff, lock, Compose, build, and diff checks.
- [ ] Review the complete diff, commit locally, and verify a clean tree without pushing.
