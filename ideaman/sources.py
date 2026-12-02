"""外の世界の文章を取ってくる。日本語版ウィキペディアと、RSS・arXiv の
フィード。

`mechanism.py` は渡された文章から一文を抜くだけで、文章をどこから持って
くるかを知らない。前回の採取は使い捨てのスクリプトで 1 回やっただけで、
**繰り返す入口が無かった**。ここがその入口。

題の集め方は「すでに採れた記事のリンク先を辿る」。`mechanisms.yaml` の
`source` にある記事は、仕組みを説明する文を実際に持っていた記事なので、
そこから張られているリンクの先も、無作為に選ぶより同じ種類の記事に
当たりやすい——**これは見込みで、測っていない**。採れた数は
`docs/mechanism-wikipedia.md` に残す。

フィード（RSS と arXiv）は、**新しい文章が向こうから来る**入口。
ウィキペディアが「すでにある知」を辿るのに対し、フィードは「いま出て
きた話」を拾う。どちらも同じ抽出器に通し、同じ形の候補を出す。候補は
人が読んで選んでから `mechanisms.yaml` に足す。

ただし、規則で一文が取れなかったフィード項目だけは、LLM に短い一文へ
圧縮させることがある（`compress_mechanism`）。長い英文の要旨は、形を
見る規則では最初から相手にならないため。**圧縮した文も必ず同じ検品を
通し、通らなければ捨てる。** LLM が使えない環境では圧縮は行わず、
規則だけの従来どおりになる。

守ること:

- **依存を足さない。** 取得は標準ライブラリの `urllib` だけ。RSS と
  Atom の読み取りも標準ライブラリの `xml.etree` だけ
- **間隔を 1 秒より詰めない。** 相手は共有の資源で、急ぐ理由が無い。
  arXiv は 3 秒空けるよう求めているので、そちらは 3 秒にする
- **見たものは二度読まない。** フィードは `data/feed-visited.txt` に
  1 行 1 件で残す。題はフィードを跨いで重なるので、**題ではなく記事の
  場所（リンク）を残す**。同じ記事を読み直しても、同じ候補をもう一度
  読まされるだけになる
- **候補は候補のまま出す。** 抽出器を通っても 2 割は仕組みではないので、
  ここからは `mechanisms.yaml` に書かない。人が読んで選んでから足す

取得の関数（URL を受け取って本文のバイト列を返す）は差し替えられる。
テストは偽の応答で動かし、ネットワークに出ない。
"""

from __future__ import annotations

import html
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from . import mechanism

API = "https://ja.wikipedia.org/w/api.php"
ARTICLE_PREFIX = "https://ja.wikipedia.org/wiki/"

#: 名乗る名前。連絡先や利用者の情報は入れない。
USER_AGENT = "ideaman-harvest/1.0"

#: 取得の間隔の下限（秒）。これより短くは設定できない。
MIN_INTERVAL = 1.0

#: 「多すぎる」（429）と言われたとき、同じ取得をやり直す回数。
MAX_RETRIES = 3

#: 429 のあとに待つ秒数の上限と、相手が秒数を言わなかったときの値。
MAX_BACKOFF = 300.0
DEFAULT_BACKOFF = 60.0

#: 429 を受けるたびに間隔を何倍にするかと、その上限（秒）。
#: **1 秒あけていても止められる**（実際に 3 回目の取得で 429 が返った）。
#: 言われた秒数だけ待って元の間隔に戻すと、すぐまた止められるので、
#: その回の採取が終わるまで間隔を広げたままにする。
SLOWDOWN = 2.0
MAX_INTERVAL = 30.0

#: 1 つの記事から辿るリンクの上限。1 記事のリンク先ばかり読むと、
#: 候補がその記事の分野に偏る。
PER_SEED = 5

#: リンクの一覧を何ページまで続けて取るか。1 ページ 500 件。
MAX_LINK_PAGES = 3

#: URL を受け取り、応答の本文を返す関数。
Fetch = Callable[[str], bytes]

