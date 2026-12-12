# Phase 2 Historical Data Platform Design

## Goal

Extend the accepted native Kubernetes and SeaweedFS platform with a bounded historical-data
workflow that preserves P0–P3 semantics: approved sources produce exact 14-field Bronze JSONL,
committed shards are merged deterministically, and the existing P3 historical path writes Bronze
and Silver Delta tables on SeaweedFS.

## Boundaries

- Spark 3.5.10, Delta Lake 3.3.2 and the existing P3 code remain authoritative.
- The existing `se363-lakehouse` bucket is reused through the internal HTTP S3 endpoint with
  path-style access and credentials injected from `se363-seaweedfs-s3`.
- Phase 2 writes only new `landing/`, `merged/`, `checkpoints/`, `bronze/news_articles/` and
  `silver/articles/` objects. Existing Docker volumes and Phase 1 objects are not migrated,
  overwritten or deleted.
- Historical jobs never publish `news.clean`; no live ingestion, NLP, Gold or Phase 3 work runs.
- One active writer per Delta table is enforced operationally. Delta safety must additionally be
  demonstrated against SeaweedFS by create, append, merge, restart/readback and replay tests.
- A shared collector runtime supports source adapters. Full text is accepted only for a source
  whose collection and use scope is verified; metadata-only sources stay metadata-only.
- The campaign cutoff is `2026-12-13T00:00:00+07:00`, stored in manifests and applied fail-closed.
- Kubernetes Jobs are finite, manually triggered, resource-bounded and globally capped at five
  collector tasks. Heavy Spark work follows collection and merge rather than competing with it.

## Components

1. `historical.registry` records at least ten candidate sources, evidence references, technical
   discovery properties, rate bounds and a closed disposition enum.
2. `historical.manifest` validates immutable shard and batch manifests, including checksums,
   exact P0 record counts, cutoff, bounds and completion status.
3. `historical.storage` exposes a small S3 object-store boundary used by upload, readback and
   checkpoint code; credentials remain environment/Secret supplied.
4. `historical.merge` reads only COMPLETE manifests, verifies every object and record, rejects
   malformed rows, deduplicates identical `ingestion_id` observations deterministically and
   commits output before its manifest.
5. Collector campaign commands upload existing approved JSONL or bounded adapter output and
   persist resumable checkpoints under source/run-specific keys.
6. Spark configuration and Kubernetes Jobs reuse `historical_app.py`, `bronze_delta.py` and
   `silver_delta.py`, adding only S3A/Delta dependencies and injected endpoint/credentials.
7. Acceptance jobs first exercise a disposable Delta safety prefix, then process approved real
   data into the Phase 2 Bronze/Silver prefixes and emit a machine-readable campaign report.

## Failure policy

If SeaweedFS cannot satisfy Delta log publication/listing requirements for the pinned runtime,
Delta migration stops and the final result is BLOCKED or PARTIAL; landing objects and old local
Delta tables remain intact. Permission uncertainty reduces real-source coverage and yields the
explicit source-coverage-limited verdict rather than fabricated full-text evidence.

## Source authority

This design implements the owner request and Section 30 of the SE363 Master Plan read on
2026-12-13. The Google Doc is read-only for this work.
