"""Registry for metadata-only and permission-gated source adapters."""

from se363_collectors.extraction import SourceAdapter

from .baodautu import ADAPTER as BAODAUTU
from .cafef import ADAPTER as CAFEF
from .thoibaonganhang import ADAPTER as THOIBAONGANHANG
from .tuoitre import ADAPTER as TUOITRE
from .vnexpress import ADAPTER as VNEXPRESS
from .voa import ADAPTER as VOA
from .worldbank import ADAPTER as WORLDBANK

_ADAPTERS = {
    adapter.source: adapter
    for adapter in (
        CAFEF,
        VNEXPRESS,
        TUOITRE,
        BAODAUTU,
        THOIBAONGANHANG,
        VOA,
        WORLDBANK,
    )
}


def get_source_adapter(source: str) -> SourceAdapter:
    try:
        return _ADAPTERS[source.strip().lower()]
    except KeyError as error:
        raise ValueError(f"unsupported source: {source}") from error


def source_names() -> tuple[str, ...]:
    return tuple(_ADAPTERS)


__all__ = ["get_source_adapter", "source_names"]