#: 読んでも仕組みの文が出ない題。年・日付・一覧・曖昧さ回避は、沿革か
#: 項目の羅列で、本文に「何をどうしているか」が無い。
_NOT_WORTH_READING = re.compile(
    r"^[0-9０-９]+(?:年|月|世紀|年代)|[0-9０-９]+月[0-9０-９]+日|一覧|の年表$|\(曖昧さ回避\)$"
)


def fetch_url(url: str, timeout: float = 30.0) -> bytes:
    """URL の中身を取る。`Wikipedia` の既定の取得関数。"""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def article_url(title: str) -> str:
    """記事の題から URL を作る。`mechanisms.yaml` の `source` と同じ形。"""
    return ARTICLE_PREFIX + title.replace(" ", "_")


def title_from_url(url: str) -> str | None:
    """`source` の URL から記事の題を取り出す。ウィキペディアでなければ None。"""
    if not url.startswith(ARTICLE_PREFIX):
        return None
    title = urllib.parse.unquote(url[len(ARTICLE_PREFIX) :]).replace("_", " ").strip()
    return title or None


def worth_reading(title: str) -> bool:
    """題を見て、読む価値があるか。年・日付・一覧は読まない。"""
    return not _NOT_WORTH_READING.search(title)


@dataclass(frozen=True)
class Article:
    """取ってきた記事。`title` は転送を辿ったあとの題。"""

    title: str
    text: str


