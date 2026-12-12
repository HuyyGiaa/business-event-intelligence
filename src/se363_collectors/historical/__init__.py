"""Bounded historical campaign primitives shared by collector adapters."""

from .registry import SourceDisposition, SourceRecord, load_source_registry

__all__ = ["SourceDisposition", "SourceRecord", "load_source_registry"]
