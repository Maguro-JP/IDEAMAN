"""ほかの道具の中に組み込んで使う入口。

MCP（`port.py`）は別のプロセスとして呼ぶ口。こちらは同じプロセスの中で、
Python の道具が IDEAMAN を部品として持つための口:

    from ideaman.embed import Ideaman

    with Ideaman("ideas.db", complete=my_local_llm) as ideaman:
        ideaman.theme("予約の流れを直す", ["通知", "締切", "在庫"])
        idea = ideaman.idea()          # {"id", "text", "reference", ...}
        ideaman.rate(idea["id"], 1)

要るのは PyYAML だけ（Web の FastAPI は読み込まない）。AI は無くても動く。

`complete` に組み込み先の AI を渡すと、仕上げと選別はそれだけを使う
（こちらで別の推論サーバーを立てない。模型を持っているのは組み込み先）。
形は `complete(system, prompt) -> str | None`。落ちても None でも、
アイデアは型のまま出る。
"""

from __future__ import annotations

import itertools
import json
import logging
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from . import llm, tools
from .store import Store

log = logging.getLogger(__name__)

#: 組み込み先の AI を登録するときの名前。
HOST_BACKEND = "host"

#: いま開いている `Ideaman` が登録した AI の名前（作った順）。
_LIVE: list[str] = []

#: 最初の `Ideaman` を開く前に、道具の側が `llm.use_only` で選んでいた AI。
_BEFORE: str | None = None

_NUMBER = itertools.count(1)

#: 登録と片付けを、1 つずつにする。
_NAMING = threading.Lock()

Complete = Callable[[str, str], "str | None"]


class IdeamanError(Exception):
    """呼び方の間違い（存在しない ID など）。文はそのまま人に見せられる。"""


class Ideaman:
    """IDEAMAN を 1 つ持つ。保管庫 1 つにつき 1 つ作る。"""

    def __init__(self, db: Path | str | None = None, *, complete: Complete | None = None) -> None:
        self.store = Store(db)
        self._backend: str | None = None
        #: 開いたときに選ばれていた AI。閉じるときに戻す。
        self._prior: str | None = None
        if complete is not None:
            self._plug(complete)

    def _plug(self, complete: Complete) -> None:
        def ask(system: str, prompt: str, **_: Any) -> str | None:
            # 組み込み先の AI が落ちても、こちらは型のまま出せる。巻き込まれない。
            try:
                text = complete(system, prompt)
            except Exception:
                log.warning("組み込み先の AI が落ちました。型のまま出します", exc_info=True)
                return None
            return text if isinstance(text, str) and text.strip() else None

        # 名前は 1 つずつ分け、閉じたあとも使い回さない。同じ名前だと、片方を
        # 閉じたときにもう片方の AI まで外れ、材料が別の AI に送られる。
        global _BEFORE
        with _NAMING:
            name = f"{HOST_BACKEND}-{next(_NUMBER)}"
            self._prior = llm.only()
            if self._prior not in _LIVE:
                _BEFORE = self._prior
            llm.register(name, available=lambda: True, complete=ask)
            llm.use_only(name)
            self._backend = name
            _LIVE.append(name)

    def _speaker(self) -> str:
        """この呼び出しで使う AI の名前。

        自分の AI があればそれ。無ければ、ほかの `Ideaman` が渡された AI は
        使わない（持ち主の違う AI に、こちらの材料を送らない）。
        """
        if self._backend is not None:
            return self._backend
        # 始めたときの選択に固定する。固定しないと、考えている途中で開いた
        # ほかの `Ideaman` の AI に、残りの材料が送られる。
        with _NAMING:
            now = llm.only()
            chosen = _BEFORE if now in _LIVE else now
        return chosen if chosen in llm.BACKENDS else llm.CONFIGURED

    def _call(self, fn: Callable[..., str], *args: Any, **kwargs: Any) -> dict[str, Any]:
        with llm.scoped(self._speaker()):
            data = json.loads(fn(self.store, *args, **kwargs))
        if isinstance(data, dict) and set(data) == {"error"}:
            raise IdeamanError(data["error"])
        return data

    def theme(
        self, name: str, materials: Sequence[str] = (), note: str | None = None
    ) -> dict[str, Any]:
        """いま取り組んでいることと、その部品の名前を教える。"""
        if not isinstance(materials, str):
            materials = list(materials or ())  # 途中で落ちる並びなら、登録する前に落とす
        return self._call(tools.register_theme, name, materials, note)

    def idea(self, domain: str | None = None) -> dict[str, Any]:
        """溜まっている考えを 1 つ受け取る。無ければその場で考える。"""
        return self._call(tools.receive_idea, domain)

    def think(self, drafts: int = 4) -> dict[str, Any]:
        """その場で考えさせて 1 つ受け取る。組み込み先の AI（`complete`）があればそれを使う。"""
        return self._call(tools.think_now, drafts)

    def rate(self, idea_id: int, score: int, note: str | None = None) -> dict[str, Any]:
        """評価を返す（1 / 0 / -1）。これで育つ。"""
        return self._call(tools.rate_idea, idea_id, score, note)

    def ideas(self, query: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """これまでの考えを見渡す。"""
        return self._call(tools.browse_ideas, query, limit)["ideas"]

    def chain(self, idea_id: int) -> list[dict[str, Any]]:
        """その考えが属する連鎖を、古い順に辿る。"""
        return self._call(tools.follow_chain, idea_id)["ideas"]

    def watch(self, name: str, *, kind: str, location: str) -> bool:
        """テーマに、見に行く先を足す（`dir` / `rss` / `arxiv`）。もうあれば False。"""
        theme = self.store.add_theme(name)
        return self.store.add_watch(theme.id, kind, location)

    def look_around(self, *, force: bool = False) -> dict[str, Any]:
        """時間の来ている先を読み、覚えた語と持ち帰った話を返す。

        常駐のワーカーを持たない組み込み先は、手の空いたときにこれを呼ぶ。
        """
        from . import observe

        with llm.scoped(self._speaker()):
            report = observe.observe(self.store, force=force)
        return {
            "read": report.read,
            "learned": [term for _, term in report.learned],
            "found": [title for _, title in report.found],
            "errors": report.errors,
        }

    def themes(self) -> list[dict[str, Any]]:
        return self._call(tools.list_themes)["themes"]

    def status(self) -> dict[str, Any]:
        """在庫の数と、いま考えていること。"""
        return self._call(tools.stock_status)

    def close(self) -> None:
        if self._backend in _LIVE:
            with _NAMING:
                chosen = llm.only() == self._backend
                llm.unregister(self._backend)
                _LIVE.remove(self._backend)
                # 自分の AI が選ばれていたときだけ、開く前の選択に戻す。それがもう
                # 閉じていれば、まだ開いているものにする。道具の側が選び直して
                # いたら、触らない。
                if chosen:
                    back = (self._prior, *reversed(_LIVE), _BEFORE)
                    llm.use_only(next((n for n in back if n in llm.BACKENDS), None))
                # `_backend` は残す。考えている途中の呼び出しが、ほかの AI に流れない。
        self.store.close()

    def __enter__(self) -> Ideaman:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
