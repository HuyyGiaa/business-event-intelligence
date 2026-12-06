# P1.1 Source Rights Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce an evidence-backed source-rights and dataset-feasibility decision for historical corpus and live ingestion without collecting publisher full text.

**Architecture:** Preserve all P0 boundaries. Research only official publisher, government, and licensing evidence; update the existing matrix and add a concise annotation-dataset proposal. No crawler, service, or new data layer is created.

**Tech Stack:** Markdown, official web evidence, existing Python contract tests.

**Spec:** Google Docs sections 19 and 22, read 06/12/2026.

## Global Constraints

- No full-text crawl, mass scraping, paywall/robots/rate-limit bypass, or production collector.
- RSS, robots, public availability, and search indexing are not licenses.
- Use VERIFIED, NOT VERIFIED, and BLOCKED consistently.
- Recommend at most five source candidates and stop before P1.2.
- Do not modify the P0 architecture or Google Docs.

## Review Focus

- Separate technical accessibility from collection/storage/annotation/ML rights.
- Separate publisher-owned content from syndicated third-party content.
- Distinguish metadata/citation discovery rights from full-text corpus rights.
- Confirm historical and live feasibility independently.
- Make the final verdict depend on a legally usable corpus, not on feed availability.

### Task 1: Official evidence audit

**Files:**
- Modify: `docs/p0/source-feasibility-matrix.md`
- Create: `docs/p1/p1-1-source-rights-evidence.md`

- [x] Verify RSS/API/archive, rights, attribution, retention, suitability, and cross-source value using official evidence.
- [x] Record evidence dates, direct links, status, and unresolved questions for the three priority publishers and additional licensed/clear-terms candidates.
- [x] Select no more than five recommended candidates with explicit blockers.

### Task 2: Dataset legality and acceptance decision

**Files:**
- Create: `docs/p1/p1-1-annotation-dataset-plan.md`
- Modify: `docs/p0/p0-acceptance-checklist.md`

- [x] Define a lawful annotation-corpus path with item-level rights provenance, immutable snapshots, attribution, retention/takedown, and leakage-safe sampling.
- [x] State what can proceed now and what remains blocked; give `P1_1_READY` or `P1_1_BLOCKED`.
- [x] Run existing tests, link/evidence checks, JSON parsing, diff checks, review, and commit locally without push.
