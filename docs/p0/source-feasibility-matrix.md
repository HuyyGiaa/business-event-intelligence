# Source Feasibility Matrix — P1.1 Source Rights Gate

Audit date: 06/12/2026. Evidence was checked against official publisher or agency pages. The audit fetched RSS metadata and response headers only; it did not crawl article bodies, bypass controls, or build a corpus.

## Status vocabulary

- **VERIFIED**: the exact capability or right is stated by an official source or directly observed at the named endpoint.
- **NOT VERIFIED**: technically plausible or publicly visible, but the required right or operational guarantee is not explicit.
- **BLOCKED**: SE363 must not perform that action until written permission, a suitable license, or a controlling contract covers it.

RSS availability and `robots.txt` are discovery/access signals, not grants to retain full text, annotate it, or train a model. A publisher-level statement also does not automatically cover wire copy, contributed material, photos, or other third-party content.

## Priority publishers

| Source / scope | Live ingestion | Historical path | Rights: collect / store / annotate / train | Attribution, retention, controls | Task fit and multi-source value | P1.1 gate |
|---|---|---|---|---|---|---|
| **CafeF** — Doanh nghiệp; Tài chính Ngân hàng | **VERIFIED** official feed index and category URLs. A direct check from this host was redirected to CafeF's anti-automation challenge, so unattended operation is **NOT VERIFIED**. RSS exposes title, summary, URL and publication time. | Sitemap/category discovery is visible; completeness, deletion, edit history and maximum depth are **NOT VERIFIED**. | RSS-reader use is described, but no official content-reuse grant was found. Metadata reuse beyond ordinary reading: **NOT VERIFIED**. Full-text collection, persistence, annotation and ML: **BLOCKED**. | Required attribution, retention, takedown, user-agent and rate are **NOT VERIFIED**. Do not bypass the challenge. Item-level provenance is needed because syndicated material may have a different owner. | **High** Event Type and company-target Impact fit; **high** overlap potential with the other business desks and disclosures. | Candidate only; obtain a written data/content license and permitted access method. |
| **VnExpress** — Kinh doanh | **VERIFIED** official RSS page and live `kinh-doanh.rss`; title, description, URL and publication time are present. | Sitemaps/category pages support discovery; historical completeness and revision/deletion behavior are **NOT VERIFIED**. | RSS is free only for individuals and nonprofit organizations, with source information. Whether SE363 qualifies is **NOT VERIFIED**. The site reserves its content; no annotation/ML grant exists. Full-text storage, annotation and ML: **BLOCKED**. | RSS attribution is required and distribution may be withdrawn. Retention, dataset redistribution, takedown SLA, automated rate and allowed user-agent are **NOT VERIFIED**. | **High** label fit and **high** cross-source overlap; useful editorial diversity. | Candidate only; written permission must explicitly cover research storage, annotation and model training. |
| **Tuổi Trẻ** — Kinh doanh | **VERIFIED** official RSS page and live Kinh doanh feed; title, summary, URL and publication time are present. | RSS/category and sitemap discovery are visible; historical completeness and article-version behavior are **NOT VERIFIED**. | RSS is free only for individuals and nonprofit organizations and may be withdrawn. The footer states all rights reserved. Project eligibility is **NOT VERIFIED**; full-text storage, annotation and ML are **BLOCKED**. | Source information is required for RSS use. Retention, dataset redistribution, takedown SLA, user-agent and rate are **NOT VERIFIED**. | **High** label fit and **high** overlap potential; may add different reporting on the same event. | Candidate only; confirm entity eligibility and obtain a separate full-text/ML grant. |

Technical identity for all three remains `source + canonical URL`; a feed GUID alone is not trusted. RSS polling would require a bounded overlap because finite feeds can miss outages, late publication and edits. This is a design observation, not authorization to implement a collector.

## Existing fallback publishers

| Source | Technical feasibility | Rights finding | Gate |
|---|---|---|---|
| **Báo Đầu Tư** | A previous endpoint returned HTTP success but no usable items; monthly sitemap discovery was visible. RSS reliability, historical completeness and revisions remain **NOT VERIFIED**. | No official grant for corpus storage, annotation or ML was verified. | Full text/ML **BLOCKED**; retain as fallback only. |
| **Dân trí — Kinh doanh** | RSS and sitemap discovery were **VERIFIED** in the earlier P0 check. Deep history, edit behavior and the project's applicable rate remain **NOT VERIFIED**. | No official grant for corpus storage, annotation or ML was verified. | Full text/ML **BLOCKED**; retain as fallback only. |

## Additional Vietnamese-language candidates

