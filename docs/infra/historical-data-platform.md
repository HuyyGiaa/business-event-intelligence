# SE363 Phase 2 Historical Data Platform

## Scope and architecture

Phase 2 is a manually triggered, finite historical workflow on the native single-node Kubernetes
cluster. It does not start live RSS/Redpanda processing and never publishes `news.clean`.

```text
rights-aware registry
  -> bounded source task
  -> exact P0 JSONL
  -> landing/{source}/{run_id}/part-*.jsonl + COMPLETE manifest
  -> deterministic merged/{batch_id}/articles.jsonl + manifest
  -> existing P3-C historical reader
  -> bronze/news_articles Delta
  -> silver/articles Delta
  -> readback + campaign report
```

The implementation reuses `se363_collectors.bronze`, the P0 14-field Bronze contract,
`historical_app.py`, `merge_bronze_batch`, Silver normalization/versioning and the existing
historical-only `publish_news_clean=False` path. It does not create a Raw Medallion layer or a
second versioning engine.

## Runtime and storage

- Collector: Python 3.11 locked by `infra/docker/collectors/uv.lock`, one shared image
  `se363-collectors:phase2`.
- Spark: Spark/PySpark 3.5.10, Delta 3.3.2, Java 17, Hadoop 3.3.4, `hadoop-aws` 3.3.4 and its
  matching AWS SDK bundle, image `se363-spark-processing:phase2`.
- S3 endpoint: `http://seaweedfs-all-in-one.se363-storage:8333`, path-style access, credentials
  injected from Secret `se363-seaweedfs-s3`; no credential is committed.
- Delta LogStore: `org.apache.spark.sql.delta.storage.S3SingleDriverLogStore`, with one active
  driver per table. Live acceptance additionally tests create, append, merge, replay, a fresh
  Spark readback and preservation of every prior JSON log.
- Bucket: `se363-lakehouse`. Phase 2 uses `landing/`, `merged/`, `checkpoints/`,
  `bronze/news_articles/`, `silver/articles/` and `reports/phase2/`.

SeaweedFS remains backed by the retained PV/PVC and host path `/var/lib/se363/seaweedfs`. Phase 2
does not delete or migrate existing Docker Delta volumes.

## Source registry and rights

The machine-readable registry is
`src/se363_collectors/historical/source_registry.json`. It records discovery, historical reach,
technical feasibility, robots/access posture, rights scope, allowed actions, attribution, rate
bounds and disposition for 13 candidates.

World Bank Vietnamese press releases remain the original 32-record pilot (educational,
noncommercial, World Bank attribution). On 2026-12-14 the owner approved bounded,
non-commercial full-text collection from CafeF, VnExpress, Tuổi Trẻ, Báo Đầu tư and Thời báo
Ngân hàng for the coursework corpus. Their registry entries record that decision, the robots.txt
evidence and attribution, and state explicitly that no publisher licence for redistribution or
model training was verified (`approved_for_ml` is false for every source). VOA stays
unavailable; Vietstock and VnBusiness stay blocked; VnEconomy and VietnamBiz still need
verification.

## Full-text crawler (five publishers)

`historical-crawl-indexed` runs one bounded task per source: category listing pages (newest
first, `start_page` + `max_listing_pages`) -> article page -> source `FullTextProfile`
selectors -> exact 14-field P0 record -> `commit_jsonl_shard`. All five publishers serve the
article body in static HTML, so the crawler uses HTTP + selectolax; Playwright is not
installed. `PoliteSession` reuses one HTTP client, checks robots.txt, waits at least one second
between requests per source, retries only timeouts/5xx (bounded) and stops the task on
401/403/429. Each article outcome is counted under its own reason, and crawl evidence is
written to `reports/fulltext/<source>/<run_id>.json`. Selectors, listing paths and per-source
limitations are documented in `docs/phase2/five-source-crawler-audit.md`.

Checkpoint `checkpoints/<source>/<run_id>/state.json` is rewritten after every listing page
and every 10 articles (queue, seen URLs, accepted records, counters), so a killed pod resumes
without refetching accepted articles. A COMPLETE run replays without network access. URLs
already landed by another run of the same source are skipped before any request.

## Campaign configuration and safety

