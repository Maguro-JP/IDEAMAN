"""任意の LLM 仕上げ。

組み合わせエンジンが作った種はときに硬い。LLM に一度だけ通して自然な
日本語にする。どの AI を使うかは `llm` が決める（既定はローカル LLM を
第一にし、動いていなければ Anthropic、無ければオフライン）。キーが無い・
サーバーが動いていない・API が失敗した場合はテンプレート出力をそのまま
返す。**ここで例外を投げてはいけない。**
"""

from __future__ import annotations

import logging
import os

from .. import llm
from .combinator import IdeaSeed

log = logging.getLogger(__name__)

#: 仕上げで 1 回の要求に待つ上限（秒）。`IDEAMAN_POLISH_TIMEOUT` で変える。
#:
#: **上限なし（窓口の既定は自前ランナーで 600 秒）のままでは、朝配信で
#: 仕上げが時間切れになり、素の型文がそのまま届いていた**（2026-12-02
#: 朝の配信で実際に起きた）。仕上げは 1〜2 文の短い頼みなので、
#: この上限で十分に返る。上限を過ぎたら空と同じく「作れなかった」
#: として扱い、頼み直しと代替（`service._close_chain`）に回す。
def _polish_timeout() -> float:
    try:
        return float(os.environ.get("IDEAMAN_POLISH_TIMEOUT", "150"))
    except ValueError:
        return 150.0

SYSTEM = """\
あなたはアイデアの種を短い日本語に整える編集者です。ユーザーの質問に答える\
アシスタントではありません。

守ること:
- 与えられた素材の語をすべて活かす。新しい題材を持ち込まない。
- 出力は1〜2文。前置き・解説・箇条書き・鉤括弧は禁止。
- 説明しない。断定して終わる。読み手が自分で考える余白を残す。
- 元の文の語調（お告げ／提案／問い）を保つ。
整えた文だけを出力してください。"""


def _prompt(seed: IdeaSeed, text: str) -> str:
    slots = "\n".join(f"- {k}: {v}" for k, v in seed.slots.items())
    return (
        f"素材:\n{slots}\n\n語調: {seed.tone}\n気分: {seed.mood}\n\n"
        f"整える前の文:\n{text}"
    )


def is_available() -> bool:
    """LLM 仕上げが使える状態かどうか。選ばれた AI のうち 1 つでも動いていれば。"""
    return llm.available()


#: 仕上がりが元の何倍までなら受け入れるか。
#: 「1〜2文」と指示しているので、大きく超えたら前置きや解説が混ざっている。
MAX_GROWTH = 2.5

#: 混ざっていたら捨てる印。タグの漏れ、箇条書き、前置き。
_SUSPICIOUS = ("<thinking", "</thinking", "<", "```", "- ", "* ", "1. ")


def usable(refined: str, original: str) -> bool:
    """仕上がりをそのままアイデアとして出してよいか。

    **ここを通った文字列は、そのままユーザーの目に入る。** モデルが前置きを
    付けたり、思考のタグを漏らしたり、箇条書きにしたりしたら、素の文章の
    ほうがまだよい。判定できないものは受け入れない側に倒す。
    """
    refined = refined.strip()
    if not refined:
        return False
    if len(refined) > max(len(original) * MAX_GROWTH, 40):
        return False
    if any(mark in refined for mark in _SUSPICIOUS):
        return False
    # 1〜2文と指示している。句点が多すぎるなら説明が始まっている。
    return refined.count("。") <= 3


def refine(seed: IdeaSeed, text: str) -> tuple[str, str]:
    """種と素の文章を受け取り、`(文章, source)` を返す。

    `source` は `llm`（磨いた）か `engine`（そのまま）。失敗時は必ず後者。

    頼み方は窓口の空応答の決まり（`llm.complete_bounded`）を通す:
    空が返ったら思考を切って短く頼み直し、1 回の要求には
    `_polish_timeout()` の上限を付ける。それでも磨けなければ
    `engine` を返し、呼び出し側（`service._close_chain`）が
    型文のまま出さずに済む代替に回す。
    """
    refined = llm.complete_bounded(
        SYSTEM, _prompt(seed, text), timeout=_polish_timeout()
    )
    if refined is not None and usable(refined, text):
        return refined, "llm"
    return text, "engine"
