"""本体の語彙を `skill/data/pools.json` に写す。

手で写すと古くなる（実際、文型の重みも、あとから足した語も入っていなかった）。
本体の語彙を変えたら、リポジトリの直下で `python3 skill/sync_pools.py` を動かす。
ずれていないことは `tests/test_skill_server.py` が確かめる。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "pools.json"


def build() -> dict:
    from ideaman.connect import export_lexicon

    data = export_lexicon(with_findings=True)
    pools = data["pools"]
    mechanisms = [
        {"subject": m["term"], "how": m["how"], "aspect": m["aspect"], "source": m["source"]}
        for m in pools.pop("mechanisms")
    ]
    return {
        "pools": {
            name: [{"kind": "noun", **row} for row in rows] for name, rows in pools.items()
        },
        "moods": data["moods"],
        "people": data["people"],
        # 外の話は本体の保管庫にしか無いので、それを使う型は配らない。
        "templates": [t for t in data["templates"] if "finding" not in t["needs"]],
        "mechanisms": mechanisms,
    }


if __name__ == "__main__":
    # 直接動かすと、読む先の先頭は skill/ になる。本体はその 1 つ上にある。
    sys.path.insert(0, str(HERE.parent))
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"書き出しました: {OUT}")
