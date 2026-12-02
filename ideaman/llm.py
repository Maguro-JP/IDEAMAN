"""LLM の窓口。どの AI を使うかはここで切り替える。

IDEAMAN はアイデアを作る基盤ツールで、特定の AI に依存しない。
仕上げ（`refiner`）も選別（`curator`）も、ここを通して AI に頼む。
どの AI を使っても同じ形でアイデアが作れる。

- `IDEAMAN_LLM` で選ぶ: `auto`（既定）/ `local` / `api` / `anthropic` / `off`
- `auto` はローカル LLM を第一にし、動いていなければ API（`api_llm`）、Anthropic、
  それも無ければオフラインの型に落ちる
- `local` は手元のサーバーだけを見る。動いていなければオフラインに落ちる
  （Anthropic には回さない）
- `off` は LLM を使わない

新しい AI を足すときは、ここに `available` と `complete` を持つ
バックエンドを 1 つ足すだけ。呼び出し側は変わらない。

ローカルの実体は、自前ランナー（`runner`。GGUF を直接読み、推論
サーバーを自前で立てる）を第一にし、無ければ Ollama 互換のサーバー
（`local_llm`）を見る。外の道具のサーバーが無くても、自前の模型と
実行ファイルがあればローカルで作れる。
"""

from __future__ import annotations

import logging
import os

from . import api_llm, local_llm, runner

log = logging.getLogger(__name__)

#: Anthropic で使うモデルの既定。`IDEAMAN_ANTHROPIC_MODEL` で変えられる。
ANTHROPIC_MODEL = "claude-opus-5"


def anthropic_key() -> str:
    """Claude API の鍵。`IDEAMAN_ANTHROPIC_API_KEY` を先に見る。

    **クラウドのセッションには `ANTHROPIC_API_KEY` という名前の変数が届かない**
    （環境に保存しても、シェルには渡されない。FX が `TRENDFX_ANTHROPIC_API_KEY`
    を使っているのと同じ理由）。手元では `ANTHROPIC_API_KEY` でも動く。
    """
    return (
        os.environ.get("IDEAMAN_ANTHROPIC_API_KEY", "").strip()
        or os.environ.get("ANTHROPIC_API_KEY", "").strip()
    )


def anthropic_model() -> str:
    return os.environ.get("IDEAMAN_ANTHROPIC_MODEL", "").strip() or ANTHROPIC_MODEL


def anthropic_problem() -> str | None:
    """Claude が使えない理由。使えるなら None。鍵の中身には触れない。

    **鍵を入れたのに動かない、を黙って起こさない。** 鍵はあるのに
    パッケージが無いときは、そう言う。
    """
    if not anthropic_key():
        return "IDEAMAN_ANTHROPIC_API_KEY がありません"
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return (
            "鍵はありますが、anthropic が入っていません: "
            'pip install "ideaman[llm]"'
        )
    return None

#: 1 回の仕上げで頼む量の上限。
MAX_TOKENS = 512


def provider() -> str:
    """使う AI。`IDEAMAN_LLM` で切り替える。

    - `auto`（既定）: ローカル LLM を第一にし、動いていなければ
      Anthropic、無ければオフライン
    - `local`: 手元のサーバーだけ
    - `anthropic`: Claude だけ
    - `off`: LLM を使わない
    - 登録したほかの AI の名前: その AI だけ

    知らない値は既定と同じにする。
    """
    if _ONLY is not None and _ONLY in BACKENDS:
        return _ONLY
    raw = os.environ.get("IDEAMAN_LLM", "auto").strip().lower()
    if raw in ("auto", "local", "api", "anthropic", "off"):
        return raw
    if raw in BACKENDS:
        return raw
    return "auto"


def _order() -> list[str]:
    """試す順番。`provider()` の値から決める。"""
    selected = provider()
    if selected == "off":
        return []
    if selected == "auto":
        # ローカルを第一にし、動いていなければ Anthropic。
        # 手元に無ければ、設定してある API（`IDEAMAN_API_*`）、次に Anthropic。
        return ["local", "api", "anthropic"]
    return [selected]


