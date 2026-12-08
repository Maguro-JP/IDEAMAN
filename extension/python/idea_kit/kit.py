"""ツールの中で持つアイデアの機能の本体。状態は 1 つの JSON ファイル。"""

from __future__ import annotations

import html
import json
import logging
import math
import re
import threading
import time
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from . import think as thinking
from .engine import combine, lexicon, render, signature

Complete = Callable[[str, str], "str | None"]

log = logging.getLogger(__name__)

DRAFTS = 7
RECENT = 30
LIKE_SCALE = 4.0
RATING_PRIOR = 3.0
LEARN_PER_CALL = 3
MAX_FINDINGS = 50
MAX_IDEAS = 200
#: ストックに持っておく案の数。
STOCK = 5
#: これより長くストックにいて選ばれない案は取り下げる（時間）。鮮度を保つため短くする。
STALE_HOURS = 2
#: 外の情報（フィード）を取り直す間（分）。新しい話が入ったらストックを作り直す。
REFRESH_MINUTES = 60
#: これより古い外の話は案に使わない（時間）。
FINDING_HOURS = 48
#: 一覧に出してこの回数選ばれなかった案は取り下げる。
MAX_SHOWN = 3

POLISH_SYSTEM = (
    "あなたはアイデアの種を短い日本語に整える編集者です。ユーザーの質問に答える"
    "アシスタントではありません。\n\n守ること:\n"
    "- 与えられた素材の語をすべて活かす。新しい題材を持ち込まない。\n"
    "- 出力は1〜2文。前書き・解説・箇条書き・鉤括弧は禁止。\n"
    "- 説明しない。断定して終わる。読み手が自分で考える余白を残す。\n"
    "- 元の文の語調（お告げ／提案／問い）を保つ。\n整えた文だけを出力してください。"
)

_STOP = {
    "the", "and", "for", "with", "this", "that", "from", "return", "const", "let", "var",
    "function", "import", "export", "class", "new", "null", "true", "false", "undefined",
    "string", "number", "async", "await", "self", "def", "none", "type", "interface",
    "default", "value", "data", "test", "場合", "ため", "こと", "もの", "これ", "それ",
    "必要", "以下", "以上", "使用", "処理", "実行",
}


def keywords(texts: Iterable[str], limit: int = 10) -> list[str]:
    """文から材料の候補を拾う。2 回以上出た語だけ。識別子は語に分ける。"""
    counts: Counter[str] = Counter()
    for text in texts:
        for w in re.findall(r"[一-鿿゠-ヿ]{2,12}", text):
            counts[w] += 1
        for ident in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,40}", text):
            for w in re.split(r"[^A-Za-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", ident)):
                w = w.lower()
                if len(w) >= 3 and not w.isdigit():
                    counts[w] += 1
    ranked = [(w, n) for w, n in counts.items() if n >= 2 and w not in _STOP]
    ranked.sort(key=lambda x: (-x[1], x[0]))
    return [w for w, _ in ranked[:limit]]


def mentions(material: str, text: str) -> bool:
    if material.isascii():
        return re.search(rf"(?<![A-Za-z0-9]){re.escape(material)}(?![A-Za-z0-9])", text, re.I) is not None
    return material in text


def clean_material(raw: str) -> str | None:
    term = raw.strip()
    if not term or re.search(r"[\s{}「」。、,.!?！？()（）]", term):
        return None
    return term if len(term) <= (24 if term.isascii() else 12) else None


def clean_title(raw: str) -> str | None:
    title = re.sub(r"\s+", " ", raw).replace("「", "『").replace("」", "』")
    title = re.sub(r"[{}\x00-\x1f]", "", title).strip(" 。.")
    return title if 8 <= len(title) <= 60 else None


def _plain(text: str) -> str:
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", text, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def parse_feed(xml: str) -> list[dict[str, str]]:
    """RSS 2.0 と Atom の項目。{title, link, summary}。"""
    out = []
    for m in re.finditer(r"<(item|entry)(?:\s[^>]*)?>(.*?)</\1>", xml, re.S | re.I):
        block = m.group(2)

        def tag(name: str, block: str = block) -> str:
            t = re.search(rf"<{name}(?:\s[^>]*)?>(.*?)</{name}>", block, re.S | re.I)
            return _plain(t.group(1)) if t else ""

        link = tag("link")
        if not link:
            h = re.search(r"<link\b[^>]*\bhref=[\"']([^\"']+)[\"']", block, re.I)
            link = h.group(1) if h else ""
        title = tag("title")
        if title:
            out.append({"title": title, "link": link.strip(),
                        "summary": tag("description") or tag("summary")})
    return out


