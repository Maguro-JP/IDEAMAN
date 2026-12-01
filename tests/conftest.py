import pytest

from ideaman.store import Store


@pytest.fixture
def store(tmp_path):
    """テストごとに使い捨ての保管庫。"""
    s = Store(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """テスト中は LLM を完全に無効化する。

    キーが環境にあっても、手元のサーバーが動いていても、テストが
    外部を叩かないようにする。ローカル LLM を試す試験だけが、
    自分で `IDEAMAN_LLM` を設定して偽のサーバーを当てる。
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("IDEAMAN_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("IDEAMAN_LLM", "off")
