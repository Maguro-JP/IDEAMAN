"""ローカル LLM（Ollama 互換）。

**ネットワークには出ない。** 要求の関数を偽のサーバーに差し替えて動かす。
見るのはクライアントの約束ごと:

- `IDEAMAN_LLM=local` で手元のサーバーを使う
- サーバーが動いていないときは、黙ってオフラインの型に落ちる
- 模型は指定があればそれ、無ければ一覧の先頭

どの AI を使うかの選択は `llm` が持つ（試験は `tests/test_llm.py`）。
"""

import json
import urllib.error

import pytest

from ideaman import curator, local_llm
from ideaman.cli import main
from ideaman.engine.refiner import refine

ORIGINAL = "通知の待ち時間を半分に削る。まず15分だけ試して捨てる。"

#: 仕上げの試験で使う、通る書き換え。
CLEAN_REWRITE = "通知の待ち時間を半分に削る。まず15分だけ試そう。"


class FakeOllama:
    """偽の Ollama サーバー。叩かれた要求を残す。"""

    def __init__(self, models=("llama3", "qwen3"), chat_reply=CLEAN_REWRITE, fail=False):
        self.models = list(models)
        self.chat_reply = chat_reply
        self.fail = fail
        self.calls: list[tuple[str, str]] = []
        self.chat_payloads: list[dict] = []

    def __call__(self, method: str, url: str, body: bytes | None, timeout: float) -> bytes:
        self.calls.append((method, url))
        if self.fail:
            raise urllib.error.URLError("繋がらない")
        if url.endswith("/api/tags"):
            return json.dumps({"models": [{"name": m} for m in self.models]}).encode()
        if url.endswith("/api/chat"):
            payload = json.loads(body)
            self.chat_payloads.append(payload)
            return json.dumps({"message": {"content": self.chat_reply}}).encode()
        raise AssertionError(url)


@pytest.fixture
def ollama(monkeypatch):
    """`local_llm` の要求を偽のサーバーに向ける。"""
    fake = FakeOllama()
    monkeypatch.setattr(local_llm, "_default_request", fake)
    return fake


@pytest.fixture
def local_only(monkeypatch):
    """ローカル LLM を選ぶ。Anthropic のキーは無いものとする。"""
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


# --- サーバーの場所 ----------------------------------------------------


def test_the_server_location_can_be_changed(monkeypatch):
    monkeypatch.setenv("IDEAMAN_LOCAL_URL", "http://192.168.1.2:11434/")
    assert local_llm.default_base_url() == "http://192.168.1.2:11434"


def test_the_default_server_is_the_local_one(monkeypatch):
    monkeypatch.delenv("IDEAMAN_LOCAL_URL", raising=False)
    assert local_llm.default_base_url() == "http://localhost:11434"


# --- 模型の解決 --------------------------------------------------------


def test_the_first_model_is_used_when_none_is_named(ollama):
    llm = local_llm.LocalLLM()
    assert llm.model() == "llama3"
    assert llm.available()


def test_a_named_model_is_used_as_is(ollama, monkeypatch):
    monkeypatch.setenv("IDEAMAN_LOCAL_MODEL", "qwen3")
    llm = local_llm.LocalLLM()
    assert llm.model() == "qwen3"
    assert llm.available()


def test_a_named_model_that_is_not_there_is_not_available(ollama, monkeypatch):
    monkeypatch.setenv("IDEAMAN_LOCAL_MODEL", "no-such-model")
    llm = local_llm.LocalLLM()
    assert llm.model() == "no-such-model"
    assert not llm.available()


def test_no_models_means_not_available(monkeypatch):
    fake = FakeOllama(models=[])
    monkeypatch.setattr(local_llm, "_default_request", fake)
    assert not local_llm.LocalLLM().available()


def test_a_dead_server_means_not_available(monkeypatch):
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    assert not local_llm.LocalLLM().available()


# --- 1 回の文章 --------------------------------------------------------


def test_complete_sends_the_chat_request_and_reads_the_answer(ollama):
    llm = local_llm.LocalLLM()
    assert llm.complete("system", "prompt") == CLEAN_REWRITE
    assert ollama.chat_payloads[0]["model"] == "llama3"
    assert ollama.chat_payloads[0]["stream"] is False
    assert ollama.chat_payloads[0]["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "prompt"},
    ]
    assert ollama.chat_payloads[0]["options"]["num_predict"] == local_llm.MAX_TOKENS


def test_complete_returns_none_when_the_server_is_down(monkeypatch):
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    assert local_llm.LocalLLM().complete("system", "prompt") is None


def test_complete_returns_none_on_a_broken_answer(monkeypatch):
    def broken(method, url, body, timeout):
        if url.endswith("/api/tags"):
            return json.dumps({"models": [{"name": "llama3"}]}).encode()
        return b"this is not json"

    monkeypatch.setattr(local_llm, "_default_request", broken)
    assert local_llm.LocalLLM().complete("system", "prompt") is None


def test_complete_returns_none_when_there_is_no_model(monkeypatch):
    fake = FakeOllama(models=[])
    monkeypatch.setattr(local_llm, "_default_request", fake)
    assert local_llm.LocalLLM().complete("system", "prompt") is None


# --- 確認 --------------------------------------------------------------


def test_check_reports_a_working_server(ollama):
    info = local_llm.LocalLLM().check()
    assert info == {
        "available": True,
        "model": "llama3",
        "detail": "模型 llama3 を使う",
    }


def test_check_reports_a_dead_server(monkeypatch):
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    info = local_llm.LocalLLM().check()
    assert info["available"] is False
    assert "繋がらない" in info["detail"]