The fixed cutoff is `2026-12-13T00:00:00+07:00`. A record at or after the cutoff, without a usable
publication timestamp, from a different source, or outside the closed P0 schema fails before any
landing object is written.

`collector-job.yaml` is an Indexed Job. The task list is fixed in its ConfigMap and code rejects
zero tasks or more than five. Default pilot settings use one World Bank task. To expand it, edit
the fixed `tasks.json`, set both `completions` and `parallelism` no higher than five, preserve
non-overlapping source/run/date ranges, then server-dry-run the manifest. Do not launch a second
campaign Job concurrently.

Every task writes state only to `checkpoints/{source}/{run_id}/state.json`. The shard is validated,
uploaded and read back byte-for-byte before its COMPLETE manifest is published. Rerunning the
same task is a no-op; different bytes at an existing immutable key fail.

The launcher refuses to start while another labeled Phase 2 Job has active Pods, validates the
collector Job parallelism is between one and five, and the fixed Job name gives Kubernetes an
atomic create conflict for simultaneous invocations. Task definitions also reject duplicate
source/run/date-range identities. Immutable S3 objects use conditional `If-None-Match: *` PUTs;
the deployed SeaweedFS endpoint was verified to reject a conflicting second value.

## Build and execution

From the repository root:

```bash
./infra/kubernetes/phase2/run-phase2.sh build
```

The build produces locked images and ignored archives under `data/phase2/images/`. Because
Kubernetes uses host containerd while Docker Snap uses its own daemon, import requires owner sudo:

```bash
sudo ctr --namespace k8s.io images import data/phase2/images/se363-collectors-phase2.tar
sudo ctr --namespace k8s.io images import data/phase2/images/se363-spark-processing-phase2.tar
```

Then run the finite sequence:

```bash
./infra/kubernetes/phase2/run-phase2.sh deploy
./infra/kubernetes/phase2/verify-phase2.sh
```

The deploy script stops at the first failure and never resets Kubernetes, deletes storage, or
touches unrelated Docker workloads. It executes Delta write/replay/fresh-readback first, then the
collector and its replay, merge, historical Spark batch and replay, and Bronze/Silver readbacks.
Reusing the same run IDs after a conflicting partial attempt deliberately fails rather than
overwriting evidence.

## Inspecting progress and data

```bash
kubectl get jobs,pods -n se363-storage -l se363.io/phase=historical-data-platform -o wide
kubectl logs -n se363-storage job/se363-historical-collectors
kubectl logs -n se363-storage job/se363-historical-merge
kubectl logs -n se363-storage job/se363-spark-historical
kubectl logs -n se363-storage job/se363-bronze-readback
kubectl logs -n se363-storage job/se363-silver-readback
```

Use an authenticated S3 client through a local port-forward to inspect:

- `landing/worldbank/worldbank-pilot-001/manifest.json`
- `merged/phase2-batch-001/manifest.json`
- `bronze/news_articles/_delta_log/`
- `silver/articles/_delta_log/`
- `checkpoints/worldbank/worldbank-pilot-001/state.json`
- `reports/phase2/campaign-report.json`

The verifier stores ignored evidence in `data/phase2/evidence/`, checks the original World Bank
file checksum and Docker container inventory, and uploads the consolidated report. Original source
shards remain the replay source of truth.

## Replay and failure recovery

Rerun the same Indexed collector task after a Pod failure; it reads the immutable manifest and
restores the same COMPLETE checkpoint without duplicating the shard. A failed adapter cannot
modify another source/run checkpoint. Merge reads only explicitly selected COMPLETE manifests and
is byte-idempotent. A checksum mismatch, missing object or conflicting duplicate `ingestion_id`
stops before batch manifest publication.

Spark replay uses the same merged JSONL and table paths. Bronze MERGE keeps one observation per
`ingestion_id`; Silver keeps one revision per `(article_id, article_version)`. A changed late
revision continues to fail according to the P3 policy. Recovery never requires table deletion.

## Acceptance and limitations

Acceptance requires all Gates A–F: Delta transaction/readback/replay; collector contract and real
approved pilot; Kubernetes bounded execution/recovery; landing checksums and deterministic merge;
Bronze/Silver schemas/counts/replay with no `news.clean`; and preserved old data/Docker continuity.

The local cluster and all-in-one SeaweedFS are not HA. The Delta safety claim is limited to the
pinned runtime, SeaweedFS 4.57 and the enforced single-driver policy demonstrated by this run. Since 2026-12-14 the corpus also holds 1,170 crawled full-text articles from five
Vietnamese publishers (see `docs/phase2/five-source-crawler-audit.md`). Phase 3 NLP/Event Intelligence is out of scope.

## Live acceptance evidence — 2026-12-13

The bounded campaign completed on the native Kubernetes cluster with Spark 3.5.10, Delta 3.3.2,
Hadoop/S3A 3.3.4 and SeaweedFS 4.57. The exact technical verdict is intentionally limited by
real-source availability, not by the platform:

`PHASE_2_TECHNICALLY_ACCEPTED_SOURCE_COVERAGE_LIMITED`

- Delta safety harness: CREATE, APPEND, MERGE, replay and a fresh Spark readback passed. Its second
  acceptance run remained at version 2 before and after replay, the transaction log remained
  consecutive, and the snapshot stayed at three rows with SHA-256
  `b0f46684ae92e41bbcae8dd0d824c2d5bfd270ee6f04a1637bb6fd701e5f5fe1`.
- World Bank landing: 32 records, 197,225 bytes, SHA-256
  `4cbc66e664921d5e495d17d8c79945e56c576a05c8cd053271a67c85c8998eb1`.
- Deterministic merge: 32 input, 32 valid, zero duplicate and zero rejected records. The merged
  JSONL is 196,361 bytes with SHA-256
  `ce655066b8814f45da20641f983e03e92af173708ac7b724b7f4648f030d22fe`.
- Fresh readbacks: 32 distinct Bronze ingestion IDs and 32 Silver logical revisions. Both tables
  reached Delta version 1; JSON logs `00000000000000000000.json` and
  `00000000000000000001.json` were present and every referenced Parquet object passed HEAD.
- Recovery: an initial Spark attempt committed Bronze and then failed before Silver because a
  local-path-only readiness check rejected `s3a://`. After the readiness check was corrected to
  use `DeltaTable.isDeltaTable`, the same batch recovered without deletion. A separate Spark
  replay resumed from its checkpoint and produced no new micro-batch.
- Failure isolation: an invalid collector task index failed before any object-store write. The
  completed World Bank Job and replay stayed successful, and landing keys, ETags and sizes were
  unchanged.
- Credential handling: Spark receives S3 credentials only as Secret-backed environment variables
  and uses the AWS SDK environment provider; access and secret keys are not serialized into
  `spark-submit` arguments.
- Coverage: 12 articles from 2024, 11 from 2025 and 9 from 2026; all 32 are Vietnamese. No title,
  content or publication timestamp was missing. The current campaign reused the verified
  32-record World Bank artifact, so it does not claim a new multi-source web crawl.
- Preservation: the source artifact checksum passed; the pre-existing Docker Bronze and Silver
  volumes retained three Delta log directories each; Docker container names, running/exited
  states, exit codes and health states were unchanged. Node, CoreDNS and SeaweedFS rollout checks
  passed.

Ignored machine evidence is under `data/phase2/evidence/`, including job logs, readbacks, S3
inventories, normalized Docker continuity snapshots and `campaign-report.json`. The report is also
stored at `s3://se363-lakehouse/reports/phase2/campaign-report.json`.

## Five-source full-text corpus — 2026-12-14

Verdict: `PHASE_2_HISTORICAL_CORPUS_ACCEPTED` (pending owner review). 1,170 new unique
Vietnamese business articles (CafeF 230, VnExpress 200, Tuổi Trẻ 230, Báo Đầu tư 230,
Thời báo Ngân hàng 280) were crawled, landed, merged as `phase2-batch-002` and ingested:
Bronze and Silver each hold 1,202 rows (32 World Bank + 1,170), Delta version 2, replay
idempotent. Per-source discovery/rejection counts, quality checks and limitations (host
executor because node images were garbage-collected) are in
`docs/phase2/five-source-crawler-audit.md`; machine evidence is in
`data/phase2/evidence/fulltext-*` and `ft-*`.
