# Five-source crawler audit — full-text corpus (updated 2026-12-14)

The fixed campaign cutoff is `2026-12-13T00:00:00+07:00`. On 2026-12-14 the owner
approved bounded, non-commercial full-text collection from the five Phase 2 publishers
for the SE363 coursework corpus. The registry records that decision together with
robots.txt evidence; it does **not** claim a publisher licence for redistribution or
model training (`approved_for_ml` stays false). Text must not be republished.

The 2026-12-13 metadata pilot (`discovery/<source>/<run_id>`) is kept unchanged as
evidence; it never enters Bronze.

## Access audit (2026-12-14, user agent `SE363-Coursework/0.4 (non-commercial)`)

| Source | robots.txt for `*` | Article HTML | Blocks observed |
|---|---|---|---|
| CafeF | `Allow: /` | full body server-rendered | none |
| VnExpress | `Allow: /` (named AI/SEO bots listed separately) | full body server-rendered | none |
| Tuổi Trẻ | `Allow: /` except search/print/login assets | full body server-rendered | none |
| Báo Đầu tư | `Allow: /` | full body server-rendered | none |
| Thời báo Ngân hàng | `Allow: /` except `/article/`, `/tag/`, APIs, login, documents | full body server-rendered | none |

No source needed JavaScript rendering, so Playwright was **not** added. All five use
HTTP + `selectolax` (lexbor). The crawler never sends cookies, never rotates identity or
proxies, enforces robots per request, keeps one request per second per source, and stops
a task on the first 401/403/429 (`SourceBlocked`) instead of retrying.

## Extraction profiles (`src/se363_collectors/sources/<source>.py: FULLTEXT`)

| Source | Title | Body / blocks | Removed | Publication time |
|---|---|---|---|---|
| CafeF | `h1.title` | `div.detail-content` → `p, h2, h3` | `.VCSortableInPreviewMode` (photo/caption boxes), related boxes, link-only teasers | `meta[property=article:published_time]`; value has no offset → interpreted as site-local `+07:00` |
| VnExpress | `h1.title-detail` | `article.fck_detail` → `p, h2` | `p.Image`, related boxes; duplicate blocks collapsed | `meta[name=pubdate]` (has `+07:00`) |
| Tuổi Trẻ | `h1.detail-title` | `div.detail-content` → `p, h2, h3` | `.VCSortableInPreviewMode`, related boxes, link-only teasers | `meta[property=article:published_time]` (has `+07:00`) |
| Báo Đầu tư | `div.title-detail` | `#content_detail_news` → `p, h2, h3` | link-only teasers | `span.post-time` text `dd/mm/YYYY HH:MM` → `+07:00` (no meta tag exists) |
| Thời báo Ngân hàng | `h1.article-detail-title` | `div.__MASTERCMS_CONTENT` → `p, h2, h3` | link-only teasers | `meta[property=article:published_time]` (has `+07:00`) |

Common rules (`src/se363_collectors/fulltext.py`): inline tags are joined with spaces
(Vietnamese pages put `<a>`/`<b>` directly against words); a body under 400 characters is
rejected as `content_too_short`; a page without any timestamp is `missing_date` and is
never filled from `collected_at`. Every outcome has its own reason:
`missing_title`, `missing_content`, `content_too_short`, `missing_date`, `out_of_range`,
`not_found`, `blocked`, `robots_denied`, `off_host_redirect`, `fetch_error`, `duplicate`.

## Historical discovery

RSS is recent-only (25–60 items) and the sitemaps carry no category, so discovery uses
server-rendered category listings, newest first, bounded by `start_page` and
`max_listing_pages`:

| Source | Listing | Depth verified |
|---|---|---|
| CafeF | `/timelinelist/{zone}/{page}.chn`, zones 18836 doanh nghiệp, 18834 tài chính–ngân hàng, 18833 vĩ mô–đầu tư, 18831 chứng khoán | page 600 ≈ Nov 2025 |
| VnExpress | `/kinh-doanh[-/vi-mo/-doanh-nghiep/-ngan-hang/-chung-khoan]-p{page}` | deep pages redirect to `timkiem.vnexpress.net`; treated as end of listing (≈ 2–3 weeks) |
| Tuổi Trẻ | `/timeline/11/trang-{page}.htm` (Kinh doanh) | page 600 ≈ Dec 2025 |
| Báo Đầu tư | `/<category>-d{n}/p{page}` for d3, d5, d6, d2 (sponsored d36/d80 excluded) | monthly sitemaps return `Not found act function sitemap_month`; category pages used instead |
| Thời báo Ngân hàng | first page of 21 economic subcategories | further items load via a POST widget carrying encoded SQL; not used. Subcategory RSS feeds all return the same 25 items |

