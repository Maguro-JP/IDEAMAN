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

import inspect
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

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
    scoped = _SCOPED.get()
    if scoped is not None and scoped != CONFIGURED:
        # 考えている途中で持ち主が閉じたら、そこで止める。ほかの AI に回すと、
        # 持ち主の違う AI に材料が送られる。
        return scoped if scoped in BACKENDS else "off"
    if scoped != CONFIGURED and _ONLY is not None and _ONLY in BACKENDS:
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
    system: str, prompt: str, *, max_tokens: int, thinking: str, timeout: float | None = None
) -> str | None:
    """Claude に 1 回だけ文章を頼む。取れなければ None。"""
    if not _anthropic_available():
        return None
    try:
        import anthropic

        client = (
            anthropic.Anthropic(api_key=anthropic_key(), timeout=timeout)
            if timeout is not None
            else anthropic.Anthropic(api_key=anthropic_key())
        )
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
    system: str, prompt: str, *, max_tokens: int, thinking: str, timeout: float | None = None
) -> str | None:
    """手元に 1 回だけ文章を頼む。自前ランナーを第一にし、無ければ
    Ollama 互換サーバー。取れなければ None。"""
    kwargs: dict = {"max_tokens": max_tokens, "thinking": thinking}
    if timeout is not None:
        kwargs["timeout"] = timeout
    text = runner.LocalRunner().complete(system, prompt, **kwargs)
    if text is not None:
        return text
    return local_llm.LocalLLM().complete(system, prompt, **kwargs)


def _local_available() -> bool:
    """手元が使えるか。自前ランナーか、Ollama 互換サーバーのどちらか。"""
    return runner.LocalRunner().available() or local_llm.LocalLLM().available()


#: 名前 -> バックエンド。`complete(system, prompt, max_tokens=..., thinking=...)`
#: で文章を頼み、取れなければ None を返す。`available()` で使えるかを見る。
#: 締め切りのある呼び出しでは `timeout=...` も渡るので、受ける側は
#: 任意引数として持っておくこと（窓口は、受けない形のバックエンドには
#: 渡さない）。新しい AI はここに 1 行足す。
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

#: `scoped` に渡すと、`use_only` を見ずに、設定（環境変数）で選ぶ。
CONFIGURED = ""

#: いまの呼び出しの間だけ使う AI の名前（`scoped`）。`_ONLY` より優先する。
_SCOPED: ContextVar[str | None] = ContextVar("ideaman_llm_scoped", default=None)


def use_only(name: str | None) -> None:
    """登録した AI だけを使う（None で元に戻す）。

    ほかの道具に組み込まれて動くとき、模型を持っているのは組み込み先。
    こちらが勝手に別の推論サーバーを立てると、組み込み先の記憶を食う。
    環境変数より優先する。
    """
    global _ONLY
    _ONLY = name


def only() -> str | None:
    """`use_only` で選ばれている AI の名前。選ばれていなければ None。"""
    return _ONLY


@contextmanager
def scoped(name: str | None) -> Iterator[None]:
    """この中の呼び出しだけ、登録した AI を使う（None なら何も変えない）。

    `Ideaman` を 2 つ持つ道具では、`use_only` だけだと最後に作ったほうの AI が
    両方に使われる。呼び出しごとに、持ち主の AI を指す。
    """
    token = _SCOPED.set(name) if name is not None else None
    try:
        yield
    finally:
        if token is not None:
            _SCOPED.reset(token)


def unregister(name: str) -> None:
    """足した AI の窓口を外す。`use_only` がそれを指していれば戻す。"""
    BACKENDS.pop(name, None)
    if name == _ONLY:
        use_only(None)


def available() -> bool:
    """選ばれた AI のうち、使えるものがあるか。"""
    return any(BACKENDS[name]["available"]() for name in _order() if name in BACKENDS)


def _accepts_timeout(fn) -> bool:
    """そのバックエンドが `timeout` を引数として受けるか。

    登録されただけの AI や API の窓口は `timeout` を知らないことがある。
    知らない形のところへ渡すと TypeError で落ちるので、渡す前に形を見る。
    """
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "timeout" in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


