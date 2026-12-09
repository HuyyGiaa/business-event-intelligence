"""Small HTML extraction primitive used by source-specific adapters."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from selectolax.lexbor import LexborHTMLParser

from se363_contracts.semantics import normalize_text

from .models import ExtractedArticle


class ExtractionError(ValueError):
    """Raised when a source page does not contain the required article payload."""


class FullTextPermissionError(PermissionError):
    """Raised before full-text use when a source policy does not authorize it."""


class FullTextPolicy(StrEnum):
    METADATA_ONLY = "METADATA_ONLY"
    PUBLIC_DOMAIN_FILTERED = "PUBLIC_DOMAIN_FILTERED"
    EDUCATIONAL_NONCOMMERCIAL = "EDUCATIONAL_NONCOMMERCIAL"


@dataclass(frozen=True)
class SourceAdapter:
    source: str
    categories: Mapping[str, str]
    title_selectors: tuple[str, ...]
    content_selectors: tuple[str, ...]
    author_selectors: tuple[str, ...] = ()
    full_text_policy: FullTextPolicy = FullTextPolicy.METADATA_ONLY
    allowed_article_hosts: tuple[str, ...] = ()
    attribution: str | None = None
    provenance_selectors: tuple[str, ...] = ()
    allowed_provenance_values: tuple[str, ...] = ()
    minimum_network_content_characters: int = 200
    minimum_content_fragment_characters: int = 1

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
        content = _all_text(
            tree,
            self.content_selectors,
            minimum_characters=self.minimum_content_fragment_characters,
        )
        author = _first_text(tree, self.author_selectors)
        if not title:
            raise ExtractionError(f"{self.source} article title not found")
        if not content:
            raise ExtractionError(f"{self.source} article content not found")
        return ExtractedArticle(title=title, content=content, author=author)

    def extract_network(self, html: str) -> ExtractedArticle:
        if self.full_text_policy is FullTextPolicy.METADATA_ONLY:
            raise FullTextPermissionError(
                f"{self.source} network full text is metadata-only until permission is verified"
            )
        if self.provenance_selectors:
            tree = LexborHTMLParser(html)
            provenance = _all_text(tree, self.provenance_selectors)
            allowed = {value.casefold() for value in self.allowed_provenance_values}
            if provenance is None or provenance.casefold() not in allowed:
                raise FullTextPermissionError(
                    f"{self.source} article provenance is not approved for full-text reuse"
                )
        try:
            extracted = self.extract(html)
        except ExtractionError as error:
            if "content not found" not in str(error):
                raise
            raise ExtractionError(
                f"{self.source} article content is below the minimum "
                f"{self.minimum_network_content_characters} characters"
            ) from error
        if len(extracted.content) < self.minimum_network_content_characters:
            raise ExtractionError(
                f"{self.source} article content is below the minimum "
                f"{self.minimum_network_content_characters} characters"
            )
        return extracted


def _first_text(tree: LexborHTMLParser, selectors: tuple[str, ...]) -> str | None:
    for selector in selectors:
        node = tree.css_first(selector)
        if node is None:
            continue
        text = normalize_text(node.text(separator="\n", strip=True))
        if text:
            return text
    return None


def _all_text(
    tree: LexborHTMLParser,
    selectors: tuple[str, ...],
    *,
    minimum_characters: int = 1,
) -> str | None:
    parts: list[str] = []
    seen: set[str] = set()
    for selector in selectors:
        for node in tree.css(selector):
            text = normalize_text(node.text(separator="\n", strip=True))
            if len(text) < minimum_characters or text in seen:
                continue
            seen.add(text)
            parts.append(text)
    return "\n".join(parts) or None
