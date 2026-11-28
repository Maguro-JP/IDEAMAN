"""API で呼ぶ AI の窓口。依存は標準ライブラリだけ。

OpenAI 互換の chat completions（`<場所>/chat/completions`）と話す。
OpenAI、Gemini の互換の口、Groq、OpenRouter、自分で立てた AI サーバーなど、
この形を話す相手ならどれでも使える。設定は環境変数 3 つ:

    IDEAMAN_API_URL    場所（例: https://api.openai.com/v1）
    IDEAMAN_API_KEY    鍵
    IDEAMAN_API_MODEL  モデルの名前

**鍵はログにも状態の表示にも出さない。** 出すのは「設定してあるか」だけ。
鍵を平文で送らないよう、場所は https に限る（手元の 127.0.0.1 / localhost
だけは http を許す）。
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import urlparse

log = logging.getLogger(__name__)

#: 1 回の返事を待つ上限（秒）。
TIMEOUT = 60.0

Request = Callable[[str, bytes, dict[str, str], float], bytes]


def _default_request(url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def settings() -> tuple[str, str, str]:
    """`(場所, 鍵, モデル)`。無いものは空文字。"""
    env = os.environ
    return (
        env.get("IDEAMAN_API_URL", "").strip().rstrip("/"),
        env.get("IDEAMAN_API_KEY", "").strip(),
        env.get("IDEAMAN_API_MODEL", "").strip(),
    )


def problem() -> str | None:
    """使えない理由。使えるなら None。鍵の中身には触れない。"""
    url, key, model = settings()
    missing = [
        name
        for name, value in (
            ("IDEAMAN_API_URL", url),
            ("IDEAMAN_API_KEY", key),
            ("IDEAMAN_API_MODEL", model),
        )
        if not value
    ]
    if len(missing) == 3:
        return "設定していません"
    if missing:
        return f"{'、'.join(missing)} がありません"
    parsed = urlparse(url)
    local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        return "IDEAMAN_API_URL は https:// で始めます（鍵を平文で送らないため）"
    try:
        key.encode("ascii")
    except UnicodeEncodeError:
        return "IDEAMAN_API_KEY に ASCII でない文字があります"
    return None


def available() -> bool:
    return problem() is None


def complete(
    system: str,
    prompt: str,
    *,
    max_tokens: int = 512,
    thinking: str = "default",
    request: Request | None = None,
) -> str | None:
    """1 回だけ文章を頼む。取れなければ None（呼び出し側は素の文を使う）。"""
    if not available():
        return None
    url, key, model = settings()
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    try:
        body = (request or _default_request)(
            f"{url}/chat/completions", json.dumps(payload).encode("utf-8"), headers, TIMEOUT
        )
        data = json.loads(body)
        text = data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        # 本文には相手の説明が入るが、こちらの鍵が写っていることがある。出さない。
        log.warning("llm: API が HTTP %s を返した（%s）", exc.code, url)
        return None
    except Exception as exc:
        log.warning("llm: API に頼めなかった（%s: %s）", url, type(exc).__name__)
        return None
    return text.strip() or None if isinstance(text, str) else None


def status() -> dict[str, str | bool]:
    """状態の表示用。鍵は「あるか」だけ。"""
    url, key, model = settings()
    return {
        "url": url,
        "model": model,
        "key": bool(key),
        "detail": problem() or "設定してあります",
    }
