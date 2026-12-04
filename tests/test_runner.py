"""自前ランナー（`ideaman/runner.py`）の試験。

ネットワークにも実際のサーバーにも出ない。要求とプロセス起動は
差し替えて、探し方・起動の成否・応答の読み方だけを見る。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ideaman import llm, runner

# ---------------------------------------------------------------------------
# 模型の探し方
# ---------------------------------------------------------------------------


def _fake_store(tmp_path: Path, name: str = "qwen3", tag: str = "4b") -> Path:
    """Ollama の保存場所の形をした偽の置き場所を作る。"""
    root = tmp_path / "ollama"
    digest = "a" * 64
    blob = root / "blobs" / f"sha256-{digest}"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"GGUF")
    manifest = (
        root / "manifests" / "registry.ollama.ai" / "library" / name / tag
    )
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "layers": [
                    {
                        "mediaType": "application/vnd.ollama.image.model",
                        "digest": f"sha256:{digest}",
                    },
                    {
                        "mediaType": "application/vnd.ollama.image.template",
                        "digest": "sha256:" + "b" * 64,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return blob


def test_resolve_ollama_gguf_by_name(tmp_path):
    blob = _fake_store(tmp_path)
    assert runner.resolve_ollama_gguf("qwen3:4b", [tmp_path / "ollama"]) == blob


def test_resolve_ollama_gguf_without_name_finds_first(tmp_path):
    blob = _fake_store(tmp_path)
    assert runner.resolve_ollama_gguf(None, [tmp_path / "ollama"]) == blob


def test_resolve_ollama_gguf_missing_returns_none(tmp_path):
    assert runner.resolve_ollama_gguf("qwen3:4b", [tmp_path / "ollama"]) is None


def test_find_model_file_prefers_explicit_env(tmp_path, monkeypatch):
    model = tmp_path / "mine.gguf"
    model.write_bytes(b"GGUF")
    monkeypatch.setenv("IDEAMAN_MODEL_FILE", str(model))
    assert runner.find_model_file() == model


def test_find_model_file_from_models_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("IDEAMAN_MODEL_FILE", raising=False)
    monkeypatch.delenv("IDEAMAN_LOCAL_MODEL", raising=False)
    monkeypatch.setenv("IDEAMAN_MODELS_DIR", str(tmp_path))
    (tmp_path / "qwen3.5-4b.gguf").write_bytes(b"GGUF")
    assert runner.find_model_file() == tmp_path / "qwen3.5-4b.gguf"


def test_find_binary_from_env(tmp_path, monkeypatch):
    binary = tmp_path / "llama-server"
    binary.write_bytes(b"#!/bin/sh\n")
    monkeypatch.setenv("IDEAMAN_LLAMA_SERVER", str(binary))
    assert runner.find_binary() == binary


def test_find_binary_env_pointing_nowhere_returns_none(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLAMA_SERVER", str(tmp_path / "nope"))
    assert runner.find_binary() is None


# ---------------------------------------------------------------------------
# サーバーの起動
# ---------------------------------------------------------------------------


class FakeProc:
    def __init__(self, exit_code: int | None = None) -> None:
        self._exit_code = exit_code
        self.terminated = False

    def poll(self):
        return self._exit_code

    def terminate(self):
        self.terminated = True
        self._exit_code = 0

    def wait(self, timeout=None):
        return self._exit_code

    def kill(self):
        self._exit_code = -9


def _server(tmp_path, *, request, popen, health_timeout=5.0) -> runner.RunnerServer:
    return runner.RunnerServer(
        tmp_path / "llama-server",
        tmp_path / "model.gguf",
        port=18123,
        popen=popen,
        request=request,
        health_timeout=health_timeout,
    )


def test_ensure_started_uses_an_already_healthy_server(tmp_path):
    calls = []

    def popen(*args, **kwargs):
        calls.append(args)
        return FakeProc()

    server = _server(tmp_path, request=lambda *a: b"{}", popen=popen)
    assert server.ensure_started() is True
    assert calls == []  # 既に応答するなら起動しない


def test_ensure_started_spawns_and_waits_for_health(tmp_path):
    state = {"up": False}
    commands = []

    def request(method, url, body, timeout):
        if not state["up"]:
            raise OSError("まだ")
        return b"{}"

    def popen(command, **kwargs):
        commands.append(command)
        state["up"] = True
        return FakeProc()

    server = _server(tmp_path, request=request, popen=popen)
    assert server.ensure_started() is True
    # 文脈の長さを固定して起動する（模型の最大に任せると小さい機械で落ちる）
    assert "--ctx-size" in commands[0]


def test_ensure_started_fails_when_the_process_exits(tmp_path):
    def request(method, url, body, timeout):
        raise OSError("繋がらない")

    server = _server(
        tmp_path, request=request, popen=lambda *a, **k: FakeProc(exit_code=1)
    )
    assert server.ensure_started() is False


def test_ensure_started_retries_on_another_port_when_the_first_process_exits(
    tmp_path, monkeypatch
):
    """ポートは取るだけでは押さえられない（bind して即解放するので、実際に
    サーバーが bind するまでの間に他が取ることがある）。競合して子プロセスが
    起動中に終わったら、諦めずに別のポートを取り直して再試行すること。"""
    free_ports = iter([18124, 18125, 18126])
    monkeypatch.setattr(runner, "_free_port", lambda: next(free_ports))
    state = {"up": False}
    commands = []

    def request(method, url, body, timeout):
        if not state["up"]:
            raise OSError("繋がらない")
        return b"{}"

    def popen(command, **kwargs):
        commands.append(command)
        if len(commands) == 1:
            # 最初のポートは競合で取られていて、サーバーが即終了する。
            return FakeProc(exit_code=1)
        state["up"] = True
        return FakeProc()

    server = _server(tmp_path, request=request, popen=popen)
    assert server.ensure_started() is True
    assert len(commands) == 2
    ports = [c[c.index("--port") + 1] for c in commands]
    assert ports[0] == "18123"
    assert ports[1] != "18123"
    assert server.port == int(ports[1])
    assert server.base_url == f"http://127.0.0.1:{ports[1]}"


def test_ensure_started_gives_up_after_retrying_other_ports(tmp_path, monkeypatch):
    """別ポートで再試行しても子プロセスが毎回終わるなら、無限に繰り返さず
    False を返すこと（模型が壊れている等の、ポート以外の失敗を隠さない）。"""
    free_ports = iter([18124, 18125, 18126, 18127])
    monkeypatch.setattr(runner, "_free_port", lambda: next(free_ports))
    commands = []

    def request(method, url, body, timeout):
        raise OSError("繋がらない")

    def popen(command, **kwargs):
        commands.append(command)
        return FakeProc(exit_code=1)

    server = _server(tmp_path, request=request, popen=popen)
    assert server.ensure_started() is False
    assert 2 <= len(commands) <= 3
    ports = [c[c.index("--port") + 1] for c in commands]
    assert len(set(ports)) == len(ports)  # 毎回違うポートで試す


# ---------------------------------------------------------------------------
# 文章を頼む
# ---------------------------------------------------------------------------


class FakeServer:
    base_url = "http://127.0.0.1:18123"

    def __init__(self, ok: bool = True) -> None:
        self._ok = ok

    def ensure_started(self) -> bool:
        return self._ok


def _chat_reply(content: str) -> bytes:
    return json.dumps(
        {"choices": [{"message": {"content": content}}]}
    ).encode("utf-8")


def test_complete_reads_the_reply(tmp_path):
    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=lambda *a: _chat_reply("  答え  "),
    )
    assert local.complete("system", "prompt") == "答え"


def test_complete_strips_a_thinking_block(tmp_path):
    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=lambda *a: _chat_reply("<think>考え中</think>本文"),
    )
    assert local.complete("system", "prompt") == "本文"


def test_complete_returns_none_when_the_server_wont_start(tmp_path):
    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(ok=False),
        request=lambda *a: _chat_reply("答え"),
    )
    assert local.complete("system", "prompt") is None


def test_complete_disables_thinking_when_asked(tmp_path):
    bodies = []

    def request(method, url, body, timeout):
        bodies.append(json.loads(body))
        return _chat_reply("答え")

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=request,
    )
    assert local.complete("system", "prompt", thinking="disabled") == "答え"
    assert bodies[0]["chat_template_kwargs"] == {"enable_thinking": False}


def test_complete_retries_without_thinking_when_the_body_is_empty(tmp_path):
    """思考型の模型は上限の文字数を全部思考に使って本文が空になることがある
    （実機 qwen3.5: completion_tokens=512、content=''、finish_reason=length）。
    そのまま None にすると仕上げが永遠にテンプレートへ落ちる。思考を切って
    もう一度だけ頼む。"""
    bodies = []
    replies = iter([_chat_reply(""), _chat_reply("整えた文")])

    def request(method, url, body, timeout):
        bodies.append(json.loads(body))
        return next(replies)

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=request,
    )
    assert local.complete("system", "prompt") == "整えた文"
    assert len(bodies) == 2
    assert "chat_template_kwargs" not in bodies[0]
    assert bodies[1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_complete_treats_an_unterminated_thinking_block_as_empty(tmp_path):
    """上限で切れた思考は `</think>` が無く、本文が始まっていない。
    思考の塊だけを本文として返してはいけない（空と同じ扱いで頼み直す）。"""
    replies = iter([_chat_reply("<think>考え中"), _chat_reply("本文")])

    def request(method, url, body, timeout):
        return next(replies)

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=request,
    )
    assert local.complete("system", "prompt") == "本文"


def test_complete_gives_up_after_one_retry(tmp_path):
    bodies = []

    def request(method, url, body, timeout):
        bodies.append(json.loads(body))
        return _chat_reply("")

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=request,
    )
    assert local.complete("system", "prompt") is None
    assert len(bodies) == 2   # 頼み直しは 1 回だけ


def test_complete_does_not_retry_when_thinking_is_already_disabled(tmp_path):
    bodies = []

    def request(method, url, body, timeout):
        bodies.append(json.loads(body))
        return _chat_reply("")

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf",
        server=FakeServer(),
        request=request,
    )
    assert local.complete("system", "prompt", thinking="disabled") is None
    assert len(bodies) == 1


def test_check_reports_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAMAN_LLAMA_SERVER", str(tmp_path / "nope"))
    local = runner.LocalRunner(model_file=tmp_path / "model.gguf")
    info = local.check()
    assert info["available"] is False
    assert "llama-server" in info["detail"]


# ---------------------------------------------------------------------------
# 窓口の順番（自前ランナーが第一、Ollama 互換が次）
# ---------------------------------------------------------------------------


class _Stub:
    def __init__(self, text):
        self._text = text

    def complete(self, system, prompt, *, max_tokens, thinking="default"):
        return self._text

    def available(self):
        return self._text is not None


def test_gateway_prefers_the_runner(monkeypatch):
    monkeypatch.setattr(llm.runner, "LocalRunner", lambda: _Stub("自前の答え"))
    monkeypatch.setattr(llm.local_llm, "LocalLLM", lambda: _Stub("ollama の答え"))
    assert llm._local_complete("s", "p", max_tokens=10, thinking="default") == "自前の答え"


def test_gateway_falls_back_to_ollama_compat(monkeypatch):
    monkeypatch.setattr(llm.runner, "LocalRunner", lambda: _Stub(None))
    monkeypatch.setattr(llm.local_llm, "LocalLLM", lambda: _Stub("ollama の答え"))
    assert llm._local_complete("s", "p", max_tokens=10, thinking="default") == "ollama の答え"


@pytest.fixture(autouse=True)
def _no_shared_server():
    runner._reset_shared()
    yield
    runner._reset_shared()
