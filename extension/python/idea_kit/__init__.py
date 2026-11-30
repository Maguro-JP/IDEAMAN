"""idea_kit — 自作ツールの中に入れる、アイデアの機能（Python 版）。

**ツールの中に丸ごと置く部品です。** IDEAMAN を別に動かす必要も、ほかの
パッケージを入れる必要もありません（標準ライブラリだけ）。AI はそのツールが
持っているローカル LLM を `complete(system, prompt) -> str | None` で渡します。

    from vendor.idea_kit import Ideas

    from vendor.idea_kit import connectors

    # ローカル LLM はツールの中。サーバー（Claude など）は外なので、口からつなぐ。
    ai = connectors.first(connectors.local(my_local_llm), connectors.anthropic())
    ideas = Ideas("data/ideas.json", complete=ai)
    ideas.set_theme("予約の流れを直す", ["通知", "締切", "在庫"])
    ideas.learn_from([開いているコードやメモ])     # 語を自分で覚える
    ideas.refresh(["https://example.com/feed.xml"])  # 外に出るのはこの部品（LLM ではない）
    idea = ideas.think()                            # その場でローカル LLM に考えさせる
    ideas.rate(idea["id"], 1)

TypeScript 版（`extension/src`）と同じ手順・同じ語彙です。語彙は `lexicon.json`。
"""

from . import connectors
from .kit import Ideas, keywords, parse_feed
from .think import think

__all__ = ["Ideas", "connectors", "keywords", "parse_feed", "think"]
__version__ = "0.1.0"