def _anthropic_available() -> bool:
    """Anthropic が使える状態か（キーと SDK）。"""
    if not anthropic_key():
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _anthropic_complete(
    system: str, prompt: str, *, max_tokens: int, thinking: str
) -> str | None:
    """Claude に 1 回だけ文章を頼む。取れなければ None。"""
    if not _anthropic_available():
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=anthropic_key())
        kwargs: dict = {
            "model": anthropic_model(),
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        if thinking == "disabled":
            kwargs["thinking"] = {"type": "disabled"}
        else:
            # 思考は切らない。**thinking を disabled にすると、
            # `<thinking>` タグが応答に漏れることがある。** ここは返ってきた
            # 文字列をそのままアイデア本文にするので、漏れるとそのまま表に出る。
            # 思考を残したまま effort を下げれば、それを避けつつ費用も下がる。
            kwargs["output_config"] = {"effort": "low"}
        response = client.messages.create(**kwargs)
        if response.stop_reason == "refusal":
            log.warning("llm: モデルが応答を拒否した")
            return None
        text = "".join(
            block.text for block in response.content if block.type == "text"
        ).strip()
        return text or None
    except Exception:
        log.warning("llm: Anthropic に頼めなかった", exc_info=True)
        return None


def _local_complete(
    system: str, prompt: str, *, max_tokens: int, thinking: str
) -> str | None:
    """手元に 1 回だけ文章を頼む。自前ランナーを第一にし、無ければ
    Ollama 互換サーバー。取れなければ None。"""
    text = runner.LocalRunner().complete(
        system, prompt, max_tokens=max_tokens, thinking=thinking
    )
    if text is not None:
        return text
    return local_llm.LocalLLM().complete(
        system, prompt, max_tokens=max_tokens, thinking=thinking
    )


def _local_available() -> bool:
    """手元が使えるか。自前ランナーか、Ollama 互換サーバーのどちらか。"""
    return runner.LocalRunner().available() or local_llm.LocalLLM().available()


#: 名前 -> バックエンド。`complete(system, prompt, max_tokens=..., thinking=...)`
#: で文章を頼み、取れなければ None を返す。`available()` で使えるかを見る。
#: 新しい AI はここに 1 行足す。
BACKENDS: dict[str, dict] = {
    "local": {
        "available": _local_available,
        "complete": _local_complete,
    },
    "api": {
        "available": api_llm.available,
        "complete": api_llm.complete,
    },
    "anthropic": {
        "available": _anthropic_available,
        "complete": _anthropic_complete,
    },
}


def register(name: str, *, available, complete) -> None:
    """新しい AI の窓口を足す。`available` は使えるかの関数、
    `complete` は文章を頼む関数（`system, prompt, max_tokens=..., thinking=...`）。"""
    BACKENDS[name] = {"available": available, "complete": complete}


#: 組み込み先が自分の AI を渡したとき、その名前。これがある間は、ほかの AI を見ない。
_ONLY: str | None = None


def use_only(name: str | None) -> None:
    """登録した AI だけを使う（None で元に戻す）。

    ほかの道具に組み込まれて動くとき、模型を持っているのは組み込み先。
    こちらが勝手に別の推論サーバーを立てると、組み込み先の記憶を食う。
    環境変数より優先する。
    """
    global _ONLY
    _ONLY = name


def unregister(name: str) -> None:
    """足した AI の窓口を外す。`use_only` がそれを指していれば戻す。"""
    BACKENDS.pop(name, None)
    if name == _ONLY:
        use_only(None)


def available() -> bool:
    """選ばれた AI のうち、使えるものがあるか。"""
    return any(BACKENDS[name]["available"]() for name in _order() if name in BACKENDS)


def complete(
    system: str,
    prompt: str,
    *,
    max_tokens: int = MAX_TOKENS,
    thinking: str = "default",
) -> str | None:
    """選ばれた AI に 1 回だけ文章を頼む。取れなければ None。

    `thinking` は `default`（思考を残す）か `disabled`（思考を切る）。
    選別では番号だけが要るので切る。仕上げでは切らない（タグが漏れると
    そのまま表に出るため）。
    """
    for name in _order():
        backend = BACKENDS.get(name)
        if backend is None:
            continue
        text = backend["complete"](
            system, prompt, max_tokens=max_tokens, thinking=thinking
        )
        if text is not None:
            return text
    return None


def status() -> dict:
    """選ばれた AI と、各バックエンドの状態。CLI の `ideaman llm` が読む。"""
    return {
        "provider": provider(),
        "backends": {
            name: BACKENDS[name]["available"]()
            for name in ("local", "api", "anthropic")
            if name in BACKENDS
        },
        "local": local_llm.LocalLLM().check(),
        "api": api_llm.status(),
        "anthropic": {
            "model": anthropic_model(),
            "detail": anthropic_problem() or "設定してあります",
        },
        "runner": runner.LocalRunner().check(),
    }
