"""AI のつなぎ方。2 種類に分けて扱う。

- ローカル LLM（`local`）: ツールの中にある。ツールが持っている関数をそのまま渡す。
  **外には出ない。** フィードなど外の情報は、この部品（`Ideas.refresh`）が取って渡す
- サーバー（`anthropic`、`openai_compatible`）: 外にある。ここで用意した口からつなぐ。
  Claude も、自分で立てる AI サーバーも同じ口の形

`first(local, server)` で、ローカルを先に試し、答えが無いときだけサーバーに頼む。
標準ライブラリだけ。鍵は環境変数（`IDEAMAN_ANTHROPIC_API_KEY`、無ければ `ANTHROPIC_API_KEY`）。
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Callable
from urllib.parse import urlparse

Complete = Callable[[str, str], "str | None"]


def local(fn: Callable[[str, str], str | None]) -> Complete:
    """ツールの中のローカル LLM。落ちても None を返すだけにする。"""

    def call(system: str, prompt: str) -> str | None:
        try:
            text = fn(system, prompt)
        except Exception:
            return None
        return text.strip() or None if isinstance(text, str) else None

    return call


def _post(url: str, body: dict, headers: dict[str, str], timeout: float) -> dict:
    parsed = urlparse(url)
    if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("サーバーは https:// でつなぎます（鍵を平文で送らない）")
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"content-type": "application/json", **headers},
    )
    with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 https か手元だけ
        return json.loads(res.read())


#: 鍵を読む環境変数の名前。前から順に見る。組み込み先は自分の名前を先頭に足せる
#: （例: `KEY_NAMES.insert(0, "MYTOOL_ANTHROPIC_API_KEY")`）。
#: **クラウドのセッションには `ANTHROPIC_API_KEY` という名前の変数が届かない**ので、
#: ツールの名前を前に付けた名前を先に見る。
KEY_NAMES = ["IDEAMAN_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"]


def env_key() -> str:
    for name in KEY_NAMES:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def anthropic(
    api_key: str | None = None,
    *,
    model: str | None = None,
    base_url: str = "https://api.anthropic.com",
    max_tokens: int = 512,
    timeout: float = 60.0,
) -> Complete | None:
    """Claude API（Messages API）。鍵が無ければ None（つながない）。"""
    key = api_key or env_key()
    if not key:
        return None
    model = model or os.environ.get("IDEAMAN_ANTHROPIC_MODEL") or "claude-opus-5"

    def call(system: str, prompt: str) -> str | None:
        try:
            data = _post(
                f"{base_url.rstrip('/')}/v1/messages",
                {"model": model, "max_tokens": max_tokens, "system": system,
                 "messages": [{"role": "user", "content": prompt}]},
                {"x-api-key": key, "anthropic-version": "2023-06-01"},
                timeout,
            )
        except Exception:
            return None  # 失敗の本文は読まない（鍵が写ることがある）
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        return text.strip() or None

    return call


def openai_compatible(
    base_url: str, model: str, *, api_key: str = "", max_tokens: int = 512, timeout: float = 60.0
) -> Complete:
    """OpenAI 互換の chat completions を話すサーバー（自分で立てた AI サーバーなど）。"""

    def call(system: str, prompt: str) -> str | None:
        headers = {"authorization": f"Bearer {api_key}"} if api_key else {}
        try:
            data = _post(
                f"{base_url.rstrip('/')}/chat/completions",
                {"model": model, "max_tokens": max_tokens,
                 "messages": [{"role": "system", "content": system},
                              {"role": "user", "content": prompt}]},
                headers, timeout,
            )
            text = data["choices"][0]["message"]["content"]
        except Exception:
            return None
        return text.strip() or None if isinstance(text, str) else None

    return call


def first(*connectors: Complete | None) -> Complete | None:
    """前から順に試し、答えが返ったものを使う。並べるのは ローカル → サーバー の順。"""
    chain = [c for c in connectors if c is not None]
    if not chain:
        return None

    def call(system: str, prompt: str) -> str | None:
        for c in chain:
            try:
                text = c(system, prompt)
            except Exception:
                continue  # 次の口へ（TypeScript 版と同じ）
            if text:
                return text
        return None

    return call
