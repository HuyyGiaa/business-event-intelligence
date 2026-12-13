"""Registry for metadata-only and permission-gated source adapters."""

from se363_collectors.extraction import SourceAdapter
from se363_collectors.fulltext import FullTextProfile

from .baodautu import ADAPTER as BAODAUTU
from .baodautu import FULLTEXT as BAODAUTU_FULLTEXT
from .cafef import ADAPTER as CAFEF
from .cafef import FULLTEXT as CAFEF_FULLTEXT
from .thoibaonganhang import ADAPTER as THOIBAONGANHANG
from .thoibaonganhang import FULLTEXT as THOIBAONGANHANG_FULLTEXT
from .tuoitre import ADAPTER as TUOITRE
from .tuoitre import FULLTEXT as TUOITRE_FULLTEXT
from .vnexpress import ADAPTER as VNEXPRESS
from .vnexpress import FULLTEXT as VNEXPRESS_FULLTEXT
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


_FULLTEXT_PROFILES = {
    profile.source: profile
    for profile in (
        CAFEF_FULLTEXT,
        VNEXPRESS_FULLTEXT,
        TUOITRE_FULLTEXT,
        BAODAUTU_FULLTEXT,
        THOIBAONGANHANG_FULLTEXT,
    )
}


def get_fulltext_profile(source: str) -> FullTextProfile:
    """Return the verified full-text extraction profile for one publisher."""

    try:
        return _FULLTEXT_PROFILES[source.strip().lower()]
    except KeyError as error:
        raise ValueError(f"no full-text profile for source: {source}") from error


def source_names() -> tuple[str, ...]:
    return tuple(_ADAPTERS)


__all__ = ["get_fulltext_profile", "get_source_adapter", "source_names"]
