"""本物の Claude API につながるかを 1 回だけ確かめる。標準ライブラリだけで動く。

    python3 extension/scripts/api_check.py

鍵（`IDEAMAN_ANTHROPIC_API_KEY`、無ければ `ANTHROPIC_API_KEY`）の値は出さない。出すのは有無と、API の応答だけ。
終了コードは、つながって案まで出たら 0、どこかで止まったら 1。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))

from idea_kit import Ideas, connectors  # noqa: E402


def main() -> int:
    key = connectors.env_key()
    names = "、".join(n for n in connectors.KEY_NAMES if os.environ.get(n)) or "どれも無い"
    print(f"1. 鍵: {'あり' if key else 'なし'}（見つかった名前: {names}）")
    if not key:
        print("   鍵がこのシェルに届いていません。クラウドのセッションには ANTHROPIC_API_KEY という")
        print("   名前の変数が届かないので、IDEAMAN_ANTHROPIC_API_KEY の名前で入れてください。")
        return 1

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/models",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:  # noqa: S310 https の固定の場所
            models = [m["id"] for m in json.loads(res.read()).get("data", [])]
    except urllib.error.HTTPError as exc:
        print(f"2. API に届いたが断られました: HTTP {exc.code}（401 は鍵が違う、403 は権限）")
        return 1
    except Exception as exc:
        print(f"2. API に届きません: {type(exc).__name__}（環境のネットワークの許可を見てください）")
        return 1
    print(f"2. API に届きました。使えるモデル {len(models)} 個: {'、'.join(models[:6])}")

    model = os.environ.get("IDEAMAN_ANTHROPIC_MODEL") or "claude-opus-5"
    if models and model not in models:
        print(f"   既定のモデル {model} が一覧にありません。{models[0]} で試します。")
        model = models[0]
    ai = connectors.anthropic(model=model)
    reply = ai("短く答える。", "「通知」という語を使って、10 字以内の日本語を 1 つだけ書いて。")
    print(f"3. 素の応答（{model}）: {reply!r}")
    if not reply:
        print("   応答が空でした。")
        return 1

    ideas = Ideas(complete=ai)
    ideas.set_theme("予約の流れを直す", ["通知", "締切", "在庫"])
    thought = ideas.think(drafts=3)
    print(f"4. その場で考える: source={thought['source']}")
    print(f"   案: {thought['text']}")
    print(f"   根拠: {thought.get('why')}")
    print(f"   最初の一手: {thought.get('first_step')}")
    for d in thought.get("thought") or []:
        print(f"   - 種: {d['sketch']}\n     展開: {d['idea'] or '（なし）'} / 捨てた理由: {d['rejected'] or 'なし'}")
    polished = ideas.next()
    print(f"5. 整える: source={polished['source']} / {polished['text']}")
    ok = thought["source"] == "ai"
    print("結果: " + ("本物の API で案まで出ました" if ok else "つながったが、案は型のままでした（検品で全部落ちた）"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
