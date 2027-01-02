"""手順を配る MCP サーバー (skill/mcp_server.py) の中身。

ほかの AI が手順を受け取れることが本体なので、繋いで初めて壊れる形に
しないよう、プロトコルの往復を実際に通す。依存は標準ライブラリだけ
なので、どの環境でも飛ばさずに走る。
"""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_PATH = ROOT / "skill" / "mcp_server.py"


def _load():
    spec = importlib.util.spec_from_file_location("ideaman_skill_server", SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = _load()


def call(method, **params):
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert reply is not None and "error" not in reply, reply
    return reply["result"]


def test_initialize_and_lists():
    init = call("initialize")
    assert init["serverInfo"]["name"] == "ideaman-skill"
    tools = {t["name"] for t in call("tools/list")["tools"]}
    assert tools == {
        "ideaman_skill_get_procedure",
        "ideaman_skill_get_step",
        "ideaman_skill_pools",
        "ideaman_skill_combine",
    }
    resources = {r["uri"] for r in call("resources/list")["resources"]}
    assert resources == {"ideaman-skill://procedure", "ideaman-skill://pools"}
    prompts = {p["name"] for p in call("prompts/list")["prompts"]}
    assert prompts == {"ideaman_idea"}


def test_procedure_resource_is_the_skill_document():
    contents = call("resources/read", uri="ideaman-skill://procedure")["contents"]
    text = contents[0]["text"]
    skill_md = (ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
    assert text == skill_md
    # 手順の段が全部あること。段が欠けた手順は手順ではない。
    for heading in (
        "材料を受け取る", "語を衝突させる", "連鎖させる", "選ぶ", "仕上げる", "渡して育てる",
    ):
        assert f"## {heading}" in text


def test_each_step_can_be_read_on_its_own():
    for step in ("intake", "combine", "chain", "curate", "refine", "deliver"):
        result = call("tools/call", name="ideaman_skill_get_step", arguments={"step": step})
        assert result["content"][0]["text"].strip()


def test_combine_follows_the_collision_rules():
    result = call(
        "tools/call",
        name="ideaman_skill_combine",
        arguments={"materials": ["線画", "検品", "レイヤー"], "seed": 7},
    )
    seed = json.loads(result["content"][0]["text"])
    assert seed["slots"]["material"] in ("線画", "検品", "レイヤー")
    # 材料と同じ語を概念側に引いていないこと (自己衝突の防止)
    assert seed["slots"]["concept_a"] != seed["slots"]["material"]
    # 側面と試し方が名指しされていること (警句で終わらせない決まり)
    assert seed["slots"]["aspect"] and seed["slots"]["probe"]
    assert seed["text"].strip()


def test_the_shipped_pools_match_the_main_lexicon():
    """配る語彙が本体とずれていないこと（ずれたら `python3 skill/sync_pools.py`）。"""
    import runpy

    # skill/ は配る物で、パッケージではない。場所で読む。
    sync = runpy.run_path(str(ROOT / "skill" / "sync_pools.py"))
    assert json.loads(sync["OUT"].read_text(encoding="utf-8")) == sync["build"]()


def test_combine_rejects_empty_materials_as_a_tool_error():
    result = call("tools/call", name="ideaman_skill_combine", arguments={"materials": []})
    assert result.get("isError")


def test_prompt_carries_the_procedure_steps():
    got = call(
        "prompts/get",
        name="ideaman_idea",
        arguments={"theme": "絵を描く道具", "materials": "線画,検品"},
    )
    text = got["messages"][0]["content"]["text"]
    assert "線画,検品" in text and "側面" in text


def test_people_get_only_aspects_that_fit_them():
    """配る手順でも「担当者の単位」を出さない（本体と同じ決まり）。"""
    server = _load()
    fits = {a["term"] for a in server._load_pools()["pools"]["aspects"] if a.get("people")}
    for seed in range(1500):
        assert server.combine(["担当者"], seed)["slots"]["aspect"] in fits
    assert all(server.combine(["待ち時間"], n)["slots"]["aspect"] != "待ち時間" for n in range(500))
