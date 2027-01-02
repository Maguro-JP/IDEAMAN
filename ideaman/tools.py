"""外から呼べる道具。MCP の SDK がある口と、無い口の両方がここを使う。

道具の中身（何を受け取り、何を返すか）を 1 か所に置く。SDK 版
（`mcp_server.py`）と、追加依存の無い版（`port.py`）で中身が分かれると、
片方だけ直して片方が古いままになる。

どの道具も最初の引数は `store`。説明（docstring）は呼ぶ側の AI が読むので、
いつ呼ぶか・何が返るかを書く。
"""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import service
from .diversity import measure
from .store import Idea, Store

SERVER_NAME = "ideaman_mcp"

#: 一度に返す件数の上限。文脈を食い潰さないため。
MAX_LIMIT = 50


def _title(about: dict[str, str]) -> str:
    """一覧に並べるときの短い見出し。材料と側面から作る（AI は使わない）。"""
    material, aspect = about.get("material"), about.get("aspect")
    if material and aspect:
        return f"{material}の{aspect}"
    return material or about.get("from") or ""


def _as_dict(store: Store, idea: Idea) -> dict[str, Any]:
    """アイデアを相手に渡す形にする。

    内部だけの値（seed_json など）は出さない。
    """
    about = store.idea_context(idea.id)
    return {
        "id": idea.id,
        "text": idea.text,
        # 一覧に並べる短い見出しと、なぜこれが来たか（利用者のどのテーマの、
        # どの材料の話で、何とぶつけたか）。カードとして見せるためのもの。
        "title": _title(about),
        "about": about,
        "score": idea.score,
        "chain_id": idea.chain_id,
        "mode": idea.mode,
        "created_at": idea.created_at,
        # 外の世界の仕組みを使った案には出典がある。辿って確かめられる。
        "reference": idea.reference,
    }


def receive_idea(store: Store, domain: str | None = None) -> str:
    """IDEAMAN が裏で考えて溜めておいたアイデアを一つ受け取る。

    ユーザーが行き詰まっているとき、発想のきっかけを求めているとき、
    「何か面白いアイデアない?」と聞かれたときに呼ぶ。返ってくるのは
    あなた自身の推論ではなく、普段結びつかない語同士を衝突させて
    作られた外部の視点。あなたの考えと並べて使うとよい。

    一度受け取ったアイデアは既読になり、次は別のものが出る。

    Args:
        domain: 分野を絞りたい場合のタグ（例: "city", "nature", "memory"）。
            省略すると分野を問わない。

    Returns:
        JSON 文字列。`{"id": int, "text": str, "title": str,
        "about": {"theme", "material", "aspect", "from"}, "score": int,
        "chain_id": int, "mode": "associate"|"wander", "created_at": str}`。
        `mode` が `associate` なら、それは直前の考えから連想して
        生まれたもの（`ideaman_follow_chain` で流れを辿れる）。
    """
    idea = service.receive_idea(store, domain=domain)
    return json.dumps(_as_dict(store, idea), ensure_ascii=False, indent=2)


def think_now(store: Store, drafts: int = 4) -> str:
    """いま、その場で考えさせて 1 つ受け取る（ローカル LLM が第一）。

    `ideaman_receive_idea` は裏で溜めた案を渡す。こちらは、テーマの材料と
    取ってきた外の話を使って、その場でローカル LLM に「案／根拠／最初の一手」を
    書かせ、検品して 1 本を選ぶ。時間がかかる（案の数 + 2 回 AI を呼ぶ）。
    AI が無いときは、型のままの案を返す。

    Args:
        drafts: 考える案の数。1〜8。多いほど良い案が残りやすいが遅い。

    Returns:
        JSON 文字列。`ideaman_receive_idea` と同じ形に、`why`（根拠）、
        `first_step`（最初の一手）、`thought`（考えた跡。捨てた理由つき）が付く。
    """
    idea, thought = service.think_idea(store, drafts=max(1, min(drafts, 8)))
    out = _as_dict(store, idea)
    out["why"] = thought.why
    out["first_step"] = thought.first_step
    out["thought"] = [
        {"sketch": d.sketch, "idea": d.idea, "rejected": d.rejected} for d in thought.drafts
    ]
    return json.dumps(out, ensure_ascii=False, indent=2)


