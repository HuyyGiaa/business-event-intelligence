# Annotation Decision Log — v0.3-pilot (Experiments A and B)

Status: **frozen by the owner on 2026-12-18** after reviewing `pilot-v0.3` (5 smoke-test articles).
Applies together with `guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md`; it does not create a
guideline v0.4 and does not change the taxonomy, the record schema or the six event labels.
Runs from now on record this file's SHA-256 (`decision_log_sha256`) in their run manifest; `annotation_tools.cli
build` refuses to run when the hash does not match.

Research scope: **A — Company NER** and **B — Document-level Event Extraction** only.
C (target-aware impact) and D (cross-document event matching) are out of research scope; impact
analysis belongs to the later Agentic AI layer and event matching stays a functional module.

The `pilot-v0.3` smoke-test artifacts are final and are not edited after this log.

| ID | Decision | Consequence for annotation |
|---|---|---|
| O1 | A company name inside the name of an award, programme or initiative is **not** labelled COMPANY automatically. Decide what the phrase actually refers to. The product-phrase substring rule is not extended automatically. | Label only when the text refers to the enterprise itself. The two `pilot-v0.3` Hanel mentions ("Giải thưởng Ngôi sao Hanel", "mô hình “Hanel số”") stay in the review queue; they are not changed in the finished record. |
| O2/O3 | Keep a historical event when it is substantially related to the article's main content; drop background information mentioned in passing. | Centrality is judged from headline, lead and how much of the article discusses the event, not from source type (PR or news). |
| O4 | Existing offerings and standing relationships are not events unless the article reports a concrete action, change or decision. | Ongoing loan packages, distribution agreements already in place, store networks etc. are not events by themselves. |
| O5 | Milestones of the same project are split when each is an independent event with enough evidence. | E.g. "zones opened" and "next zone planned for year X" are two events; capacity figures and descriptive details are not split. |
| O6 | An event participant may be identified through anaphora when the surrounding text clearly supports it. | Record the anaphor in evidence and add a review flag naming the antecedent. |
| O7 | Industry is metadata. Use `unknown` when evidence is missing; do not infer the sector from a legal name alone. | Words like "Dược phẩm" in a legal name are not industry evidence; the article must state what the company does. |
| O8 | Places and facilities are not COMPANY unless the text actually refers to the enterprise. | Station, venue, hospital or urban-area names stay unlabelled when used as locations. |
| O9 | Silver and the snapshot stay unchanged. Data-quality problems are flagged. An article suspected of truncation is not used as no-event gold by default. | Use `data_quality:` review flags (truncation, placeholders, broken headings). |
| O10 | The data-processing authorization is never widened by the annotator. | Full text is sent to a model only for articles whose processing permission is verified for that batch; otherwise only metadata manifests are prepared and the blocker is reported. |
| O11 | Keep the current heuristic date validator; do not build a complex date parser. | Unsupported dates and reporting cut-offs remain review warnings in v0.3. |
| O12 | Claude annotations are pre-labels, not independent gold. | Gold requires blind human annotation and adjudication; agreement between Claude runs is not evidence of quality. |

## Addendum: checkpoint 25 review (O13–O22)

Status: recorded on 2026-12-18 from the Technical Reviewer verdict **CHECKPOINT25_CONDITIONALLY_ACCEPTED**.
O1–O12 above are unchanged (their frozen text had SHA-256 `84c1a3b0cc7f605cea8c69b8a7c6453e8303d0253d0a1e0da18ab72f1c96f487`).
This addendum is still not a guideline v0.4. It does not extend the taxonomy or the schema and adds no tooling. Runs after this addendum record the new hash of this file. Earlier records keep the hash of the run that built them.

| ID | Decision | Consequence for annotation |
|---|---|---|
| O13 | Distinguish `business_deal` from `corporate_change` by the nature of the event, not by keywords such as "đầu tư" or "góp vốn". | `corporate_change`: changes to the company's own structure, such as founding or setting up a subsidiary, a completed change of the company's own charter capital, a change of legal form, or a completed ownership or control change. `business_deal`: transactions with or into another party, such as contracts, partnerships, acquisitions, financing transactions (share or bond offerings, loans) and capital contributions to a project company or partner. A company's own expansion programme with no counterparty (e.g. a multi-year plan to open stores) follows the guideline row for concrete operating plans (`product_operations`). Investment or capital contribution is not `business_deal` by default. |
| O14 | Split events when the action, object or time is independent and the evidence is sufficient. Do not force-split aggregated results that lack detail. | This refines O5 and applies beyond single projects. Separately dated foundings are separate events. A sentence listing several outcomes with no individual details stays one event. |
| O15 | Market movements, rankings and sovereign ratings stay `other` when a concrete event is reported. | General views, forecasts and commentary are not extracted as events. |
| O16 | Operating KPIs (production volume, sales volume) are `product_operations`. Financial results are `earnings`. | The existing banking-metrics rule is unchanged. |
| O17 | A stock ticker may be COMPANY when it is used to refer to the enterprise. | Market indices (VN-Index, VN30, HNX-Index…) and assets such as Bitcoin are never COMPANY. |
| O18 | In cases involving a company's executives, the company is not `actor` or `affected` by default. | The role must follow the evidence. Allegations (`alleged`) are kept distinct from established facts (`occurred`). |
| O19 | Company NER and event participation are independent tasks. | An enterprise used as a data source may still be COMPANY when it is a named enterprise. Being a COMPANY does not make it an event participant. Media names used only as attribution stay excluded (guideline §COMPANY). |
| O20 | Establish the type of organisation before deciding COMPANY and participant status (e.g. guarantors). | Development-finance institutions, funds and multilateral facilities are not companies by default (e.g. CGIF). |
| O21 | Industry `unknown` and zero-event records are not errors by default. | They are queued for priority review only when there is a real ambiguity or data-quality issue. |
| O22 | Silver and the snapshot are not modified. | Data-quality issues are logged and handled centrally after the pilot (extends O9). |

Revisions to existing records made under this addendum are written as new records with their own run id and provenance. Each revision lists the change before and after, the evidence and the reason. The original checkpoint25 records are kept unchanged.

## Addendum: checkpoint 100 quality review (O23–O28)

Status: recorded on 2026-12-18 from the Technical Reviewer decision **CHECKPOINT100_FULL_QUALITY_REVIEW_REQUIRED**.
O1–O22 are unchanged (this file had SHA-256 `93aac6273fafa32da82032d2d5da5c00ce08eceb2f852d4b99e976696fe1dac6` before this addendum).
These are clarifications, not a guideline v0.4. No taxonomy class, schema field or tooling is added.

| ID | Clarification | Consequence for annotation |
|---|---|---|
| O23 | A company name inside a product, brand, model or facility name is COMPANY only when the context refers to the enterprise. | Label the substring when it names the maker or operator as an enterprise. This follows the guideline example for VinFast in "ô tô điện VinFast", and covers the possessive "nhà máy LEGO" (= LEGO's factory) and "máy bay Boeing". Do not label it when the whole phrase is a proper name of a facility, project or product used only as an identifier, such as "sân vận động VinFast", "Vinhomes Royal Island", "Aeon Mall Long Biên" or "Meliá Vinpearl Phú Quốc". A brand that is only a product or service (e.g. Hảo Hảo) is not COMPANY unless the article establishes the enterprise. |
| O24 | Revenue or profit targets are `earnings` with status `planned`. | Supersedes the earlier convention that typed financial targets as `product_operations` `planned`. |
| O25 | Operating targets are `product_operations` with status `planned`. | Covers production or sales volume, capacity, store or outlet count and commercial-operation dates (consistent with O16). |
| O26 | A historical event is annotated when it is central to the article: in the headline, the lead or its own section, or needed to understand the main event. It is not annotated when it is incidental background, such as a one-clause "trước đó" or "tiếp nối" reference. | Refines O14 and the earlier practice of keeping dated background transactions as secondary events. |
| O27 | A company used as an information source stays COMPANY (O19). | It is a participant only when the evidence makes it one. Media names used only as attribution stay excluded (guideline §COMPANY). |
| O28 | Do not infer unsupported aliases, industries, dates or business facts. | Group two names as one company only when the text links them or one is an unambiguous short form used for the same entity in the same context. Industry needs textual evidence (O7). `event_date` needs a stated or directly derivable date. Event facts must be stated in the article. |

## Addendum: final pilot adjudication (O29–O34)

Status: recorded on 2026-12-18 from the Technical Reviewer verdict **QUALITY_REVIEW_ACCEPTED_PENDING_FINAL_ADJUDICATION**.
O1–O28 stay in force; where an entry below is more specific, it governs (this file had SHA-256 `08304721a5076a9ec80847075280efff427e7a8204519d7ba49171179cc32622` before this addendum).
These are final clarifications for the frozen pilot rules, not a guideline v0.4. No taxonomy class, participant role, schema field or tooling is added.

| ID | Final principle | Consequence for annotation |
|---|---|---|
| O29 | Decide company identity before, and independently of, attribution or event role. Every named organisation reference falls into one of four classes: (a) an enterprise reference; (b) a product, brand, service, platform, publication or facility reference; (c) a non-commercial organisation; (d) an uncertain organisation identity. Only (a) is COMPANY. | A named enterprise stays COMPANY after "Theo …", "dữ liệu từ/của …" or "báo cáo của …". A recognised enterprise name, such as a consultancy, auditor, research firm, data vendor or exchange group, needs no stated legal form (as for BCG, Worldpay, FiinGroup, LSEG, Grant Thornton, Nielsen, PwC, AgFunder). (b) covers a name the text presents as a platform or tool ("nền tảng …") or as a data service. It also covers media outlets and websites used as attribution (Reuters, Forbes, Kitco News, CoinDesk, AirHistory). (d) is left unlabelled with a review flag and is not gold-eligible. This supersedes the qr1 practice of leaving data-source enterprises unlabelled because "identity is not stated" (O27/O19 already required them). |
| O30 | A brand, service, facility or project name is COMPANY only when the context refers to the enterprise behind it acting as an organisation: it signs, cooperates, sponsors, announces, publishes, organises, sells as a business or owns something. | Being owned by an enterprise does not make a name COMPANY. A venue reference ("quán X trên đường …"), a product purchased or a platform used as a tool is (b). The principle is applied per mention and has no brand-specific exceptions. A named business unit of an enterprise (for example a branch or research department) is an enterprise reference. It is linked to its parent only when the text states the link. |
| O31 | Do not keep an aggregate event that only summarises detailed events already extracted completely. | Keep an aggregate only when it carries independent business information that the detailed events do not cover (total amount, other instruments, other period). Otherwise remove it or merge its evidence into the detailed events. |
| O32 | Roles use the existing four values. A company carrying out a change to its own structure (conversion, capital change, appointment, subsidiary set-up) is `actor`. A company undergoing another party's action (acquired target, newly founded entity, company taken over) may be `affected`. Transaction counterparties follow the event's perspective and evidence. Guarantors, owners and other supporting parties are `other` when no more specific role applies. A contractor's role follows the event action: `counterparty` when contracted for the action, `other` when it only supports the action (for example the architect of a project whose groundbreaking is the event). | Non-company guarantors (O20) are not participants. |
| O33 | Status describes the extracted event itself. When the extracted event is a future action (investment programme, subsidiary founding, pilot programme, target), it is `planned`, even if the article reports the plan as announced or approved. Use `announced` when the extracted event is a concrete announcement, proposal or pending transaction whose action may not yet occur: offer, acquisition proposal, AGM proposal, registration to trade, auction notice. | Policy: publishing a proposal or draft is `announced`. Adoption, approval or issuance is `occurred`. Taking effect or being implemented is `occurred` once it has started and `planned` when scheduled. |
| O34 | Final adjudication outcomes are KEEP_ORIGINAL, REVISE, ACCEPT_AMBIGUITY or DATA_QUALITY_FLAG. | ACCEPT_AMBIGUITY and DATA_QUALITY_FLAG items stay in the record with a review flag and are excluded from any future human-gold selection until a human adjudicates them. |
