"""追加依存の無い MCP の口（`port.py`）。

ほかの道具（Company、AdaptiveAIStudio）が実際に送ってくる順番で話す:
initialize → notifications/initialized → tools/list → tools/call。
"""

import json
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from ideaman import port, service, tools
from ideaman.app import app


def ask(store, method, params=None, *, local=True, msg_id=1):
    message = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        message["params"] = params
    return port.handle(message, store, local=local)


def call(store, name, arguments=None, *, local=True):
    reply = ask(store, "tools/call", {"name": name, "arguments": arguments or {}}, local=local)
    result = reply["result"]
    return result["content"][0]["text"], result["isError"]


def test_initialize_answers_with_a_version_the_caller_asked_for(store):
    for version in port.PROTOCOL_VERSIONS:
        reply = ask(store, "initialize", {"protocolVersion": version})
        assert reply["result"]["protocolVersion"] == version
    # 知らない版を言われたら、こちらの一番新しい版で答える
    reply = ask(store, "initialize", {"protocolVersion": "1999-01-01"})
    assert reply["result"]["protocolVersion"] == port.PROTOCOL_VERSIONS[0]
    assert reply["result"]["serverInfo"]["name"] == tools.SERVER_NAME


def test_notifications_get_no_reply(store):
    message = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert port.handle(message, store, local=True) is None


def test_unknown_methods_and_garbage_are_refused_not_crashed(store):
    assert ask(store, "resources/list")["error"]["code"] == port.METHOD_NOT_FOUND
    for garbage in (None, 3, "x", [], {}, {"id": 1}, {"id": 1, "method": 5}):
        assert port.handle(garbage, store, local=True)["error"]["code"] == port.INVALID_REQUEST
    assert ask(store, "tools/call", {"name": 3})["error"]["code"] == port.INVALID_PARAMS


def test_every_tool_is_listed_with_a_usable_schema(store):
    listed = ask(store, "tools/list")["result"]["tools"]
    assert [t["name"] for t in listed] == [t.name for t in tools.TOOLS]
    for item in listed:
        assert item["description"], item["name"]
        schema = item["inputSchema"]
        assert schema["type"] == "object"
        # 型の分からない引数（空の形）を出さない。相手が何を入れるか決められない
        for name, prop in schema["properties"].items():
            assert prop.get("type"), (item["name"], name)
    theme = next(t for t in listed if t["name"] == "ideaman_register_theme")
    assert theme["inputSchema"]["required"] == ["name"]
    assert theme["inputSchema"]["properties"]["materials"] == {
        "type": "array",
        "items": {"type": "string"},
    }


def test_the_whole_use_goes_through(store):
    """テーマを教える → 受け取る → 評価する。"""
    text, is_error = call(
        store, "ideaman_register_theme", {"name": "予約", "materials": ["通知", "在庫"]}
    )
    assert not is_error and json.loads(text)["materials"] == ["通知", "在庫"]
    service.prefill(store, 3, use_llm=False)
    text, is_error = call(store, "ideaman_receive_idea")
    assert not is_error
    idea = json.loads(text)
    text, is_error = call(store, "ideaman_rate_idea", {"idea_id": idea["id"], "score": 1})
    assert not is_error and json.loads(text)["score"] == 1


def test_mistakes_come_back_as_readable_errors(store):
    for name, arguments, word in (
        ("ideaman_no_such_tool", {}, "ありません"),
        ("ideaman_rate_idea", {"idea_id": 1}, "score"),
        ("ideaman_rate_idea", {"idea_id": 1, "score": 1, "extra": 2}, "extra"),
        ("ideaman_rate_idea", {"idea_id": 99999, "score": 1}, "存在しません"),
        ("ideaman_follow_chain", {"idea_id": 99999}, "存在しません"),
    ):
        text, is_error = call(store, name, arguments)
        assert is_error, (name, arguments)
        assert word in text, text


def test_the_public_port_does_not_read_directories(store, tmp_path):
    """**公開の口から、任意のパスを読ませない。**

    `scan` は手元用に作ったものを公開の経路に広げて、任意のパスが読める
    穴になったことがある。HTTP の口では引数ごと出さないし、送られても断る。
    """
    (tmp_path / "notes.md").write_text("予約 予約 予約 締切 締切 締切\n" * 5, encoding="utf-8")
    listed = ask(store, "tools/list", local=False)["result"]["tools"]
    theme = next(t for t in listed if t["name"] == "ideaman_register_theme")
    assert "scan_path" not in theme["inputSchema"]["properties"]

    text, is_error = call(
        store, "ideaman_register_theme", {"name": "x", "scan_path": str(tmp_path)}, local=False
    )
    assert is_error and "scan_path" in text
    assert store.themes(active_only=False) == []  # 断ったのに作っていない

    # 手元の口（相手がこのプロセスを起こす）では今までどおり使える
    text, is_error = call(
        store, "ideaman_register_theme", {"name": "x", "scan_path": str(tmp_path)}
    )
    assert not is_error


