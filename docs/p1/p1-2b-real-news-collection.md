# P1.2B Permission-Gated Real News Collection

## Capability versus permission

The collector can discover metadata for CafeF, VnExpress and Tuổi Trẻ, but their adapters are
`METADATA_ONLY`. Network full-text requests for those sources fail before HTTP. Their extraction
selectors are tested only with local synthetic HTML and do not represent collection approval.

The World Bank Vietnamese press-release adapter is enabled only for educational,
noncommercial coursework use under the World Bank terms, with attribution. The VOA adapter
accepts only exact VOA-produced provenance and rejects AP or other third-party bylines; its live
feed was unavailable during the pilot, so no VOA text was collected.

## Safety and data semantics

- Archive discovery requires inclusive dates, a positive article limit, page size and page cap.
- Article access enforces an adapter policy, exact host allowlist, `robots.txt`, bounded
  concurrency, a per-host start interval, bounded retries/backoff, HTML content type and response
  size limits.
- Extraction requires a nonempty title and at least 200 characters of article text. Source-level
  provenance gates run before extraction where required.
- Historical and live records use the unchanged P0 Bronze schema, canonical URL identity,
  normalized content hash and durable observation reservation.
- Historical output is local JSONL. State becomes `COMMITTED` only after the replay-safe sink
  accepts the record. Live state becomes `ACKNOWLEDGED` only after Kafka confirms publication.
- Corpus JSONL, state files, reports and Delta data belong under ignored `data/`; never commit
  publisher or permitted-source text.

## Historical collection

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli collect-remote \
  --source worldbank --category vietnamese-press-releases \
  --start-date 2024-01-01 --end-date 2026-12-10 --max-articles 50 \
  --page-size 25 --max-pages 4 --fetch-workers 2 --minimum-interval 1 \
  --state data/p1-2b/worldbank-state.json \
  --output data/p1-2b/worldbank-bronze.jsonl
```

Pass the JSONL to the existing P3-C `historical_app.py`; do not create a second processing path.
Replaying the command with identical state/output emits zero new observations.

## Live collection

Start the existing Redpanda and Spark services, then run a bounded cycle (omit `--max-cycles` for
continuous polling):

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli publish-remote \
  --source worldbank --category vietnamese-press-releases \
  --start-date 2026-01-01 --end-date 2026-12-31 --max-articles 10 \
  --page-size 25 --max-pages 4 --fetch-workers 2 --minimum-interval 1 \
  --poll-interval 300 --max-cycles 1 --brokers localhost:19092 \
  --state data/p1-2b/worldbank-live-state.json
```

The workflow republishes neither an acknowledged `(article_id, content_hash)` nor an
unmodified revision. A failed Kafka acknowledgement leaves the reservation pending so restart
reuses its original `ingestion_id` and `collected_at`.

## Quality report and pilot evidence

```bash
PYTHONPATH=src uv run --project infra/docker/collectors --locked \
  python -m se363_collectors.cli quality-report \
  --input data/p1-2b/worldbank-bronze.jsonl \
  --output data/p1-2b/quality.json
```

Pilot on 10/12/2026: 32 discovered, 32 extracted, zero extraction failures, zero missing title,
content or publication timestamp fields, and zero duplicate observations. Content length was
2,293–7,961 characters (mean 4,139.38; median 3,807). P3-C produced 32 distinct Bronze records
and 32 Silver revisions; all Silver records were `VALID` and `vi`. A separate real Redpanda live
pilot published three approved articles; replay published zero, live Bronze retained six distinct
observations from two deliberately independent collector-state runs, and Silver correctly
deduplicated them to three logical revisions.

Live RSS metadata probes on the same date returned ten bounded items each for CafeF Doanh nghiệp,
VnExpress Kinh doanh and Tuổi Trẻ Kinh doanh. Tuổi Trẻ's current feed uses a naive local
`MM/DD/YYYY` timestamp; the parser now applies `Asia/Ho_Chi_Minh` only when an RSS timestamp has no
explicit offset. These probes did not request publisher article pages.

## Known limits

- The World Bank grant is narrow and attribution-bound; it is not permission for annotation,
  model training, redistribution or commercial use beyond those terms.
- Archive API completeness and future availability are not guaranteed.
- Template changes can cause validation failures and require fixture-backed adapter maintenance.
- Boilerplate can remain in extracted body text; P1.2B does not implement NLP or Gold cleanup.
- CafeF, VnExpress and Tuổi Trẻ remain unauthorized for full-text collection.