def browse_ideas(store: Store, query: str | None = None, limit: int = 20) -> str:
    """これまでに生まれたアイデアを見渡す。

    特定の話題に関係しそうな発想を探すときに使う。`query` を省くと
    評価の高いものから返るので、「これまでで良かったアイデアは?」と
    聞かれたときにも使える。

    `ideaman_receive_idea` との違い: こちらは在庫を消費せず、既に
    表に出たものも含めて検索する。

    Args:
        query: 本文に含まれる語で絞る（例: "地図", "待ち時間"）。
            省略すると評価の高い順。
        limit: 返す件数。1〜50。

    Returns:
        JSON 文字列。`{"count": int, "ideas": [...]}`。各要素は
        `ideaman_receive_idea` と同じ形。
    """
    limit = max(1, min(limit, MAX_LIMIT))
    ideas = store.search(query, limit=limit)
    return json.dumps(
        {"count": len(ideas), "ideas": [_as_dict(store, i) for i in ideas]},
        ensure_ascii=False,
        indent=2,
    )


def follow_chain(store: Store, idea_id: int) -> str:
    """そのアイデアが属する思考の連鎖を、古い順に辿る。

    IDEAMAN は一つの発想から連想を広げていくので、面白いアイデアの
    前後には関連する発想が並んでいることがある。一つ気になるものが
    あったとき、その周辺を読むために使う。

    Args:
        idea_id: 起点にするアイデアの ID。

    Returns:
        JSON 文字列。`{"chain_id": int, "count": int, "ideas": [...]}`。
        古い順に並ぶ。連鎖が1件だけなら、それは連想ではなく単発の発想
        （放浪モード）。

    Errors:
        存在しない ID を渡すと `{"error": "..."}` が返る。
    """
    try:
        chain = store.chain(idea_id)
    except KeyError:
        return json.dumps(
            {"error": f"アイデア {idea_id} は存在しません。"
                      " ideaman_browse_ideas で有効な ID を探してください。"},
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "chain_id": chain[0].chain_id if chain else None,
            "count": len(chain),
            "ideas": [_as_dict(store, i) for i in chain],
        },
        ensure_ascii=False,
        indent=2,
    )


def rate_idea(store: Store, idea_id: int, score: int, note: str | None = None) -> str:
    """アイデアに評価をつける。IDEAMAN はこれで育つ。

    会話の中でユーザーが「これは良い」「それは違う」と反応したら呼ぶ。
    評価はそのアイデアを構成していた語の重みを動かし、次に何を考えるかに
    効いてくる。**評価しないと育たない**ので、反応があったら記録すること。

    Args:
        idea_id: 評価するアイデアの ID。
        score: `1` なら良い、`-1` ならそうでもない、`0` は中立。
        note: 一言残す場合の理由（例: "この切り口は使えそう"）。

    Returns:
        JSON 文字列。更新後のアイデア（`score` は累計）。

    Errors:
        存在しない ID、または -1/0/1 以外の score で `{"error": "..."}`。
    """
    try:
        idea = store.rate(idea_id, score, note)
    except KeyError:
        return json.dumps(
            {"error": f"アイデア {idea_id} は存在しません。"},
            ensure_ascii=False,
        )
    except ValueError:
        return json.dumps(
            {"error": f"score は 1 / 0 / -1 のいずれかです（受け取った値: {score}）。"},
            ensure_ascii=False,
        )
    return json.dumps(_as_dict(store, idea), ensure_ascii=False, indent=2)


def register_theme(
    store: Store,
    name: str,
    materials: list[str] | None = None,
    note: str | None = None,
    scan_path: str | None = None,
) -> str:
    """IDEAMAN に「いま何について考えてほしいか」を教える。

    **これが有益さの入口。** テーマと材料が無いと、IDEAMAN は汎用の語を
    ぶつけただけの警句しか作れない。材料（ユーザー自身の言葉）が入ると、
    衝突の相手側がユーザーの手元の課題になり、案が着地する。

    会話の中でユーザーが取り組んでいる対象（プロジェクト、仕組み、
    制作物）が分かったら、その構成要素を材料として登録するとよい。
    同名のテーマがあれば材料が足される（重複は無視される）。

    Args:
        name: テーマ名（例: "IDEAMANを伸ばす", "店の予約フローを直す"）。
        materials: ユーザー自身の語。**普通名詞の部品名がよい**
            （例: ["通知", "語彙", "連鎖", "評価"]）。文章ではなく単語。
        note: 補足。
        scan_path: 読ませるディレクトリの絶対パス。**指定すると、そこで
            実際に使われている語を自動で材料にする。** ユーザーが作業中の
            リポジトリの場所が分かっているなら、`materials` を推測するより
            こちらのほうが正確（その人が自分で書いた語だけが採れる）。
            ユーザーが見せてよいと言った場所にだけ使うこと。

    Returns:
        JSON 文字列。`{"id": int, "name": str, "materials": [...]}`。
        `scan_path` を使った場合は `harvested` に自動で採った語が入る。
    """
    # 文字列のまま渡されると 1 文字ずつに割れ、全部が材料の検査で落ちて、
    # 材料 0 件のまま成功したように返る。
    materials = materials if materials is not None else []
    if not isinstance(materials, (list, tuple)) or not all(isinstance(m, str) for m in materials):
        return json.dumps(
            {"error": '材料は並びで渡してください（例: ["通知", "予約枠"]）。'}, ensure_ascii=False
        )
    found = []
    if scan_path:
        from pathlib import Path

        from .harvest import harvest as run_harvest
        from .harvest import initial_weights

        try:
            found = run_harvest(Path(scan_path))
        except (NotADirectoryError, OSError) as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)
    # 読めると分かってから登録する。先に登録すると、失敗と返したのにテーマが残る。
    theme = store.add_theme(name, note)
    store.add_materials(theme.id, materials or ())
    harvested = [c.term for c in found]
    if harvested:
        store.add_materials(theme.id, harvested, weights=initial_weights(found))
    return json.dumps(
        {
            **theme.to_dict(),
            "materials": store.materials(theme.id),
            "harvested": harvested,
        },
        ensure_ascii=False,
        indent=2,
    )


