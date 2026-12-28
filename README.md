# SE363 Business Event Intelligence

Contract-first implementation of a Real-Time Business Event Intelligence data platform. The
repository currently implements collection and the Bronze/Silver lifecycle through P3 using
synthetic or rights-approved inputs; it is not a production-ready end-to-end system.

## Architecture

```text
Historical:
JSONL -> Spark Batch -> Bronze Delta -> Silver Delta

Live:
Collector -> Redpanda news.raw
          -> Spark Streaming
          -> Bronze Delta
          -> Silver Delta
          -> Redpanda news.clean
```

Historical P3-C processing deliberately does not publish `news.clean`. Historical and live paths
share the same contracts, identity rules, Bronze writer, and Silver processor.

## Implemented phases

- P0 — executable JSON Schemas, identity/versioning semantics, and synthetic fixtures.
- P1.2A — rights-gated collector runtime and source adapters.
- P1.2B — permission-gated real HTTP/archive collection and live full-text publication.
- P2 — local Redpanda `news.raw` ingestion with retry and acknowledgement state.
- P3-A — Spark Structured Streaming to Bronze Delta.
- P3-B — canonical Silver revisions and acknowledgement-aware `news.clean` publication.
- P3-C — bounded historical batch processing and exact 14-field batch/streaming parity.
- Historical corpus — bounded five-publisher full-text crawler (coursework use only).

To rebuild the corpus on a new machine, see [infra/local/README.md](infra/local/README.md).

Not yet implemented: Event Matching/Fusion, Gold and PostgreSQL serving, agents, or production
deployment. The NLP research track (annotation, Experiments A and B) is described below; its models are
not deployed.

## NLP research (Phase 3, Experiments A and B)

Full document index with status (official / historical / superseded): [experiments/DOCUMENT_INDEX_vi.md](experiments/DOCUMENT_INDEX_vi.md).

Status (2026-12-28): both experiments are complete on a 1,150-article Vietnamese business-news dataset
(split 920/115/115), labelled by the project owner (one annotator, LLM-assisted initial labels, every record
reviewed and corrected by the owner; no inter-annotator agreement measured).

- **Experiment A, Business NER** (COMPANY, PERSON, LOCATION, MONEY): Selected Model A06, Alternative A03; Dev and
  Test results in the Final Report.
- **Experiment B, Business Event Extraction** (6 event types: earnings, business_deal, legal_regulatory,
  product_operations, corporate_change, other): B00–B09 and B05-R on Dev; Selected Model **B06 refit**
  (Qwen3-4B QLoRA), **Final Test typed micro F1 0.468** (Dev 0.496).
- **Experiment B Extension** (after the Final Test, Train/Dev only): BX01 Dev 0.509, **BX02 Dev 0.601**. These are
  exploratory Dev numbers, not Test results; they do not change the selected model or the frozen evaluation.

| Topic | Start here |
|---|---|
| Dataset and annotation guideline (effective `v0.4-rev1+add1`) | [experiments/annotation/README.md](experiments/annotation/README.md), [guidelines/](experiments/annotation/guidelines/) |
| Evaluation protocol (eval-v3) and initial baseline | [experiments/initial_baseline/EVALUATION_PROTOCOL_vi.md](experiments/initial_baseline/EVALUATION_PROTOCOL_vi.md) |
| Experiment A: Business NER (complete) | [experiments/experiment_a/README.md](experiments/experiment_a/README.md), [Final Report](experiments/experiment_a/docs/EXPERIMENT_A_FINAL_REPORT_vi.md) |
| Experiment B: Business Event Extraction (complete) | [Final Report](experiments/experiment_b/docs/EXPERIMENT_B_FINAL_REPORT_vi.md), [Design](experiments/experiment_b/docs/EXPERIMENT_B_DESIGN_vi.md) |
| Experiment B Extension: BX01, BX02 (exploratory, Train/Dev only) | [Extension Report](experiments/experiment_b/docs/EXPERIMENT_B_EXTENSION_REPORT_vi.md) |
| Experiment notebooks | [experiments/notebooks/](experiments/notebooks/README.md) |
| Error-analysis notebooks | [experiments/notebooks/error_analysis/](experiments/notebooks/error_analysis/README.md) |
| Official results, frozen manifests, run layout | [experiments/outputs/README.md](experiments/outputs/README.md) |
| Reproducing runs (uv projects, Vast.ai GPU scripts) | [experiments/experiment_b/vast/README_vi.md](experiments/experiment_b/vast/README_vi.md), [experiments/experiment_a/vast/README_vi.md](experiments/experiment_a/vast/README_vi.md) |

Article text, annotations, predictions, model weights and review bundles are local only (git-ignored:
`data/`, `experiments/model_artifacts/`, `**/predictions/`, `local_artifacts/`).

## Repository structure

- `contracts/` — P0 medallion, Kafka, NLP, and annotation JSON Schemas.
- `src/se363_contracts/` — shared identity, URL, hashing, and replay semantics.
- `src/se363_collectors/` — historical/live collector runtime.
- `src/se363_data_platform/` — Bronze, Silver, streaming, and historical processing.
- `infra/docker/` — independent collector/Spark uv projects and local Docker Compose services.
- `tests/` — contract, collector, Spark/Delta, and real integration tests.
- `docs/` — phase contracts, runbooks, rights evidence, and acceptance notes.
- `experiments/` — NLP research: annotation, dataset split, EDA, baseline, Experiments A/B, notebooks, outputs.

## Local setup and tests

Python 3.11 is used for P0 and collectors. The Spark image pins Python 3.10, Spark/PySpark 3.5.10,
and Delta Lake 3.3.2. Install `uv` and Docker with Compose, then run from the repository root:

```bash
# P0 contracts and reference semantics
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Collector unit tests
uv run --project infra/docker/collectors --locked \
  pytest -q tests/collectors

# Spark/Delta unit tests
uv run --project infra/docker/spark-processing --locked \
  pytest -q tests/data_platform
```

The opt-in real integrations and their isolated-state commands are documented in the runbooks:

- [P2 Redpanda live ingestion](docs/p2/redpanda-live-ingestion.md)
- [P3-A Bronze streaming](docs/p3/p3-a-bronze-streaming.md)
- [P3-B Silver processing](docs/p3/p3-b-silver-processing.md)
- [P3-C historical batch parity](docs/p3/p3-c-historical-batch-parity.md)

Contract definitions and phase context are in [P0 data contracts](docs/p0/data-contracts-v1.md),
[Kafka topic contracts](docs/p0/kafka-topic-contracts.md), and the
[P1.2A collector runbook](docs/p1/p1-2a-historical-collector.md). Permission-gated real collection
is documented in the [P1.2B runbook](docs/p1/p1-2b-real-news-collection.md).

## Source rights

CafeF, VnExpress, and Tuổi Trẻ remain metadata-only: full-text corpus rights have not been
established. Real full-text collection is enabled only per adapter after a documented grant; the
coursework pilot uses World Bank Vietnamese press releases under its educational,
noncommercial-use terms. Do not use collected text beyond the source-specific permissions in the
source-rights documentation.
