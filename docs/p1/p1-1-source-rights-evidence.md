# P1.1 Source Rights Evidence

Evidence date: 06/12/2026 (Asia/Ho_Chi_Minh). Scope: Historical Corpus and Live Ingestion feasibility only. No production crawler, full-text download, mass scraping or P1.2 work was performed.

Phase 2 registry refresh: 13/12/2026 (Asia/Ho_Chi_Minh). The machine-readable registry at
`src/se363_collectors/historical/source_registry.json` expands the shortlist to 13 candidates and
keeps collection rights separate from technical access. The refresh performed no article-body
crawl. It adds Vietstock (licensed data/rightsholder posture), VnEconomy and VietnamBiz (terms for
corpus/ML use not verified), and VnBusiness (current terms explicitly prohibit robot/crawler
collection and copying without approval). World Bank remains approved only for the bounded local
educational/noncommercial full-text pipeline with attribution; its registry record deliberately
does not claim annotation or ML-training permission. CafeF, VnExpress and Tuổi Trẻ remain
metadata-only.

P1.2B implementation addendum date: 10/12/2026. The World Bank educational-use pilot and VOA
availability check described below were performed after the original audit.

## Decision rule

An item may enter an annotation/training corpus only when evidence covers all four actions: collection, storage, annotation/derivative labels, and model training. Public visibility, RSS, a sitemap, `robots.txt`, an attribution footer, or the absence of a prohibition is insufficient.

For each accepted item, the content owner must be identifiable. A publisher's permission does not cover wire copy, contributor content, user submissions, images, or licensed material unless the grant says so.

## Priority-source findings

### CafeF