def _empty() -> dict[str, Any]:
    return {"theme": None, "materials": [], "learned": [], "dropped": [], "findings": [],
            "rated": {}, "recent": [], "ideas": {}, "counter": 0, "stock": []}


class Ideas:
    """1 つのツールの中で持つ、アイデアの機能。

    Args:
        path: 状態を置く JSON ファイル（省くとメモリだけ）。
        complete: ツールのローカル LLM。`(system, prompt) -> str | None`。省くと AI なし。
        fetch: フィードを取る関数 `(url) -> bytes`。省くと urllib（https だけ）。
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        complete: Complete | None = None,
        fetch: Callable[[str], bytes] | None = None,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.path = Path(path) if path else None
        self.complete = complete
        self._fetch = fetch or _default_fetch
        self._memory = _empty()
        self._lock = threading.RLock()
        self._now = now or time.time

    # ---- 状態 ----
    def _load(self) -> dict[str, Any]:
        if self.path is None:
            return self._memory
        try:
            return {**_empty(), **json.loads(self.path.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            return _empty()

    def _save(self, s: dict[str, Any]) -> None:
        if self.path is None:
            self._memory = s
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass  # 書けなくても案は出す

    # ---- 材料 ----
    def set_theme(self, name: str, materials: Sequence[str] = ()) -> None:
        with self._lock:
            s = self._load()
            if s["theme"] != name:
                s = {**_empty(), "rated": s["rated"], "counter": s["counter"], "theme": name}
            add = [m for m in (clean_material(x) for x in materials) if m]
            s["materials"] = list(dict.fromkeys(s["materials"] + add))
            s["dropped"] = [d for d in s["dropped"] if d not in s["materials"]]
            self._save(s)

    def drop_materials(self, terms: Sequence[str]) -> None:
        with self._lock:
            s = self._load()
            s["materials"] = [m for m in s["materials"] if m not in terms]
            s["dropped"] = list(dict.fromkeys(s["dropped"] + list(terms)))
            self._save(s)

    @property
    def theme(self) -> dict[str, Any]:
        s = self._load()
        return {"name": s["theme"], "materials": list(s["materials"]),
                "learned": [t for t in s["learned"] if t in s["materials"]]}

    def learn_from(self, texts: Sequence[str]) -> list[str]:
        """ツールの中の文（コード、メモ、記事）から語を覚える。1 回に 3 語まで。"""
        with self._lock:
            s = self._load()
            fresh = [w for w in keywords(texts, 20) if w not in s["materials"] and w not in s["dropped"]]
            picked = [w for w in (clean_material(x) for x in fresh) if w][:LEARN_PER_CALL]
            s["materials"] = list(dict.fromkeys(s["materials"] + picked))
            s["learned"] = list(dict.fromkeys(s["learned"] + picked))
            self._save(s)
            return picked

    def add_findings(self, findings: Iterable[dict[str, str]]) -> int:
        """外の話を持ち込む。材料に触れているものだけ残す。"""
        with self._lock:
            s = self._load()
            kept = 0
            for f in findings:
                title = clean_title(f.get("title", ""))
                url = f.get("url") or f.get("link") or ""
                if not title or (url and not url.startswith("https://")):
                    continue
                body = f"{title} {f.get('summary', '')}"
                material = f.get("material") if f.get("material") in s["materials"] else None
                if material is None:
                    hits = [m for m in s["materials"] if mentions(m, body)]
                    material = max(hits, key=len) if hits else None
                if not material or any(x["title"] == title or (url and x.get("url") == url) for x in s["findings"]):
                    continue
                s["findings"].insert(0, {"material": material, "title": title, "url": url,
                                         "summary": (f.get("summary") or "")[:200], "used": 0,
                                         "at": self._now()})
                kept += 1
            s["findings"] = s["findings"][:MAX_FINDINGS]
            self._save(s)
            return kept

    def refresh(self, feeds: Sequence[str]) -> dict[str, Any]:
        """フィードを読む。**外に出るのはここだけ（ローカル LLM は出ない）。** 読めなくても止まらない。"""
        items, errors = [], []
        for url in feeds:
            if not url.startswith("https://"):
                errors.append(f"{url}: https:// で始まる場所だけを読みます")
                continue
            try:
                items += parse_feed(self._fetch(url).decode("utf-8", errors="replace"))
            except Exception as exc:  # オフライン、許可されていない、壊れたフィード
                errors.append(f"{url}: {type(exc).__name__}")
        kept = self.add_findings(items)
        with self._lock:
            s = self._load()
            s["refreshed_at"] = self._now()
            self._save(s)
        return {"read": len(items), "kept": kept, "errors": errors}

    def tick(self, feeds: Sequence[str] = ()) -> dict[str, Any]:
        """定期的に呼ぶ。時間が来ていればフィードを読み直し、新しい話が入ったらストックを作り直す。"""
        s = self._load()
        refreshed = None
        last = s.get("refreshed_at")
        if feeds and (last is None or self._now() - last >= REFRESH_MINUTES * 60):
            refreshed = self.refresh(feeds)
            if refreshed["kept"]:
                with self._lock:
                    t = self._load()
                    t["stock"] = []
                    self._save(t)
        return {"refreshed": refreshed, "withdrawn": self.fill()}

    def auto(self, feeds: Sequence[str] = (), every_seconds: float = 300) -> Callable[[], None]:
        """`tick` を裏の糸で回す（起動しっぱなしのツール用）。止める関数を返す。"""
        stop = threading.Event()

        def loop() -> None:
            while not stop.is_set():
                try:
                    self.tick(feeds)
                except Exception:
                    # 次の回に持ち越す。理由は残す（組み込み先のログに出る）
                    log.warning("idea_kit: 定期の更新が落ちました", exc_info=True)
                stop.wait(every_seconds)

        threading.Thread(target=loop, daemon=True, name="idea_kit").start()
        return stop.set

    # ---- 案 ----
    def _weights(self, s) -> dict[str, float]:
        out = {}
        for term, r in s["rated"].items():
            mean = r["sum"] / (r["count"] + RATING_PRIOR)
            out[term] = 1 + LIKE_SCALE * mean if mean >= 0 else 1 / (1 - LIKE_SCALE * mean)
        return out

    def _record(self, s, seed: dict, text: str, source: str, extra: dict | None = None) -> dict:
        s["counter"] += 1
        idea_id = f"i{s['counter']}"
        s["recent"] = [signature(seed)] + s["recent"][: RECENT - 1]
        s["ideas"][idea_id] = {"terms": seed["terms"], "score": 0}
        for old in list(s["ideas"])[:-MAX_IDEAS]:
            del s["ideas"][old]
        if seed["slots"].get("finding"):
            for f in s["findings"]:
                if f["title"] == seed["slots"]["finding"]:
                    f["used"] += 1
        sl = seed["slots"]
        created = self._now()
        about = {"theme": s["theme"], "material": sl.get("material"),
                 "aspect": sl.get("aspect") or sl.get("mechanism_aspect"),
                 "from": sl.get("mechanism") or sl.get("finding") or sl.get("concept_a")}
        about = {k: v for k, v in about.items() if v}
        ref = sl.get("mechanism_source") or sl.get("finding_url") or ""
        title = (f"{about['material']}の{about['aspect']}" if about.get("material") and about.get("aspect")
                 else about.get("material") or about.get("from") or "")
        return {"id": idea_id, "text": text, "title": title, "about": about,
                "reference": ref if ref.startswith("https://") else "", "template_id": seed["template_id"],
                "source": source, "created_at": created, **(extra or {})}

    # ---- ストック ----
    def start(self, feeds: Sequence[str] = ()) -> dict[str, Any]:
        """起動したときに呼ぶ。**ストックは必ず作り直す。** フィードがあれば先に読む。"""
        refreshed = self.refresh(feeds) if feeds else None
        with self._lock:
            s = self._load()
            withdrawn = len(s["stock"])
            s["stock"] = []
            self._save(s)
        self.fill()
        return {"withdrawn": withdrawn, "stock": len(self._load()["stock"]), "refreshed": refreshed}

    def fill(self) -> int:
        """ストックを満たす。長くいて選ばれない案と、何度見せても選ばれない案を取り下げる。

        取り下げた案がまた作られるのは止めない（そのときは仕方ない）。
        """
        with self._lock:
            s = self._load()
            now = self._now()
            before = len(s["stock"])
            s["stock"] = [
                x for x in s["stock"]
                if x["shown"] < MAX_SHOWN and now - x["idea"]["created_at"] < STALE_HOURS * 3600
            ]
            withdrawn = before - len(s["stock"])
            while len(s["stock"]) < STOCK:
                s["stock"].append({"idea": self._compose(s), "shown": 0})
            self._save(s)
            return withdrawn

    def list(self) -> list[dict[str, Any]]:
        """ストックを一覧で見る。見せた回数を数える。"""
        self.fill()
        with self._lock:
            s = self._load()
            for x in s["stock"]:
                x["shown"] += 1
            self._save(s)
            return [x["idea"] for x in s["stock"]]

    def choose(self, idea_id: str) -> dict[str, Any]:
        """ストックから選ぶ（採用）。外して作り足す。"""
        with self._lock:
            s = self._load()
            at = next((i for i, x in enumerate(s["stock"]) if x["idea"]["id"] == idea_id), None)
            if at is None:
                raise KeyError(f"案 {idea_id} はストックにありません（取り下げたか、もう選んだ）")
            taken = s["stock"].pop(at)["idea"]
            self._save(s)
        self.fill()
        return taken

    def next(self) -> dict[str, Any]:
        """案を 1 本。ストックの先頭を渡し、作り足す。"""
        self.fill()
        return self.choose(self._load()["stock"][0]["idea"]["id"])

    def _fresh_findings(self, s: dict[str, Any]) -> list[dict]:
        fresh = self._now() - FINDING_HOURS * 3600
        return sorted(
            (f for f in s["findings"] if f.get("at", fresh) >= fresh),
            key=lambda f: (f["used"], -f.get("at", 0)),
        )

    def _compose(self, s: dict[str, Any]) -> dict[str, Any]:
        """案を 1 本作る（ストックに入れる前）。何本か作って選び、AI があれば整える。"""
        weights = self._weights(s)
        findings = self._fresh_findings(s)
        recent = set(s["recent"])
        best = None
        for _ in range(DRAFTS):
            seed = combine(s["materials"], findings, weights)
            liked = sum(math.log(weights.get(t, 1.0)) for _, t in seed["terms"]) / max(len(seed["terms"]), 1)
            score = (0.5 * seed["novelty"] + 0.3 * math.tanh(liked)
                     + (-1 if signature(seed) in recent else 0.2) + (0.1 if seed["slots"].get("finding") else 0))
            if best is None or score > best[1]:
                best = (seed, score)
        seed = best[0]
        text, source = render(seed), "engine"
        polished = self._polish(seed, text)
        if polished and _usable(polished, text):
            text, source = polished.strip(), "ai"
        return self._record(s, seed, text, source)

    def think(self, drafts: int = 4) -> dict[str, Any]:
        """その場でローカル LLM に考えさせる。AI が無ければ next() と同じ。"""
        if self.complete is None:
            return {**self.next(), "why": "", "first_step": ""}
        with self._lock:
            s = self._load()
            t = thinking.think(
                self.complete, theme=s["theme"], materials=s["materials"],
                findings=[(f["material"], f["title"], f.get("url", ""), f.get("summary", ""))
                          for f in self._fresh_findings(s)],
                weights=self._weights(s), drafts=drafts, lexicon=lexicon(),
            )
            idea = self._record(s, t.chosen.seed, t.text, "ai" if t.source == "thought" else "engine",
                                {"why": t.why, "first_step": t.first_step,
                                 "thought": [{"sketch": d.sketch, "idea": d.idea, "rejected": d.rejected}
                                             for d in t.drafts]})
            self._save(s)
            return idea

    def rate(self, idea_id: str, score: int) -> None:
        if score not in (-1, 0, 1):
            raise ValueError("評価は 1 / 0 / -1 のどれかです")
        with self._lock:
            s = self._load()
            idea = s["ideas"].get(idea_id)
            if idea is None:
                raise KeyError(f"案 {idea_id} はありません（古い案は 200 件を超えると忘れます）")
            delta, idea["score"] = score - idea["score"], score
            if score < 0:  # 不採用の案は、ストックにあれば取り下げる
                s["stock"] = [x for x in s["stock"] if x["idea"]["id"] != idea_id]
            for pool, term in idea["terms"]:
                if pool == "probes" or delta == 0:
                    continue
                r = s["rated"].setdefault(term, {"sum": 0.0, "count": 0})
                r["sum"] += delta
                r["count"] += 1
            self._save(s)
        self.fill()  # 不採用で取り下げても、減った分はすぐ作り足す

    def _polish(self, seed: dict, text: str) -> str | None:
        if self.complete is None:
            return None
        slots = "\n".join(f"- {k}: {v}" for k, v in seed["slots"].items()
                          if not k.endswith(("_source", "_url")))
        prompt = f"素材:\n{slots}\n\n語調: {seed['tone']}\n気分: {seed['mood']}\n\n整える前の文:\n{text}"
        try:
            return self.complete(POLISH_SYSTEM, prompt)
        except Exception:
            return None


def _usable(polished: str, original: str) -> bool:
    text = polished.strip()
    if not text or len(text) > max(len(original) * 2.5, 40):
        return False
    if any(m in text for m in ("<thinking", "<", "```", "- ", "* ", "1. ")):
        return False
    return text.count("。") <= 3


def _default_fetch(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("https:// だけを読みます")
    req = urllib.request.Request(url, headers={"User-Agent": "idea_kit"})
    with urllib.request.urlopen(req, timeout=15) as res:  # noqa: S310 https だけ
        return res.read()
