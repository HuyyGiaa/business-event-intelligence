"""Source-specific full-text article extraction and listing-page link discovery.

Each publisher module declares one :class:`FullTextProfile` with CSS selectors that
were verified against live public article pages. Extraction failures carry an
explicit :class:`RejectReason` so crawl reports never collapse distinct causes
into one generic failure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from urllib.parse import urljoin, urlsplit

from se363_contracts.semantics import normalize_text
from selectolax.lexbor import LexborHTMLParser, LexborNode

VIETNAM_OFFSET = timezone(timedelta(hours=7))
_WHITESPACE = re.compile(r"[ \t ]+")


class RejectReason(StrEnum):
    """Closed set of per-article outcomes that do not produce a Bronze record."""

    MISSING_TITLE = "missing_title"
    MISSING_CONTENT = "missing_content"
    CONTENT_TOO_SHORT = "content_too_short"
    MISSING_DATE = "missing_date"
    OUT_OF_RANGE = "out_of_range"
    NOT_FOUND = "not_found"
    BLOCKED = "blocked"
    ROBOTS_DENIED = "robots_denied"
    OFF_HOST_REDIRECT = "off_host_redirect"
    FETCH_ERROR = "fetch_error"
    DUPLICATE = "duplicate"


class ArticleRejected(ValueError):
    """Raised when a fetched page cannot become a valid full-text article."""

    def __init__(self, reason: RejectReason, detail: str) -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason


@dataclass(frozen=True)
class FullTextArticle:
    """Validated article body and publication time extracted from one page."""

    title: str
    content: str
    published_at: datetime
    published_at_raw: str


@dataclass(frozen=True)
class FullTextProfile:
    """Verified selectors and listing templates for one publisher."""

    source: str
    allowed_hosts: tuple[str, ...]
    listing_templates: tuple[str, ...]
    listing_link_selector: str
    article_url_pattern: str
    title_selectors: tuple[str, ...]
    body_selector: str
    block_selector: str
    excluded_ancestor_classes: tuple[str, ...] = ()
    published_meta_selectors: tuple[str, ...] = ()
    published_text_selector: str | None = None
    published_text_pattern: str | None = None
    published_text_format: str | None = None
    minimum_content_characters: int = 400
    first_page_overrides: tuple[tuple[str, str], ...] = ()

    def listing_url(self, template_index: int, page: int) -> str:
        """Render one bounded listing page URL; page 1 may use a canonical override."""

        if page < 1:
            raise ValueError("listing page must be positive")
        template = self.listing_templates[template_index]
        if page == 1:
            override = dict(self.first_page_overrides).get(template)
            if override:
                return override
        return template.format(page=page)

    def is_paginated(self, template_index: int) -> bool:
        return "{page}" in self.listing_templates[template_index]

    def article_links(self, html: str, base_url: str) -> list[str]:
        """Return in-order, unique article URLs from the main listing column only."""

        tree = LexborHTMLParser(html)
        pattern = re.compile(self.article_url_pattern)
        links: list[str] = []
        seen: set[str] = set()
        for node in tree.css(self.listing_link_selector):
            href = node.attributes.get("href")
            if not href:
                continue
            url = urljoin(base_url, href.strip()).split("#", 1)[0]
            host = (urlsplit(url).hostname or "").casefold()
            if host not in self.allowed_hosts or not pattern.search(url) or url in seen:
                continue
            seen.add(url)
            links.append(url)
        return links

    def extract(self, html: str) -> FullTextArticle:
        """Extract title, ordered body blocks and an offset-aware publication time."""

        tree = LexborHTMLParser(html)
        title = _first_text(tree, self.title_selectors)
        if not title:
            raise ArticleRejected(RejectReason.MISSING_TITLE, f"{self.source} title not found")
        body = tree.css_first(self.body_selector)
        if body is None:
            raise ArticleRejected(
                RejectReason.MISSING_CONTENT, f"{self.source} body {self.body_selector} absent"
            )
        blocks: list[str] = []
        seen: set[str] = set()
        for node in body.css(self.block_selector):
            if self._excluded(node, body):
                continue
            text = _block_text(node)
            if not text or text in seen or _link_only(node, text):
                continue
            seen.add(text)
            blocks.append(text)
        content = "\n".join(blocks)
        if not content:
            raise ArticleRejected(RejectReason.MISSING_CONTENT, f"{self.source} body is empty")
        if len(content) < self.minimum_content_characters:
            raise ArticleRejected(
                RejectReason.CONTENT_TOO_SHORT,
                f"{self.source} body has {len(content)} < "
                f"{self.minimum_content_characters} characters",
            )
        published_at, published_raw = self._published(tree)
        return FullTextArticle(
            title=title,
            content=content,
            published_at=published_at,
            published_at_raw=published_raw,
        )

    def _excluded(self, node: LexborNode, body: LexborNode) -> bool:
        if not self.excluded_ancestor_classes:
            return False
        current: LexborNode | None = node
        while current is not None and current.mem_id != body.mem_id:
            classes = (current.attributes.get("class") or "").split()
            if any(name in classes for name in self.excluded_ancestor_classes):
                return True
            current = current.parent
        return False

    def _published(self, tree: LexborHTMLParser) -> tuple[datetime, str]:
        for selector in self.published_meta_selectors:
            node = tree.css_first(selector)
            value = (node.attributes.get("content") or "").strip() if node else ""
            if not value:
                continue
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError:
                continue
            if parsed.utcoffset() is None:
                # Vietnamese publishers emit wall-clock Asia/Ho_Chi_Minh times without
                # an offset; the offset is the site's documented local time, not a guess
                # at the date itself.
                parsed = parsed.replace(tzinfo=VIETNAM_OFFSET)
            return parsed, parsed.isoformat()
        if self.published_text_selector and self.published_text_pattern:
            node = tree.css_first(self.published_text_selector)
            text = node.text(strip=True) if node else ""
            match = re.search(self.published_text_pattern, text)
            if match and self.published_text_format:
                try:
                    parsed = datetime.strptime(match.group(0), self.published_text_format)
                except ValueError:
                    parsed = None
                if parsed is not None:
                    parsed = parsed.replace(tzinfo=VIETNAM_OFFSET)
                    return parsed, parsed.isoformat()
        raise ArticleRejected(
            RejectReason.MISSING_DATE, f"{self.source} publication timestamp not found"
        )


def _first_text(tree: LexborHTMLParser, selectors: tuple[str, ...]) -> str | None:
    for selector in selectors:
        node = tree.css_first(selector)
        if node is None:
            continue
        text = normalize_text(_WHITESPACE.sub(" ", node.text(separator=" ", strip=True)))
        if text:
            return text
    return None


def _link_only(node: LexborNode, text: str) -> bool:
    """Detect inline related-article teasers: a block whose whole text is link text."""

    anchors = node.css("a")
    if not anchors:
        return False
    linked = " ".join(_block_text(anchor) for anchor in anchors)
    return _WHITESPACE.sub("", linked) == _WHITESPACE.sub("", text)


def _block_text(node: LexborNode) -> str:
    # Separate inline children with spaces; Vietnamese pages often place links and
    # emphasis tags directly against neighbouring words.
    text = node.text(separator=" ", strip=True)
    return normalize_text(_WHITESPACE.sub(" ", text)).replace(" ,", ",").replace(" .", ".")
