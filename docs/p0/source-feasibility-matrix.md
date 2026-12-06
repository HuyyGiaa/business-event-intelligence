# Source Feasibility Matrix — P1.1 Gate Retained

Audit date: 06/12/2026. This is a read-only feasibility record carried into P0 implementation. No full-text crawl or mass scraping was performed.

## Status meaning

- **VERIFIED**: directly observed from the publisher endpoint/page during the audit.
- **NOT VERIFIED**: plausible or partially visible, but not evidenced sufficiently for implementation.
- **BLOCKED**: collection/storage/training must not proceed until an explicit right, permission, or owner decision is obtained.

Robots directives describe crawler access preferences; they are not copyright or ML-training licenses. RSS availability likewise does not grant permission to store or train on full article text.

## Matrix

| Source and scope | RSS | History/archive | Observable metadata and identity | Incremental path | Robots/rate risk | Full text and ML rights | Gate |
|---|---|---|---|---|---|---|---|
| CafeF — Doanh nghiệp; Tài chính Ngân hàng | **VERIFIED** category feeds: `https://cafef.vn/doanh-nghiep.rss`, `https://cafef.vn/tai-chinh-ngan-hang.rss` | **VERIFIED** sitemap declarations; completeness/depth **NOT VERIFIED** | Title, link, summary, publication time/category are feasible. Stable identity should use CafeF + canonical article URL; reliability of a source GUID is **NOT VERIFIED** | Feed cursor plus overlap window is feasible; late edits/deletions behavior **NOT VERIFIED** | `robots.txt` allowed general paths and declared sitemaps when checked. Safe request rate and commercial automation terms are **NOT VERIFIED** | **BLOCKED**: no verified grant to persist full text or use it for annotation/model training | Candidate only |
| VnExpress — Kinh doanh | **VERIFIED** `https://vnexpress.net/rss/kinh-doanh.rss` | **VERIFIED** sitemap declarations, including current/date-oriented discovery; historical completeness **NOT VERIFIED** | Title, link, description, publication time and source/category are feasible. Identity: VnExpress + canonical URL | RSS overlap plus bounded sitemap backfill is technically feasible | `robots.txt` allows general access but explicitly disallows Scrapy and numerous named crawlers. Project user-agent, frequency, and written terms remain **NOT VERIFIED** | **BLOCKED**: RSS availability/use terms do not establish full-text storage or ML-training permission | Candidate only |
| Tuổi Trẻ — Kinh doanh | **VERIFIED** `https://tuoitre.vn/rss/kinh-doanh.rss` and publisher RSS page | **VERIFIED** sitemap/RSS indexes; historical depth **NOT VERIFIED** | Title, link, summary and publication time are feasible; a stable GUID was not established. Identity: Tuổi Trẻ + canonical URL | RSS overlap and sitemap discovery are feasible; modification semantics **NOT VERIFIED** | General paths allowed with exclusions when checked; publisher RSS terms limit free feeds to individuals/nonprofits and allow withdrawal | **BLOCKED**: publisher asserts rights; RSS terms do not authorize retaining full text or training models | Candidate only |
| Báo Đầu Tư — fallback | Endpoint returned HTTP success during audit but contained zero usable items: availability **NOT VERIFIED** | **VERIFIED** monthly sitemap pattern; completeness **NOT VERIFIED** | Article URL/title/time appear feasible from sitemap/pages; stable source ID **NOT VERIFIED** | Sitemap-based bounded increments may be possible; RSS cannot yet be relied on | `robots.txt`, safe rate, and automation conditions were not sufficiently verified | **BLOCKED**: reuse requires permission; no full-text/ML license was verified | Fallback, not implementation-ready |
| Dân trí — fallback Kinh doanh | **VERIFIED** `https://dantri.com.vn/rss/kinh-doanh.rss` | **VERIFIED** sitemap declarations; deep historical completeness **NOT VERIFIED** | Title, link, description and time are feasible. Identity: Dân trí + canonical URL | RSS overlap plus sitemap discovery is technically feasible | General paths allowed; `Crawl-delay: 1` appeared for named bots, but the project's applicable rate/terms are **NOT VERIFIED** | **BLOCKED**: no verified full-text persistence or ML-training permission | Fallback only |

## Source-specific crawler risks

- Feed fields, HTML templates, canonical tags, and timestamp formats can change without notice; parser/version provenance is mandatory.
- Canonical URLs may contain tracking parameters or redirect between mobile/desktop variants. V1 canonicalization must be applied before identity.
- RSS windows are finite. A cursor alone can miss outages, late posts, or edits; future collectors need a bounded overlap and deterministic replay.
- Publication timestamps can be absent, edited, or timezone-ambiguous. Preserve the raw value; do not substitute crawler time for publication time.
- Some article bodies may be syndicated from third parties. Publisher-level permission may not cover every item; item-level rights provenance is required.
- Rate limiting, anti-bot controls, paywalls, authentication, and blocked paths must never be bypassed.

## Rights-safe dataset candidates for owner review

- **VOA-owned material**: VOA states that material produced exclusively by VOA is public domain, while AFP/AP/Reuters and other third-party material is not. This could support a small rights-controlled pilot only if each item records ownership provenance and third-party items are excluded. Vietnamese business-event coverage and label fit still need sampling. Source: `https://www.voanews.com/p/5338.html`.
- **Wikinews content published from 16/12/2024**: the project declares CC BY 4.0 for that period. Attribution and per-page license/version evidence are required; Vietnamese volume and business relevance may be too limited. Source: `https://en.wikinews.org/wiki/Wikinews:Copyright`.

Neither candidate is adopted by this document. Legal/owner approval and a representative sampling check are prerequisites.

## P1.2 gate

Before any source implementation, the owner must approve: exact permitted fields/content, storage duration, annotation and ML-training uses, attribution, applicable user-agent/rate, archive scope, and deletion/takedown handling. Then a non-production 50–100 item metadata/sample feasibility run can validate timestamp, identity, revision, and cursor assumptions. Until then, all five publishers remain metadata/RSS feasibility candidates and full-text collection remains blocked.