A run of 15 consecutive articles older than `date_from` ends a listing. URLs already
landed by any earlier run of the same source are skipped without a request, and
duplicate content hashes are rejected.

## Execution, checkpoint and replay

`historical-crawl-indexed` (one task per source, ≤ 5 tasks) writes
`checkpoints/<source>/<run_id>/state.json` after each listing page and every 10
articles, then commits through the unchanged `commit_jsonl_shard` (P0 validation,
date range, cutoff, readback, COMPLETE manifest). A rerun of a COMPLETE run makes no
HTTP request. Crawl evidence is stored at `reports/fulltext/<source>/<run_id>.json`.

`infra/kubernetes/phase2/fulltext-crawl-job.yaml` + `run-fulltext-batch.sh` run a batch
as an Indexed Job (parallelism 5, `activeDeadlineSeconds: 3600`, overlap refused).

## Corpus results — 2026-12-14

Three bounded batches (pilot 30/source; batch 002 = 2026 pages; batch 003 = deep
pages for 2024–2025). Request totals include robots.txt and listing pages. Zero
401/403/429 responses, zero robots denials, zero fetch errors.

| Source | Discovered | Fetched | Valid full text | Rejected (reason) | Earliest | Latest | Silver |
|---|---:|---:|---:|---|---|---|---:|
| CafeF | 285 | 251 | 230 | out_of_range 17, missing_content 2, missing_title 2 | 2025-10-27 | 2026-12-12 | 230 |
| VnExpress | 226 | 209 | 200 | out_of_range 7, content_too_short 2 | 2026-11-28 | 2026-12-12 | 200 |
| Tuổi Trẻ | 290 | 255 | 230 | out_of_range 24, missing_content 1 | 2025-12-11 | 2026-12-12 | 230 |
| Báo Đầu tư | 257 | 237 | 230 | out_of_range 4, content_too_short 3 | 2024-10-09 | 2026-12-12 | 230 |
| Thời báo Ngân hàng | 354 | 305 | 280 | out_of_range 22, missing_content 3 | 2026-04-24 | 2026-12-12 | 280 |
| **Total** | **1,412** | **1,257** | **1,170** | 87 | | | **1,170** |

`missing_date` = 0 for every source. `out_of_range` means the article was published on
or after the cutoff day or outside the task's date window; it was not stored.
URLs already landed by the pilot were skipped without a request (30 for Thời báo Ngân
hàng's second batch).

Quality (scan of all 1,170 landed records and Silver): 1,170 unique URLs and 1,170 unique
content hashes; Silver `language = vi` and `processing_status = VALID` for all 1,170;
no null `published_at`; body 442–20,397 characters (median Silver word count 829);
1,128 contain common economic terms in the title or first 1,500 characters (the rest are
business-category items about e.g. tourism or retail). By year: 2024 = 90, 2025 = 180,
2026 = 900. Manual spot checks found no menus, ads or related-link lists in bodies.

Storage: `landing/<source>/<run_id>/{part-00001.jsonl,manifest.json}` for 13 runs
(26 objects), `reports/fulltext/<source>/<run_id>.json`, merged batch
`merged/phase2-batch-002/articles.jsonl` (1,170 records, 7,256,891 bytes, SHA-256
`8ae78ff1b2270e8e65a41534b462ae7efa32cc634e68e899faeff1f6e2dcf315`, 0 duplicates,
0 rejected). Bronze 32 → 1,202 observations and Silver 32 → 1,202 logical articles
(1,170 new, no multi-revision article); both tables moved Delta version 1 → 2, and a
replay of the same batch left counts and versions unchanged.

## Known limitations

- History depth is uneven: VnExpress listings end after ≈ 2 weeks and Thời báo Ngân
  hàng exposes only the first page per subcategory; 2024 coverage comes from Báo Đầu
  tư only. CafeF/Tuổi Trẻ/Báo Đầu tư pagination reaches further for later batches.
- CafeF and Báo Đầu tư times are site-local wall-clock values stored with `+07:00`.
- On 2026-12-14 the node's containerd had garbage-collected the project images after
  disk pressure (disk 83 %), so these batches ran the same CLI from the host against
  SeaweedFS (port-forward) and Spark ran the unchanged `se363-spark-processing:phase2`
  image under Docker. The Indexed Job manifest is ready once the image archives are
  re-imported with `sudo ctr --namespace k8s.io images import`.
- Publisher licence for model training is not verified; text must not be redistributed.
