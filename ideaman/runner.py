"""自前のローカル推論ランナー。GGUF を直接読み、推論サーバーを自前で立てる。

Ollama のような外の道具に依存しないためのもの。模型の実体は GGUF
ファイルで、推論の実行そのものは llama.cpp の `llama-server` に任せる。
ここは模型と実行ファイルの置き場所探し、サーバーの起動と停止、
HTTP で文章を頼むところを持つ。どの AI を使うかの選択は `llm` が持つ。

- 依存は標準ライブラリだけ（サーバーの起動は `subprocess`）
- 模型の探し方:
  1. `IDEAMAN_MODEL_FILE`（GGUF への道）
  2. `IDEAMAN_MODELS_DIR`、無ければ `~/.ideaman/models` の `*.gguf`
  3. Ollama の保存場所の目録（manifest）から GGUF を引く。
     サーバーと話すのではなく、既にある模型のファイルを再利用するだけ
  `IDEAMAN_LOCAL_MODEL` があれば、その名前の模型を優先する
- 実行ファイルの探し方:
  1. `IDEAMAN_LLAMA_SERVER`
  2. リポジトリの `tools/llama/llama-server`
  3. PATH の `llama-server`
- サーバーは初回の利用で起動し、プロセスの終わりで止める
- 起動できなければ例外ではなく None を返す（`local_llm` と同じ約束。
  **動いていないせいで壊れてはいけない**）
"""

from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

#: 文章を頼むときの待ち時間の上限（秒）。自前のサーバーは手元の模型で
#: 遅いことがある。`IDEAMAN_RUNNER_TIMEOUT` で変える。
def _complete_timeout() -> float:
    try:
        return float(os.environ.get("IDEAMAN_RUNNER_TIMEOUT", "600"))
    except ValueError:
        return 600.0


#: サーバーの起動（模型の読み込み）を待つ上限（秒）。
HEALTH_TIMEOUT = 180.0


def _context_size() -> int:
    """サーバーの文脈の長さ。`IDEAMAN_RUNNER_CTX` で変える。

    模型の最大（25万超）に任せると、その分の記憶領域を取りにいって
    小さい機械では模型を読む前に落ちる。IDEAMAN の頼みは短いので
    既定は 4096 で十分。
    """
    try:
        return int(os.environ.get("IDEAMAN_RUNNER_CTX", "4096"))
    except ValueError:
        return 4096

#: 健康確認の間隔（秒）。
HEALTH_INTERVAL = 0.5

#: 1 回の仕上げで頼む量の上限。
MAX_TOKENS = 512

#: 要求の形。`request` を差し替えると、ネットワークに出ずに動く。
Request = Callable[[str, str, bytes | None, float], bytes]

#: プロセス起動の形。差し替えると、実際に起動せずに動く。
Popen = Callable[..., subprocess.Popen]


