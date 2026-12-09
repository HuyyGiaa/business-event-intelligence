"""World Bank Vietnamese press releases allowed for educational use with attribution."""

from se363_collectors.extraction import FullTextPolicy, SourceAdapter

ADAPTER = SourceAdapter(
    source="worldbank",
    categories={
        "vietnamese-press-releases": "https://webapi.worldbank.org/aemsite/everything/search"
    },
    title_selectors=(
        ".news-metadata > div:first-child > div:nth-child(2)",
        "meta[property='og:title']",
        "title",
    ),
    content_selectors=(
        (
            "main > div:nth-child(2) > .custom-text, "
            "main > div:nth-child(2) > .expert-quotes > div:nth-child(2) > "
            "div:nth-child(3), "
            "main > div:nth-child(2) > .expert-quotes > div:nth-child(2) > "
            "div:nth-child(4), "
            "main > div:nth-child(2) > .expert-quotes > div:nth-child(2) > "
            "div:nth-child(6)"
        ),
    ),
    full_text_policy=FullTextPolicy.EDUCATIONAL_NONCOMMERCIAL,
    allowed_article_hosts=("www.worldbank.org",),
    attribution=(
        "The World Bank Group authorizes educational, noncommercial use subject to "
        "https://www.worldbank.org/ext/en/legal/terms-conditions"
    ),
    minimum_content_fragment_characters=40,
)
