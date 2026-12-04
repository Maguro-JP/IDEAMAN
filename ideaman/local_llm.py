"""ローカル LLM（Ollama 互換の HTTP API）と話す。

手元のサーバーで動く模型を使うためのもの。どの AI を使うかの選択は
`llm` が持つ。ここは Ollama と話すだけ。

- 依存は標準ライブラリの `urllib` だけ。新しい依存は足さない
- `IDEAMAN_LOCAL_URL` でサーバーの場所（既定 http://localhost:11434）
- `IDEAMAN_LOCAL_MODEL` で使う模型。未設定なら `/api/tags` で一覧を
  取って先頭のものを使う。模型が 1 つも無ければ使えない
- サーバーが動いていないときは、例外ではなく None を返す。
  **動いていないせいで壊れてはいけない**。例外はここで飲み込む

Ollama の API:

- GET /api/tags → `{"models": [{"name": "...", ...}]}`
- POST /api/chat → `{"model": ..., "messages": [...], "stream": false,
  "options": {"num_predict": N}}` → `{"message": {"content": "..."}}`
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable

log = logging.getLogger(__name__)

#: 既定のサーバーの場所。Ollama の既定。
DEFAULT_BASE_URL = "http://localhost:11434"

#: 模型の一覧を取るときの待ち時間の上限（秒）。ここで長く待っても仕方ない。
TAGS_TIMEOUT = 5.0

#: 文章を頼むときの待ち時間の上限（秒）。手元の模型は遅いことがある。
CHAT_TIMEOUT = 120.0

#: 1 回の仕上げで頼む量の上限。
MAX_TOKENS = 512

#: 要求の形。`request` を差し替えると、ネットワークに出ずに動く。
Request = Callable[[str, str, bytes | None, float], bytes]


def default_base_url() -> str:
    """サーバーの場所。`IDEAMAN_LOCAL_URL` で変える。"""
    return os.environ.get("IDEAMAN_LOCAL_URL", DEFAULT_BASE_URL).rstrip("/")


def configured_model() -> str | None:
    """使う模型。`IDEAMAN_LOCAL_MODEL` で指定する。未設定なら None。"""
    return os.environ.get("IDEAMAN_LOCAL_MODEL") or None


def _default_request(method: str, url: str, body: bytes | None, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, data=body, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


class LocalLLM:
    """Ollama 互換の HTTP API と話す。依存は標準ライブラリだけ。"""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        *,
        request: Request | None = None,
    ) -> None:
        self.base_url = (base_url or default_base_url()).rstrip("/")
        self._model = model if model is not None else configured_model()
        self._request = request or _default_request
        #: `/api/tags` の結果の控え。成功したものだけ残す。
        self._models: list[str] | None = None

    def _get(self, path: str, timeout: float) -> dict | None:
        """JSON を 1 回取る。取れなければ None（例外はここで飲み込む）。"""
        try:
            body = self._request("GET", f"{self.base_url}{path}", None, timeout)
            data = json.loads(body)
        except Exception:
            log.warning("ローカル LLM に繋がらなかった: %s%s", self.base_url, path, exc_info=True)
            return None
        return data if isinstance(data, dict) else None

    def models(self) -> list[str]:
        """サーバーにある模型の一覧。取れなければ空。成功した結果は控える。"""
        if self._models is None:
            data = self._get("/api/tags", TAGS_TIMEOUT)
            names = []
            if data is not None:
                for entry in data.get("models") or []:
                    name = entry.get("name") if isinstance(entry, dict) else None
                    if name:
                        names.append(name)
                self._models = names
            else:
                # 失敗は控えない。サーバーはあとから起きることがある。
                return []
        return self._models

    def model(self) -> str | None:
        """使う模型。指定があればそれ、無ければ一覧の先頭。"""
        if self._model:
            return self._model
        models = self.models()
        return models[0] if models else None

    def available(self) -> bool:
        """サーバーに繋がり、使える模型があるか。"""
        if self._model:
            return self._model in self.models()
        return bool(self.models())

    def complete(
        self,
        system: str,
        prompt: str,
        *,
        max_tokens: int = MAX_TOKENS,
        thinking: str = "default",
        timeout: float | None = None,
    ) -> str | None:
        """1 回だけ文章を頼む。取れなければ None（呼び出し側は素の文を使う）。

        `thinking="disabled"` のときは、思考を切るようサーバーにも伝える
        （Ollama の `think: false`。自前ランナーの `enable_thinking: False`
        と同じ役目）。**窓口（`llm`）から渡っていなかった**ため、選別など
        思考が要らない呼び出しでも、思考型の模型は上限いっぱい考えて
        本文が空になりえた。既定（`default`）では何も足さない——従来の
        要求とバイト単位で同じにする。

        `timeout` は 1 回の要求で待つ上限（秒）。渡さなければ
        `CHAT_TIMEOUT` の既定。締め切りのある経路（朝配信）は必ず渡す。
        """
        model = self.model()
        if model is None:
            return None
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        if thinking == "disabled":
            payload["think"] = False
        try:
            body = self._request(
                "POST",
                f"{self.base_url}/api/chat",
                json.dumps(payload).encode("utf-8"),
                timeout if timeout is not None else CHAT_TIMEOUT,
            )
            data = json.loads(body)
        except Exception:
            log.warning("ローカル LLM に繋がらなかったため素の文を使います", exc_info=True)
            return None
        message = data.get("message") if isinstance(data, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        return content.strip() if isinstance(content, str) and content.strip() else None

    def check(self) -> dict:
        """使えるかどうかの確認。CLI の `ideaman llm` が読む。"""
        data = self._get("/api/tags", TAGS_TIMEOUT)
        if data is None:
            return {
                "available": False,
                "model": self._model,
                "detail": "サーバーに繋がらない",
            }
        names = [
            entry.get("name")
            for entry in data.get("models") or []
            if isinstance(entry, dict) and entry.get("name")
        ]
        if self._model:
            if self._model in names:
                return {
                    "available": True,
                    "model": self._model,
                    "detail": f"模型 {self._model} を使う",
                }
            return {
                "available": False,
                "model": self._model,
                "detail": f"模型 {self._model} が無い（あるのは {', '.join(names) or '無し'}）",
            }
        if names:
            return {
                "available": True,
                "model": names[0],
                "detail": f"模型 {names[0]} を使う",
            }
        return {"available": False, "model": None, "detail": "模型が 1 つも無い"}
