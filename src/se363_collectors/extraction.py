"""Small HTML extraction primitive used by source-specific adapters."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from selectolax.lexbor import LexborHTMLParser

from se363_contracts.semantics import normalize_text

from .models import ExtractedArticle


class ExtractionError(ValueError):
    """Raised when a source page does not contain the required article payload."""


@dataclass(frozen=True)
class SourceAdapter:
    source: str
    categories: Mapping[str, str]
    title_selectors: tuple[str, ...]
    content_selectors: tuple[str, ...]
    author_selectors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "categories", MappingProxyType(dict(self.categories)))

    def rss_url(self, category: str) -> str:
        try:
            return self.categories[category]
        except KeyError as error:
            raise ValueError(
                f"unsupported {self.source} category: {category}"
            ) from error

    def extract(self, html: str) -> ExtractedArticle:
        tree = LexborHTMLParser(html)
        title = _first_text(tree, self.title_selectors)
        content = _first_text(tree, self.content_selectors)
        author = _first_text(tree, self.author_selectors)
        if not title:
            raise ExtractionError(f"{self.source} article title not found")
        if not content:
            raise ExtractionError(f"{self.source} article content not found")
        return ExtractedArticle(title=title, content=content, author=author)


def _first_text(tree: LexborHTMLParser, selectors: tuple[str, ...]) -> str | None:
    for selector in selectors:
        node = tree.css_first(selector)
        if node is None:
            continue
        text = normalize_text(node.text(separator="\n", strip=True))
        if text:
            return text
    return None