def list_themes(store: Store) -> str:
    """IDEAMAN がいま何について考えているかを見る。

    アイデアを受け取る前に、狙いどおりの題材が登録されているかを
    確かめるために使う。`materials` が空のテーマは、案を具体的に
    できないので、`ideaman_register_theme` で材料を足すとよい。

    Returns:
        JSON 文字列。`{"themes": [{"id", "name", "note", "active",
        "materials"}]}`。`active` が false のテーマは休んでいる。
    """
    return json.dumps(
        {
            "themes": [
                {**t.to_dict(), "materials": store.materials(t.id)}
                for t in store.themes(active_only=False)
            ]
        },
        ensure_ascii=False,
        indent=2,
    )


def stock_status(store: Store) -> str:
    """いくつ考えが溜まっているか、いま何を考えているかを見る。

    「IDEAMAN は今どうなってる?」と聞かれたときや、受け取る前に在庫を
    確かめたいときに使う。

    Returns:
        JSON 文字列:
        `stock` 未閲覧の在庫数、`mode` いまの思考モード
        (`associate` = 連想中 / `wander` = 放浪中)、
        `chain_length` 現在の連鎖の長さ、`dormant_terms` いま休眠中の語数
        （しばらく考えないようにしている題材）、`total` 総生成数、
        `themes` 登録済みテーマ数。**これが 0 なら案は汎用の警句にしか
        ならないので、`ideaman_register_theme` を勧めること。**
    """
    state = store.thought_state()
    health = measure(store, limit=200)
    return json.dumps(
        {
            "stock": store.stock_count(),
            "mode": state.mode,
            "chain_length": state.chain_length,
            "dormant_terms": health.dormant_now,
            # `health.total` は測った直近の件数で、200 で頭打ちになる。
            "total": store.idea_count(),
            "themes": len(store.themes(active_only=True)),
        },
        ensure_ascii=False,
        indent=2,
    )


@dataclass(frozen=True)
class Tool:
    """道具 1 つ。名前・表示名・読むだけか・同じ呼び出しを繰り返してよいか。"""

    name: str
    title: str
    fn: Callable[..., str]
    read_only: bool  # 何も書き換えないか
    idempotent: bool  # 同じ呼び出しを繰り返しても結果が変わらないか

    @property
    def description(self) -> str:
        return inspect.cleandoc(self.fn.__doc__ or "")

    def bound(self, store: Store) -> Callable[..., str]:
        """`store` を束ねた関数。引数の形と説明は元のまま見える。"""
        fn = self.fn
        signature = inspect.signature(fn)
        params = [p for name, p in signature.parameters.items() if name != "store"]

        @functools.wraps(fn)
        def call(*args: Any, **kwargs: Any) -> str:
            return fn(store, *args, **kwargs)

        call.__signature__ = signature.replace(parameters=params)  # type: ignore[attr-defined]
        call.__annotations__ = {k: v for k, v in fn.__annotations__.items() if k != "store"}
        del call.__wrapped__  # SDK が元の関数（store つき）を辿らないように
        return call


TOOLS: tuple[Tool, ...] = (
    Tool("ideaman_receive_idea", "溜まっている考えを一つ受け取る", receive_idea, False, False),
    Tool("ideaman_think_now", "その場で考えさせる", think_now, False, False),
    Tool("ideaman_browse_ideas", "溜まった考えを見渡す", browse_ideas, True, True),
    Tool("ideaman_follow_chain", "連鎖を辿る", follow_chain, read_only=True, idempotent=True),
    Tool("ideaman_rate_idea", "アイデアを評価する", rate_idea, read_only=False, idempotent=False),
    Tool("ideaman_register_theme", "いま取り組んでいることを登録する", register_theme, False, True),
    Tool("ideaman_list_themes", "登録されているテーマを見る", list_themes, True, True),
    Tool("ideaman_stock_status", "在庫といま考えていること", stock_status, True, True),
)