def _default_request(method: str, url: str, body: bytes | None, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, data=body, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


# ---------------------------------------------------------------------------
# 置き場所探し
# ---------------------------------------------------------------------------


def models_dir() -> Path:
    """自前の模型の置き場所。`IDEAMAN_MODELS_DIR` で変える。"""
    raw = os.environ.get("IDEAMAN_MODELS_DIR")
    return Path(raw) if raw else Path.home() / ".ideaman" / "models"


def _wanted_model() -> str | None:
    """優先する模型の名前。`IDEAMAN_LOCAL_MODEL` を `local_llm` と共有する。"""
    return os.environ.get("IDEAMAN_LOCAL_MODEL") or None


def _split_name(name: str) -> tuple[str, str]:
    """`qwen3:4b` を (`qwen3`, `4b`) に分ける。札が無ければ `latest`。"""
    if ":" in name:
        model, tag = name.rsplit(":", 1)
        return model, tag
    return name, "latest"


def ollama_roots() -> list[Path]:
    """Ollama の保存場所の候補。模型のファイルの再利用のためだけに読む。"""
    roots = []
    raw = os.environ.get("OLLAMA_MODELS")
    if raw:
        roots.append(Path(raw))
    roots.append(Path.home() / ".ollama" / "models")
    return roots


def resolve_ollama_gguf(name: str | None, roots: list[Path] | None = None) -> Path | None:
    """Ollama の目録から模型の GGUF ファイルを引く。無ければ None。

    目録は `<保存場所>/manifests/registry.ollama.ai/library/<模型>/<札>`
    の JSON で、模型の実体は `application/vnd.ollama.image.model` の層が
    指す `<保存場所>/blobs/sha256-<digest>` のファイル。
    """
    for root in roots if roots is not None else ollama_roots():
        library = root / "manifests" / "registry.ollama.ai" / "library"
        manifests: list[Path] = []
        if name:
            model, tag = _split_name(name)
            manifests = [library / model / tag]
        elif library.is_dir():
            manifests = sorted(p for p in library.glob("*/*") if p.is_file())
        for manifest in manifests:
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except Exception:
                continue
            for layer in data.get("layers") or []:
                if not isinstance(layer, dict):
                    continue
                if layer.get("mediaType") != "application/vnd.ollama.image.model":
                    continue
                digest = str(layer.get("digest") or "")
                if digest.startswith("sha256:"):
                    blob = root / "blobs" / f"sha256-{digest[len('sha256:'):]}"
                    if blob.is_file():
                        return blob
    return None


def find_model_file() -> Path | None:
    """使う GGUF を探す。探し方はモジュールの冒頭のとおり。"""
    raw = os.environ.get("IDEAMAN_MODEL_FILE")
    if raw:
        path = Path(raw)
        return path if path.is_file() else None
    wanted = _wanted_model()
    directory = models_dir()
    if directory.is_dir():
        files = sorted(directory.glob("*.gguf"))
        if wanted:
            base, _ = _split_name(wanted)
            for path in files:
                if base in path.name:
                    return path
        if files:
            return files[0]
    return resolve_ollama_gguf(wanted)


def find_binary() -> Path | None:
    """`llama-server` を探す。探し方はモジュールの冒頭のとおり。"""
    raw = os.environ.get("IDEAMAN_LLAMA_SERVER")
    if raw:
        path = Path(raw)
        return path if path.is_file() else None
    bundled = Path(__file__).resolve().parent.parent / "tools" / "llama" / "llama-server"
    if bundled.is_file():
        return bundled
    found = shutil.which("llama-server")
    return Path(found) if found else None


def _free_port() -> int:
    """空いているポートを 1 つ取る。

    取るだけでは押さえられない（bind して即解放するので、実際に使う側が
    bind するまでの間に他が取ることがある）。競合したときの復旧は
    `RunnerServer.ensure_started` の別ポートでの再試行が担う。
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


#: 起動の試行回数。子プロセスが起動中に終わったら（ポート競合の典型）、
#: 別のポートを取り直してここまで再試行する。
START_ATTEMPTS = 3


# ---------------------------------------------------------------------------
# サーバーの起動と停止
# ---------------------------------------------------------------------------


class RunnerServer:
    """自前の推論サーバー 1 台の起動と停止。

    `llama-server` を子プロセスで立て、`GET /health` が返るまで待つ。
    """

    def __init__(
        self,
        binary: Path,
        model_file: Path,
        *,
        port: int | None = None,
        popen: Popen | None = None,
        request: Request | None = None,
        health_timeout: float = HEALTH_TIMEOUT,
    ) -> None:
        self.binary = binary
        self.model_file = model_file
        self.port = port if port is not None else _free_port()
        self._popen = popen or subprocess.Popen
        self._request = request or _default_request
        self._health_timeout = health_timeout
        self._proc: subprocess.Popen | None = None
        self._started_by_us = False

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def healthy(self) -> bool:
        """サーバーが応答するか。"""
        try:
            self._request("GET", f"{self.base_url}/health", None, 3.0)
        except Exception:
            return False
        return True

    def ensure_started(self) -> bool:
        """サーバーを起こす。既に起きていれば何もしない。成否を返す。

        子プロセスが起動中に終わったら、ポート競合（取ったポートを実際に
        bind する前に他に取られた）とみて、別のポートを取り直して
        `START_ATTEMPTS` 回まで再試行する。起動が時間切れのとき（プロセスは
        生きている）は二重に起こさないよう再試行しない。
        """
        if self._proc is not None and self._proc.poll() is None:
            return True
        if self.healthy():
            # 別の機会に起こした自前のサーバーが生きている。
            return True
        for attempt in range(START_ATTEMPTS):
            if attempt:
                self.port = _free_port()
                if self.healthy():
                    # 取り直したポートに自前のサーバーが既に生きている。
                    return True
            if self._start_once():
                return True
            if self._proc is None or self._proc.poll() is None:
                # 起動そのものが失敗したか、生きているのに応答が無い。
                # 別ポートで起こし直しても解決しないので諦める。
                return False
            # 子プロセスが起動中に終わった。次の周で別ポートを試す。
        return False

    def _start_once(self) -> bool:
        """今のポートで 1 回だけ起動を試み、健康確認まで待つ。"""
        command = [
            str(self.binary),
            "-m",
            str(self.model_file),
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            "--ctx-size",
            str(_context_size()),
        ]
        try:
            log_file = self.model_file.parent / "ideaman-runner.log"
            sink = open(log_file, "ab")  # noqa: SIM115 - サーバーの間開いたまま
        except Exception:
            sink = subprocess.DEVNULL  # type: ignore[assignment]
        try:
            self._proc = self._popen(
                command, stdout=sink, stderr=subprocess.STDOUT
            )
        except Exception:
            log.warning("推論サーバーを起動できなかった", exc_info=True)
            return False
        self._started_by_us = True
        deadline = time.monotonic() + self._health_timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                log.warning("推論サーバーが起動中に終わった")
                return False
            if self.healthy():
                return True
            time.sleep(HEALTH_INTERVAL)
        log.warning("推論サーバーの起動が時間切れになった")
        return False

    def stop(self) -> None:
        """自分で起こしたサーバーを止める。"""
        if self._proc is not None and self._started_by_us:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=10)
            except Exception:
                with contextlib.suppress(Exception):
                    self._proc.kill()
            self._proc = None
            self._started_by_us = False


#: プロセスの中で共有するサーバー。`LocalRunner` は呼び出しごとに作られる
#: ので、サーバーはここに 1 台だけ持つ。
_shared: RunnerServer | None = None
_shared_key: tuple[str, str] | None = None


def _shared_server(binary: Path, model_file: Path) -> RunnerServer:
    global _shared, _shared_key
    key = (str(binary), str(model_file))
    if _shared is None or _shared_key != key:
        if _shared is not None:
            _shared.stop()
        _shared = RunnerServer(binary, model_file)
        _shared_key = key
        atexit.register(_shared.stop)
    return _shared


def _reset_shared() -> None:
    """共有サーバーを忘れる。試験用。"""
    global _shared, _shared_key
    if _shared is not None:
        _shared.stop()
    _shared = None
    _shared_key = None


# ---------------------------------------------------------------------------
# 文章を頼む
# ---------------------------------------------------------------------------


def _strip_thinking(text: str) -> str:
    """思考の塊が本文に混ざっていたら、それより後ろだけを返す。

    上限で切れて `</think>` が無い思考は、本文が始まっていない。
    塊だけを本文として返さないよう、空として扱う（呼び出し側が
    思考を切って頼み直す判断に使う）。
    """
    text = text.strip()
    if "</think>" in text:
        return text.rsplit("</think>", 1)[1].strip()
    if text.startswith("<think>"):
        return ""
    return text


class LocalRunner:
    """自前ランナーと話す。`local_llm.LocalLLM` と同じ形（available /
    complete / check）。依存は標準ライブラリだけ。"""

    def __init__(
        self,
        model_file: Path | None = None,
        binary: Path | None = None,
        *,
        request: Request | None = None,
        server: RunnerServer | None = None,
    ) -> None:
        self._model_file = model_file
        self._binary = binary
        self._request = request or _default_request
        self._server = server

    def model_file(self) -> Path | None:
        if self._model_file is None:
            self._model_file = find_model_file()
        return self._model_file

    def binary(self) -> Path | None:
        if self._binary is None:
            self._binary = find_binary()
        return self._binary

    def available(self) -> bool:
        """実行ファイルと模型が揃っているか（起動はしない）。"""
        return self.binary() is not None and self.model_file() is not None

    def _server_or_none(self) -> RunnerServer | None:
        if self._server is not None:
            return self._server
        binary, model_file = self.binary(), self.model_file()
        if binary is None or model_file is None:
            return None
        return _shared_server(binary, model_file)

    def _ask(
        self, server: RunnerServer, payload: dict, timeout: float | None = None
    ) -> str | None:
        """サーバーに 1 回頼んで、思考を取り除いた本文を返す。

        応答が取れない・形がおかしいときは None。本文が空（思考だけで
        終わった）のときは空文字列を返し、失敗と区別する。

        `timeout` は 1 回の要求で待つ上限（秒）。渡さなければ
        `_complete_timeout()` の既定。締め切りのある経路（朝配信）は
        必ず渡す——既定の 600 秒のままでは、空応答や時間切れが
        1 回起きるだけで配信枠が吹き飛ぶ。
        """
        try:
            body = self._request(
                "POST",
                f"{server.base_url}/v1/chat/completions",
                json.dumps(payload).encode("utf-8"),
                timeout if timeout is not None else _complete_timeout(),
            )
            data = json.loads(body)
        except Exception:
            log.warning("自前ランナーに頼めなかったため素の文を使います", exc_info=True)
            return None
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices or not isinstance(choices[0], dict):
            return None
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            return None
        return _strip_thinking(content)

    def complete(
        self,
        system: str,
        prompt: str,
        *,
        max_tokens: int = MAX_TOKENS,
        thinking: str = "default",
        timeout: float | None = None,
    ) -> str | None:
        """1 回だけ文章を頼む。取れなければ None。

        `thinking="disabled"` のときは、模型の思考を切るようサーバーに
        伝える。思考型の模型は、切らないと上限の文字数を全部思考に
        使って本文が空になることがある。実際、仕上げ（思考を切らない
        呼び出し）では qwen3.5 が 512 トークン全部を思考に使い、
        本文が空で返るのが常態化していた（finish_reason=length、
        reasoning だけが返る）。本文が空だったら、思考を切って
        もう一度だけ頼む。頼み直しは 1 回だけ。
        """
        server = self._server_or_none()
        if server is None or not server.ensure_started():
            return None
        model_file = self.model_file()
        payload = {
            "model": model_file.name if model_file else "ideaman",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "stream": False,
        }
        if thinking == "disabled":
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        text = self._ask(server, payload, timeout)
        if text == "" and thinking != "disabled":
            log.info("本文が空だったため、思考を切って頼み直す")
            payload["chat_template_kwargs"] = {"enable_thinking": False}
            retry = self._ask(server, payload, timeout)
            if retry:
                text = retry
        return text or None

    def check(self) -> dict:
        """使えるかどうかの確認。CLI の `ideaman llm` が読む。"""
        binary, model_file = self.binary(), self.model_file()
        if binary is None:
            return {
                "available": False,
                "model": None,
                "detail": "llama-server が無い（IDEAMAN_LLAMA_SERVER で場所を指定できる）",
            }
        if model_file is None:
            return {
                "available": False,
                "model": None,
                "detail": "GGUF の模型が無い（IDEAMAN_MODEL_FILE で指定できる）",
            }
        return {
            "available": True,
            "model": model_file.name,
            "detail": f"自前ランナーで模型 {model_file.name} を使う",
        }
