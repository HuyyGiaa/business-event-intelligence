"""Registry for the three approved P1.2A source adapters."""

from se363_collectors.extraction import SourceAdapter

from .cafef import ADAPTER as CAFEF
from .tuoitre import ADAPTER as TUOITRE
from .vnexpress import ADAPTER as VNEXPRESS

_ADAPTERS = {adapter.source: adapter for adapter in (CAFEF, VNEXPRESS, TUOITRE)}


def get_source_adapter(source: str) -> SourceAdapter:
    try:
        return _ADAPTERS[source.strip().lower()]
    except KeyError as error:
        raise ValueError(f"unsupported source: {source}") from error


def source_names() -> tuple[str, ...]:
    return tuple(_ADAPTERS)


__all__ = ["get_source_adapter", "source_names"]
