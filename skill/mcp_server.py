"""IDEAMAN のアイデア生成手順を配る MCP サーバー。

IDEAMAN 本体の `ideaman/mcp_server.py` が「溜まったアイデア」を配るのに
対し、こちらは「アイデアの作り方そのもの」を配る。受け取った側の AI が
`SKILL.md` の手順を読み、手順の段に対応する道具で材料を衝突させれば、
IDEAMAN 本体が無くても同じ手順でアイデアを作れる。

依存は標準ライブラリだけ。MCP は JSON-RPC 2.0 を標準入出力でやり取りする
プロトコルなので、SDK が無い環境でもそのまま動く。

    python3 skill/mcp_server.py

提供するもの:
- resource `ideaman-skill://procedure` — 手順書 (SKILL.md) そのもの
- resource `ideaman-skill://pools` — 手順で使う語彙プールと文型 (data/pools.json)
- prompt `ideaman_idea` — 手順に沿って 1 件作らせるための頼み方
- tool `ideaman_skill_get_procedure` — 手順書を返す
- tool `ideaman_skill_get_step` — 手順の 1 段だけを返す
- tool `ideaman_skill_pools` — 語彙プールと文型を返す
- tool `ideaman_skill_combine` — 手順の衝突の段を実行し、アイデアの種を返す
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_MD = HERE / "SKILL.md"
POOLS_JSON = HERE / "data" / "pools.json"

SERVER_NAME = "ideaman-skill"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2024-11-05"

#: 手順の段。SKILL.md の見出しと対応する。
STEPS = {
    "intake": "材料を受け取る",
    "combine": "語を衝突させる",
    "chain": "連鎖させる",
    "curate": "選ぶ",
    "refine": "仕上げる",
    "deliver": "渡して育てる",
}

#: combinator.CANDIDATE_TRIES と同じ。遠い組を探す試行回数。
CANDIDATE_TRIES = 6


def _load_pools() -> dict:
    return json.loads(POOLS_JSON.read_text(encoding="utf-8"))


def _skill_text() -> str:
    return SKILL_MD.read_text(encoding="utf-8")


def _step_text(step: str) -> str | None:
    """SKILL.md から、その段の見出しの節だけを取り出す。"""
    heading = STEPS.get(step)
    if heading is None:
        return None
    lines = _skill_text().splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() == heading
        if inside:
            out.append(line)
    return "\n".join(out).strip() or None


def _distance(a: dict, b: dict) -> float:
    """combinator._distance と同じ。分野タグの Jaccard 距離。"""
    da, db = set(a.get("domains") or []), set(b.get("domains") or [])
    if not da and not db:
        return 0.5
    union = da | db
    if not union:
        return 0.5
    return 1.0 - len(da & db) / len(union)


def combine(materials: list[str], seed: int | None = None) -> dict:
    """手順の衝突の段。材料 x 遠い概念に、側面と試し方を名指しした種を返す。

    IDEAMAN 本体の combinator と同じ決まり:
    - 材料があるときは材料を使う文型を優先し、片側を材料にする
    - 概念は候補を CANDIDATE_TRIES 回引いて一番遠い組から 1 つ使う
    - 材料と同じ語は概念側から引かない (自己衝突の防止)
    - 材料が人 (参加者、常連客) なら、人に使える側面だけにする
    """
    data = _load_pools()
    pools = data["pools"]
    rng = random.Random(seed)
    materials = [m for m in materials if isinstance(m, str) and m.strip()]
    if not materials:
        raise ValueError("材料が空です。テーマの材料 (名詞の単語) を 1 つ以上渡してください")

    material = rng.choice(materials)
    people = data["people"]
    is_people = material.endswith(tuple(people["endings"])) and not material.endswith(
        tuple(people["except"])
    )
    nouns = [
        a["term"]
        for a in pools["aspects"]
        if a.get("kind", "noun") == "noun"
        and a["term"] not in material
        and material not in a["term"]
        and (a.get("people") or not is_people)
    ]
    concepts = [
        c for c in pools["concepts"] if c["term"] != material and set(c["aspects"]) & set(nouns)
    ]
    best, best_score = None, -1.0
    for _ in range(CANDIDATE_TRIES):
        cand = rng.choice(concepts)
        # 材料は分野タグを持たない語として扱う。本体でも材料はプールの
        # タグ計算の外にあり、概念同士の遠さが novelty になる。ここでは
        # 概念候補同士の散らばりを保つため、直前候補との距離で選ぶ。
        score = 0.5 if best is None else _distance(best, cand)
        if best is None or score > best_score:
            best, best_score = cand, score
    concept = best["term"]
    # 側面は、その概念のやり方が効くものから引く。試し方と変え方は、決まった
    # 側面に効くものだけ（乱数で付けると、後ろの一手が前の話とつながらない）。
    aspect = rng.choice([a for a in best["aspects"] if a in nouns])
    probe = rng.choice([p for p in pools["probes"] if aspect in p["aspects"]])["term"]
    move = rng.choice([m for m in pools["moves"] if aspect in m["aspects"]])["term"]
    mood = rng.choice(data.get("moods") or ["静穏"])

    templates = {t["id"]: t for t in data["templates"]}
    chosen = rng.choice(["borrow_from", "move_aspect", "question_absence"])
    slots = {
        "material": material,
        "concept_a": concept,
        "aspect": aspect,
        "probe": probe,
        "concept_how": best["how"],
        "move": move,
    }
    template = templates[chosen]
    text = template["text"]
    for key, value in {**slots, "concept_b": concept}.items():
        text = text.replace("{" + key + "}", value)
    return {
        "template_id": chosen,
        "tone": template["tone"],
        "mood": mood,
        "slots": slots,
        "text": text,
        "procedure_step": "combine",
        "next_steps": ["chain", "curate", "refine"],
    }


TOOLS = [
    {
        "name": "ideaman_skill_get_procedure",
        "description": "IDEAMAN のアイデア生成手順書 (SKILL.md) 全文を返す。受け取った側はまずこれを読み、手順の段どおりに進める。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ideaman_skill_get_step",
        "description": "手順の 1 段だけを返す。step は intake / combine / chain / curate / refine / deliver のいずれか。",
        "inputSchema": {
            "type": "object",
            "properties": {"step": {"type": "string", "enum": sorted(STEPS)}},
            "required": ["step"],
        },
    },
    {
        "name": "ideaman_skill_pools",
        "description": "手順で使う語彙プール (概念・操作・制約・問いかけ・側面・試し方)、文型、側面付きの仕組みの一文を返す。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ideaman_skill_combine",
        "description": "手順の衝突の段を実行する。テーマの材料 (名詞の単語の配列) を受け取り、遠い概念と衝突させ、側面と試し方を名指ししたアイデアの種と文を返す。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "materials": {"type": "array", "items": {"type": "string"}},
                "seed": {"type": "integer"},
            },
            "required": ["materials"],
        },
    },
]

RESOURCES = [
    {
        "uri": "ideaman-skill://procedure",
        "name": "IDEAMAN アイデア生成手順",
        "mimeType": "text/markdown",
        "description": "IDEAMAN 本体の生成手順を書き出した技能文書 (SKILL.md)。",
    },
    {
        "uri": "ideaman-skill://pools",
        "name": "IDEAMAN 語彙プールと文型",
        "mimeType": "application/json",
        "description": "手順で使う語彙プール、文型、仕組みの一文。",
    },
]

PROMPTS = [
    {
        "name": "ideaman_idea",
        "description": "IDEAMAN の手順に沿って、テーマの材料からアイデアを 1 件作る。",
        "arguments": [
            {"name": "theme", "description": "いま取り組んでいること", "required": True},
            {"name": "materials", "description": "材料をカンマ区切りで", "required": True},
        ],
    }
]


def _call_tool(name: str, args: dict) -> str:
    if name == "ideaman_skill_get_procedure":
        return _skill_text()
    if name == "ideaman_skill_get_step":
        text = _step_text(str(args.get("step", "")))
        if text is None:
            raise ValueError(f"step は {sorted(STEPS)} のいずれかです")
        return text
    if name == "ideaman_skill_pools":
        return POOLS_JSON.read_text(encoding="utf-8")
    if name == "ideaman_skill_combine":
        return json.dumps(
            combine(list(args.get("materials") or []), args.get("seed")),
            ensure_ascii=False,
            indent=2,
        )
    raise ValueError(f"未知のツール {name!r}")


def _prompt_messages(args: dict) -> list[dict]:
    theme = str(args.get("theme", ""))
    materials = str(args.get("materials", ""))
    text = (
        f"テーマ「{theme}」について、IDEAMAN の手順でアイデアを 1 件作ってください。\n"
        f"材料: {materials}\n\n"
        "手順 (ideaman-skill://procedure の段どおり):\n"
        "1. 材料を受け取る: 材料は名詞の単語だけを使う。\n"
        "2. 語を衝突させる: ideaman_skill_combine で種を作るか、遠い概念を 1 つ選んで材料とぶつけ、側面と試し方を必ず名指しする。\n"
        "3. 連鎖させる: 同じ主題の語を 1〜2 語引き継いで 3 件まで広げる。\n"
        "4. 選ぶ: 遠さ・具体性・新しさで一番きっかけになりそうな 1 件だけ残す。\n"
        "5. 仕上げる: 素材の語を全部活かし、1〜2 文、前置きなしで出す。\n"
        "警句で終わらせず、いじる側面と最初の一歩を必ず入れること。"
    )
    return [{"role": "user", "content": {"type": "text", "text": text}}]


def handle(message: dict) -> dict | None:
    """JSON-RPC 1 件を処理する。通知 (id 無し) には None を返す。"""
    method = message.get("method", "")
    msg_id = message.get("id")
    params = message.get("params") or {}

    def result(value) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "result": value}

    def error(code: int, text: str) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}

    if method == "initialize":
        return result(
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            }
        )
    if method.startswith("notifications/"):
        return None
    if method == "ping":
        return result({})
    if method == "tools/list":
        return result({"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name", "")
        try:
            text = _call_tool(name, params.get("arguments") or {})
        except Exception as exc:  # 道具の失敗は会話を止めず、エラーとして返す
            return result(
                {"content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}], "isError": True}
            )
        return result({"content": [{"type": "text", "text": text}]})
    if method == "resources/list":
        return result({"resources": RESOURCES})
    if method == "resources/read":
        uri = params.get("uri", "")
        if uri == "ideaman-skill://procedure":
            return result({"contents": [{"uri": uri, "mimeType": "text/markdown", "text": _skill_text()}]})
        if uri == "ideaman-skill://pools":
            return result({"contents": [{"uri": uri, "mimeType": "application/json", "text": POOLS_JSON.read_text(encoding="utf-8")}]})
        return error(-32602, f"未知のリソース {uri!r}")
    if method == "prompts/list":
        return result({"prompts": PROMPTS})
    if method == "prompts/get":
        if params.get("name") != "ideaman_idea":
            return error(-32602, f"未知のプロンプト {params.get('name')!r}")
        return result({"messages": _prompt_messages(params.get("arguments") or {})})
    return error(-32601, f"未知のメソッド {method!r}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = handle(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
