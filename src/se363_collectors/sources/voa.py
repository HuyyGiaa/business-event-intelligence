"""VOA-exclusive Vietnamese text is public domain; third-party material is excluded."""

from se363_collectors.extraction import FullTextPolicy, SourceAdapter

ADAPTER = SourceAdapter(
    source="voa",
    categories={"kinh-te": "https://www.voatiengviet.com/api/zquyvl-vomx-tpeiiur"},
    title_selectors=("h1.title", "h1"),
    content_selectors=(".wsw", ".article-content"),
    author_selectors=(".byline",),
    full_text_policy=FullTextPolicy.PUBLIC_DOMAIN_FILTERED,
    allowed_article_hosts=("www.voatiengviet.com",),
    attribution="Voice of America (VOA), public-domain exclusively produced material",
    provenance_selectors=(".byline",),
    allowed_provenance_values=("VOA", "Voice of America"),
)