- **VERIFIED — discovery:** the official [RSS index](https://cafef.vn/index.rss) lists Doanh nghiệp and Tài chính - ngân hàng feeds and describes title, summary and link payloads.
- **NOT VERIFIED — operational live feed:** both selected URLs redirected this audit host to an anti-automation challenge. A permitted access method, rate, user-agent and service expectation are unresolved.
- **NOT VERIFIED — history:** category/sitemap discovery exists, but historical completeness, correction history, deletions and revision semantics are not documented.
- **NOT VERIFIED/BLOCKED — rights:** the located [privacy policy](https://cafef.vn/static/chinh-sach-bao-mat.html) concerns visitor data, not content reuse. No official grant was located for automated corpus collection, storage, annotation, model training, redistribution or retention.
- **Fit:** high for both SE363 labels and cross-source clustering. Syndicated articles make item-level ownership a material risk.

Required evidence to unblock: written permission that names the two categories, exact fields/full text, historical/live access method, annotation, ML training, internal sharing, retention/deletion, attribution, rate and treatment of third-party copy.

### VnExpress

- **VERIFIED — discovery/live:** the official [RSS directory](https://vnexpress.net/rss) lists Kinh doanh, and the feed returned RSS metadata in this audit.
- **NOT VERIFIED — history:** category/sitemap discovery is feasible, but no complete historical corpus or edit/deletion guarantee was found.
- **VERIFIED — narrow RSS condition:** feeds are free to individuals and nonprofit organizations, require source information, and may be withdrawn. SE363's legal eligibility under this condition is **NOT VERIFIED**.
- **BLOCKED — corpus rights:** the official [terms](https://vnexpress.net/dieu-khoan-su-dung) reserve all displayed content and require prior written approval for commercial copying/distribution/publication. They do not grant research storage, annotation, derivative dataset creation or ML training.
- **Fit:** high business-event density and high overlap with CafeF/Tuổi Trẻ; editorial diversity makes it a strong licensing target.

Required evidence to unblock: a written research/data license explicitly covering corpus actions regardless of any ambiguity over commercial purpose, plus attribution, retention, deletion and third-party content rules.

### Tuổi Trẻ

- **VERIFIED — discovery/live:** the official [RSS page](https://tuoitre.vn/rss.htm) lists Kinh doanh and the feed returned RSS metadata in this audit.
- **NOT VERIFIED — history:** discovery paths exist, but complete archive depth, corrections, removals and article revisions are not documented.
- **VERIFIED — narrow RSS condition:** feeds are free to individuals and nonprofit organizations, require source information, and may be withdrawn.
- **BLOCKED — corpus rights:** the same official page states that Tuổi Trẻ retains all website-content rights. No storage, annotation or ML-training grant was found; SE363's nonprofit eligibility is also **NOT VERIFIED**.
- **Fit:** high business-event and target-company fit, with strong potential for duplicate-event evidence across publishers.

Required evidence to unblock: entity-eligibility confirmation plus a separate written grant for full text, annotation, ML, retention, deletion, access rate and third-party copy.

## Additional-source evidence

### VOA Tiếng Việt — conditional rights-cleared subset

- **VERIFIED — live/history:** the official [RSS directory](https://www.voatiengviet.com/rssfeeds) includes Việt Nam and Kinh tế feeds; an official [archive page](https://www.voatiengviet.com/z/152) is public. Completeness and SLA are not guaranteed.
- **VERIFIED — rights:** VOA's [copyright statement](https://www.voatiengviet.com/p/3943.html) places material produced exclusively by VOA in the public domain and requests VOA credit.
- **BLOCKED — exclusions:** the same statement excludes third-party/licensed content and AP material. Blog, contributor, user-submitted, wire, photo and multimedia content cannot be presumed public domain.
- **Fit risk:** likely too few Vietnamese target-company events for a representative dataset. It is suitable for a small, manually rights-reviewed seed only.
- **P1.2B availability result:** the configured Vietnamese RSS hostname did not resolve from the
  execution environment, and the corresponding `voanews.com` API path returned no items. The
  provenance-enforcing adapter is implemented and fixture-tested, but the pilot collected zero
  VOA articles. No third-party item was downloaded or accepted.

### World Bank Vietnamese press releases — coursework pilot

- **VERIFIED — discovery:** the official World Bank search API exposes bounded Vietnamese press
  release results with canonical URL, title, description, publication timestamp and identifier.
- **VERIFIED — narrow reuse basis:** the official
  [terms and conditions](https://www.worldbank.org/ext/en/legal/terms-conditions) authorize
  personal, educational and noncommercial use with attribution, subject to the stated exclusions.
  This is the basis for the local SE363 coursework pilot, not a general-purpose corpus license.
- **IMPLEMENTED — controls:** requests are bounded, robots-aware, host-restricted, rate-limited,
  retried with bounded backoff, response-size limited and validated before P0 Bronze emission.
- **PILOT RESULT (10/12/2026):** 32 of 32 selected Vietnamese press releases extracted
  successfully; generated content remains under ignored local `data/` storage. The unchanged P3-C
  path produced 32 Bronze observations and 32 valid Vietnamese Silver revisions.
- **LIMIT:** attribution remains mandatory, generated text must not be committed, and this grant
  does not authorize CafeF, VnExpress, Tuổi Trẻ or unrelated third-party content.

### Báo Điện tử Chính phủ / Cổng TTĐT Chính phủ

- **VERIFIED — discovery:** official category/archive pages exist. [Công báo RSS](https://congbao.chinhphu.vn/rss) is a separate feed for gazette documents and is limited to individuals/nonprofits with attribution; it is not a general business-news API.
- **VERIFIED — republication statement:** the official [publisher page](https://baochinhphu.vn/gioi-thieu.htm) instructs users to credit the named government source when republishing.
- **NOT VERIFIED — ML rights:** the statement does not explicitly address annotation, transformed labels, model training, dataset retention or redistribution. Credited third-party articles remain outside any inferred permission.
- **Fit:** useful for policy/regulation and some state-enterprise events; Impact labels can be indirect and skew positive/neutral.

### HNX/HOSE company disclosures

- **VERIFIED — technical presence:** official-hosted disclosure records and files provide precise issuer/time evidence. HNX advertises [licensed data packages](https://hnx.vn/vi-vn/dich-vu-cctt/du-lieu-cung-cap-bond.html), confirming that public display should not be treated as unrestricted data licensing.
- **NOT VERIFIED/BLOCKED — corpus rights:** no official term was found that permits bulk collection, annotation, model training, indefinite retention or redistribution. Rights may be split among exchange, issuer, auditor and other document authors; personal data can occur.
- **Fit:** excellent Event Type and target-company evidence; useful to corroborate news and anchor event time. Filings alone are not balanced journalistic Impact examples.

### Bộ Công Thương

- **VERIFIED — limited storage/attribution:** official [terms](https://moit.gov.vn/quy-che) permit unmodified download/storage/printing with source attribution.
- **BLOCKED — ambiguity requiring writing:** the same official page says written consent is required when exploiting/citing the source. Annotation and ML transform the material and are not expressly granted.
- **Fit:** strong for sector policy, trade, energy and official press releases; limited balance for target-aware Impact.

### National Business Registration Portal

- **VERIFIED — official/paid access:** the [service FAQ](https://dangkykinhdoanh.gov.vn/vn/Pages/Hoidap.aspx?cID=91) documents free basic lookup and paid information products, including account-based volume access.
- **NOT VERIFIED — reuse:** the [portal terms](https://dangkykinhdoanh.gov.vn/vn/gioi-thieu/1763/dieu-khoan-su-sung.aspx) do not provide an unrestricted bulk/ML license.
- **Role:** potential contracted company-identity reference, not a news annotation corpus. Privacy and service-contract review are required.

## Cross-source event feasibility

The three priority news desks are likely to cover the same high-salience transactions, earnings, leadership changes, regulatory actions and incidents. HNX/HOSE and government sources can provide primary timestamps and issuer identity. This is enough to validate the *concept* of event matching, but not enough to authorize collection.

When rights are obtained, the feasibility pilot should measure:

- percentage of articles that map to a target company and approved Event Type;
- duplicate event clusters with at least two independently owned sources;
- syndicated near-duplicates versus genuinely independent reports;
- publication-time spread, canonical-URL stability and correction frequency;
- distribution of positive, negative, neutral and `NEEDS_REVIEW` Impact outcomes.

## Owner/legal questions

1. What legal entity and purpose (academic/nonprofit/commercial) will operate SE363?
2. May approved content be stored indefinitely, or must it expire at a fixed date?
3. Does permission cover human annotation, model training, evaluation, embeddings and derived model weights?
4. Can annotated snippets or full text be shared among team members or external annotators?
5. Which attribution must accompany internal datasets, models and published results?
6. What deletion/takedown SLA applies to source corrections, withdrawal and license termination?
7. Does the grant cover syndicated material, or must item-level owner filtering exclude it?

## Verdict

The priority set remains blocked for full-text annotation/training. VOA-exclusive text is rights-usable with strict exclusions but has not demonstrated representative business-event coverage. **`P1_1_BLOCKED`**.
