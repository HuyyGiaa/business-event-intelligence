# Phase 3.2–3.5 — Annotation pilot tooling

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

> **Human Annotation V2 (2027-01-01, đang chuẩn bị).** Guideline dự kiến cho vòng mới là
> `guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md` (**v0.5-draft.2 — DRAFT, Pending Human Pilot, chưa freeze**; sha256 trong
> `guidelines/DRAFT_v0.5.json`; thay đổi so với bản v0.5 ban đầu: `guidelines/ANNOTATION_GUIDELINES_v0.5_CHANGELOG_vi.md`;
> đối chiếu với v0.4: `guidelines/ANNOTATION_GUIDELINES_v0.5_REVIEW_NOTES_vi.md`). Hai annotator gán độc lập NER, Core Event
> và Argument (`earnings`, `business_deal`; Experiment B Part II, artifact riêng) trên 150 bài Main (seed 42) và 15 bài Pilot.
> Công cụ, lấy mẫu và đóng gói: `human_annotation/` (xem `human_annotation/README_vi.md`). Guideline hiệu lực cho bộ nhãn V1
> vẫn là `v0.4-rev1+add1`; các tệp bên dưới không đổi.

**Current: v0.4-pilot (Phase 3.5, simplified schema).** Experiment A tags four entity labels
(COMPANY, PERSON, LOCATION, MONEY), each with only `field/start/end/text/label`. Experiment B
records events as `event_type/participants/evidence`. A target record is exactly
`{article_id, entities, events}`; operational metadata lives in a separate manifest. The
guideline is a **DRAFT** until the owner's human review. All records are LLM-assisted prelabels,
not human-verified ground truth.

```text
schemas/article_annotation_v0.4.schema.json   # v0.4 target record (closed objects)
guidelines/ANNOTATION_GUIDELINES_v0.4.md      # DRAFT guideline (SHA-256 in run_v04.json)
prompts/article_annotation_v0.4.md            # v0.4 prompt (SHA-256 in run_v04.json)
annotation_tools/v04.py                       # v0.4 schema + semantic checks, draft builder
annotation_tools/v04_report.py                # descriptive statistics + change report vs the v0.3 baseline
annotation_tools/v04_review.py                # reproducible 10-article review sample + local review page
```

```bash
cd experiments/annotation
P=../../data/phase3/annotations/pilot-v0.4
uv run python -m annotation_tools.cli build-v04 --run-config $P/run_v04.json --out-dir $P $P/drafts/*.json
uv run python -m annotation_tools.cli validate-v04 --run-config $P/run_v04.json --out-dir $P --preserved $P/preserved_artifacts.sha256
uv run python -m annotation_tools.v04_report --out-dir $P
uv run python -m annotation_tools.v04_review --out-dir $P
```

The v0.4 outputs are in `data/phase3/annotations/pilot-v0.4/` (records, manifest, reports/, review/); they stay
unchanged as the baseline. The targeted revision 1 (owner-approved implicit-currency MONEY, stock tickers as COMPANY,
named regions as LOCATION, context-first ambiguity principle) is in `data/phase3/annotations/pilot-v0.4-rev1/`
(prompt `article-annotation-prompt-v0.4.1`). Its reports add `revision_diff.json` (`v04_report --previous`) and its review
page keeps the v0.4 selection (`v04_review --reuse-selection`).
The review page holds annotations only. The reviewer loads the local `data/phase3/dataset/articles.jsonl`,
so no article text is stored in it.

## Earlier versions (v0.1–v0.3)

Experimental annotation format for the two active research experiments: A (COMPANY NER) and
B (document-level events). The v0.3 guideline: `guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md`
(`v0.3-pilot`), whose records have no `target_impacts`. Experiment C (target-aware impact) was
removed in v0.3 and Experiment D (event matching) in v0.2; their code is kept inactive. Records
declaring `v0.1-pilot`/`v0.2-pilot` are validated with the legacy schema and their original
rules, so the preserved v0.1/v0.2 pilots stay valid. This is **not** a P0 production contract (`contracts/` is unchanged).

