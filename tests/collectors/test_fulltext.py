"""Full-text selectors, rejection reasons and the bounded resumable crawl task."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from se363_collectors.fulltext import ArticleRejected, RejectReason
from se363_collectors.historical.fulltext_campaign import FullTextTaskConfig, run_fulltext_task
from se363_collectors.http import SourceBlocked
from se363_collectors.sources import get_fulltext_profile

BODY = "Doanh nghiệp công bố kết quả kinh doanh quý ba với doanh thu tăng mạnh. " * 8

# Synthetic pages reproducing each publisher's verified DOM structure (2026-12-14).
PAGES = {
    "cafef": f"""<html><head><meta property="article:published_time"
        content="2026-11-02T08:30:00.000000"></head><body><h1 class="title">Tiêu đề CafeF</h1>
        <div class="detail-content afcbc-body"><p>{BODY}</p>
        <div class="VCSortableInPreviewMode"><p>Chú thích ảnh</p></div>
        <p><a href="/x-188261102000000000.chn">Bài liên quan</a></p><h2>Tiểu mục</h2></div>
        </body></html>""",
    "vnexpress": f"""<html><head><meta name="pubdate" content="2026-11-02T08:30:00+07:00">
        </head><body><h1 class="title-detail">Tiêu đề VnExpress</h1>
        <article class="fck_detail"><p class="Normal">{BODY}</p><p class="Image">Ảnh</p>
        <p class="Normal">{BODY}</p></article></body></html>""",
    "tuoitre": f"""<html><head><meta property="article:published_time"
        content="2026-11-02T08:30:00+07:00"></head><body>
        <h1 class="detail-title article-title">Tiêu đề Tuổi Trẻ</h1>
        <div class="detail-content afcbc-body">
        <p><a href="/a-10026110200000000.htm">Liên quan</a></p>
        <p>{BODY}</p></div></body></html>""",
    "baodautu": f"""<html><body><div class="title-detail"> Tiêu đề Báo Đầu tư </div>
        <span class="post-time"> - 02/11/2026 08:30</span>
        <div id="content_detail_news"><p>{BODY}</p></div></body></html>""",
    "thoibaonganhang": f"""<html><head><meta property="article:published_time"
        content="2026-11-02T08:30:00+07:00"></head><body>
        <h1 class="article-detail-title f0">Tiêu đề TBNH</h1>
        <div class="bx-cat __MASTERCMS_CONTENT fw"><p>{BODY}</p></div></body></html>""",
}


@pytest.mark.parametrize("source", sorted(PAGES))
def test_profile_extracts_body_title_and_vietnam_offset(source: str) -> None:
    article = get_fulltext_profile(source).extract(PAGES[source])

    assert article.title.startswith("Tiêu đề")
    assert article.content.startswith("Doanh nghiệp công bố")
    assert "Chú thích ảnh" not in article.content
    assert "Liên quan" not in article.content and "Bài liên quan" not in article.content
    assert "Ảnh" not in article.content.split("\n")
    assert article.content.count(BODY.strip()) == 1  # duplicate blocks collapse
    assert article.published_at_raw == "2026-11-02T08:30:00+07:00"


def test_rejections_name_the_actual_cause() -> None:
    profile = get_fulltext_profile("tuoitre")
    no_date = PAGES["tuoitre"].replace("article:published_time", "other")
    short = PAGES["tuoitre"].replace(BODY, "Ngắn.")
    no_body = PAGES["tuoitre"].replace("detail-content", "comments")

    for html, reason in (
        (no_date, RejectReason.MISSING_DATE),
        (short, RejectReason.CONTENT_TOO_SHORT),
        (no_body, RejectReason.MISSING_CONTENT),
        ("<html><body></body></html>", RejectReason.MISSING_TITLE),
    ):
        with pytest.raises(ArticleRejected) as error:
            profile.extract(html)
        assert error.value.reason is reason


def test_listing_links_are_scoped_unique_and_on_host() -> None:
    profile = get_fulltext_profile("baodautu")
    html = """<ul class="list_news_home"><li><a href="https://baodautu.vn/a-d700001.html">A</a>
      <a href="https://baodautu.vn/a-d700001.html">A</a></li>
      <li><a href="https://evil.example/a-d700002.html">X</a></li></ul>
      <div class="sidebar"><a href="https://baodautu.vn/side-d700003.html">S</a></div>"""
    assert profile.article_links(html, "https://baodautu.vn/kinh-doanh-d3/p2") == [
        "https://baodautu.vn/a-d700001.html"
    ]
    assert profile.listing_url(0, 1) == "https://baodautu.vn/kinh-doanh-d3/p1"
    assert get_fulltext_profile("vnexpress").listing_url(0, 1) == "https://vnexpress.net/kinh-doanh"


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None:
        if if_absent and key in self.objects and self.objects[key] != value:
            raise FileExistsError(key)
        self.objects[key] = value

    def exists(self, key: str) -> bool:
        return key in self.objects

    def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(sorted(key for key in self.objects if key.startswith(prefix)))


def _article(day: int, marker: str) -> str:
    return PAGES["tuoitre"].replace("2026-11-02", f"2026-11-{day:02d}").replace(
        "Tiêu đề Tuổi Trẻ", f"Tiêu đề {marker}"
    ).replace(BODY, BODY + marker)


class FakeSession:
    """Serves one Tuổi Trẻ timeline page and its articles; can fail mid-run."""

    def __init__(self, articles: dict[str, str], *, crash_after: int | None = None) -> None:
        self.articles = articles
        self.crash_after = crash_after
        self.requests = 0
        self.urls: list[str] = []

    def get_html(self, url: str) -> tuple[str, str]:
        self.requests += 1
        self.urls.append(url)
        if self.crash_after is not None and self.requests > self.crash_after:
            raise KeyboardInterrupt("simulated pod kill")
        if "/timeline/" in url:
            if url.endswith("trang-1.htm"):
                links = "".join(f'<a href="{link}">x</a>' for link in self.articles)
                return f"<html><body>{links}</body></html>", url
            return "<html><body></body></html>", url
        body = self.articles[url]
        if body == "BLOCK":
            raise SourceBlocked(f"429 for {url}")
        return body, url


def _links(count: int, start: int = 0) -> list[str]:
    return [f"https://tuoitre.vn/bai-{n}-1002611{n:010d}.htm" for n in range(start, start + count)]


def _config(run_id: str, **overrides: object) -> FullTextTaskConfig:
    values: dict[str, object] = {
        "source": "tuoitre",
        "run_id": run_id,
        "date_from": "2026-11-01",
        "date_to": "2026-11-30",
        "historical_cutoff": "2026-12-13T00:00:00+07:00",
        "collector_version": "0.4.0",
        "max_articles": 50,
        "max_listing_pages": 5,
    }
    values.update(overrides)
    return FullTextTaskConfig(**values)  # type: ignore[arg-type]


def _clock() -> datetime:
    return datetime(2026, 12, 14, 1, 0, tzinfo=UTC)


def test_crawl_resumes_after_pod_kill_and_replays_without_network() -> None:
    store = MemoryStore()
    links = _links(12)
    articles = {link: _article(5 + n % 20, f"M{n}") for n, link in enumerate(links)}
    profile = get_fulltext_profile("tuoitre")
    config = _config("tuoitre-test-001")

    with pytest.raises(KeyboardInterrupt):
        crashing = FakeSession(articles, crash_after=12)
        run_fulltext_task(store, config, profile, crashing, clock=_clock)
    state = json.loads(store.objects["checkpoints/tuoitre/tuoitre-test-001/state.json"])
    assert state["status"] == "IN_PROGRESS" and len(state["records"]) == 10

    resumed = FakeSession(articles)
    manifest, report = run_fulltext_task(store, config, profile, resumed, clock=_clock)
    assert manifest is not None and manifest.objects[0].records == 12
    assert report.fulltext_valid == 12 and report.status == "COMPLETE"
    assert sum(url in links for url in resumed.urls) == 2  # only unfinished articles refetched

    replay = FakeSession(articles)
    again, _ = run_fulltext_task(store, config, profile, replay, clock=_clock)
    assert again == manifest and replay.urls == []


def test_later_run_skips_landed_urls_and_rejects_out_of_range_dates() -> None:
    store = MemoryStore()
    profile = get_fulltext_profile("tuoitre")
    first = _links(3)
    run_fulltext_task(
        store, _config("tuoitre-test-001"), profile,
        FakeSession({link: _article(10, link) for link in first}), clock=_clock,
    )
    later = _links(2, start=3)
    articles = {link: _article(10, link) for link in first}
    articles[later[0]] = _article(10, "new")
    articles[later[1]] = PAGES["tuoitre"].replace("2026-11-02", "2026-12-20")  # after range
    session = FakeSession(articles)
    manifest, report = run_fulltext_task(
        store, _config("tuoitre-test-002"), profile, session, clock=_clock
    )

    assert manifest is not None and manifest.objects[0].records == 1
    assert report.skipped_already_landed == 3
    assert report.rejected == {"out_of_range": 1}
    assert not set(first) & set(session.urls)


def test_block_stops_the_task_and_keeps_valid_articles() -> None:
    store = MemoryStore()
    links = _links(4)
    articles = {link: _article(10, link) for link in links}
    articles[links[2]] = "BLOCK"
    session = FakeSession(articles)
    manifest, report = run_fulltext_task(
        store, _config("tuoitre-test-001"), get_fulltext_profile("tuoitre"), session, clock=_clock
    )

    assert report.status == "BLOCKED" and report.rejected == {"blocked": 1}
    assert manifest is not None and manifest.objects[0].records == 2
    assert links[3] not in session.urls  # no request after the block


def test_task_bounds_are_enforced() -> None:
    with pytest.raises(ValueError):
        _config("tuoitre-test-001", max_articles=10_000)
    with pytest.raises(ValueError):
        _config("tuoitre-test-001", max_listing_pages=0)