| Source / role | RSS/API/archive | Rights finding | Fit / overlap | Gate |
|---|---|---|---|---|
| **VOA Tiếng Việt — VOA-exclusive text only** | **VERIFIED** RSS directory includes Việt Nam and Kinh tế feeds; a public archive page exists. Archive completeness and an API SLA are **NOT VERIFIED**. | VOA states material produced exclusively by VOA is public domain and asks for VOA credit. This permits collection, storage, annotation and ML for that subset. Third-party, AP, blog/contributor and licensed material is explicitly excluded and **BLOCKED**. | **Medium-low** density for Vietnamese company events; useful as a rights-cleared seed and occasional duplicate evidence, not a representative corpus by itself. | **Conditional pass** only with item-level ownership review, VOA attribution and third-party exclusion. |
| **Báo Điện tử Chính phủ / Cổng TTĐT Chính phủ** | Category/archive pages are public. Công báo has official RSS; a stable business-news RSS/API and complete archive contract are **NOT VERIFIED**. | The official footer permits republication with source attribution. It does not explicitly grant annotation, ML training, derivative dataset creation or indefinite retention; those uses are **NOT VERIFIED**. Syndicated items (for example, credited to another agency) are excluded unless separately cleared. | **Medium** for regulation, policy and state-enterprise events; good cross-source anchor, but Impact is often indirect. | Seek written ML/annotation clarification before corpus use. Metadata/link discovery only meanwhile. |
| **HNX/HOSE corporate disclosures** | Public disclosure pages and document archives are **VERIFIED** by official-hosted records. Supported RSS/API, bulk historical access, revision semantics and service limits are **NOT VERIFIED**; HNX also markets licensed data packages. | Publication is not a training license. Exchange, issuer and document-level ownership may differ; storage, annotation, ML, redistribution and retention are **NOT VERIFIED**. Some filings contain personal or third-party data. | **Very high** Event Type and target-company precision; valuable primary evidence and overlap anchor for news reports. Raw filings are not always narrative Impact examples. | **BLOCKED** for bulk corpus use pending exchange/API terms, written permission and privacy review. |
| **Bộ Công Thương — press releases / business news** | Official category and press-release pages are **VERIFIED**; stable RSS/API, archive completeness and revision behavior are **NOT VERIFIED**. | Terms allow downloading/storing/printing unmodified material with attribution, but the same official page requires written consent when exploiting/citing the source. Annotation, transformation and ML are therefore **BLOCKED** until written consent resolves the ambiguity. | **Medium-high** sector/event relevance; useful official corroboration, less suitable for balanced Impact labels. | Ask for written dataset/training permission; do not ingest a corpus yet. |
| **National Business Registration Portal** — auxiliary registry, not article corpus | Search and paid information services are official; bulk information is available as a paid service. No public ingestion API/SLA was verified. | Terms do not grant unrestricted bulk reuse or ML rights; some products are fee-based. Use must follow the service contract and privacy rules. | **High** for company identity/aliases and corporate-change facts; **low** as prose for Event Type/Impact annotation. | Not an annotation source. Consider later only as a contracted identity reference; outside this P1.1 corpus gate. |

English Wikinews is not promoted as a Vietnamese source. Its English project has clear period-dependent Creative Commons terms, but that license cannot be generalized to a Vietnamese project, and language/volume/target-company fit does not meet this task.

## Recommended shortlist (maximum five)

1. **VOA Tiếng Việt, VOA-exclusive text** — the only currently evidenced rights-cleared text subset; run an item-ownership and label-fit pilot before adoption.
2. **HNX/HOSE corporate disclosures** — negotiate approved API/archive use; highest-quality primary event evidence.
3. **Báo Điện tử Chính phủ** — request written confirmation for annotation, model training, retention and derived datasets; strong policy corroboration.
4. **CafeF** — negotiate licensed access because it has the best business-event density; include syndicated-content rules and an allowed access method.
5. **VnExpress Kinh doanh** — negotiate a research/data license for editorial diversity and cross-source event matching.

Tuổi Trẻ remains a high-value priority candidate but falls just outside the five-item negotiation shortlist because its current evidence is the same nonprofit-only RSS/full-text-blocked posture as VnExpress, while VnExpress provides comparable overlap value. It should be reconsidered if it offers clearer research terms first.

## Evidence index

- CafeF RSS index: https://cafef.vn/index.rss
- CafeF privacy policy (not a content license): https://cafef.vn/static/chinh-sach-bao-mat.html
- VnExpress RSS terms: https://vnexpress.net/rss
- VnExpress copyright terms: https://vnexpress.net/dieu-khoan-su-dung
- Tuổi Trẻ RSS terms and copyright footer: https://tuoitre.vn/rss.htm
- VOA RSS directory: https://www.voatiengviet.com/rssfeeds
- VOA copyright statement: https://www.voatiengviet.com/p/3943.html
- VOA archive page: https://www.voatiengviet.com/z/152
- Báo Điện tử Chính phủ attribution statement: https://baochinhphu.vn/gioi-thieu.htm
- Công báo RSS terms: https://congbao.chinhphu.vn/rss
- HNX licensed data packages: https://hnx.vn/vi-vn/dich-vu-cctt/du-lieu-cung-cap-bond.html
- Bộ Công Thương terms: https://moit.gov.vn/quy-che
- National Business Registration Portal terms: https://dangkykinhdoanh.gov.vn/vn/gioi-thieu/1763/dieu-khoan-su-sung.aspx
- Registration information service FAQ: https://dangkykinhdoanh.gov.vn/vn/Pages/Hoidap.aspx?cID=91

## P1.2 gate and verdict

The priority publishers have no verified full-text annotation/training grant, and the single conditional rights-cleared subset (VOA-exclusive text) has not demonstrated enough representative Vietnamese business-event coverage. Therefore the corpus is not ready for P1.2.

**Verdict: `P1_1_BLOCKED`.** The unblock condition is at least one representative Vietnamese business source plus sufficient complementary sources with explicit collection, storage, annotation, model-training, attribution, retention and deletion/takedown rights. Only then may the approved 50–100-item metadata/rights pilot begin.