```text
schemas/article_annotation_v0.3.schema.json     # active: JSON Schema 2020-12, closed objects (A/B)
schemas/article_annotation.schema.json          # legacy v0.1/v0.2 records (A/B + inactive C)
schemas/event_matching_annotation.schema.json   # INACTIVE: D pair format (out of scope since v0.2)
guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.{2,3}.md  # guideline copies whose SHA-256 runs record
ANNOTATION_DECISIONS.md                         # frozen decision log O1-O34, final pilot rules (SHA-256 in run config)
prompts/article_annotation_v0.3.1.md            # active A/B prompt for future batches: v0.3 + Decision Log digest (SHA-256 in run config)
prompts/article_annotation_v0.3.md              # pilot A/B prompt (records of the 100-article pilot; SHA-256 in run config)
prompts/article_annotation_v0.2.md              # legacy A/B/C prompt (kept for the v0.2 pilot)
annotation_tools/spans.py       # exact code-point span resolution; repeated quotes need an occurrence
annotation_tools/validator.py   # version-specific schema + semantic checks (v0.3: heuristics -> warnings)
annotation_tools/selection.py   # deterministic stratified pilot selection (metadata only)
annotation_tools/build.py       # draft (quoted spans) -> validated record with offsets/provenance
annotation_tools/cli.py         # select | batch | show | build | validate
tests/                          # synthetic tests only (no article text)
```

## Workflow (from the repository root)

```bash
uv sync --locked --project experiments/annotation
cd experiments/annotation
uv run --locked python -m annotation_tools.cli select            # selection_manifest.json
uv run --locked python -m annotation_tools.cli batch --selection <selection_manifest.json> \
    --annotations <article_annotations.jsonl...> --batch-id <id> --out <batch_manifest.json>
uv run --locked python -m annotation_tools.cli show <id|prefix>... [--wrap 400] # full text, offsets, END counts
uv run --locked python -m annotation_tools.cli build --run-config <run.json> <drafts...>
uv run --locked python -m annotation_tools.cli validate [--smoke-only] [--dry-run] [--out-dir <dir>]
uv run --locked pytest -q tests
```

Read articles only through `show` and never pipe its output through `cut`, `head -c` or similar: `cut -c`
counts bytes, so Vietnamese paragraphs lose text silently (Phase 3.14 found 24 of 100 articles of batch 701–800
partly unread this way). Use `--wrap N` when a viewer truncates long lines, and check that the `END` line's
`printed_content_chars` equals `content_chars`.

Drafts write spans as quotes (`{"field", "quote", "occurrence"}`); the builder resolves exact
offsets, copies `article_version`/`content_hash` from the snapshot and fills provenance from
the run config at runtime. When the run config names `prompt_path`/`guideline_path`/`decision_log_path`, `build`
refuses to run unless their SHA-256 matches `prompt_sha256`/`guideline_sha256`/`decision_log_sha256`; v0.2 records from a
model run without a prompt hash are rejected (same for v0.3). Valid records are appended (checkpointed) to
`article_annotations.jsonl` and never rewritten; failures go to `failures.jsonl`. (Inactive D pair
IDs are `sha256("<run>|<left>|<right>")` over canonically sorted `article_id:version:event_id`.)

Outputs live in `data/phase3/annotations/pilot-v0.3/` (default); the v0.1 and v0.2 pilots in
`pilot-v0.1/` and `pilot-v0.2/` are preserved unchanged (all gitignored: they contain article
excerpts). Claude output is a pre-label, not gold.

`batch` picks the next batch from the existing selection manifest using metadata only (no text is
read): per source `size/5` not-yet-annotated articles, balanced over length bins. Full text may be
shown to a model only after the batch's processing permission is verified (decision O10).