def complete(
    system: str,
    prompt: str,
    *,
    max_tokens: int = MAX_TOKENS,
    thinking: str = "default",
    timeout: float | None = None,
) -> str | None:
    """選ばれた AI に 1 回だけ文章を頼む。取れなければ None。

    `thinking` は `default`（思考を残す）か `disabled`（思考を切る）。
    選別では番号だけが要るので切る。仕上げでは切らない（タグが漏れると
    そのまま表に出るため）。

    `timeout` は 1 回の要求で待つ上限（秒）。渡さなければ各バックエンドの
    既定のまま。**朝配信のような締め切りのある経路は必ず渡す**——既定の
    上限（自前ランナーで 600 秒）のまま空応答や時間切れを重ねると、
    配信枠そのものが吹き飛ぶ。`timeout` を受けない形のバックエンドには
    渡さない（そのバックエンドでは上限なしになる）。
    """
    for name in _order():
        backend = BACKENDS.get(name)
        if backend is None:
            continue
        kwargs: dict = {"max_tokens": max_tokens, "thinking": thinking}
        if timeout is not None and _accepts_timeout(backend["complete"]):
            kwargs["timeout"] = timeout
        try:
            text = backend["complete"](system, prompt, **kwargs)
        except Exception:
            # 1 つの AI が落ちても、窓口ごと落とさない。次の AI を試す。
            log.warning("AI の窓口 %s が落ちました。次を試します", name, exc_info=True)
            continue
        if text is not None:
            return text
    return None


# ---------------------------------------------------------------------------
# 空応答の扱い（共通の決まり）
# ---------------------------------------------------------------------------

#: 空とみなす返事の短さ。本文がこれ以下なら、文章として使えない。
EMPTY_MAX_CHARS = 1

#: 空だったときに頼み直す回数の既定。最初の 1 回と合わせて最大 2 回。
DEFAULT_TRIES = 2

#: 頼み直しで量を絞るときの下限。これより少なくはしない。
MIN_RETRY_TOKENS = 64


def is_empty(text: str | None) -> bool:
    """返事が「空」かどうか。None・空白だけ・極端に短い（1 字以下）。

    思考型の模型は、上限の文字数を全部思考に使って本文が空で返ることが
    ある。本文が取れなかったことは、失敗と同じく「使えない返事」として
    扱う。バックエンドは空を None に寄せて返す約束だが、空白だけや
    1 字だけの返事が紛れることもあるので、判定はここに一本化する。
    """
    if text is None:
        return True
    return len(text.strip()) <= EMPTY_MAX_CHARS


def complete_bounded(
    system: str,
    prompt: str,
    *,
    max_tokens: int = MAX_TOKENS,
    thinking: str = "default",
    tries: int = DEFAULT_TRIES,
    timeout: float | None = None,
) -> str | None:
    """空応答の決まり付きで文章を頼む。締め切りのある経路はここを通す。

    - 空（`is_empty`）が返ったら、**短く頼み直す**: 思考を切り、量を
      半分にして、もう一度だけ頼む。思考に文字数を使い切って空になる
      のが空応答の主因なので、頼み直しはその原因を外す形にする
    - 頼み直しは `tries` 回までで打ち切る。無制限に重ねない
    - 1 回の要求には `timeout` の上限を付ける
    - 全部空だったら None。呼び出し側は「LLM では作れなかった」として
      扱う（型文で埋めるかどうかは呼び出し側の判断）
    """
    tokens = max_tokens
    mode = thinking
    for attempt in range(max(1, tries)):
        text = complete(
            system, prompt, max_tokens=tokens, thinking=mode, timeout=timeout
        )
        if not is_empty(text):
            return text
        if attempt + 1 < max(1, tries):
            log.info("返事が空だったため、思考を切って短く頼み直す")
            mode = "disabled"
            tokens = max(MIN_RETRY_TOKENS, tokens // 2)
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
