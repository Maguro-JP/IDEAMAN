"""ほかの道具の中に組み込む入口（`embed.py`）。"""

import subprocess
import sys
import textwrap

import pytest

from ideaman import llm, tools
from ideaman.embed import HOST_BACKEND, Ideaman, IdeamanError


def test_the_whole_use_goes_through_without_any_ai(tmp_path):
    with Ideaman(tmp_path / "e.db") as ideaman:
        theme = ideaman.theme("予約", ["通知", "締切"])
        assert theme["materials"] == ["通知", "締切"]
        idea = ideaman.idea()
        assert idea["text"]
        assert ideaman.rate(idea["id"], 1)["score"] == 1
        assert idea["id"] in [i["id"] for i in ideaman.ideas()]
        assert idea["id"] in [i["id"] for i in ideaman.chain(idea["id"])]
        assert [t["name"] for t in ideaman.themes()] == ["予約"]
        assert ideaman.status()["themes"] == 1


def test_mistakes_are_raised_with_a_readable_sentence(tmp_path):
    with Ideaman(tmp_path / "e.db") as ideaman:
        with pytest.raises(IdeamanError, match="存在しません"):
            ideaman.rate(99999, 1)
        with pytest.raises(IdeamanError, match="存在しません"):
            ideaman.chain(99999)


def test_the_hosts_ai_is_the_only_one_asked(tmp_path, monkeypatch):
    """組み込み先が AI を渡したら、それだけを使う。

    環境が別の AI を指していても見に行かない（こちらで推論サーバーを
    立てると、模型を持っている組み込み先の記憶を食う）。
    """
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    asked = []

    def host(system, prompt):
        asked.append(prompt)
        return None  # 何も返さなくても、型のまま出る

    with Ideaman(tmp_path / "e.db", complete=host) as ideaman:
        assert llm.provider().startswith(HOST_BACKEND)
        ideaman.theme("予約", ["通知", "締切", "在庫"])
        for _ in range(12):
            assert ideaman.idea()["text"]
    assert asked, "組み込み先の AI が一度も呼ばれなかった"
    # 閉じたら元に戻る。次に作る人に、前の人の AI を残さない
    assert not [n for n in llm.BACKENDS if n.startswith(HOST_BACKEND)]
    assert llm.provider() == "local"


def test_a_crashing_host_ai_does_not_take_us_down(tmp_path):
    def host(system, prompt):
        raise RuntimeError("模型が落ちた")

    with Ideaman(tmp_path / "e.db", complete=host) as ideaman:
        ideaman.theme("予約", ["通知", "締切", "在庫"])
        for _ in range(12):
            assert ideaman.idea()["text"]