class Wikipedia:
    """日本語版ウィキペディアの API。**どの取得も、前の取得から間隔を空ける。**

    `fetch` `sleep` `clock` を差し替えると、ネットワークにも時計にも
    触らずに動く。
    """

    def __init__(
        self,
        fetch: Fetch | None = None,
        *,
        interval: float = MIN_INTERVAL,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if interval < MIN_INTERVAL:
            raise ValueError(f"間隔は {MIN_INTERVAL} 秒以上にします（{interval} は短すぎる）")
        self._fetch = fetch or fetch_url
        self._interval = interval
        self._sleep = sleep or time.sleep
        self._clock = clock or time.monotonic
        self._last: float | None = None

    @property
    def interval(self) -> float:
        """いまの間隔（秒）。429 を受けると広がる。"""
        return self._interval

    def _get(self, **params: str) -> dict:
        query = urllib.parse.urlencode({"action": "query", "format": "json", **params})
        for attempt in range(MAX_RETRIES + 1):
            if self._last is not None:
                wait = self._interval - (self._clock() - self._last)
                if wait > 0:
                    self._sleep(wait)
            try:
                body = self._fetch(f"{API}?{query}")
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt == MAX_RETRIES:
                    raise
                # 相手が言った秒数だけ待ち、以後の間隔も広げる。
                self._interval = min(self._interval * SLOWDOWN, MAX_INTERVAL)
                backoff = _retry_after(exc)
            else:
                return json.loads(body)
            finally:
                # 失敗した取得も 1 回と数える。失敗のあとに間を空けずに
                # 叩き直すのが、一番相手に迷惑な形。
                self._last = self._clock()
            self._sleep(backoff)
        raise AssertionError("ここには来ない")  # pragma: no cover

    def links(self, title: str) -> list[str]:
        """その記事から張られている、記事（名前空間 0）への リンクの題。"""
        found: list[str] = []
        params = {"prop": "links", "plnamespace": "0", "pllimit": "max", "titles": title}
        for _ in range(MAX_LINK_PAGES):
            data = self._get(**params)
            for page in (data.get("query", {}).get("pages") or {}).values():
                found.extend(link["title"] for link in page.get("links") or [])
            more = data.get("continue")
            if not more:
                break
            params = {**params, **more}
        return found

    def article(self, title: str) -> Article | None:
        """記事の本文（プレーンテキスト）。無い記事なら None。"""
        data = self._get(prop="extracts", explaintext="1", redirects="1", titles=title)
        for page in (data.get("query", {}).get("pages") or {}).values():
            text = page.get("extract")
            if text:
                return Article(title=page.get("title") or title, text=text)
        return None


def _retry_after(exc: urllib.error.HTTPError) -> float:
    """429 の応答が言う「何秒待て」。読めなければ既定の秒数。"""
    try:
        seconds = float(exc.headers.get("Retry-After", ""))
    except (AttributeError, TypeError, ValueError):
        return DEFAULT_BACKOFF
    return min(max(seconds, 0.0), MAX_BACKOFF)


def read_visited(path: Path) -> set[str]:
    """これまでに読んだ題。ファイルが無ければ空。"""
    if not path.is_file():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def remember(path: Path, title: str) -> None:
    """読んだ題を 1 行足す。**1 件ごとに書く**ので、途中で止めても残る。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(title + "\n")


@dataclass
class Harvest:
    """1 回の採取の結果。"""

    #: 本文を読めた記事の数。
    articles: int = 0
    #: 割った文の数。
    sentences: int = 0
    #: 抽出器を通り、まだ保存されていない一文。
    candidates: list[mechanism.Mechanism] = field(default_factory=list)
    #: 抽出器を通ったが、すでに保存されていた一文の数。
    already_saved: int = 0
    #: 規則で取れず、LLM の圧縮で候補になった一文の数。
    compressed: int = 0
    #: 落ちた理由ごとの文の数。
    reasons: Counter[str] = field(default_factory=Counter)
    #: 材料の切り替えが起きた記録。黙って別の材料に差し替わったことに
    #: ならないよう、起きたら必ずここに残して報告に出す。
    switched: list[str] = field(default_factory=list)
    #: 取れなかった題と、その理由。
    failed: list[tuple[str, str]] = field(default_factory=list)
    #: 辿れるリンクが尽きて、頼まれた数に届かなかった。
    exhausted: bool = False
    #: LLM の圧縮が時間の上限に達し、残りを規則だけで判定した。
    llm_budget_exhausted: bool = False

    def report(self, top: int = 5) -> list[str]:
        lines = [
            f"記事 {self.articles} / 文 {self.sentences} / 候補 {len(self.candidates)}"
            f"（保存済みで除いた一文 {self.already_saved}）",
        ]
        if self.compressed:
            lines.append(
                f"うち {self.compressed} 件は、規則で取れなかった項目を LLM が"
                "圧縮した一文（同じ検品は通してある）"
            )
        if self.llm_budget_exhausted:
            lines.append(
                "LLM の圧縮は時間の上限に達したため、残りの項目は規則だけで"
                "判定しました"
            )
        lines.extend(f"切り替え: {note}" for note in self.switched)
        if self.failed:
            lines.append(f"取れなかった記事 {len(self.failed)}: {self.failed[0][0]} ほか")
        if self.exhausted:
            lines.append("辿れるリンクが尽きたので、頼まれた数より少なく終わりました")
        lines.append(f"落ちた理由（上位 {top}）:")
        lines.extend(f"  {count:6d}  {reason}" for reason, count in self.reasons.most_common(top))
        lines.append("候補は生成に使われません。読んで選んだ文だけを mechanisms.yaml に足します。")
        return lines


def collect(
    count: int,
    *,
    wiki: Wikipedia,
    saved: Iterable[dict],
    visited_path: Path,
    rng: random.Random | None = None,
    per_seed: int = PER_SEED,
    limit: int = 50,
    progress: Callable[[str], None] | None = None,
) -> Harvest:
    """保存済みの記事のリンク先を `count` 記事読み、新しい候補を集める。

    `saved` は `mechanisms.yaml` の項目。`source` が辿る起点になり、`how` が
    「もう持っている一文」になる。**ここからは何も保存しない**（見た題を除く）。
    """
    if count < 1:
        raise ValueError("読む記事の数は 1 以上にします")
    rng = rng or random.Random()
    saved = list(saved)
    known_hows = {item["how"] for item in saved}
    seeds = sorted({t for item in saved if (t := title_from_url(item.get("source", "")))})
    # 起点の記事は前に読んでいる。リンク先として出てきても読み直さない。
    seen = read_visited(visited_path) | set(seeds)
    rng.shuffle(seeds)

    result = Harvest()
    for seed in seeds:
        if result.articles >= count:
            break
        try:
            links = wiki.links(seed)
        except (OSError, ValueError) as exc:
            result.failed.append((seed, f"リンクが取れない: {exc}"))
            continue
        fresh = [t for t in dict.fromkeys(links) if t not in seen and worth_reading(t)]
        rng.shuffle(fresh)
        for title in fresh[:per_seed]:
            if result.articles >= count:
                break
            try:
                article = wiki.article(title)
            except (OSError, ValueError) as exc:
                # 取れなかった題は「見た」に入れない。次の回にもう一度試せる。
                result.failed.append((title, str(exc)))
                continue
            seen.add(title)
            remember(visited_path, title)
            if article is None:
                continue
            if article.title != title:
                # 転送の先。別の題から同じ記事に着くことがある。
                if article.title in seen:
                    continue
                seen.add(article.title)
                remember(visited_path, article.title)
            _read(
                article.title,
                article.text,
                article_url(article.title),
                result,
                known_hows,
                limit,
            )
            if progress:
                found = len(result.candidates)
                progress(f"{result.articles}/{count} {article.title}: 候補 {found}")
    else:
        result.exhausted = result.articles < count
    return result


def _read(
    title: str, text: str, source: str, result: Harvest, known_hows: set[str], limit: int
) -> None:
    """1 つの文章を文に割り、通った一文のうち新しいものを候補に足す。"""
    result.articles += 1
    pieces = mechanism.split_sentences(text)
    result.sentences += len(pieces)
    for piece in pieces:
        reason = mechanism.reject_reason(piece)
        if reason:
            result.reasons[reason] += 1
    for item in mechanism.extract(title, text, source=source, limit=limit):
        if item.how in known_hows:
            result.already_saved += 1
            continue
        known_hows.add(item.how)
        result.candidates.append(item)


def to_yaml(candidates: Iterable[mechanism.Mechanism]) -> str:
    """候補を `mechanisms.yaml` と同じ形の YAML にする。

    `aspect` と `domains` は空で出す。**どちらも読んで付ける判定**なので、
    機械では埋めない。選んだ項目だけを、埋めてから `mechanisms.yaml` に移す。
    """
    lines = ["mechanisms:"]
    for item in candidates:
        # JSON の文字列は、そのまま YAML の二重引用符の文字列として読める。
        lines.append(f"  - subject: {json.dumps(item.subject, ensure_ascii=False)}")
        lines.append(f"    how: {json.dumps(item.how, ensure_ascii=False)}")
        lines.append(f"    source: {json.dumps(item.source, ensure_ascii=False)}")
        lines.append("    aspect:")
        lines.append("    domains: []")
    if len(lines) == 1:
        lines = ["mechanisms: []"]
    return "\n".join(lines) + "\n"


# --- フィード（RSS / arXiv） -----------------------------------------------
# ウィキペディアが「すでにある知」を辿るのに対し、フィードは「いま出て
# きた話」を拾う。どちらも同じ抽出器に通し、同じ形の候補を出す。


#: arXiv の API。arXiv は取得の間隔を 3 秒空けるよう求めている。
ARXIV_API = "https://export.arxiv.org/api/query"

#: arXiv の RSS。API と同じ新着の要旨が読める、arxiv.org 側の入口。
#: API が使えないときの切り替え先（`ArxivFeed` を見る）。
ARXIV_RSS = "https://rss.arxiv.org/rss"

#: arXiv が読めなかったときの代わりの材料。arXiv と同じく研究の要旨が
#: 読める公開フィード（ScienceDaily の科学ニュース）で、実際に取得
#: できることを確かめてある（2026-12-02）。
SUBSTITUTE_FEED_URL = "https://www.sciencedaily.com/rss/top/science.xml"

#: arXiv の取得の間隔（秒）。arXiv の求める 3 秒。
ARXIV_INTERVAL = 3.0

#: arXiv の API に 1 回で頼む件数の上限。
ARXIV_MAX_RESULTS = 50

#: 1 つのフィードから読む項目の上限。1 つのフィードばかり読むと、
#: 候補がそのフィードの分野に偏る。
PER_FEED = 20

#: HTML の印。RSS の説明文は HTML が混ざるので、読む前に落とす。
_TAG = re.compile(r"<[^>]+>")


def _local(tag: str) -> str:
    """名前空間の付いた要素名から、後ろの名前だけ取り出す。"""
    return tag.rsplit("}", 1)[-1]


def _child_text(elem: ET.Element, name: str) -> str:
    """子要素のうち、名前が合うものの本文。無ければ空。"""
    for child in elem:
        if _local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _link_href(elem: ET.Element) -> str:
    """`<link>` の href。RSS は本文、Atom は属性に場所を書く。"""
    text = _child_text(elem, "link")
    if text:
        return text
    for child in elem:
        if _local(child.tag) == "link":
            href = child.get("href", "").strip()
            if href:
                return href
    return ""


def _plain(text: str) -> str:
    """HTML を落として、空白を詰めた読み物にする。"""
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub("", text))).strip()


@dataclass(frozen=True)
class FeedItem:
    """フィードの 1 項目。`title` が題、`text` が読む文章、`link` が場所。"""

    title: str
    text: str
    link: str


class _FeedSource:
    """1 つのフィード元。取得の間隔と 429 の扱いはウィキペディアと同じ型。

    `fetch` `sleep` `clock` を差し替えると、ネットワークにも時計にも
    触らずに動く。
    """

    def __init__(
        self,
        fetch: Fetch | None = None,
        *,
        interval: float = MIN_INTERVAL,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if interval < MIN_INTERVAL:
            raise ValueError(f"間隔は {MIN_INTERVAL} 秒以上にします（{interval} は短すぎる）")
        self._fetch = fetch or fetch_url
        self._interval = interval
        self._sleep = sleep or time.sleep
        self._clock = clock or time.monotonic
        self._last: float | None = None

    @property
    def interval(self) -> float:
        """いまの間隔（秒）。429 を受けると広がる。"""
        return self._interval

    @property
    def name(self) -> str:
        """失敗の報告に出す名前。"""
        raise NotImplementedError

    def _get(self, url: str) -> bytes:
        for attempt in range(MAX_RETRIES + 1):
            if self._last is not None:
                wait = self._interval - (self._clock() - self._last)
                if wait > 0:
                    self._sleep(wait)
            try:
                body = self._fetch(url)
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt == MAX_RETRIES:
                    raise
                # 相手が言った秒数だけ待ち、以後の間隔も広げる。
                self._interval = min(self._interval * SLOWDOWN, MAX_INTERVAL)
                backoff = _retry_after(exc)
            else:
                return body
            finally:
                # 失敗した取得も 1 回と数える。失敗のあとに間を空けずに
                # 叩き直すのが、一番相手に迷惑な形。
                self._last = self._clock()
            self._sleep(backoff)
        raise AssertionError("ここには来ない")  # pragma: no cover

    def items(self) -> list[FeedItem]:
        """フィードの項目を、古い順ではなく来た順に返す。"""
        raise NotImplementedError


def _rss_items(root: ET.Element) -> list[ET.Element]:
    """RSS 2.0 の `<item>` と Atom の `<entry>` を、どちらも拾う。"""
    if _local(root.tag) == "feed":
        return [e for e in root if _local(e.tag) == "entry"]
    for child in root:
        if _local(child.tag) == "channel":
            return [e for e in child if _local(e.tag) == "item"]
    return []


def _item_text(elem: ET.Element) -> str:
    """項目の読む文章。RSS は `content:encoded` を、無ければ説明文を。

    Atom は要約を、無ければ内容を見る。
    """
    for name in ("encoded", "description", "summary", "content"):
        text = _child_text(elem, name)
        if text:
            return _plain(text)
    return ""


def _item_link(elem: ET.Element) -> str:
    """項目の場所。Atom は `id` が場所でもある。"""
    return _link_href(elem) or _child_text(elem, "id")


def parse_feed(data: bytes) -> list[FeedItem]:
    """フィードの XML から項目を抜く。壊れた XML なら空にする。

    **壊れたフィードで採取全体を止めない。** 1 つのフィードが読めなくても、
    ほかのフィードは読む。
    """
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    items: list[FeedItem] = []
    for elem in _rss_items(root):
        title = _plain(_child_text(elem, "title"))
        link = _item_link(elem)
        text = _item_text(elem)
        if not title or not link or not text:
            continue
        items.append(FeedItem(title=title, text=text, link=link))
    return items


class RssFeed(_FeedSource):
    """1 つの RSS / Atom フィード。"""

    def __init__(self, url: str, fetch: Fetch | None = None, **kwargs) -> None:
        super().__init__(fetch, **kwargs)
        self.url = url

    @property
    def name(self) -> str:
        return self.url

    def items(self) -> list[FeedItem]:
        return parse_feed(self._get(self.url))


def _arxiv_category(query: str) -> str | None:
    """検索条件が分野 1 つだけならその分野。RSS で代わりが利くのはこの形だけ。"""
    matched = re.fullmatch(r"cat:([A-Za-z][A-Za-z0-9.-]*)", query.strip())
    return matched.group(1) if matched else None


#: arXiv の RSS の説明文に付く頭（論文番号と告知の種別）。要旨そのもの
#: ではないので、抽出器に渡す前に落とす。
_ARXIV_RSS_HEAD = re.compile(r"^arXiv:\S+\s+Announce Type:\s*\w+\s*Abstract:\s*")


def _arxiv_rss_item(item: FeedItem) -> FeedItem:
    """RSS の項目の説明文から、要旨の前の頭を落とした項目にする。"""
    return FeedItem(
        title=item.title, text=_ARXIV_RSS_HEAD.sub("", item.text), link=item.link
    )


class ArxivFeed(_FeedSource):
    """arXiv の検索 1 件。`query` は API の検索条件（例: `cat:cs.AI`）。

    **API が使えないときは、同じ分野の RSS に切り替える。**
    `export.arxiv.org` は、出す側のネットワークによっては 403 を返して
    一切読めない（2026-12-02 に実測。名乗りを変えても、http にしても
    同じ）。黙って候補 0 件になるのが一番困るので、分野を 1 つ指す検索
    については、同じ新着の要旨が読める RSS から読む。切り替えたことは
    `served_via` に残り、採取の報告に出る。RSS は検索ができないので、
    分野以外の検索では切り替えず、失敗をそのまま上げる。
    """

    def __init__(
        self,
        query: str,
        fetch: Fetch | None = None,
        *,
        max_results: int = ARXIV_MAX_RESULTS,
        **kwargs,
    ) -> None:
        kwargs.setdefault("interval", ARXIV_INTERVAL)
        super().__init__(fetch, **kwargs)
        self.query = query
        self.max_results = max_results
        #: どちらの入口で読めたか（`"api"` / `"rss"`）。まだ読めていなければ None。
        self.served_via: str | None = None

    @property
    def name(self) -> str:
        return f"arXiv:{self.query}"

    def items(self) -> list[FeedItem]:
        params = urllib.parse.urlencode(
            {
                "search_query": self.query,
                "start": 0,
                "max_results": self.max_results,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        error: Exception | None = None
        items: list[FeedItem] = []
        try:
            items = parse_feed(self._get(f"{ARXIV_API}?{params}"))
        except (OSError, ValueError) as exc:
            error = exc
        if items:
            self.served_via = "api"
            return items
        category = _arxiv_category(self.query)
        if category is None:
            if error is not None:
                raise error
            return []
        try:
            rss_items = parse_feed(self._get(f"{ARXIV_RSS}/{category}"))
        except (OSError, ValueError) as rss_error:
            if error is not None:
                raise error from rss_error
            raise
        if rss_items:
            self.served_via = "rss"
            return [_arxiv_rss_item(item) for item in rss_items[: self.max_results]]
        if error is not None:
            raise error
        return []


#: 圧縮を頼むときの system。形の決まりはプロンプト側に書く。
_COMPRESS_SYSTEM = (
    "あなたは文章を『仕組みの一文』に圧縮する係です。"
    "言われた形に厳密に合わせて、文だけを返します。"
)

#: 圧縮の試行回数。1 回目は素で頼み、落ちたら理由を伝えて直させる。
_COMPRESS_TRIES = 2

#: 圧縮の材料にする文章の長さの上限（文字数）。要旨ならこの範囲で足りる。
_COMPRESS_TEXT_MAX = 1500


def _compress_timeout() -> float:
    """圧縮で 1 回の要求に待つ上限（秒）。`IDEAMAN_COMPRESS_TIMEOUT` で変える。

    窓口の既定（自前ランナーで 600 秒）のままでは、空応答や時間切れが
    数件重なるだけで採取が 10 分を超える。圧縮は 200 トークンの短い
    頼みなので、この上限で十分に返る。
    """
    try:
        return float(os.environ.get("IDEAMAN_COMPRESS_TIMEOUT", "90"))
    except ValueError:
        return 90.0


def _compress_budget() -> float:
    """1 回の採取で LLM の圧縮に使ってよい時間の合計（秒）。

    `IDEAMAN_FEED_LLM_BUDGET` で変える。上限に達したら、残りの項目は
    規則だけで判定する（**採取そのものは止めない**）。朝配信の枠に
    収めるための歯止めで、項目ごとの上限（`_compress_timeout`）とは
    別に、全体の合計も見る。
    """
    try:
        return float(os.environ.get("IDEAMAN_FEED_LLM_BUDGET", "300"))
    except ValueError:
        return 300.0

#: 文章を頼む関数の形。`llm.complete` と同じ。
CompleteFn = Callable[..., "str | None"]


def _compress_prompt(title: str, excerpt: str, reason: str | None) -> str:
    """圧縮の頼み方。検品（`mechanism.reject_reason`）の形をそのまま書く。"""
    lines = [
        "次の文章が述べている方法・仕組みを、日本語の「仕組みの一文」にしてください。",
        "",
        "形の決まり:",
        "- 20〜60字。読点（、）は2つまで",
        "- 「〜ことで」「〜ことにより」「〜せずに」「代わりに」のような、手段と結果を結ぶ形を使う",
        "- 操作を表す動詞（分ける、減らす、並べる、切り替える、取り除く、割り当てる、"
        "知らせる、保つ、止める、流す、待つ、選ぶ、戻す、防ぐ など）で文を終える。"
        "名詞や「〜である」で終わらない",
        "- 定義や評価ではなく、何をどうしているかを書く",
        "- 文だけを返す。前置き、引用符、説明は付けない",
    ]
    if reason:
        lines += ["", f"前の文は「{reason}」で使えませんでした。その点を直してください。"]
    lines += ["", f"題: {title}", "", excerpt]
    return "\n".join(lines)


def _reply_sentence(reply: str) -> str | None:
    """LLM の返事から一文だけを取り出す。最初の行の、最初の句点まで。"""
    for line in reply.splitlines():
        line = line.strip().strip("「」\"' ")
        if not line:
            continue
        if "。" in line:
            line = line.split("。", 1)[0]
        return line or None
    return None


def compress_mechanism(
    title: str,
    text: str,
    source: str,
    *,
    complete: CompleteFn | None = None,
) -> mechanism.Mechanism | None:
    """規則で取れなかった項目を、LLM に頼んで仕組みの一文に圧縮する。

    **圧縮した文も必ず `mechanism` の検品を通す。** 通らなければ捨てる
    （1 回だけ、落ちた理由を伝えて直させる）。LLM が使えないときは
    None を返し、採取は規則だけの従来どおりになる。
    """
    if complete is None:
        from . import llm

        if not llm.available():
            return None

        def _bounded(system, prompt, *, max_tokens, thinking):
            # 既定の経路だけ、1 回の要求に時間の上限を付ける。
            # 試行の回し直しはこの関数の形の検品ループが持つので、
            # 窓口側の頼み直しは重ねない（tries=1）。
            return llm.complete_bounded(
                system,
                prompt,
                max_tokens=max_tokens,
                thinking=thinking,
                tries=1,
                timeout=_compress_timeout(),
            )

        complete = _bounded
    excerpt = " ".join(text.split())[:_COMPRESS_TEXT_MAX]
    if not excerpt:
        return None
    reason: str | None = None
    for _ in range(_COMPRESS_TRIES):
        reply = complete(
            _COMPRESS_SYSTEM,
            _compress_prompt(title, excerpt, reason),
            max_tokens=200,
            thinking="disabled",
        )
        if not reply:
            # 空の返事は「取れなかった」で即座に諦めず、形の落ちと
            # 同じく理由を伝えて 1 回だけ直させる。ただし試行回数の
            # 上限は変えない——空が重なるほど採取が遅れるので、
            # 粘るのは全体の予算（`collect_feed`）の側で止める。
            reason = "返事が空だった"
            continue
        sentence = _reply_sentence(reply)
        if sentence is None:
            reason = "一文になっていない"
            continue
        reason = mechanism.reject_reason(sentence)
        if reason is None:
            found = mechanism.extract(title, f"{sentence}。", source=source, limit=1)
            return found[0] if found else None
    return None


def collect_feed(
    count: int,
    *,
    feeds: Iterable[_FeedSource],
    saved: Iterable[dict],
    visited_path: Path,
    rng: random.Random | None = None,
    per_feed: int = PER_FEED,
    limit: int = 50,
    progress: Callable[[str], None] | None = None,
    compress: Callable[[str, str, str], mechanism.Mechanism | None] | None = None,
    fallback_feeds: Iterable[_FeedSource] = (),
    compress_budget: float | None = None,
) -> Harvest:
    """フィードの項目を `count` 件読み、新しい候補を集める。

    `saved` は `mechanisms.yaml` の項目。`how` が「もう持っている一文」
    になる。**ここからは何も保存しない**（見た場所を除く）。

    主な材料が 1 件も読めなかったときだけ、`fallback_feeds` の代わりの
    材料に切り替える。材料が取れないからといって話題を作ることはせず、
    別の本物の材料を読む。切り替えたことは結果の `switched` に残る。

    `compress_budget` は LLM の圧縮に使ってよい時間の合計（秒）。
    渡さなければ `_compress_budget()` の既定。上限に達したら残りの
    項目への圧縮はやめ、規則だけで判定する（採取は止めない）。
    空応答が重なっても、採取全体がこの予算を超えて長引かない。
    """
    if count < 1:
        raise ValueError("読む項目の数は 1 以上にします")
    if compress is None:
        compress = compress_mechanism
    if compress_budget is None:
        compress_budget = _compress_budget()
    llm_spent = 0.0
    rng = rng or random.Random()
    saved = list(saved)
    known_hows = {item["how"] for item in saved}
    # 題はフィードを跨いで重なるので、見たものは場所（リンク）で残す。
    seen = read_visited(visited_path)

    result = Harvest()

    def run(feed_list: Iterable[_FeedSource]) -> None:
        nonlocal llm_spent
        for feed in feed_list:
            if result.articles >= count:
                return
            try:
                items = feed.items()
            except (OSError, ValueError) as exc:
                result.failed.append((feed.name, f"フィードが読めない: {exc}"))
                continue
            if isinstance(feed, ArxivFeed) and feed.served_via == "rss":
                note = f"{feed.name}: API が使えなかったので、arXiv の RSS に切り替えて読んだ"
                if note not in result.switched:
                    result.switched.append(note)
            rng.shuffle(items)
            for item in items[:per_feed]:
                if result.articles >= count:
                    break
                if item.link in seen:
                    continue
                seen.add(item.link)
                remember(visited_path, item.link)
                before = len(result.candidates)
                _read(item.title, item.text, item.link, result, known_hows, limit)
                if len(result.candidates) == before:
                    # 規則では一文が取れなかった項目だけ、LLM の圧縮を試す。
                    # ただし圧縮に使った時間の合計が予算を超えたら、残りは
                    # 規則だけで判定する。空応答の頼み直しが重なっても、
                    # 採取が配信の枠を超えて長引かないための歯止め。
                    if llm_spent >= compress_budget:
                        result.llm_budget_exhausted = True
                    else:
                        asked_at = time.monotonic()
                        made = compress(item.title, item.text, item.link)
                        llm_spent += time.monotonic() - asked_at
                        if made is not None and made.how not in known_hows:
                            known_hows.add(made.how)
                            result.candidates.append(made)
                            result.compressed += 1
                if progress:
                    found = len(result.candidates)
                    progress(f"{result.articles}/{count} {item.title}: 候補 {found}")

    run(feeds)
    if result.articles == 0 and fallback_feeds:
        fallback_feeds = list(fallback_feeds)
        names = "、".join(feed.name for feed in fallback_feeds)
        result.switched.append(
            f"主な材料が 1 件も読めなかったので、代わりの材料（{names}）に切り替えた"
        )
        run(fallback_feeds)
    result.exhausted = result.articles < count
    return result
