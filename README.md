# SE363 Business Event Intelligence

Contract-first P0 foundation for the SE363 data platform. This repository currently contains schemas, synthetic fixtures, executable reference semantics, and P0 documentation only. It does not contain collectors or production pipelines.

## Architecture boundary

News Sources -> Collectors -> Redpanda -> Spark -> Bronze -> Silver -> NLP -> Event Matching/Fusion -> `event.updates` -> PostgreSQL + Gold Delta.

Historical processing remains Airflow-orchestrated bounded Spark batch. Medallion has Bronze, Silver, and Gold only; collected source data is not a fourth Raw layer.

## Repository structure

- `contracts/medallion/`: seven logical table contracts.
- `contracts/kafka/`: the three approved topic contracts.
- `contracts/nlp/`: Event Type, target-aware Impact, and internal embedding handoff.
- `contracts/annotation.schema.json`: annotation sample V1.
- `src/se363_contracts/semantics.py`: pure reference semantics, not pipeline code.
- `tests/fixtures/`: synthetic historical/live/revision/replay examples.
- `docs/p0/`: P0 contracts, source gate, integration boundary, and acceptance evidence.

## Validate

Python 3.11+ and `jsonschema` 4.x are required for tests.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

No news article full text is included. Candidate-source rights remain blocked until explicit collection, storage, and ML-use permission is verified.
# business-event-intelligence