def test_embedding_needs_no_web_framework(tmp_path):
    """組み込みに FastAPI を引きずらないこと。実際に読めない状態で動かす。"""
    script = textwrap.dedent(
        """
        import sys

        class Block:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in ("fastapi", "uvicorn", "starlette", "pydantic", "mcp"):
                    raise ImportError(name)

        sys.meta_path.insert(0, Block())
        from ideaman.embed import Ideaman

        with Ideaman(sys.argv[1]) as ideaman:
            ideaman.theme("予約", ["通知"])
            print(ideaman.idea()["text"])
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "e.db")],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
        env={"PATH": "", "PYTHONUTF8": "1", "IDEAMAN_LLM": "off"},
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip()


def test_two_of_them_keep_their_own_ai(tmp_path):
    """2 つ持つ道具で、AI が混ざらず、片方を閉じてももう片方の AI が残ること。"""
    asked = []

    def host(name):
        return lambda system, prompt: asked.append(name)

    one = Ideaman(tmp_path / "1.db", complete=host("one"))
    two = Ideaman(tmp_path / "2.db", complete=host("two"))
    for x in (one, two):
        x.theme("予約", ["通知", "締切", "在庫"])
    one.think(2)
    assert set(asked) == {"one"}
    asked.clear()
    two.think(2)
    assert set(asked) == {"two"}
    asked.clear()
    two.close()
    one.think(2)
    assert set(asked) == {"one"}
    one.close()
    assert not [n for n in llm.BACKENDS if n.startswith(HOST_BACKEND)]


def test_a_string_of_materials_is_refused(tmp_path):
    """文字列で渡すと 1 文字ずつに割れ、材料 0 件のまま成功が返っていた。"""
    with Ideaman(tmp_path / "e.db") as ideaman:
        with pytest.raises(IdeamanError, match="並び"):
            ideaman.theme("予約", "通知、締切")
        with pytest.raises(IdeamanError):
            ideaman._call(tools.register_theme, "予約", ["通知"], None, str(tmp_path / "無い"))
        assert ideaman.themes() == [], "失敗と返したのに、テーマが残った"


def test_the_total_and_the_search_are_not_cut_short(tmp_path):
    with Ideaman(tmp_path / "e.db") as ideaman:
        ideaman.theme("予約", ["通知", "締切", "在庫"])
        ideaman.idea()
        ideaman.store.conn.executemany(
            "INSERT INTO ideas (text, template_id, tone, mood, seed_json, source, created_at) "
            "SELECT ?, template_id, tone, mood, seed_json, source, created_at FROM ideas LIMIT 1",
            [(f"案 {i}",) for i in range(250)],
        )
        assert ideaman.status()["total"] > 250
        assert ideaman.ideas("%") == [] and ideaman.ideas("_") == []
        assert len(ideaman.ideas("案 24")) == 11


def test_an_ai_is_not_lent_to_another(tmp_path, monkeypatch):
    """AI を渡していないほうの材料が、別の持ち主の AI に送られないこと。"""
    monkeypatch.setenv("IDEAMAN_LLM", "off")
    asked = []
    owner = Ideaman(tmp_path / "1.db", complete=lambda s, p: asked.append(p))
    with owner, Ideaman(tmp_path / "2.db") as other:
        other.theme("秘密", ["通知", "締切", "在庫"])
        assert other.think(2)["text"]
    assert asked == []


def test_closing_does_not_undo_the_choice_of_the_tool(tmp_path):
    one = Ideaman(tmp_path / "1.db", complete=lambda s, p: None)
    llm.register("mine", available=lambda: True, complete=lambda s, p, **_: "答え")
    try:
        llm.use_only("mine")
        one.close()
        assert llm.only() == "mine"
    finally:
        llm.unregister("mine")


def test_closing_while_thinking_does_not_send_the_rest_to_another_ai(tmp_path):
    """考えている途中で閉じたら、残りはどの AI にも送らない。"""
    other_asked = []
    other = Ideaman(tmp_path / "b.db", complete=lambda s, p: other_asked.append(p))

    def closes(system, prompt):
        name = one._backend
        llm.unregister(name)  # 別のスレッドの close() が外したのと同じ状態
        llm.use_only(other._backend)

    one = Ideaman(tmp_path / "a.db", complete=closes)
    one.theme("秘密の計画", ["通知", "締切", "在庫"])
    one.think(3)
    assert other_asked == []
    one.close()
    other.close()


def test_the_choice_made_before_opening_comes_back(tmp_path):
    llm.register("mine", available=lambda: True, complete=lambda s, p, **_: "答え")
    try:
        llm.use_only("mine")
        with Ideaman(tmp_path / "1.db", complete=lambda s, p: None):
            pass
        assert llm.only() == "mine"
        with Ideaman(tmp_path / "2.db", complete=lambda s, p: None):
            llm.use_only("mine")
            with Ideaman(tmp_path / "3.db", complete=lambda s, p: None):
                pass
            assert llm.only() == "mine"
    finally:
        llm.unregister("mine")


def test_a_broken_list_of_materials_leaves_nothing_behind(tmp_path):
    def breaks():
        yield "通知"
        raise RuntimeError("途中で落ちた")

    with Ideaman(tmp_path / "e.db") as ideaman:
        with pytest.raises(RuntimeError):
            ideaman.theme("予約", breaks())
        with pytest.raises(IdeamanError):
            ideaman.theme("予約", ["通知", 5])
        assert "error" in tools.register_theme(ideaman.store, "予約", 7)
        assert ideaman.themes() == [] and not ideaman.store.conn.in_transaction


def test_opening_another_while_thinking_does_not_take_over(tmp_path):
    """AI を渡していない側が考えている途中で、ほかが開いても、材料は渡らない。"""
    asked, other_asked, opened = [], [], []

    def mine(system, prompt, **_):
        asked.append(prompt)
        if not opened:
            opened.append(Ideaman(tmp_path / "b.db", complete=lambda s, p: other_asked.append(p)))

    llm.register("mine", available=lambda: True, complete=mine)
    try:
        llm.use_only("mine")
        with Ideaman(tmp_path / "a.db") as one:
            one.theme("秘密の計画", ["通知", "締切", "在庫"])
            one.think(3)
        assert opened and len(asked) > 1 and other_asked == []
    finally:
        for o in opened:
            o.close()
        llm.unregister("mine")