def test_the_sdk_port_offers_the_same_tools(store):
    """SDK 版と追加依存の無い版で、道具と引数がずれないこと。"""
    pytest.importorskip("mcp")
    import asyncio

    from ideaman.mcp_server import build_server

    sdk = {t.name: t for t in asyncio.run(build_server(store).list_tools())}
    plain = {t["name"]: t for t in ask(store, "tools/list")["result"]["tools"]}
    assert set(sdk) == set(plain)
    for name, item in plain.items():
        mine = item["inputSchema"]
        theirs = sdk[name].input_schema
        assert set(mine["properties"]) == set(theirs.get("properties", {})), name
        assert set(mine.get("required", [])) == set(theirs.get("required", [])), name
        assert "store" not in mine["properties"]


def test_stdio_speaks_one_json_per_line_and_nothing_else(tmp_path):
    """実際に起こして話す。**標準出力に返事以外が混ざらないこと**も見る。

    保管庫は空（在庫なし）から始める。受け取りはその場で考えるので、
    その途中の出力が標準出力に漏れると相手は読めなくなる。
    """
    sent = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "ideaman_register_theme",
                    "arguments": {"name": "予約", "materials": ["通知"]}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "ideaman_receive_idea", "arguments": {}}},
    ]
    stdin = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in sent) + "こわれた行\n"
    done = subprocess.run(
        [sys.executable, "-m", "ideaman", "mcp", "--db", str(tmp_path / "stdio.db")],
        input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=120,
        cwd=tmp_path, env={"PATH": "", "PYTHONUTF8": "1", "IDEAMAN_LLM": "off"},
    )
    assert done.returncode == 0, done.stderr
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, None]
    assert replies[-1]["error"]["code"] == port.PARSE_ERROR
    idea = json.loads(replies[3]["result"]["content"][0]["text"])
    assert idea["text"]
    assert (tmp_path / "stdio.db").exists()  # 言われた場所の保管庫を使った


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("IDEAMAN_STOCK", "1")
    with TestClient(app) as c:
        yield c


def test_http_port_answers_and_accepts_notifications(client):
    res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert res.status_code == 200
    assert len(res.json()["result"]["tools"]) == len(tools.TOOLS)

    res = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert res.status_code == 202 and res.content == b""

    res = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "ideaman_receive_idea", "arguments": {}}},
    )
    assert json.loads(res.json()["result"]["content"][0]["text"])["text"]


def test_http_port_refuses_what_it_cannot_read(client):
    assert client.post("/mcp", content=b"{not json").status_code == 400
    batch = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}]
    assert client.post("/mcp", json=batch).status_code == 400


def test_http_port_needs_the_same_key_as_the_rest(client, monkeypatch):
    monkeypatch.setenv("IDEAMAN_TOKEN", "aikagi")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post("/mcp", json=body).status_code == 401
    ok = client.post("/mcp", json=body, headers={"Authorization": "Bearer aikagi"})
    assert ok.status_code == 200


def test_an_idea_says_what_it_is_about(store):
    """受け取った案に、見出しと「なぜこれが来たか」が付くこと。

    誰にでも当てはまる提案より、その人が話したことに基づく提案のほうが
    効く。相手の画面がカードにできるように、テーマ・材料・ぶつけた相手を
    本文とは別に渡す。乱数で型が変わるので、何度も引いて確かめる。
    """
    call(store, "ideaman_register_theme", {"name": "予約", "materials": ["通知", "締切", "在庫"]})
    seen_from = False
    for _ in range(40):
        idea = json.loads(call(store, "ideaman_receive_idea")[0])
        about = idea["about"]
        assert about["theme"] == "予約", idea
        assert about["material"] in ("通知", "締切", "在庫"), idea
        assert about["material"] in idea["title"], idea
        assert about["material"] in idea["text"], idea
        assert all(isinstance(v, str) and v for v in about.values()), idea
        seen_from = seen_from or "from" in about
    assert seen_from, "ぶつけた相手が一度も出なかった"


def test_an_idea_without_a_theme_has_nothing_made_up(store):
    for _ in range(10):
        idea = json.loads(call(store, "ideaman_receive_idea")[0])
        assert "theme" not in idea["about"] and "material" not in idea["about"], idea


def test_a_wrongly_typed_argument_does_not_take_the_server_down(store):
    """数のところに並びや辞書を渡されても、落ちずに読める文で返すこと。

    標準入出力の口は 1 つのプロセスなので、ここで例外が抜けるとサーバーごと
    落ちる（実際に `idea_id: [1]` で sqlite の例外が外まで抜けた）。
    """
    for name, arguments in (
        ("ideaman_follow_chain", {"idea_id": [1]}),
        ("ideaman_rate_idea", {"idea_id": {"a": 1}, "score": 1}),
        ("ideaman_browse_ideas", {"query": ["x"], "limit": "many"}),
        ("ideaman_think_now", {"drafts": "三"}),
    ):
        text, is_error = call(store, name, arguments)
        assert is_error, (name, arguments, text)
        assert "呼べませんでした" in text or "存在しません" in text, text
    # そのあとも、ふつうに使える
    text, is_error = call(store, "ideaman_stock_status")
    assert not is_error
