"""IDEAMAN の MCP サーバー。

Claude から、裏で溜まり続けているアイデアを覗けるようにする。

    claude mcp add ideaman -- python -m ideaman.mcp_server

想定している使われ方: ワーカーが裏で考え続けて在庫を溜めている。ユーザーが
Claude に「何か良いアイデアない?」と聞くと、Claude は自分で考えるのに加えて
ここを見に行く。Claude 自身の思考には出てこない、衝突ベースの外部の視点が
混ざる。

`mcp` はこのモジュールの中でだけ import する（入っていない環境でも本体と
テストが動くように）。
"""

from __future__ import annotations

from . import tools
from .store import Store

SERVER_NAME = tools.SERVER_NAME


def build_server(store: Store):
    """MCP サーバーを組み立てて返す。

    MCP SDK 2.x の `MCPServer` を使う（1.x の `FastMCP` は無くなった）。

    Raises:
        ImportError: `mcp` が入っていない場合。
    """
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations

    mcp = MCPServer(SERVER_NAME)

    # 道具の中身は `tools.py` にある（SDK の無い口と同じものを出すため）。
    # ここでは store を束ねて、SDK に引数の形と説明を読ませるだけ。
    for tool in tools.TOOLS:
        mcp.tool(
            name=tool.name,
            annotations=ToolAnnotations(
                title=tool.title,
                read_only_hint=tool.read_only,
                destructive_hint=False,
                idempotent_hint=tool.idempotent,
                open_world_hint=False,
            ),
        )(tool.bound(store))

    return mcp


def main() -> int:
    from . import envfile

    envfile.load()
    store = Store()
    try:
        mcp = build_server(store)
    except ImportError:
        # SDK が無くても話せる（`port.py`）。入れてくれとは言わない。
        import sys

        from . import port

        try:
            return port.serve_stdio(store, sys.stdin, sys.stdout)
        finally:
            store.close()
    try:
        mcp.run()
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
