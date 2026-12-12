# Phase 2 Historical Data Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and live-verify the bounded historical pipeline from approved JSONL through SeaweedFS landing/merge to P3 Bronze/Silver Delta.

**Architecture:** Add small registry, manifest, object-store and deterministic-merge modules beside the existing collector, then run them through versioned Kubernetes Jobs. Reuse the existing historical Spark application with pinned S3A jars and validate SeaweedFS transaction behavior before real-data ingestion.

**Tech Stack:** Python 3.11, Spark/PySpark 3.5.10, Delta Lake 3.3.2, Hadoop S3A, SeaweedFS 4.57, Kubernetes 1.37.4, uv locked runtimes.

**Spec:** `docs/superpowers/specs/2026-12-13-historical-data-platform-design.md`

## Global Constraints

- Preserve exact P0 Bronze and Silver contracts and existing P3 identity/version semantics.
- Do not delete or overwrite existing Docker Delta volumes, Kubernetes storage or old data.
- Use `2026-12-13T00:00:00+07:00` as the fixed campaign cutoff.
- Keep CafeF, VnExpress and Tuổi Trẻ metadata-only unless verified evidence changes.
- One active Spark writer per Delta table; at most five collector tasks across the campaign.
- Do not push, merge, reboot, reset Kubernetes, deploy live services, NLP, Gold or Phase 3.

## Review Focus

- A COMPLETE manifest pointing to a missing or checksum-mismatched object must fail closed.
- Two manifests containing a conflicting duplicate `ingestion_id` must fail rather than pick one.
- Rerunning the same merge must reproduce the same bytes/checksum and not rewrite a conflict.
- A timestamp equal to or later than the cutoff, or an ambiguous missing timestamp, must be rejected.
- Spark restart/readback and replay must preserve Delta versions, counts, keys and hashes.

---

### Task 1: Delta S3A runtime and safety job

**Files:**
- Modify: `infra/docker/spark-processing/Dockerfile`
- Modify: `infra/docker/spark-processing/warm_jars.py`
- Create: `src/se363_data_platform/streaming/s3_delta_acceptance.py`
- Create: `infra/kubernetes/phase2/spark-delta-acceptance-job.yaml`
- Create: `tests/data_platform/test_s3_delta_acceptance.py`

**Interfaces:**
- Consumes: existing `merge_bronze_batch`, `merge_silver_batch`, P0 schemas and Secret keys.
- Produces: `DeltaAcceptanceConfig`, deterministic acceptance JSON, pinned S3A runtime settings.

- [ ] Write failing tests for config validation, safety-prefix guarding and stable parity summaries.
- [ ] Run the focused tests and observe the expected missing-module/API failures.
- [ ] Implement minimal Spark acceptance orchestration and Kubernetes manifest.
- [ ] Run focused and existing data-platform tests; expected PASS.
- [ ] Commit the verified task.

### Task 2: Rights-aware source registry

**Files:**
- Create: `src/se363_collectors/historical/registry.py`
- Create: `src/se363_collectors/historical/source_registry.json`
- Create: `tests/collectors/test_historical_registry.py`
- Modify: `docs/p1/p1-1-source-rights-evidence.md`

**Interfaces:**
- Consumes: existing P1 rights evidence and official-source evidence captured during this run.
- Produces: `SourceDisposition`, `SourceRecord`, `load_source_registry()`.

- [ ] Write failing tests for ten-source coverage, closed statuses and full-text evidence gates.
- [ ] Run tests and observe missing registry failures.
- [ ] Implement the registry without changing adapter permissions.
- [ ] Run collector tests and Ruff; expected PASS.
- [ ] Commit the verified task.

### Task 3: Committed landing manifests and deterministic merge

**Files:**
- Create: `src/se363_collectors/historical/manifest.py`
- Create: `src/se363_collectors/historical/storage.py`
- Create: `src/se363_collectors/historical/merge.py`
- Create: `tests/collectors/test_historical_manifest.py`
- Create: `tests/collectors/test_historical_merge.py`
- Modify: `infra/docker/collectors/pyproject.toml`
- Modify: `infra/docker/collectors/uv.lock`

**Interfaces:**
- Consumes: exact 14-field `validate_bronze()` and registry evidence references.
- Produces: `ShardManifest`, `BatchManifest`, `ObjectStore`, `merge_completed_shards()`.

- [ ] Write failing tests for checksum, cutoff, malformed rows, conflicts and byte-idempotent merge.
- [ ] Run focused tests and observe missing-module/API failures.
- [ ] Implement immutable upload/readback and deterministic merge with rejected-row accounting.
- [ ] Run focused/full collector tests, Ruff and locked dependency checks; expected PASS.
- [ ] Commit the verified task.

### Task 4: Bounded campaign CLI and Kubernetes collector Jobs

**Files:**
- Create: `src/se363_collectors/historical/campaign.py`
- Modify: `src/se363_collectors/cli.py`
- Create: `infra/kubernetes/phase2/collector-job.yaml`
- Create: `infra/kubernetes/phase2/campaign-rbac.yaml`
- Create: `tests/collectors/test_historical_campaign.py`

**Interfaces:**
- Consumes: registry, object store and manifest APIs from Tasks 2–3.
- Produces: resumable upload/merge commands and source/run-scoped checkpoints.

- [ ] Write failing tests for cutoff enforcement, resume, separate state and five-task cap.
- [ ] Run focused tests and observe missing command/API failures.
- [ ] Implement the minimal bounded commands and manifests.
- [ ] Run collector and manifest tests plus Kubernetes dry-run validation; expected PASS.
- [ ] Commit the verified task.

### Task 5: Historical Spark jobs, report and live acceptance

**Files:**
- Create: `infra/kubernetes/phase2/spark-historical-job.yaml`
- Create: `infra/kubernetes/phase2/run-phase2.sh`
- Create: `infra/kubernetes/phase2/verify-phase2.sh`
- Create: `src/se363_collectors/historical/report.py`
- Create: `tests/collectors/test_historical_report.py`
- Create: `docs/infra/historical-data-platform.md`

**Interfaces:**
- Consumes: committed merged manifests, P3 historical CLI and Task 1 runtime.
- Produces: Bronze/Silver tables, acceptance evidence and consolidated campaign report.

- [ ] Write failing report tests using literal source/year/language/count expectations.
- [ ] Run tests and observe missing report API failure.
- [ ] Implement report, safe execution/verification scripts and runbook.
- [ ] Build/import images and execute Gates A–F with bounded World Bank data.
- [ ] Verify restart/readback/replay, object checksums, Kubernetes evidence and old-data preservation.
- [ ] Run all tests, Ruff, lock checks and `git diff --check`; expected PASS.
- [ ] Commit the verified task.

## Closing verification

- Run the repository contract/collector/data-platform suites in their locked runtimes.
- Run live Kubernetes Jobs and archive logs/results without committing generated datasets/secrets.
- Verify cluster health, SeaweedFS persistence, existing World Bank input and Docker-volume paths.
- Compare every acceptance gate to actual evidence and choose only an allowed exact verdict.
