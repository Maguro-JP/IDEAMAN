"""追加依存の無い MCP の口。

`mcp` の SDK が無くても、ほかの道具（AdaptiveAIStudio、Company、AIOS など）
から IDEAMAN を呼べるようにする。話すのは MCP の JSON-RPC のうち、道具を
並べて呼ぶのに要る分だけ:

    initialize / notifications/* / ping / tools/list / tools/call

口は 2 つ。中身は同じ `handle()`:

- 標準入出力（`ideaman mcp`）— 1 行に 1 通の JSON。相手がこのプロセスを
  起こす。手元で動く前提なので、ディレクトリを読む `scan_path` も使える
- HTTP（Web の `POST /mcp`）— 1 回の POST に 1 通。**公開の場所で動く
  前提**なので、任意のパスを読ませる `scan_path` は出さないし、受けない

道具の中身は `tools.py`。SDK 版（`mcp_server.py`）と同じものを出す。
"""

from __future__ import annotations

import inspect
import json
import logging
import types
import typing
from typing import IO, Any

from . import __version__, tools
from .store import Store

log = logging.getLogger(__name__)

#: 話せる版。相手が求めた版がこの中にあればそれで、無ければ先頭で答える。
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

#: 公開の口では出さない引数（道具の名前 → 引数の名前）。
REMOTE_HIDDEN = {"ideaman_register_theme": ("scan_path",)}

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

_JSON_TYPES = {str: "string", int: "integer", bool: "boolean", float: "number"}


def _schema_of_type(tp: Any) -> dict[str, Any]:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        inner = [a for a in typing.get_args(tp) if a is not type(None)]
        return _schema_of_type(inner[0]) if len(inner) == 1 else {}
    if origin is list:
        (item,) = typing.get_args(tp) or (str,)
        return {"type": "array", "items": _schema_of_type(item)}
    return {"type": _JSON_TYPES[tp]} if tp in _JSON_TYPES else {}


def _hidden(tool: tools.Tool, local: bool) -> tuple[str, ...]:
    return () if local else REMOTE_HIDDEN.get(tool.name, ())


def input_schema(tool: tools.Tool, *, local: bool) -> dict[str, Any]:
    """道具の引数の形を、関数の型から作る。"""
    hints = typing.get_type_hints(tool.fn)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, param in inspect.signature(tool.fn).parameters.items():
        if name == "store" or name in _hidden(tool, local):
            continue
        properties[name] = _schema_of_type(hints.get(name, str))
        if param.default is inspect.Parameter.empty:
            required.append(name)
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


def describe(tool: tools.Tool, *, local: bool) -> dict[str, Any]:
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": input_schema(tool, local=local),
        "annotations": {
            "title": tool.title,
            "readOnlyHint": tool.read_only,
            "destructiveHint": False,
            "idempotentHint": tool.idempotent,
            "openWorldHint": False,
        },
    }


def _text_result(text: str, *, is_error: bool) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def call_tool(
    store: Store, name: str, arguments: dict[str, Any], *, local: bool
) -> dict[str, Any]:
    """道具を 1 つ呼ぶ。間違いは例外にせず、相手が読める文で返す。"""
    tool = next((t for t in tools.TOOLS if t.name == name), None)
    if tool is None:
        known = "、".join(t.name for t in tools.TOOLS)
        return _text_result(f"{name} という道具はありません。あるのは: {known}", is_error=True)
    allowed = input_schema(tool, local=local)
    unknown = sorted(set(arguments) - set(allowed["properties"]))
    if unknown:
        return _text_result(
            f"{name} は {'、'.join(unknown)} を受け取りません。"
            f"受け取るのは: {'、'.join(allowed['properties']) or '（引数なし）'}",
            is_error=True,
        )
    missing = [k for k in allowed.get("required", ()) if k not in arguments]
    if missing:
        return _text_result(f"{name} には {'、'.join(missing)} が要ります。", is_error=True)
    try:
        text = tool.fn(store, **arguments)
    except (TypeError, ValueError) as exc:
        return _text_result(f"{name} を呼べませんでした: {exc}", is_error=True)
    except Exception as exc:
        # 型の違う引数（数のところに並びなど）は、道具の中の深い所で別の例外になる。
        # ここで受けないと、標準入出力のサーバーが丸ごと落ちて、相手は理由も分からない。
        log.warning("道具 %s が落ちた", name, exc_info=True)
        return _text_result(
            f"{name} を呼べませんでした（{type(exc).__name__}）。引数の型を確かめてください。",
            is_error=True,
        )
    # 道具は、間違いを `{"error": ...}` の JSON で返す決まり。
    is_error = text.lstrip().startswith('{"error"')
    return _text_result(text, is_error=is_error)


def error_reply(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(message: Any, store: Store, *, local: bool) -> dict[str, Any] | None:
    """1 通を受けて、返事を作る。返事の要らない通知には None を返す。"""
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        msg_id = message.get("id") if isinstance(message, dict) else None
        return error_reply(msg_id, INVALID_REQUEST, "method のある 1 通を送ってください")
    method = message["method"]
    if "id" not in message:
        return None  # 通知（notifications/initialized など）
    msg_id = message["id"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return error_reply(msg_id, INVALID_PARAMS, "params はオブジェクトで送ってください")

    if method == "initialize":
        asked = params.get("protocolVersion")
        result: dict[str, Any] = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": tools.SERVER_NAME, "title": "IDEAMAN", "version": __version__},
            "instructions": (
                "IDEAMAN は裏でアイデアを考えて溜めている。行き詰まったときに "
                "ideaman_receive_idea で 1 つ受け取る。先に ideaman_register_theme で、"
                "いま取り組んでいることと材料（部品の名前）を教えると、案が手元の話になる。"
            ),
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [describe(t, local=local) for t in tools.TOOLS]}
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return error_reply(
                msg_id, INVALID_PARAMS, "name（文字列）と arguments（オブジェクト）が要ります"
            )
        result = call_tool(store, name, arguments, local=local)
    else:
        return error_reply(msg_id, METHOD_NOT_FOUND, f"{method} は扱っていません")
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def serve_stdio(store: Store, stdin: IO[str], stdout: IO[str]) -> int:
    """標準入出力で話す。1 行に 1 通。入力が閉じたら終わる。

    **標準出力には返事しか書かない。** ほかの文字が混ざると相手が読めない。
    """
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply: dict[str, Any] | None = error_reply(None, PARSE_ERROR, "JSON として読めません")
        else:
            reply = handle(message, store, local=True)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
