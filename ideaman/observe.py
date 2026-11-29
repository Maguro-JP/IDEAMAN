"""外を見に行って、語と話を持ち帰る。

ただ語をぶつけるだけの案は、誰にでも当てはまる。効くのは、その人が
いま書いているコードと、世の中でいま起きていることに結び付いた案。
そのために、テーマごとに「見に行く先」を覚えて、間をあけて読みに行く:

- ディレクトリ（自分のコード、ほかのコード）— 使われている語を読み、
  **まだ材料に無い語を少しずつ覚える**。一度に全部は入れない
- RSS / Atom、arXiv — 新しい項目のうち、**材料に触れているものだけ**を
  「話」として残す。関係の無い見出しを当てても占いにしかならない

持ち帰った話は、それが触れている材料に当てて案にする（`news_link` の型）。
覚えた語は帳面（`learned_terms`）に残り、人があとから外せる。外した語は
覚え直さない。

AI は使わない。読むのは手元のディレクトリと、登録されたフィードだけ。
"""

from __future__ import annotations

import logging
import re
import urllib.error
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import harvest, sources
from .store import Store, utcnow

log = logging.getLogger(__name__)

#: 同じ先を読み直すまでの間（時間）。鮮度のため 1 時間ごと。これより短くは
#: しない（フィードの持ち主に迷惑をかけない）。
REREAD_HOURS = 1

#: 1 回に覚える語の上限。**一度に増やすと、材料が読んだ場所の語で埋まる。**
LEARN_PER_READ = 3

#: 1 回に残す話の上限。
FIND_PER_READ = 5

#: 題の長さ。短すぎると何の話か分からず、長すぎると案が読めなくなる。
TITLE_MIN, TITLE_MAX = 8, 60

#: 英数字の材料は、語の切れ目で合わせる（`api` が `capital` に当たらないように）。
_ASCII = re.compile(r"^[\x00-\x7f]+$")

Fetch = Callable[[str], bytes]


@dataclass
class Report:
    """1 回見に行った結果。"""

    read: int = 0
    learned: list[tuple[str, str]] = field(default_factory=list)  # (テーマ名, 語)
    found: list[tuple[str, str]] = field(default_factory=list)  # (材料, 題)
    errors: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"読んだ先: {self.read}"]
        out += [f"覚えた語: {term}（{theme}）" for theme, term in self.learned]
        out += [f"持ち帰った話: {title}（{material}）" for material, title in self.found]
        out += [f"読めなかった: {e}" for e in self.errors]
        return out


def clean_title(raw: str) -> str | None:
    """フィードの題を、案に差し込める形にする。使えなければ None。

    題はよその人の文で、そのまま「」に入れて運ぶ。改行や括弧の入れ子、
    差し込みの印（波括弧）は落とす。長さが合わないものは使わない。
    """
    title = re.sub(r"\s+", " ", raw).strip()
    title = title.replace("「", "『").replace("」", "』")
    title = re.sub(r"[{}\x00-\x1f]", "", title).strip(" 。.")
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        return None
    return title


def mentions(material: str, text: str) -> bool:
    """その文が材料に触れているか。"""
    if _ASCII.match(material):
        pattern = rf"(?<![A-Za-z0-9]){re.escape(material)}(?![A-Za-z0-9])"
        return re.search(pattern, text, re.I) is not None
    return material in text


def matching_material(materials: list[str], item: sources.FeedItem) -> str | None:
    """項目が触れている材料。いくつもあれば、長い語（より特定的）を取る。"""
    text = f"{item.title} {item.text}"
    hits = [m for m in materials if mentions(m, text)]
    return max(hits, key=len) if hits else None


def _due(watch: dict, now: datetime) -> bool:
    last = watch["last_read_at"]
    if not last:
        return True
    return now - datetime.fromisoformat(last) >= timedelta(hours=REREAD_HOURS)


def _read_dir(store: Store, watch: dict, theme_name: str, report: Report) -> None:
    theme_id, location = watch["theme_id"], watch["location"]
    have = set(store.materials(theme_id))
    found = harvest.harvest(Path(location))
    fresh = [
        c for c in found
        if c.term not in have and not store.was_learned_before(theme_id, c.term)
    ]
    picked = fresh[:LEARN_PER_READ]
    if not picked:
        return
    store.add_materials(
        theme_id, [c.term for c in picked], weights=harvest.initial_weights(picked)
    )
    now_have = set(store.materials(theme_id))
    for c in picked:
        if c.term in now_have:  # 材料の検査で落ちた語は、覚えたことにしない
            store.note_learned(theme_id, c.term, location)
            report.learned.append((theme_name, c.term))


def _read_feed(store: Store, watch: dict, fetch: Fetch | None, report: Report) -> None:
    theme_id, location = watch["theme_id"], watch["location"]
    materials = store.materials(theme_id)
    if not materials:
        return  # 当てる先が無い
    feed: sources._FeedSource
    if watch["kind"] == "rss":
        feed = sources.RssFeed(location, fetch)
    else:
        feed = sources.ArxivFeed(location, fetch)
    kept = 0
    for item in feed.items():
        if kept >= FIND_PER_READ:
            break
        title = clean_title(item.title)
        if title is None or not item.link.startswith("https://"):
            continue
        material = matching_material(materials, item)
        if material is None:
            continue
        summary = re.sub(r"\s+", " ", item.text).strip()
        if store.add_finding(theme_id, material, title, item.link, summary):
            kept += 1
            report.found.append((material, title))


def observe(
    store: Store,
    *,
    now: datetime | None = None,
    fetch: Fetch | None = None,
    force: bool = False,
) -> Report:
    """時間の来ている先を読む。**1 つ読めなくても、ほかは読む。**

    Args:
        now: いまの時刻（省くと保管庫の時計）。
        fetch: フィードを取る関数。差し替えるとネットワークに触らない。
        force: 間をあけずに全部読む（`ideaman watch --now`）。
    """
    now = now or utcnow()
    report = Report()
    names = {t.id: t.name for t in store.themes(active_only=True)}
    for watch in store.watches(active_only=True):
        if not force and not _due(watch, now):
            continue
        error: str | None = None
        try:
            if watch["kind"] == "dir":
                _read_dir(store, watch, names.get(watch["theme_id"], ""), report)
            else:
                _read_feed(store, watch, fetch, report)
        except (OSError, ValueError, ET.ParseError, urllib.error.URLError) as exc:
            # 読めなくても時刻は進める。落ちている先を毎回叩かない。
            error = f"{watch['location']}: {exc}"
            report.errors.append(error)
            log.warning("見に行けなかった: %s", error)
        store.mark_watch_read(watch["id"], error)
        report.read += 1
    return report
