"""ほかの道具から IDEAMAN を見つけられるようにする。

同じ作者の道具（Company、AdaptiveAIStudio など）は、互いの口を 1 つの
登録簿（`services.json`）で知らせ合う。各道具が自分の項目だけを書き、
ほかの項目には触らない。IDEAMAN もここに自分の口を書く。

    ideaman connect            登録簿に書く（AdaptiveAIStudio の設定があれば、そこにも）
    ideaman connect --remove   自分の項目だけを消す

書くのは「MCP をどう起こすか」（このマシンの Python と保管庫の場所）。
相手はそれを読んで `ideaman mcp` を起こす。常駐は要らない。

登録簿の置き場は Company の `company/partners.py` と同じ決まり:
`MAGURO_SERVICES`、無ければ Windows は `%ProgramData%\\Maguro\\services.json`、
それ以外は `~/.local/share/maguro/services.json`。
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .engine.lexicon import Lexicon, default_lexicon

SERVICE_ID = "ideaman"

#: `ideaman export` の形の版。形を変えたら上げる。
EXPORT_FORMAT = 1


def registry_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("MAGURO_SERVICES"):
        return Path(env["MAGURO_SERVICES"])
    if sys.platform == "win32":
        return Path(env.get("ProgramData") or "C:\\ProgramData") / "Maguro" / "services.json"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "maguro" / "services.json"


def aas_config_path(env: Mapping[str, str] | None = None) -> Path:
    """AdaptiveAIStudio の設定の場所（向こうの探し方と同じ順）。"""
    env = os.environ if env is None else env
    if env.get("AAS_CONFIG"):
        return Path(env["AAS_CONFIG"])
    if env.get("AAS_HOME"):
        return Path(env["AAS_HOME"]) / "aas.config.json"
    return Path(env.get("USERPROFILE") or Path.home()) / ".aas" / "aas.config.json"


def mcp_command(db: Path) -> list[str]:
    """このマシンで IDEAMAN の MCP を起こす命令。

    **保管庫は絶対パスで渡す。** 既定の `ideaman.db` は起こした場所からの
    相対なので、相手が別の場所から起こすと空の保管庫が新しく出来てしまう。
    """
    return [sys.executable, "-m", "ideaman", "mcp", "--db", str(db.resolve())]


def entry(db: Path, url: str | None = None) -> dict[str, Any]:
    """登録簿に書く、IDEAMAN の項目。"""
    out: dict[str, Any] = {
        "id": SERVICE_ID,
        "name": "IDEAMAN",
        "dept": "企画",
        "about": (
            "裏でアイデアを考えて溜める。テーマと材料を教えると、遠い分野の仕組みと"
            "ぶつけた案を 1 つずつ渡す"
        ),
        # `cwd` は空にしない。Company は、起こす場所が分からない相手を
        # 「入っていない」と見て、道具を数えに来ない。
        "mcp": {"command": mcp_command(db), "cwd": str(db.resolve().parent)},
    }
    if url:
        base = url.rstrip("/")
        out["http"] = {"base_url": base, "probe": "/api/stock"}
        out["mcp"] = {"url": f"{base}/mcp"}
    return out


def _read_object(path: Path) -> dict[str, Any]:
    """JSON のオブジェクトを読む。無ければ空。壊れていたら ValueError。"""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} が JSON として読めません（{exc}）。手で直してください") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} の先頭がオブジェクトではありません")
    return data


def _write_object(path: Path, data: dict[str, Any], *, indent: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8")
    tmp.replace(path)


def register(db: Path, url: str | None = None, path: Path | None = None) -> Path:
    """登録簿に自分の項目を書く。ほかの道具の項目には触らない。"""
    path = path or registry_path()
    current = _read_object(path)
    current[SERVICE_ID] = {**entry(db, url), "pid": os.getpid(), "updated_at": int(time.time())}
    _write_object(path, current, indent=1)
    return path


def unregister(path: Path | None = None) -> bool:
    """登録簿から自分の項目だけを消す。消したら True。"""
    path = path or registry_path()
    current = _read_object(path)
    if SERVICE_ID not in current:
        return False
    del current[SERVICE_ID]
    _write_object(path, current, indent=1)
    return True


def register_with_aas(db: Path, url: str | None = None, path: Path | None = None) -> Path | None:
    """AdaptiveAIStudio の設定に `mcp.servers.ideaman` を書く。

    **設定のファイルが無ければ何もしない**（入っていない道具の設定を勝手に
    作らない）。ほかの項目と、利用者が切った `enabled: false` は残す。
    """
    path = path or aas_config_path()
    if not path.exists():
        return None
    current = _read_object(path)
    mcp = current.get("mcp") if isinstance(current.get("mcp"), dict) else {}
    servers = mcp.get("servers") if isinstance(mcp.get("servers"), dict) else {}
    before = servers.get(SERVICE_ID) if isinstance(servers.get(SERVICE_ID), dict) else {}
    if url:
        mine: dict[str, Any] = {"url": f"{url.rstrip('/')}/mcp"}
    else:
        command, *args = mcp_command(db)
        mine = {"command": command, "args": args}
    kept = {k: v for k, v in before.items() if k not in ("url", "command", "args")}
    servers = {**servers, SERVICE_ID: {"enabled": True, **kept, **mine}}
    _write_object(path, {**current, "mcp": {**mcp, "servers": servers}}, indent=2)
    return path


def unregister_from_aas(path: Path | None = None) -> bool:
    path = path or aas_config_path()
    if not path.exists():
        return False
    current = _read_object(path)
    mcp = current.get("mcp")
    servers = mcp.get("servers") if isinstance(mcp, dict) else None
    if not isinstance(servers, dict) or SERVICE_ID not in servers:
        return False
    del servers[SERVICE_ID]
    _write_object(path, current, indent=2)
    return True


def export_lexicon(
    lexicon: Lexicon | None = None, *, with_findings: bool = False
) -> dict[str, Any]:
    """語彙・文型・仕組みを、Python の無い道具が読める JSON にする。

    AdaptiveAIStudio と AIOS は、生成の仕組みを TypeScript に移して持って
    いる。語彙を手で写すと古くなるので、ここから書き出したものを読ませる。
    形は向こうの `IdeaLexicon`（`pools` `moods` `templates`）に合わせてある。
    既定の値（`kind: noun`、空の `how`）は書かない。

    `with_findings` は「いまの決まりを全部知っている相手（`extension/`）」の印。
    そうでない相手には、語を 1 つずつ差し込むだけで埋まる型と文だけを出す:
    `plain` の文を持つ型はその文にし、持たない型のうち、持ち帰った話
    （`finding`）と変え方（`move`）を使うものは外す。
    """
    lexicon = lexicon or default_lexicon()
    pools: dict[str, list[dict[str, Any]]] = {}
    for name, terms in lexicon.pools.items():
        rows = []
        for t in terms:
            row: dict[str, Any] = {"term": t.term, "domains": list(t.domains)}
            if t.kind != "noun":
                row["kind"] = t.kind
            for key in ("how", "source", "aspect"):
                if getattr(t, key):
                    row[key] = getattr(t, key)
            if t.aspects:
                row["aspects"] = list(t.aspects)
            # 話の題から側面を読むための印。古い決まりの相手には要らない。
            if with_findings and t.cues:
                row["cues"] = list(t.cues)
            if with_findings and t.people:
                row["people"] = True
            rows.append(row)
        pools[name] = rows
    return {
        "format": EXPORT_FORMAT,
        "from": "ideaman",
        "pools": pools,
        "moods": list(lexicon.moods),
        **(
            {"people": {
                "endings": list(lexicon.people_endings),
                "except": list(lexicon.people_except),
            }}
            if with_findings
            else {}
        ),
        "templates": [
            {
                "id": t.id,
                "tone": t.tone,
                "needs": list(t.needs),
                "text": t.text if with_findings else t.plain or t.text,
                **({"weight": t.weight} if t.weight != 1.0 else {}),
                **({"aspects": list(t.aspects)} if t.aspects else {}),
            }
            for t in lexicon.templates
            # 持ち帰った話は保管庫ごとのもので、語彙には無い。話を受け取れる相手
            # （`extension/`）にだけ出す。AdaptiveAIStudio の今の作りでは埋められない。
            if with_findings
            or t.plain
            or not {"finding", "move"} & set(t.needs)
        ],
    }
