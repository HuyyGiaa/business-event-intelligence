# Five-source crawler audit — 2026-12-13

The fixed campaign cutoff is `2026-12-13T00:00:00+07:00`. All five source
tasks are metadata-only until the source registry contains evidence for
full-text storage. Metadata evidence is stored below `discovery/<source>/<run_id>`;
it is deliberately excluded from P0 Bronze and Delta processing.

| Source | Live discovery | Historical path | Rendering / article URL | Operational result |
|---|---|---|---|---|
| CafeF | Category RSS (50 items/feed) | sitemap index with five-day XML shards | server HTML; `*.chn` | RSS metadata permitted; body remains fail-closed |
| VnExpress | Business RSS (60 items) | daily sitemap entries | server HTML; numeric `*.html` | RSS metadata permitted; body remains fail-closed |
| Tuổi Trẻ | Business RSS (50 items) | five-day static sitemap shards | server HTML; numeric `*.htm` | RSS metadata permitted; body remains fail-closed |
| Báo Đầu tư | RSS directory exists, but audited category feeds currently contain zero items | monthly sitemap entries advertised; audited child returned an application-level not-found response | server HTML; `*-d<ID>.html` | adapter implemented; live RSS pilot expected to report source limitation |
| Thời báo Ngân hàng | Category RSS (25 items/feed) | public category sitemap and category archive | server HTML plus JSON-LD; `*-<ID>.html` | RSS metadata discovery available; body remains fail-closed |

Robots checks returned `Allow: /` for CafeF, VnExpress and Báo Đầu tư.
Tuổi Trẻ allows public paths with explicit exclusions for search/print/login
assets. Thời báo Ngân hàng allows public paths with explicit exclusions for
statistics, APIs, login, documents and other listed paths. The crawler does
not use any excluded path, browser automation, CAPTCHA bypass, proxy rotation,
login or paywall path.

The five-task Indexed Job has campaign-wide `parallelism: 5`. Every task has a
fixed source, categories, date range, cutoff, 50-record ceiling, immutable
manifest, source/run checkpoint and independent retry index. One source may
fail without deleting or modifying completed evidence from the other four.

## Runbook

1. Run collector tests and validate the manifest client-side.
2. Build `se363-collectors:phase2-five-source`, save it as an OCI archive and
   import it into containerd's `k8s.io` namespace.
3. Confirm no Phase 2 campaign Job is active and SeaweedFS is `Available`.
4. Apply `campaign-rbac.yaml`, then `five-source-discovery-job.yaml`.
5. Wait for terminal indexes and inspect each pod log separately.
6. Verify `discovery/<source>/<run_id>/part-00001.jsonl`, `manifest.json` and
   `checkpoints/<source>/<run_id>/state.json` by S3 readback.
7. Do not launch Bronze/Silver merge for metadata-only artifacts. A full-text
   source must pass the registry gate and the unchanged 14-field P0 validator
   before it can use `landing/` and Spark.

Recovery is rerun-safe: a matching immutable object/manifest is accepted; a
different payload at the same run identity fails. Use a new `run_id` for a new
bounded campaign. Never delete a PV, prior landing shard or Delta table to
recover a crawler task.

## Live pilot result

The Kubernetes pilot and corrected replay ran on 2026-12-13. CafeF and
VnExpress each committed 50 metadata records, Tuổi Trẻ committed 39, and Thời
báo Ngân hàng committed 7. Báo Đầu tư committed none because all three audited
category RSS endpoints returned empty feeds. The failed index was isolated;
the four completed sources retained their manifests and checkpoints.

Replay reads and verifies a COMPLETE checkpoint before making an HTTP request.
The final replay kept exactly two discovery objects per completed source and
the original SHA-256 values. No target source created a `landing/` object, so
the five-source metadata was not merged into Bronze or Silver. This is the
required fail-closed result while every target remains `METADATA_ONLY`.
