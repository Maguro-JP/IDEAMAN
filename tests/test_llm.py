"""LLM の窓口。どの AI を使うかはここで切り替える。

**ネットワークには出ない。** バックエンドを偽物に差し替えて動かす。
見るのは窓口の約束ごと:

- 既定は `auto`（ローカル LLM を第一にし、動いていなければ Anthropic、
  無ければオフライン）
- `local` は手元のサーバーだけ、`anthropic` は Claude だけ、`off` は使わない
- 新しい AI は窓口に足せば選べる。呼び出し側は変わらない
"""

import pytest

from ideaman import llm


@pytest.fixture
def fake_backends():
    """バックエンドを偽物に置き換える。試験が終わったら元に戻す。"""
    saved = dict(llm.BACKENDS)
    states = {
        "local": {"calls": [], "reply": None, "on": True},
        "anthropic": {"calls": [], "reply": None, "on": True},
    }

    def make(state):
        def available():
            return state["on"]

        def complete(system, prompt, *, max_tokens, thinking):
            state["calls"].append((system, prompt))
            return state["reply"]

        return {"available": available, "complete": complete}

    for name, state in states.items():
        llm.BACKENDS[name] = make(state)
    yield states
    llm.BACKENDS.clear()
    llm.BACKENDS.update(saved)


# --- 切り替え ----------------------------------------------------------


def test_the_default_is_local_first(monkeypatch):
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    assert llm.provider() == "auto"


def test_local_is_selected_by_the_env_var(monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    assert llm.provider() == "local"


def test_anthropic_is_selected_by_the_env_var(monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLM", "anthropic")
    assert llm.provider() == "anthropic"


def test_off_turns_the_llm_off(monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLM", "off")
    assert llm.provider() == "off"


def test_an_unknown_value_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLM", "something-else")
    assert llm.provider() == "auto"


def test_a_registered_backend_can_be_selected(monkeypatch, fake_backends):
    llm.register(
        "fake-ai",
        available=lambda: True,
        complete=lambda system, prompt, **kwargs: "fake answer",
    )
    monkeypatch.setenv("IDEAMAN_LLM", "fake-ai")
    assert llm.provider() == "fake-ai"
    assert llm.complete("system", "prompt") == "fake answer"


def test_the_anthropic_model_is_the_one_we_intend():
    assert llm.ANTHROPIC_MODEL == "claude-opus-5"


# --- 順番 --------------------------------------------------------------


def test_complete_uses_the_local_backend_first(monkeypatch, fake_backends):
    """`auto` はローカル LLM を第一にする。"""
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    fake_backends["local"]["reply"] = "local answer"
    fake_backends["anthropic"]["reply"] = "anthropic answer"
    assert llm.complete("system", "prompt") == "local answer"
    assert not fake_backends["anthropic"]["calls"]


def test_complete_falls_back_to_anthropic_when_local_is_down(
    monkeypatch, fake_backends
):
    """ローカルが動いていなければ Anthropic に回る。"""
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    fake_backends["local"]["reply"] = None
    fake_backends["anthropic"]["reply"] = "anthropic answer"
    assert llm.complete("system", "prompt") == "anthropic answer"
    assert fake_backends["local"]["calls"]
    assert fake_backends["anthropic"]["calls"]


def test_complete_returns_none_when_nothing_works(monkeypatch, fake_backends):
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    fake_backends["local"]["reply"] = None
    fake_backends["anthropic"]["reply"] = None
    assert llm.complete("system", "prompt") is None


def test_local_only_does_not_fall_back_to_anthropic(monkeypatch, fake_backends):
    """`local` を選んだら、キーがあっても Anthropic には行かない。"""
    monkeypatch.setenv("IDEAMAN_LLM", "local")
    fake_backends["local"]["reply"] = None
    fake_backends["anthropic"]["reply"] = "anthropic answer"
    assert llm.complete("system", "prompt") is None
    assert not fake_backends["anthropic"]["calls"]


def test_off_never_calls_a_backend(monkeypatch, fake_backends):
    monkeypatch.setenv("IDEAMAN_LLM", "off")
    fake_backends["local"]["reply"] = "local answer"
    fake_backends["anthropic"]["reply"] = "anthropic answer"
    assert llm.complete("system", "prompt") is None
    assert not fake_backends["local"]["calls"]
    assert not fake_backends["anthropic"]["calls"]


# --- 使えるか ----------------------------------------------------------


def test_available_is_false_when_nothing_works(monkeypatch, fake_backends):
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    fake_backends["local"]["on"] = False
    fake_backends["anthropic"]["on"] = False
    assert not llm.available()


def test_available_is_true_when_one_backend_works(monkeypatch, fake_backends):
    monkeypatch.delenv("IDEAMAN_LLM", raising=False)
    fake_backends["local"]["on"] = False
    fake_backends["anthropic"]["on"] = True
    assert llm.available()


def test_one_falling_ai_does_not_close_the_window(monkeypatch):
    """登録した AI が例外を出しても、次の AI を試すこと。"""

    def down(system, prompt, **_):
        raise RuntimeError("落ちた")

    monkeypatch.setitem(llm.BACKENDS, "down", {"available": lambda: True, "complete": down})
    monkeypatch.setitem(
        llm.BACKENDS, "up", {"available": lambda: True, "complete": lambda s, p, **_: "答え"}
    )
    monkeypatch.setattr(llm, "_order", lambda: ["down", "up"])
    assert llm.complete("s", "p") == "答え"
