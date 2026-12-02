"""arXiv の取得の切り替え。**ネットワークには出ない。**

`export.arxiv.org` の API は、出す側のネットワークによっては 403 を
返して一切読めない（2026-12-02 に実測）。そのときに黙って候補 0 件に
ならないよう、同じ分野の RSS に切り替えることと、それでも読めなければ
代わりの材料に切り替えることを見る。切り替えは必ず記録に残る。
"""

from __future__ import annotations

import random
import urllib.error

import pytest

from ideaman import sources

#: 抽出器を通る一文（`tests/test_sources.py` と同じ文）。
PASSES = "改札は通れなかった人を後ろに溜めるのではなく、脇へ出して個別に捌く。"

API_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>API Paper</title><id>http://arxiv.org/abs/2501.00002v1</id>
<summary>Abstract served by the API.</summary></entry>
</feed>
"""

EMPTY_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
</feed>
"""

RSS_FEED = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>cs.AI</title>
<item><title>RSS Paper</title><link>https://arxiv.org/abs/2501.00001</link>
<description>arXiv:2501.00001v1 Announce Type: new Abstract: {PASSES}</description></item>
</channel></rss>
""".encode()


SUBSTITUTE_FEED = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Science</title>
<item><title>Substitute Paper</title><link>https://example.com/paper</link>
<description>{PASSES}</description></item>
</channel></rss>
""".encode()


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.com", code, "error", {}, None)


class FakeArxivNet:
    """API と RSS で違う応答を返す偽の取得。叩かれた URL を残す。"""

    def __init__(self, api, rss):
        self.api = api
        self.rss = rss
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url.startswith(sources.ARXIV_API):
            if isinstance(self.api, Exception):
                raise self.api
            return self.api
        if url.startswith(sources.ARXIV_RSS):
            if isinstance(self.rss, Exception):
                raise self.rss
            return self.rss
        raise AssertionError(f"想定外の URL: {url}")


def _arxiv(query, net) -> sources.ArxivFeed:
    return sources.ArxivFeed(query, net, sleep=lambda _: None, clock=lambda: 0.0)


def test_arxiv_uses_the_api_when_it_answers():
    net = FakeArxivNet(API_FEED, RSS_FEED)
    feed = _arxiv("cat:cs.AI", net)
    items = feed.items()
    assert [item.title for item in items] == ["API Paper"]
    assert feed.served_via == "api"
    assert len(net.calls) == 1


def test_arxiv_falls_back_to_rss_on_403():
    net = FakeArxivNet(_http_error(403), RSS_FEED)
    feed = _arxiv("cat:cs.AI", net)
    items = feed.items()
    assert [item.title for item in items] == ["RSS Paper"]
    assert feed.served_via == "rss"
    # RSS の説明文の頭（論文番号と告知の種別）は要旨ではないので落ちている。
    assert items[0].text == PASSES


def test_arxiv_falls_back_to_rss_when_the_api_returns_nothing():
    net = FakeArxivNet(EMPTY_FEED, RSS_FEED)
    feed = _arxiv("cat:cs.AI", net)
    assert [item.title for item in feed.items()] == ["RSS Paper"]
    assert feed.served_via == "rss"


def test_arxiv_without_a_category_cannot_fall_back():
    net = FakeArxivNet(_http_error(403), RSS_FEED)
    feed = _arxiv("all:electron", net)
    with pytest.raises(urllib.error.HTTPError):
        feed.items()
    assert len(net.calls) == 1  # RSS は叩いていない


def test_arxiv_raises_the_api_error_when_rss_also_fails():
    net = FakeArxivNet(_http_error(403), _http_error(503))
    feed = _arxiv("cat:cs.AI", net)
    with pytest.raises(urllib.error.HTTPError) as caught:
        feed.items()
    assert caught.value.code == 403


def _collect(tmp_path, feeds, fallback_feeds=()):
    return sources.collect_feed(
        5,
        feeds=feeds,
        saved=[],
        visited_path=tmp_path / "visited.txt",
        rng=random.Random(0),
        compress=lambda title, text, source: None,
        fallback_feeds=fallback_feeds,
    )


def test_collect_feed_records_the_rss_switch(tmp_path):
    net = FakeArxivNet(_http_error(403), RSS_FEED)
    result = _collect(tmp_path, [_arxiv("cat:cs.AI", net)])
    assert [c.how for c in result.candidates] == [PASSES.rstrip("。")]
    assert len(result.switched) == 1
    assert "RSS" in result.switched[0]
    assert any("切り替え" in line for line in result.report())


def test_collect_feed_switches_to_the_substitute_when_nothing_could_be_read(tmp_path):
    def dead(url: str) -> bytes:
        raise _http_error(503)

    def alive(url: str) -> bytes:
        return SUBSTITUTE_FEED

    primary = sources.RssFeed(
        "https://example.com/dead", dead, sleep=lambda _: None, clock=lambda: 0.0
    )
    substitute = sources.RssFeed(
        sources.SUBSTITUTE_FEED_URL, alive, sleep=lambda _: None, clock=lambda: 0.0
    )
    result = _collect(tmp_path, [primary], fallback_feeds=[substitute])
    assert result.articles == 1
    assert [c.how for c in result.candidates] == [PASSES.rstrip("。")]
    assert len(result.switched) == 1
    assert "代わりの材料" in result.switched[0]
    assert any("切り替え" in line for line in result.report())


def test_collect_feed_leaves_the_substitute_alone_when_the_primary_works(tmp_path):
    calls: list[str] = []

    def alive(url: str) -> bytes:
        calls.append(url)
        return RSS_FEED

    primary = sources.RssFeed(
        "https://example.com/ok", alive, sleep=lambda _: None, clock=lambda: 0.0
    )
    substitute = sources.RssFeed(
        sources.SUBSTITUTE_FEED_URL, alive, sleep=lambda _: None, clock=lambda: 0.0
    )
    result = _collect(tmp_path, [primary], fallback_feeds=[substitute])
    assert result.articles == 1
    assert result.switched == []
    assert calls == ["https://example.com/ok"]  # 代わりは叩いていない
