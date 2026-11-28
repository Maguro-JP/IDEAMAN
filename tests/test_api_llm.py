"""API で呼ぶ AI の窓口（`api_llm.py`）と、`.env` の読み込み。"""

import json
import logging
import urllib.error

import pytest

from ideaman import api_llm, envfile, llm

KEY = "sk-test-himitsu-0123456789"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("IDEAMAN_API_URL", "https://api.example.com/v1/")
    monkeypatch.setenv("IDEAMAN_API_KEY", KEY)
    monkeypatch.setenv("IDEAMAN_API_MODEL", "some-model")


def reply(text):
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


def test_it_asks_in_the_openai_compatible_shape(configured):
    sent = {}

    def request(url, body, headers, timeout):
        sent.update(url=url, body=json.loads(body), headers=headers)
        return reply("  通知を一日一回にまとめる。 ")

    text = api_llm.complete("あなたは編集者", "直して", max_tokens=99, request=request)
    assert text == "通知を一日一回にまとめる。"
    assert sent["url"] == "https://api.example.com/v1/chat/completions"
    assert sent["headers"]["Authorization"] == f"Bearer {KEY}"
    assert sent["body"]["model"] == "some-model" and sent["body"]["max_tokens"] == 99
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user"]


@pytest.mark.parametrize("missing", ["IDEAMAN_API_URL", "IDEAMAN_API_KEY", "IDEAMAN_API_MODEL"])
def test_it_says_which_setting_is_missing(configured, monkeypatch, missing):
    monkeypatch.delenv(missing)
    assert not api_llm.available()
    assert missing in api_llm.problem()
    assert api_llm.complete("s", "p", request=lambda *a: pytest.fail("送ってはいけない")) is None


def test_the_key_is_not_sent_over_plain_http(configured, monkeypatch):
    monkeypatch.setenv("IDEAMAN_API_URL", "http://api.example.com/v1")
    assert "https" in api_llm.problem()
    assert api_llm.complete("s", "p", request=lambda *a: pytest.fail("送ってはいけない")) is None
    # 手元のサーバーだけは http でよい
    monkeypatch.setenv("IDEAMAN_API_URL", "http://127.0.0.1:8080/v1")
    assert api_llm.available()


def test_failures_fall_back_and_never_show_the_key(configured, caplog):
    """落ちても None を返すだけ。**鍵をログにも状態にも出さない。**"""

    def refused(url, body, headers, timeout):
        raise urllib.error.HTTPError(url, 401, f"bad key {KEY}", {}, None)

    def garbage(url, body, headers, timeout):
        return b"<html>not json</html>"

    def odd_shape(url, body, headers, timeout):
        return json.dumps({"choices": []}).encode()

    with caplog.at_level(logging.DEBUG):
        for request in (refused, garbage, odd_shape):
            assert api_llm.complete("s", "p", request=request) is None
    assert KEY not in caplog.text
    assert KEY not in json.dumps(api_llm.status())
    assert KEY not in json.dumps(llm.status()["api"])
    assert api_llm.status()["key"] is True


def test_auto_tries_local_first_then_the_api(configured, monkeypatch):
    """ローカル LLM が先。無いときだけ API に頼む。"""
    monkeypatch.setenv("IDEAMAN_LLM", "auto")
    asked = []
    backends = {
        "local": {"available": lambda: False, "complete": lambda *a, **k: asked.append("local")},
        "api": {
            "available": lambda: True,
            "complete": lambda *a, **k: asked.append("api") or "できた",
        },
        "anthropic": {
            "available": lambda: True,
            "complete": lambda *a, **k: asked.append("anthropic") or "x",
        },
    }
    monkeypatch.setattr(llm, "BACKENDS", backends)
    assert llm.complete("s", "p") == "できた"
    assert asked == ["local", "api"]
    monkeypatch.setenv("IDEAMAN_LLM", "api")
    asked.clear()
    assert llm.complete("s", "p") == "できた" and asked == ["api"]


def test_env_file_fills_what_is_missing_and_overrides_nothing(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "# 鍵\n"
        f'IDEAMAN_API_KEY="{KEY}"\n'
        "export IDEAMAN_API_MODEL=from-file\n"
        "IDEAMAN_API_URL=https://file.example.com/v1\n"
        "PATH=/evil\n"
        "IDEAMAN_EMPTY=\n"
        "こわれた行\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("IDEAMAN_API_KEY", raising=False)
    monkeypatch.delenv("IDEAMAN_API_URL", raising=False)
    monkeypatch.setenv("IDEAMAN_API_MODEL", "from-env")
    path_before = __import__("os").environ["PATH"]

    loaded = envfile.load(env)
    try:
        assert sorted(loaded) == ["IDEAMAN_API_KEY", "IDEAMAN_API_URL"]
        assert api_llm.settings() == ("https://file.example.com/v1", KEY, "from-env")
        assert __import__("os").environ["PATH"] == path_before  # 関係の無い名前は入れない
    finally:
        for name in loaded:
            monkeypatch.delenv(name, raising=False)


def test_a_missing_env_file_is_fine(tmp_path):
    assert envfile.load(tmp_path / "none.env") == []
