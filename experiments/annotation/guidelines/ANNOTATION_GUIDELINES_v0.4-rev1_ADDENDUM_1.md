# Interpretation Addendum 1 to Annotation Guidelines v0.4-rev1

- **Addendum id:** `v0.4-rev1-add1`
- **Effective guideline id:** `v0.4-rev1+add1` (frozen guideline v0.4-rev1 + this addendum)
- **Effective prompt id:** `article-annotation-prompt-v0.4.1+add1` (frozen prompt v0.4.1 + this addendum)
- **Date:** 2026-12-21
- **Authority:** Phase 3.9 instruction of the project owner (chat, 2026-12-21), which finalised the interpretations below.
- **Scope:** semantic clarification only. The schema, the four entity labels, the six event types and the record structure do not change. The frozen files `ANNOTATION_GUIDELINES_v0.4.md` and `article_annotation_v0.4.md` are not edited; their hashes stay as recorded in `FREEZE_v0.4-rev1.json`.
- **Applies to:**
  - the targeted corrections of `v0.4-cumulative-300-rev1`, for corrected records only;
  - batch 301–400 and later batches.

  Records left unchanged in the 300-article revision were annotated under v0.4-rev1 and the conventions of 2026-12-21. They were not produced with this addendum.

Where this addendum and an earlier convention disagree, this addendum wins. In particular, it supersedes two earlier conventions:

- macro statistics are always an `other` event;
- O25, as applied to aspirational targets.

## A1. Business event versus business information

An event is something that happens: an action, a decision, an official release, a milestone or a market movement. Numbers that only describe a state are information, not events.

**Keep as an event:**

- a concrete economic action or decision;
- a significant economic milestone that is central to the article, for example "import-export turnover exceeds USD 1 trillion for the first time";
- an actual market movement that is central to the article (an index or price change in a session or week);
- a monetary-policy operation;
- an official announcement or release when the release itself is relevant (a statistics office publishing its report, a regulator publishing a list);
- any other concrete business or economic development that fits none of the five specific types. These are `other`.

**Do not extract as a standalone event:**

- macroeconomic or sector figures that only describe a condition (GDP level, credit growth, export value of a sector, number of dissolved firms, public-debt ratios);
- background statistics;
- generic market descriptions;
- figures repeated in support of an event that is already extracted;
- forecasts, aspirations and targets without a concrete underlying action or decision.

A number can still serve as evidence of an event without being a separate event. An empty participant list is valid, so an event is never removed only because it has no participants. Decisions are made after reading the whole article, never by keyword.

## A2. Central banks and economic institutions

| Content | Type |
|---|---|
| Actual gold purchases by a central bank | `other` |
| Actual open-market operations (liquidity injection or withdrawal) | `other` |
| Formal monetary-policy decisions, for example an official policy-rate change (Fed/FOMC, NHNN) | `legal_regulatory` |
| OPEC production decisions | `other`, unless the article describes a genuine legal or regulatory act |

Central banks, OPEC, development banks and international organisations remain outside COMPANY.

## A3. Granularity of corporate financial reports

- Quarterly and year-to-date figures from the same report form one `earnings` event. Several metrics in the same report also form one event.
- Separate `earnings` events are kept only for genuinely distinct reporting actions, for example:
  - a preliminary release and a later audited report;
  - reports of different companies;
  - a company's financial guidance issued as its own decision.
- A financial target or guidance is `earnings` only when the company formally sets or issues it, for example a target approved by the shareholders' meeting or published guidance. An aspiration ("aims to reach … by 2030") is not an event.

## A4. Existing relationships versus concrete developments

A generic description of an existing partnership ("continues to cooperate with …") is not a `business_deal`. Keep a `business_deal` when there is a concrete identifiable development, for example:

- an agreement, MOU, contract or transaction;
- a partnership announcement;
- a renewal or an expansion.

## A5. Direct event participation

A COMPANY mention in the article does not by itself make that company a participant.

- A participant must be directly involved in the event, the evidence must support it, and it must be a COMPANY mention of the same article.
- **Individual share transactions** (an insider or a relative buys or sells shares) may be a `business_deal` when concrete and relevant. The issuing company is a participant only if it takes part directly, for example as the seller in a placement. Otherwise the participant list is empty.
- **Audits, investigations, sanctions and regulatory decisions:** companies named as direct subjects of the action may be participants. Companies mentioned only as background or as unrelated examples are not.
- Participant roles and other new fields are not introduced.

## A6. Contextual enterprise identification (Experiment A)

- A retail chain is COMPANY when it is identified as a business.
- A named manufacturer or enterprise is COMPANY when the context identifies it as an enterprise, even if it appears at a festival or fair (for example Acecook, Cholimex).
- Hotels, restaurants and festival vendors are labelled according to their actual business identity in context. An identifiable enterprise is never excluded merely because it appears at a festival. A name used only as the name of a stall, venue or dish is not labelled.
- Distinguish enterprise references from publication names, product names, platforms and brands.
- Rating, ranking and data companies are COMPANY when the enterprise is meant (O29).
- EU and ASEAN stay outside the taxonomy.
- Anonymised personal initials stay unlabelled.
- Genuinely unresolved ambiguity may stay unlabelled.
