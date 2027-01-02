"""語彙プールとテンプレートの読み込み。

YAML はプロセス起動時に一度だけ読み、以降はメモリ上のものを使い回す。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from ..mechanism import reject_reason

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

#: 抽選対象になる語彙プールの名前。テンプレの needs で使う名前とは
#: concept_a / concept_b -> concepts の対応で結びつく。
POOL_NAMES = (
    "concepts",
    "operations",
    "constraints",
    "provocations",
    # 具体性を担う2つ。どの側面をいじるか、まず何で試すか。
    "aspects",
    "probes",
    # 側面ごとの「変え方」。側面が決まってから、それに合うものだけを引く。
    "moves",
)


@dataclass(frozen=True)
class Term:
    """語彙プールの1語。

    `kind` は語の文法的な形。`aspects` でだけ意味を持つ:

    - `noun`（既定）— 名詞句。「{aspect}を{操作}」に入れられる
    - `clause` — 疑問節（「誰が決めるか」）。**「〜を取り除く」に入れると
      日本語が壊れる**ので、問いの位置にしか置けない

    この区別が無かったせいで「連鎖の誰が決めるかを自動で忘れさせる」の
    ような文が出ていた。区別したことで、逆に疑問節系の語を増やせる。
    """

    term: str
    domains: tuple[str, ...] = ()
    kind: str = "noun"
    #: `mechanisms` でだけ使う。何をどうしているかの一文と、その出典。
    #: 裸の語（改札）ではなく仕組み（脇へ出して個別に捌く）を運ぶための場所。
    how: str = ""
    source: str = ""
    #: その仕組みが、どの側面の話か。読んで付けた判定（形では決められない）。
    aspect: str = ""
    #: この語が**どの側面に効くか**。空なら、どの側面とも組める。
    #: 概念と制約は、選ばれると側面の候補をここに絞る。試し方と変え方は、
    #: 決まった側面をここに含むものだけが引かれる。
    aspects: tuple[str, ...] = ()
    #: `aspects` でだけ使う。外の話の題にあれば、この側面の話だと読む語。
    cues: tuple[str, ...] = ()
    #: `aspects` でだけ使う。材料が人のときにも使える側面か。
    people: bool = False


@dataclass(frozen=True)
class Template:
    """アイデアを文章にする型。"""

    id: str
    tone: str
    needs: tuple[str, ...]
    text: str
    #: 選ぶ重み。出力を型ごとに読んで決める（`templates.yaml` の先頭の注記）。
    weight: float = 1.0
    #: この型で使ってよい側面。空なら全部。「待ち時間を丸ごと取り除く」は
    #: 読めるが「単位を丸ごと取り除く」は意味を成さない、という型のため。
    aspects: tuple[str, ...] = ()
    #: 語を 1 つずつ差し込むだけの道具に渡す文（`connect.export_lexicon`）。
    #: 空なら `text` をそのまま渡す。
    plain: str = ""


@dataclass(frozen=True)
class Lexicon:
    pools: dict[str, tuple[Term, ...]]
    moods: tuple[str, ...]
    templates: tuple[Template, ...] = field(default=())
    #: 材料が人だと見る語尾と、語尾が同じでも人ではない語。
    people_endings: tuple[str, ...] = ()
    people_except: tuple[str, ...] = ()

    def is_people(self, material: str) -> bool:
        """材料が人を指す語か。"""
        return material.endswith(self.people_endings) and not material.endswith(
            self.people_except
        )

    def pool(self, name: str) -> tuple[Term, ...]:
        return self.pools[name]

    def templates_for(self, tone: str | None = None) -> tuple[Template, ...]:
        if tone is None:
            return self.templates
        return tuple(t for t in self.templates if t.tone == tone)


def _noun_aspects(data_dir: Path) -> frozenset[str] | None:
    """語彙にある名詞の側面の一覧。読めなければ None（側面の検証はしない）。

    側面は読んで付けた判定で、語彙に無い語を書くと「通知の〇〇で」が
    意味を成さなくなる（`tests/test_mechanism.py` の規約）。
    """
    path = data_dir / "lexicon.yaml"
    if not path.is_file():
        return None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return None
    return frozenset(
        str(item["term"])
        for item in raw.get("aspects") or []
        if item.get("term") and item.get("kind", "noun") == "noun"
    )


def _mechanism_ok(item: dict, noun_aspects: frozenset[str] | None) -> bool:
    """保存した一文が、生成に使う規約を満たしているか。

    **ファイルに残っていても、規約に合わない一文は引かない。** arXiv から
    採った3件が、出典の形（Wikipedia ではない）・側面（語彙に無い）・
    文の形の規約を破ったままプールに入り、断片文がそのまま利用者に
    届いていた。データは消さない——直せば引かれるようになる（側面の
    付いていない一文と同じ扱い）。
    """
    source = str(item.get("source") or "")
    if not source.startswith("https://ja.wikipedia.org/wiki/"):
        return False
    if noun_aspects is not None and item.get("aspect") not in noun_aspects:
        return False
    return reject_reason(str(item.get("how") or "")) is None


def load_mechanisms(path: Path | None = None) -> tuple[Term, ...]:
    """外の世界から採った「仕組みの一文」を読む。

    **無くてもよい。** 採取がまだなら空で、仕組みを使うテンプレートは
    選ばれないだけ。語彙プールと違って、空でも起動を止めない。
    """
    path = path or DATA_DIR / "mechanisms.yaml"
    if not path.is_file():
        return ()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    # 一番上は `mechanisms:` のキー（lexicon.yaml の `concepts:` と同じ形）。
    raw = raw.get("mechanisms") or []
    noun_aspects = _noun_aspects(path.parent)
    return tuple(
        Term(
            term=item["subject"],
            domains=tuple(item.get("domains") or ()),
            # `short` は、長い一文を読んで縮めたもの（あれば、そちらを出す）。
            # 元の一文は `how` に残す——出典と突き合わせられるように。
            how=str(item.get("short") or item["how"]).strip().rstrip("。"),
            source=item.get("source", ""),
            aspect=item.get("aspect", ""),
        )
        for item in raw
        # **側面の付いていない一文は引かない。** 物の構造の話（閘門の浮函、
        # 滑車）は材料に移しにくく、的も名指しできない。ファイルには残す——
        # 読み直して付ければ引かれるようになる。
        # 規約に合わない一文も同じく引かない（`_mechanism_ok`）。
        if item.get("subject") and item.get("how") and item.get("aspect")
        and _mechanism_ok(item, noun_aspects)
    )


def _load_terms(raw: list[dict]) -> tuple[Term, ...]:
    return tuple(
        Term(
            term=item["term"],
            domains=tuple(item.get("domains") or ()),
            kind=item.get("kind", "noun"),
            how=str(item.get("how") or "").strip().rstrip("。"),
            aspects=tuple(item.get("aspects") or ()),
            cues=tuple(str(c) for c in item.get("cues") or ()),
            people=bool(item.get("people", False)),
        )
        for item in raw
    )


def load_lexicon(
    lexicon_path: Path | None = None, templates_path: Path | None = None
) -> Lexicon:
    """YAML から語彙とテンプレートを読み込む。"""
    lexicon_path = lexicon_path or DATA_DIR / "lexicon.yaml"
    templates_path = templates_path or DATA_DIR / "templates.yaml"

    raw = yaml.safe_load(lexicon_path.read_text(encoding="utf-8"))
    pools = {name: _load_terms(raw[name]) for name in POOL_NAMES}
    for name, terms in pools.items():
        if not terms:
            raise ValueError(f"語彙プール {name} が空です: {lexicon_path}")
    pools["mechanisms"] = load_mechanisms()

    raw_templates = yaml.safe_load(templates_path.read_text(encoding="utf-8"))
    templates = tuple(
        Template(
            id=item["id"],
            tone=item["tone"],
            needs=tuple(item["needs"]),
            text=item["text"],
            weight=float(item.get("weight", 1.0)),
            aspects=tuple(item.get("aspects") or ()),
            plain=item.get("plain", ""),
        )
        for item in raw_templates["templates"]
    )
    if not templates:
        raise ValueError(f"テンプレートが空です: {templates_path}")

    people = raw.get("people") or {}
    return Lexicon(
        people_endings=tuple(people.get("endings") or ()),
        people_except=tuple(people.get("except") or ()),
        pools=pools,
        moods=tuple(raw.get("moods") or ("静穏",)),
        templates=templates,
    )


@lru_cache(maxsize=1)
def default_lexicon() -> Lexicon:
    """既定の語彙。プロセス内でキャッシュされる。"""
    return load_lexicon()


def all_domains(lexicon: Lexicon) -> set[str]:
    """語彙に登場する分野タグの一覧。Phase 3 の分野特化で使う。"""
    return {d for terms in lexicon.pools.values() for t in terms for d in t.domains}