def test_check_reports_a_missing_named_model(ollama, monkeypatch):
    monkeypatch.setenv("IDEAMAN_LOCAL_MODEL", "no-such-model")
    info = local_llm.LocalLLM().check()
    assert info["available"] is False
    assert "no-such-model" in info["detail"]


# --- 仕上げ ------------------------------------------------------------


class _Seed:
    tone = "proposal"
    mood = "実務"

    def __init__(self) -> None:
        self.slots = {"material": "通知"}


def test_refine_uses_the_local_model_when_it_is_selected(ollama, local_only):
    text, source = refine(_Seed(), ORIGINAL)
    assert (text, source) == (CLEAN_REWRITE, "llm")


def test_refine_falls_back_quietly_when_the_server_is_down(monkeypatch, local_only):
    """動いていないせいで壊れてはいけない。例外も出さない。"""
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    text, source = refine(_Seed(), ORIGINAL)
    assert (text, source) == (ORIGINAL, "engine")


def test_refine_rejects_an_unusable_local_answer(ollama, local_only):
    ollama.chat_reply = "- 通知を削る\n- 15分だけ試す"
    text, source = refine(_Seed(), ORIGINAL)
    assert (text, source) == (ORIGINAL, "engine")


def test_refine_does_not_touch_anthropic_when_local_is_selected(
    ollama, local_only, monkeypatch
):
    """ローカルを選んだら、キーがあっても Anthropic には行かない。"""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    text, source = refine(_Seed(), ORIGINAL)
    assert (text, source) == (CLEAN_REWRITE, "llm")
    assert all("/api/chat" in url for _, url in ollama.calls if "chat" in url)


# --- 選別 --------------------------------------------------------------


def _chain(store, texts):
    from ideaman.engine.combinator import combine

    ideas = []
    parent = None
    for i, text in enumerate(texts):
        idea = store.save(
            combine(seed=100 + i),
            text,
            "engine",
            parent_id=parent.id if parent else None,
            chain_id=parent.chain_id if parent else None,
            mode="associate" if parent else "wander",
        )
        ideas.append(idea)
        parent = idea
    return ideas


def test_llm_pick_uses_the_local_model(store, ollama, local_only):
    ollama.chat_reply = "2,1"
    chain = _chain(store, ["考え0", "考え1", "考え2"])
    picked = curator._llm_pick(chain, 2)
    assert picked == [chain[1].id, chain[0].id]


def test_llm_pick_returns_none_on_an_unreadable_answer(store, ollama, local_only):
    ollama.chat_reply = "どれも良いと思います"
    chain = _chain(store, ["考え0", "考え1"])
    assert curator._llm_pick(chain, 1) is None


def test_llm_pick_returns_none_when_the_server_is_down(store, monkeypatch, local_only):
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    chain = _chain(store, ["考え0", "考え1"])
    assert curator._llm_pick(chain, 1) is None


def test_curation_falls_back_to_metrics_when_local_is_down(store, monkeypatch, local_only):
    """選別でローカルが死んでも、指標で選ぶ。何も出ないことはない。"""
    fake = FakeOllama(fail=True)
    monkeypatch.setattr(local_llm, "_default_request", fake)
    chain = _chain(store, [f"考え{i}" for i in range(6)])
    assert curator.curate(store, chain, use_llm=True)


# --- 常駐ワーカー ------------------------------------------------------


def test_worker_think_uses_the_local_model(store, ollama, local_only):
    """常駐ワーカーは、ローカル LLM を選べばそれで考え、在庫を保つ。"""
    from ideaman.worker import Worker

    worker = Worker(store, stock=2, use_llm=True)
    assert worker.think() >= 2
    assert store.stock_count() >= 2
    assert any("/api/chat" in url for _, url in ollama.calls)


def test_worker_think_keeps_working_when_the_server_is_down(
    store, monkeypatch, local_only
):
    """サーバーが動いていなくても、ワーカーは止まらない。在庫は保つ。"""
    from ideaman.worker import Worker

    monkeypatch.setattr(local_llm, "_default_request", FakeOllama(fail=True))
    worker = Worker(store, stock=2, use_llm=True)
    assert worker.think() >= 2
    assert store.stock_count() >= 2


# --- コマンド ----------------------------------------------------------


@pytest.fixture
def llm_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "llm.db"))
    return FakeOllama()


def test_llm_command_reports_a_working_server(llm_cli, monkeypatch, capsys):
    monkeypatch.setattr(local_llm, "_default_request", llm_cli)
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    assert main(["llm"]) == 0
    out = capsys.readouterr().out
    assert "使う AI: local" in out
    assert "使える" in out
    assert "llama3" in out


def test_llm_command_fails_when_local_is_chosen_but_down(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "llm.db"))
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    monkeypatch.setattr(local_llm, "_default_request", FakeOllama(fail=True))
    assert main(["llm"]) == 1
    assert "使えない" in capsys.readouterr().out


def test_llm_command_fails_when_nothing_works(tmp_path, monkeypatch, capsys):
    """既定（auto）のまま、サーバーもキーも無ければ失敗。"""
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "llm.db"))
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    monkeypatch.setattr(local_llm, "_default_request", FakeOllama(fail=True))
    assert main(["llm"]) == 1
    assert "どの AI も使えない" in capsys.readouterr().out


def test_llm_command_is_fine_when_the_llm_is_off(tmp_path, monkeypatch, capsys):
    """`off` は選んだ設定なので、動いていなくても失敗ではない。"""
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "llm.db"))
    monkeypatch.setenv("IDEAMAN_LLM", "off")
    assert main(["llm"]) == 0
    assert "LLM を使わない設定です" in capsys.readouterr().out
