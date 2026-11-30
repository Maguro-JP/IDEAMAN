"""`.env` から設定を読む。鍵をコマンドの履歴やコードに書かないための置き場。

読むのは、起動した場所の `.env`（`IDEAMAN_ENV_FILE` で場所を変えられる）。
決まり:

- **もう環境にある値は上書きしない。** 本番（Fly.io など）は環境変数で
  渡すので、置き忘れた `.env` がそれを書き換えてはいけない
- 読むのは IDEAMAN が使う名前だけ（`IDEAMAN_` で始まるものと下の一覧）。
  よその道具の `.env` を拾っても、関係の無い値は環境に入れない
- `.env` は `.gitignore` に入れてある。リポジトリには `.env.example` だけ置く
"""

from __future__ import annotations

import os
from pathlib import Path

#: `IDEAMAN_` で始まらないが、IDEAMAN が読む名前。
ALSO_READ = frozenset({"ANTHROPIC_API_KEY", "DISCORD_BOT_TOKEN", "DISCORD_CHANNEL_ID"})


def _wanted(name: str) -> bool:
    return name.startswith("IDEAMAN_") or name in ALSO_READ


def parse(text: str) -> dict[str, str]:
    """`名前=値` の行を読む。`#` の行と空行は飛ばす。値の両端の引用符は外す。"""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name:
            out[name] = value
    return out


def load(path: Path | str | None = None) -> list[str]:
    """`.env` を読んで環境に入れる。入れた名前を返す（値は返さない）。"""
    path = Path(path or os.environ.get("IDEAMAN_ENV_FILE") or ".env")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    loaded = []
    for name, value in parse(text).items():
        if _wanted(name) and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded
