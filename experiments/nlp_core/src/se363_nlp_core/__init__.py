"""Reusable NLP core shared by dataset preparation, experiments and (later) model serving.

Modules:
- ``contracts``: typed articles, entity mentions, events and annotations.
- ``io``: UTF-8 JSONL helpers and SHA-256 hashing.
- ``integrity``: immutable-input checks for the Silver snapshot and reference annotations.
- ``alignment``: deterministic Unicode code-point span alignment for model outputs.
- ``chunking``: deterministic overlapping chunks that preserve source offsets.
- ``parsing``: tolerant extraction of a JSON payload from a raw model response.
"""

__version__ = "0.1.0"
