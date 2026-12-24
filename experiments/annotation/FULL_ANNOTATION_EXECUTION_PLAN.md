# Full annotation execution plan: remaining 1,050 articles (A/B, frozen pilot rules)

Status: **PLAN ONLY. Do not start** until the owner approves the processing scope (O10). This plan creates no new infrastructure. It uses only the existing `annotation_tools` CLI (`select`, `batch`, `show`, `build`, `validate`) and the frozen rules below. All output is an LLM pre-label, not human gold.

## 1. Frozen inputs

| Item | Path | SHA-256 |
|---|---|---|
| Guideline (unchanged, `v0.3-pilot`) | `guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md` | `ce51de7c7d7cbfa72b8848b273b44c1e79677ab8326bcc34c411a005a34ad836` |
| Decision Log O1–O34 (final pilot rules) | `ANNOTATION_DECISIONS.md` | `08caa2bf66d69c245354c0b7e6f78e0e08b0eae3a511f9ed171d909982aded7a` |
| Effective prompt for future batches | `prompts/article_annotation_v0.3.1.md` (`article-annotation-prompt-v0.3.1` = v0.3.0 + a Decision Log digest that references the full log) | `e03d2b662ecdf0d18973d453c71715b8771811a0b615c3236fa4ee1bcc5af10d` |
| Schema | `schemas/article_annotation_v0.3.schema.json` | unchanged |
| Dataset snapshot | `data/phase3/dataset/articles.jsonl` (1,150 articles, 230 per source) | `03963d46b7372684fea52c6ec0e569a9dbb505d42a9ff67283b5deb793993b4b` |

Every run config names `prompt_path`, `guideline_path` and `decision_log_path` with their hashes. `build` refuses any mismatch, so a changed rule file stops the run instead of silently mixing rule versions. Each record stores `prompt_sha256`, `model_id`, `annotator_id` and `annotation_run_id`. The run config holds the guideline and Decision Log hashes. A dry-run build with the v0.3.1 config succeeded, and the 69 existing tests pass.

Any rule change during execution is a new prompt or Decision Log version with a new hash and a new run id. Records already built are never rewritten.

## 2. Scope and authorization gate (blocker)

- The scope is the 1,050 snapshot articles not in the pilot (210 per source). This is not authorized yet.
- The owner must approve the processing scope in writing in the session. This means sending the full text of these articles to the model (Claude, `claude-opus-5-5`, interactive Claude Code annotator) for A/B pre-labelling.
- An owner decision is recorded as processing authorization only. It is **not** source-rights evidence. `P1_1_BLOCKED` and `source_registry.json` stay unchanged (O10, `docs/p1/p1-1-source-rights-evidence.md`).
- Until approval, only metadata manifests may be produced (step 3.1 reads no article text).

## 3. Execution with the existing CLI

1. **Selection (metadata only).** `annotation select --per-source 230 --seed 42 --out-dir data/phase3/annotations/full-v0.3.1/`. This writes a stratified manifest covering all 1,150 snapshot articles without reading any text.
2. **Batches.**
   - Command: `annotation batch --selection <full manifest> --annotations <pilot-v0.3*/article_annotations.jsonl, full-v0.3.1/article_annotations.jsonl> --size 50 --batch-id full-bNN --out <batch manifest>`.
   - It picks 10 not-yet-annotated articles per source, balanced over length bins. Already-annotated articles, including the 100 pilot articles, are excluded automatically.
   - This gives 21 batches of 50.
3. **Per batch:**
   - Check that the batch is within the approved scope.
   - For each article, run `annotation show <id>`, write the draft (quoted spans), then run `annotation build --run-config run_full_bNN.json --out-dir full-v0.3.1/ <drafts>`.
   - `build` validates each record against the schema plus semantic checks. Valid records are appended to `article_annotations.jsonl` and never rewritten. Failures go to `failures.jsonl`.
4. **Resume and failure recovery.**
   - Because `batch` excludes annotated articles and `build` skips existing ones (`skipped_existing`), re-running after an interruption continues where the run stopped.
   - Each failure in `failures.jsonl` is fixed in its draft and rebuilt under the same run id. A run config is never edited after records exist.
   - Partial batches are allowed. The batch manifest records what was planned.
5. **Per-record validation.**
   - `build` runs the validator on every record.
   - After each batch, run `annotation validate --out-dir full-v0.3.1/`. It must show 0 errors before the next batch starts.
   - Warnings, such as unlabelled occurrences or relative dates, are triaged in the batch review.

A metadata-only dry run, written to a scratch folder and not kept, confirmed the plan: `select --per-source 230` lists all 1,150 articles once each, and the first `batch --size 50` returns 10 articles per source with 0 overlap with the 100 pilot articles. No article text was read.

## 4. Consistency and quality control (no new tooling)

- **Per batch (annotator).**
  - Review the validator warnings and `auto:` flags.
  - Apply the O29–O33 checklist: company identity class, legal-name boundary, brand vs enterprise, target typing, deal vs corporate change, historical centrality, aggregate duplication, roles, status, and evidence grounding of dates.
  - Add a review flag for each genuine ambiguity (O34). Do not flag routine cases.
- **Every 250 articles (≈5 batches): checkpoint export for the Technical Reviewer.**
  - Contents: records, validation report, flag counts, distributions of type, status and role, and a list of ambiguity and data-quality flags. Use the same ZIP and SHA256SUMS pattern as the pilot, with no full texts and no secrets.
  - The reviewer may sample records. Systematic errors found there are fixed with targeted revision runs that keep provenance, as in pilot runs qr1 and final, and never by rewriting records.
- **Cross-batch checks before each checkpoint (read-only queries over the JSONL output):**
  - unlabelled information-source names after "Theo/dữ liệu/báo cáo của";
  - legal-prefix boundary misses;
  - status `announced` on future actions;
  - aggregate events that duplicate detailed ones;
  - role conventions for `corporate_change`;
  - type and status drift against the pilot distributions.
- **Data quality.** Suspected truncation, placeholders and typos get a `data_quality:` flag. Silver and the snapshot are not changed (O22). Flagged and ambiguous records are excluded from any future human-gold selection until adjudicated.

## 5. Time and effort

- The pilot's per-article time was measured only partly (qr1 median 23 s per re-shown article for review, not first-pass annotation). First-pass annotation takes longer and is not measured reliably, so no firm estimate is given.
- Each batch logs `show` and `build` timestamps so throughput can be reported at the first checkpoint.
- Token usage is not available in the interactive setting.

## 6. Out of scope

Guideline v0.4, taxonomy or schema changes, new tooling, crawling, changes to Silver, Gold, Bronze, Kafka or the P0 contracts, training, Experiments C/D, commits and pushes.
