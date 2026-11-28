"""ほかの道具の中に組み込む入口（`embed.py`）。"""

import subprocess
import sys
import textwrap

import pytest

from ideaman import llm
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
        assert llm.provider() == HOST_BACKEND
        ideaman.theme("予約", ["通知", "締切", "在庫"])
        for _ in range(12):
            assert ideaman.idea()["text"]
    assert asked, "組み込み先の AI が一度も呼ばれなかった"
    # 閉じたら元に戻る。次に作る人に、前の人の AI を残さない
    assert HOST_BACKEND not in llm.BACKENDS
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
