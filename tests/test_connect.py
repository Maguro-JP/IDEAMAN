"""ほかの道具から見つけてもらう（`connect.py`）と、語彙の書き出し。"""

import json

import pytest

from ideaman import connect
from ideaman.cli import main


@pytest.fixture
def places(tmp_path, monkeypatch):
    """登録簿・AdaptiveAIStudio の設定・保管庫を、使い捨ての場所に向ける。"""
    registry = tmp_path / "maguro" / "services.json"
    aas = tmp_path / "aas" / "aas.config.json"
    monkeypatch.setenv("MAGURO_SERVICES", str(registry))
    monkeypatch.setenv("AAS_CONFIG", str(aas))
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "ideas.db"))
    return registry, aas


def test_connect_writes_how_to_start_us_and_keeps_the_others(places, tmp_path):
    registry, _ = places
    registry.parent.mkdir(parents=True)
    other = {"company": {"id": "company", "mcp": {"url": "http://127.0.0.1:8770/mcp"}}}
    registry.write_text(json.dumps(other), encoding="utf-8")

    assert main(["connect"]) == 0
    saved = json.loads(registry.read_text(encoding="utf-8"))
    assert saved["company"] == other["company"]
    mine = saved["ideaman"]
    command = mine["mcp"]["command"]
    assert command[1:4] == ["-m", "ideaman", "mcp"]
    # 保管庫は絶対パスで渡す。相対だと、相手が起こした場所に空の保管庫が出来る
    assert command[-1] == str((tmp_path / "ideas.db").resolve())
    # Company は cwd が空の相手を「入っていない」と見る
    assert mine["mcp"]["cwd"] == str(tmp_path.resolve())
    assert mine["name"] == "IDEAMAN" and mine["updated_at"] > 0


def test_connect_with_a_url_points_at_the_running_web(places):
    registry, _ = places
    assert main(["connect", "--url", "http://127.0.0.1:8000/"]) == 0
    mine = json.loads(registry.read_text(encoding="utf-8"))["ideaman"]
    assert mine["mcp"] == {"url": "http://127.0.0.1:8000/mcp"}
    assert mine["http"] == {"base_url": "http://127.0.0.1:8000", "probe": "/api/stock"}


def test_remove_takes_out_only_our_entry(places):
    registry, aas = places
    aas.parent.mkdir(parents=True)
    aas.write_text(json.dumps({"mcp": {"servers": {"github": {"command": "npx"}}}}), "utf-8")
    assert main(["connect"]) == 0
    saved = json.loads(registry.read_text(encoding="utf-8"))
    saved["company"] = {"id": "company"}
    registry.write_text(json.dumps(saved), encoding="utf-8")

    assert main(["connect", "--remove"]) == 0
    assert json.loads(registry.read_text(encoding="utf-8")) == {"company": {"id": "company"}}
    assert json.loads(aas.read_text("utf-8"))["mcp"]["servers"] == {"github": {"command": "npx"}}
    assert main(["connect", "--remove"]) == 0  # もう無くても、間違いにはしない


def test_connect_does_not_create_settings_for_a_tool_that_is_not_there(places):
    _, aas = places
    assert main(["connect"]) == 0
    assert not aas.exists() and not aas.parent.exists()


def test_connect_adds_us_to_adaptiveaistudio_and_respects_what_is_there(places):
    _, aas = places
    aas.parent.mkdir(parents=True)
    before = {
        "temperature": 0.2,
        "mcp": {"servers": {"github": {"enabled": False, "command": "npx"},
                            "ideaman": {"enabled": False, "url": "http://old/mcp"}}},
    }
    aas.write_text(json.dumps(before), encoding="utf-8")
    assert main(["connect"]) == 0
    after = json.loads(aas.read_text(encoding="utf-8"))
    assert after["temperature"] == 0.2
    assert after["mcp"]["servers"]["github"] == before["mcp"]["servers"]["github"]
    mine = after["mcp"]["servers"]["ideaman"]
    assert mine["args"][:3] == ["-m", "ideaman", "mcp"] and "url" not in mine
    # 利用者が切っていたら、切ったままにする
    assert mine["enabled"] is False


def test_a_broken_registry_is_reported_and_left_alone(places, capsys):
    registry, _ = places
    registry.parent.mkdir(parents=True)
    registry.write_text("{こわれている", encoding="utf-8")
    assert main(["connect"]) == 1
    assert "読めません" in capsys.readouterr().err
    assert registry.read_text(encoding="utf-8") == "{こわれている"


def test_remove_with_a_url_makes_no_sense(places, capsys):
    assert main(["connect", "--remove", "--url", "http://x"]) == 1
    assert "一緒に使えません" in capsys.readouterr().err


def test_export_is_what_the_other_engines_read(places, tmp_path):
    out = tmp_path / "lexicon.json"
    assert main(["export", "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["format"] == connect.EXPORT_FORMAT
    assert set(data) == {"format", "from", "pools", "moods", "templates"}
    for name, terms in data["pools"].items():
        assert terms, name
        for term in terms:
            assert term["term"] and isinstance(term["domains"], list)
    # 仕組みは、一文と出典と側面をそろえて出す（向こうの文型が 3 つとも使う）
    for term in data["pools"]["mechanisms"]:
        assert term["how"] and term["aspect"], term
        assert term["source"].startswith("https://"), term
    # 疑問節の印は落とさない。落とすと「〜を取り除く」に入って日本語が壊れる
    assert any(t.get("kind") == "clause" for t in data["pools"]["aspects"])
    for template in data["templates"]:
        assert set(template) - {"weight", "aspects"} == {"id", "tone", "needs", "text"}


def test_export_to_stdout_is_only_json(places, capsys):
    assert main(["export"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["from"] == "ideaman"


def test_the_extension_carries_the_current_lexicon():
    """TypeScript の拡張機能が持つ語彙は、いまの語彙と同じであること。

    手で写すと古くなる。語彙・型・仕組みを足したら `npm run sync` で写す。
    """
    import re
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "extension" / "src" / "lexicon-data.ts"
    text = path.read_text(encoding="utf-8")
    body = re.search(r"DEFAULT_LEXICON: Lexicon = (\{.*\});\s*$", text, re.S)
    assert body, "lexicon-data.ts の形が変わった"
    carried = json.loads(body.group(1))
    assert carried == connect.export_lexicon(with_findings=True), (
        "extension の語彙が古い。cd extension && npm run sync で写す"
    )
