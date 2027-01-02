"""語の衝突を作る抽選エンジン。

「AI が質問に答える」のではなく「普段結びつかないものが偶然ぶつかる」ことで
きっかけを生む。そのため素直な重み付きランダムではなく、候補を複数回引いて
**互いの分野タグが遠い組**を選ぶ。
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, field

from .lexicon import Lexicon, Template, Term, default_lexicon

#: 1回の抽選で試す候補の数。多いほど「遠い組」が選ばれやすくなるが、
#: 大きすぎると毎回似たような最遠ペアに収束するので控えめにする。
CANDIDATE_TRIES = 6

#: スロット名 -> そこに入れてよい語の形。
#: 名詞句と疑問節を混ぜると「連鎖の誰が決めるかを取り除く」のような
#: 壊れた日本語が出るので、スロットの側で形を決める。
SLOT_KINDS = {
    "aspect": "noun",
    "aspect_q": "clause",
    # 「{aspect}を{operation_v}」に入れられるのは、自分の目的語を持たない
    # 動詞だけ。「頻度を主役と脇役を入れ替える」は「を」が二重になる。
    "operation_v": "verb",
}

#: 側面を入れるスロット。1つの型に、どちらか1つだけ。
ASPECT_SLOTS = ("aspect", "aspect_q")

#: 連鎖が持ち越すべき「主題」のプール。ここにある語は何についての思考かを
#: 決める。provocations / probes / operations は言い回しと段取りなので、
#: 引き継ぐと「同じ問いが話題を変えて繰り返される」形になる。
SUBJECT_POOLS = frozenset({"materials", "concepts", "aspects"})

#: 分野で絞った結果、これ未満しか残らないなら絞らない。
#: 少なすぎる候補から引くと、分野の色ではなく同じ語の繰り返しになる。
MIN_NARROWED = 4

#: テンプレの needs にある名前 -> 引くべきプール名
SLOT_TO_POOL = {
    "concept_a": "concepts",
    "concept_b": "concepts",
    "operation": "operations",
    "operation_v": "operations",
    "constraint": "constraints",
    "provocation": "provocations",
    "aspect": "aspects",
    # 同じプールから引くが、引ける語の形が違う（下の SLOT_KINDS）。
    "aspect_q": "aspects",
    "probe": "probes",
    "move": "moves",
    # material はプールから引かない。呼び出し側が渡すテーマの材料を使う。
    "material": "materials",
    # 外の世界から採った仕組み。語ではなく一文を運ぶ（`mechanism_how`）。
    "mechanism": "mechanisms",
}


@dataclass(frozen=True)
class IdeaSeed:
    """アイデアの構造化された種。

    同じ seed と同じ語彙なら同じ文章が再現できる。
    """

    template_id: str
    tone: str
    slots: dict[str, str]
    domain: str | None
    mood: str
    seed: int
    #: 抽選に使われた語を (プール名, 語) の形で持つ。評価による重み更新で使う。
    terms: tuple[tuple[str, str], ...] = field(default=())
    #: 引いた概念同士の遠さ（0〜1）。連想を始めるかの判断に使う。
    novelty: float = 0.0

    #: 署名に数えないプール。**発想の中身ではない**もの。
    #: probes は「まず何で試すか」であって、試し方が違うだけの2件は
    #: 読み手にとって同じ発想（実際「Botで誰が得をしているか」が probe
    #: 違いで2件出ていた）。
    #: 発想の中身ではないプール。署名に数えず、評価でも重みを動かさない。
    #: 「まず15分だけ試す」は**言い方**であって思いつきではないので、
    #: 👍 をこれの手柄にすると、当たった発想の道連れで太っていく。
    #: 実測で 4.64（他は約1.0、上限5.0）まで走り、選ばれた案の probe の
    #: 49% が同じ一文になっていた。署名から外してあるぶん、反復抑制でも
    #: 見えない——止めるものが無かった。
    SIGNATURE_IGNORED_POOLS = frozenset({"probes"})

    @property
    def signature(self) -> str:
        """同じ組み合わせに再到達したかを判定するための署名。

        テンプレートと、発想を担う語の集合だけで決まる。語順やシードは
        含めない（「星座と手紙」と「手紙と星座」は同じ発想）。
        """
        # 外の話は、話が違えば別の発想。側面を題から読むので、話を入れないと
        # 「レジの障害の話」を 1 回使っただけで、次の障害の話が既出になる。
        finding = self.slots.get("finding")
        terms = sorted(
            # 仕組みは、同じ名前でも説明が違えば別の発想。
            f"{pool}:{term}:{self.slots.get('mechanism_how', '')}"
            if pool == "mechanisms"
            else f"{pool}:{term}"
            for pool, term in self.terms
            if pool not in self.SIGNATURE_IGNORED_POOLS
        )
        if finding:
            terms.append(f"findings:{finding}")
        return f"{self.template_id}|" + "|".join(terms)


def _weighted_choice(
    rng: random.Random, terms: tuple[Term, ...], weights: dict[str, float]
) -> Term:
    ws = [max(weights.get(t.term, 1.0), 0.0) for t in terms]
    if sum(ws) <= 0:
        return rng.choice(terms)
    return rng.choices(terms, weights=ws, k=1)[0]


def _distance(a: Term, b: Term) -> float:
    """2語の「遠さ」。分野タグの重なりが少ないほど大きい。

    Jaccard 距離。どちらもタグなしのときは中間値を返す（極端に優遇しない）。
    """
    da, db = set(a.domains), set(b.domains)
    if not da and not db:
        return 0.5
    union = da | db
    if not union:
        return 0.5
    return 1.0 - len(da & db) / len(union)


def _pick_far_pair(
    rng: random.Random, terms: tuple[Term, ...], weights: dict[str, float]
) -> tuple[Term, Term]:
    """互いに遠い2語を選ぶ。"""
    if len(terms) < 2:
        raise ValueError("ペアを作るには2語以上必要です")

    best: tuple[Term, Term] | None = None
    best_score = -1.0
    for _ in range(CANDIDATE_TRIES):
        a = _weighted_choice(rng, terms, weights)
        b = _weighted_choice(rng, terms, weights)
        if a.term == b.term:
            continue
        score = _distance(a, b)
        if score > best_score:
            best, best_score = (a, b), score

    if best is None:
        # 全試行が同じ語を引いた場合のフォールバック
        a, b = rng.sample(terms, 2)
        best = (a, b)
    return best


def _pool_for_slot(
    lexicon: Lexicon, slot: str, pool_name: str, domain: str | None = None
) -> tuple[Term, ...]:
    """そのスロットに入れてよい語だけに絞ったプール。

    絞った結果が空になることは無いはず（語彙側で両方の形を用意している）
    だが、万一空になったら絞らずに返す——文が壊れるより、語が偏るほうが
    まだましなので。

    分野の指定は**全てのプールに掛ける**。concepts だけに掛けていた頃は、
    概念を使わないテンプレートが大半なので `domain` がほぼ効いていなかった
    （60件中16件しか触れない、しかも同じ3語の繰り返し）。側面も操作も制約も
    タグを持っているので、掛ければ分野の色が文全体に乗る。
    """
    kind = SLOT_KINDS.get(slot)
    pool = lexicon.pool(pool_name)
    if kind is not None:
        pool = tuple(t for t in pool if t.kind == kind) or pool
    return _filter_by_domain(pool, domain)


def _speaks_to(terms: tuple[Term, ...], allowed: set[str]) -> tuple[Term, ...]:
    """側面の候補のどれかに効く語だけに絞る。

    **側面と関係なく引くと、後ろに付いた語が浮く。** 「通知で誰が決めるか。
    まず一番困っている場面を1つ書き出す」は、文法は正しいのに、試しても
    問いの答えに近づかない。`aspects` の無い語はどの側面とも組める。
    1つも残らなければ絞らない（文が作れないより、合わないほうがまし）。
    """
    kept = tuple(t for t in terms if not t.aspects or allowed & set(t.aspects))
    return kept or terms


def _repeats(aspect: str, material: str) -> bool:
    """材料の隣に置くと同じ語が続く側面か（「病院の待ち時間の待ち時間」
    「記録の記録の残り方」）。"""
    return bool(aspect and material) and (aspect in material or material in aspect)


def read_aspects(lexicon: Lexicon, finding: Sequence[str]) -> set[str]:
    """外の話 `(材料, 題, 場所[, 要約])` が、どの側面の話かを読む。読めなければ空。

    題を先に見て、読めないときだけ要約を見る（要約は長いぶん、関係の無い語も
    当たる）。材料の語は外してから見る。材料が「値上げ」なら、その語が題に
    あるのは当たり前で、お金の話だという手がかりにはならない。材料と同じ語の
    入った側面も読まない（`_repeats`）。
    """
    material, title = finding[0], finding[1]
    people = lexicon.is_people(material)
    for text in (title, *finding[3:4]):
        rest = (text or "").replace(material, " ")
        hit = {
            t.term
            for t in lexicon.pool("aspects")
            if (t.people or not people)
            and not _repeats(t.term, material)
            and any(c in rest for c in t.cues)
        }
        if hit:
            return hit
    return set()


def _without(terms: tuple[Term, ...], avoid: set[str]) -> tuple[Term, ...]:
    """すでに使った語を候補から外す。

    外した結果が空になったら外さない——語が被るより、文が作れないほうが困る。
    """
    if not avoid:
        return terms
    kept = tuple(t for t in terms if t.term not in avoid)
    return kept or terms


def _filter_by_domain(terms: tuple[Term, ...], domain: str | None) -> tuple[Term, ...]:
    """分野指定があれば、そのタグを持つ語に寄せる。

    **排他ではなく偏り。** タグ付きの語だけに絞ると、候補が2〜3語しかない
    分野で同じ語が繰り返される（実際「まず1日だけその運用にしてみる」が3件
    続いた）。分野特化ではなく故障に見える。

    そこで、タグ付きが `MIN_NARROWED` に満たないときは、足りない分を
    タグ無しの語で埋める。タグ付きの語は候補の中で厚くなるので偏りは残り、
    同じ文の繰り返しは避けられる。
    """
    if domain is None:
        return terms
    narrowed = tuple(t for t in terms if domain in t.domains)
    if not narrowed:
        return terms
    if len(narrowed) >= MIN_NARROWED:
        return narrowed
    others = tuple(t for t in terms if domain not in t.domains)
    return narrowed + others[: MIN_NARROWED - len(narrowed)]


def _pick_inherited(
    rng: random.Random,
    inherit: Sequence[tuple[str, str]],
    count: int,
    usable_pools: set[str],
) -> dict[str, list[str]]:
    """引き継ぐ語を、プール名ごとに分けて返す。

    **今回のテンプレートが実際に使うプールの語だけを候補にする。** これを
    しないと、引き継いだつもりの語が使われず、連鎖が名ばかりになる
    （親子として記録されているのに一語も共有していない状態）。

    そのうえで、**主題を担う語を優先して引き継ぐ**（`SUBJECT_POOLS`）。
    問いかけや試し方を引き継ぐと、話題は毎回変わるのに同じ問いが繰り返される
    ——「逆に不便にしたらどうなるか」が全体の20%を占めていた。連鎖は主題に
    ついてのものであって、問いの形についてのものではない。
    """
    if count <= 0 or not inherit:
        return {}
    usable = [(pool, term) for pool, term in inherit if pool in usable_pools]
    if not usable:
        return {}
    subject = [pair for pair in usable if pair[0] in SUBJECT_POOLS]
    # 主題の語だけで足りるなら、そちらから引く。足りなければ残りで補う。
    if len(subject) >= count:
        usable = subject
    elif subject:
        rest = [pair for pair in usable if pair[0] not in SUBJECT_POOLS]
        usable = subject + rng.sample(rest, min(count - len(subject), len(rest)))
    chosen = rng.sample(usable, min(count, len(usable)))
    carried: dict[str, list[str]] = {}
    for pool, term in chosen:
        carried.setdefault(pool, []).append(term)
    return carried


def combine(
    *,
    lexicon: Lexicon | None = None,
    weights: dict[str, float] | None = None,
    domain: str | None = None,
    tone: str | None = None,
    seed: int | None = None,
    inherit: Sequence[tuple[str, str]] = (),
    inherit_count: int = 0,
    materials: Sequence[str] = (),
    mood: str | None = None,
    findings: Sequence[Sequence[str]] = (),
) -> IdeaSeed:
    """語彙を衝突させて `IdeaSeed` を1つ作る。

    Args:
        lexicon: 使う語彙。省略時は既定の語彙。
        weights: 語 -> 重み。評価によって育った値を渡す。未知の語は 1.0 扱い。
            0.0 の語は抽選から外れる（休眠している語）。
        domain: 分野を指定すると concepts をその分野に寄せる（Phase 3 の下地）。
        tone: `oracle` / `proposal` / `question` のいずれか。省略時はランダム。
        seed: 乱数シード。指定すると結果が決定的になる。
        inherit: 直前のアイデアが使った (プール名, 語)。連想モードで持ち越す候補。
        inherit_count: このうち何語を引き継ぐか。0 なら引き継がない（放浪）。
        materials: いま取り組んでいるテーマの材料（例: 通知, 会議）。
            **これが有益さの源**。汎用の概念だけを衝突させても宙に浮いた
            警句にしかならないので、片方をユーザー自身の語にする。
            空のときは material を使わないテンプレートに限定される。
        findings: 外から持ち帰った話。`(材料, 題, 場所[, 要約])` の並び。**その材料に
            触れている話だけ**が入っている前提で、話を引いたら材料もそれに
            合わせる（関係の無い話を当てない）。空なら、話を使う型は選ばれない。
        mood: この思考の気分。**連鎖に属する**もので、呼び出し側（`service`）が
            連鎖の始まりに決めて最後まで渡す。省略するとその場で引く。

    Returns:
        文章化前の構造化された種。
    """
    lexicon = lexicon or default_lexicon()
    weights = weights or {}
    if seed is None:
        seed = random.randrange(2**31)
    rng = random.Random(seed)

    candidates = lexicon.templates_for(tone)
    if not candidates:
        candidates = lexicon.templates
    if materials:
        # 材料があるなら、それを使うテンプレートを優先する。汎用の概念だけの
        # フォールバックは、テーマが無いときのためのもの。
        grounded = [t for t in candidates if "material" in t.needs]
        candidates = grounded or candidates
    else:
        # 材料が無いなら material を使うテンプレートは埋められない。
        usable = [t for t in candidates if "material" not in t.needs]
        candidates = usable or [
            t for t in lexicon.templates if "material" not in t.needs
        ]
    if not lexicon.pools.get("mechanisms"):
        # 仕組みをまだ採っていないなら、それを使う型は埋められない。
        candidates = [t for t in candidates if "mechanism" not in t.needs] or [
            t for t in lexicon.templates if "mechanism" not in t.needs
        ]
    # 話は、材料に結び付いたものしか使えない。
    findings = [f for f in findings if f[0] in materials]
    # 連想のときは、親の材料の話だけにする。ほかの材料の話を引くと、親と 1 語も
    # 共有しない子になる（連鎖が名ばかりになる）。
    subject = {t for p, t in inherit if p == "materials"} if inherit_count > 0 else set()
    if subject:
        findings = [f for f in findings if f[0] in subject]
    if not findings:
        candidates = [t for t in candidates if "finding" not in t.needs] or [
            t for t in lexicon.templates if "finding" not in t.needs
        ]
    # どの側面の話かを読める話と、読めない話に分ける。読めない話に乱数の側面を
    # 当てて「変える」と言い切ると、話と案がつながらない（「障害で通知が届かない」
    # に「見た目」が付く）。読めない話しか無いときは、問いの型だけにする。
    readable = [f for f in findings if read_aspects(lexicon, f)]

    def weigh(t: Template) -> float:
        # 読める話が少ないほど、話で言い切る型を選びにくくする。重みが同じままだと、
        # 読める話が 1 件しか無いときに、使い古した同じ話が続く。
        if "finding" in t.needs and t.tone != "question":
            return t.weight * len(readable) / len(findings)
        return t.weight

    if findings and not readable:
        candidates = [
            t for t in candidates if "finding" not in t.needs or t.tone == "question"
        ] or candidates
    weighed = [weigh(t) for t in candidates]
    template: Template = rng.choices(
        candidates, weights=weighed if any(weighed) else None, k=1
    )[0]
    finding: Sequence[str] | None = None
    if "finding" in template.needs:
        # 先頭ほどまだ使っていない話なので、前のほうから引く。
        # 問いの型は読めない話も運ぶ（新しい話を黙って捨てない）。
        usable = findings if template.tone == "question" else readable or findings
        finding = usable[min(rng.randrange(len(usable)), rng.randrange(len(usable)))]

    usable_pools = {
        SLOT_TO_POOL[slot] for slot in template.needs if slot in SLOT_TO_POOL
    }
    # この型に入らない側面（名詞句の所に疑問節など）は、引き継ぐ語に数えない。
    # 選んだあとで捨てると、親と 1 語も共有しない子になる。
    shaped = {
        t.term
        for s in template.needs
        if s in ASPECT_SLOTS
        for t in _pool_for_slot(lexicon, s, "aspects")
        if not template.aspects or t.term in template.aspects
    }
    inherit = [(p, t) for p, t in inherit if p != "aspects" or t in shaped]
    carried = _pick_inherited(rng, inherit, inherit_count, usable_pools)
    slots: dict[str, str] = {}
    used: list[tuple[str, str]] = []
    # 概念を1つしか引かないテンプレートでは衝突の距離が測れない。0 にすると
    # 「つまらない」と誤解されるので、測れない＝中立として 0.5 を既定にする
    # （`_distance` がタグ無し同士に 0.5 を返すのと同じ考え方）。
    novelty = 0.5

    def take_carried(pool_name: str) -> str | None:
        """そのプールに引き継ぎ語があれば1つ取り出す。"""
        pending = carried.get(pool_name)
        return pending.pop() if pending else None

    # 材料を先に決める。**材料はユーザーの語彙なので、語彙プールと衝突しうる**
    # （「通知」は材料にもなり concepts にも入っている）。先に決めておけば、
    # あとの抽選から除外できる。これをしないと「通知と通知は、例外の扱いだけ
    # 見れば同じではないか」「待ち時間を作り直すとしたら、待ち時間はどうなるか」
    # が出る（3000件中32件で実際に出ていた）。
    about: set[str] = set()
    for_people = {t.term for t in lexicon.pool("aspects") if t.people}
    if finding is not None:
        # 材料は、その話が触れている語にする。
        material, title, url = finding[:3]
        about = read_aspects(lexicon, finding)
        slots["finding"] = title
        slots["finding_url"] = url
        slots["material"] = material
        used.append(("materials", material))
    elif "material" in template.needs:
        kept = take_carried("materials")
        # 側面だけを引き継いだときは、その側面が使える材料から引く。
        fits = [
            m
            for m in materials
            if all(
                not _repeats(a, m) and (a in for_people or not lexicon.is_people(m))
                for a in carried.get("aspects", ())
            )
        ]
        chosen = kept or _weighted_choice(
            rng, tuple(Term(term=m) for m in fits or materials), weights
        ).term
        slots["material"] = chosen
        used.append(("materials", chosen))
    avoid = {slots["material"]} if "material" in slots else set()

    # 側面は、ほかの語が決まったあとに引く。それまでは「使ってよい側面」の
    # 集合を持ち回り、概念や制約が選ばれるたびに、その語が効く側面へ狭める。
    aspect_slot = next((s for s in template.needs if s in ASPECT_SLOTS), None)
    people = lexicon.is_people(slots.get("material", ""))
    allowed: set[str] = set()
    carried_aspect: str | None = None
    if aspect_slot:
        allowed = {
            t.term
            for t in _without(_pool_for_slot(lexicon, aspect_slot, "aspects"), avoid)
            if (not template.aspects or t.term in template.aspects)
            and not _repeats(t.term, slots.get("material", ""))
        }
        if people:
            allowed = allowed & for_people or allowed
        allowed = allowed & about or allowed
        # 引き継いだ側面があれば、それを先に決める（連鎖は主題を掘るもの）。
        kept = take_carried("aspects")
        if kept in allowed:
            carried_aspect = kept
            allowed = {kept}

    def narrow(term: Term | None) -> None:
        """選んだ語が効く側面へ、候補を狭める。重ならなければそのまま。"""
        nonlocal allowed
        if term is not None and term.aspects and allowed & set(term.aspects):
            allowed &= set(term.aspects)

    # concepts は「遠い2語」をまとめて引く必要があるので先に処理する。
    concept_slots = [s for s in template.needs if SLOT_TO_POOL.get(s) == "concepts"]
    if concept_slots:
        concepts = lexicon.pool("concepts")
        if "{concept_how}" in template.text:
            # やり方の一文を運ぶ型。一文の無い語では文が埋まらない。
            concepts = tuple(t for t in concepts if t.how) or concepts
        concepts = _speaks_to(concepts, allowed)
        # 引き継いだ概念も、この型で使えるものだけ（語彙から消えた語や、
        # 決まった側面に効かない語を運ぶと、文が埋まらないか話がずれる）。
        usable_concepts = {t.term for t in concepts}
        if "concepts" in carried:
            carried["concepts"] = [
                c for c in carried["concepts"] if c in usable_concepts
            ]
        pool = _without(_filter_by_domain(concepts, domain), avoid)
        if len(concept_slots) >= 2:
            # 片方だけ引き継ぐと「同じ題材を別の角度から見る」形になる。
            # 両方引き継ぐと元と同じ組になるので、必ず片方は引き直す。
            kept = take_carried("concepts")
            if kept is not None:
                other = _weighted_choice(rng, pool, weights)
                for _ in range(CANDIDATE_TRIES):
                    if other.term != kept:
                        break
                    other = _weighted_choice(rng, pool, weights)
                if other.term == kept:
                    # **プールが引き継ぎ語だけだと、ここで StopIteration に
                    # なる**（分野絞り＋材料の除外で実際に起こる）。まず
                    # プール内の別の語を探し、無ければ絞っていない概念
                    # プールから引き直す（`_pool_for_slot` と同じ考え方:
                    # 文が作れないより、語が偏るほうがまし）。
                    other = next(
                        (t for t in pool if t.term != kept), None
                    ) or _weighted_choice(
                        rng,
                        _without(lexicon.pool("concepts"), avoid | {kept})
                        or pool,
                        weights,
                    )
                a_term, b_term = kept, other.term
            else:
                a, b = _pick_far_pair(rng, pool, weights)
                a_term, b_term = a.term, b.term
            slots["concept_a"], slots["concept_b"] = a_term, b_term
            used += [("concepts", a_term), ("concepts", b_term)]
            by_term = {t.term: t for t in pool}
            if a_term in by_term and b_term in by_term:
                novelty = _distance(by_term[a_term], by_term[b_term])
        else:
            kept = take_carried("concepts")
            term = kept or _weighted_choice(rng, pool, weights).term
            slots[concept_slots[0]] = term
            used.append(("concepts", term))
        lead = next(
            (t for t in lexicon.pool("concepts") if t.term == slots["concept_a"]), None
        )
        narrow(lead)
        if "{concept_how}" in template.text:
            slots["concept_how"] = lead.how if lead else ""

    # 側面を狭める語（制約）、側面、側面に従う語（試し方・変え方）の順に引く。
    order = [s for s in template.needs if s == "constraint"]
    order += [aspect_slot] if aspect_slot else []
    order += [s for s in template.needs if s not in order]
    for slot in order:
        if slot in slots:
            continue
        pool_name = SLOT_TO_POOL.get(slot)
        if pool_name is None:
            raise ValueError(f"未知のスロット {slot!r} (template={template.id})")
        whole = _without(_pool_for_slot(lexicon, slot, pool_name), avoid)
        if slot == aspect_slot:
            whole = tuple(t for t in whole if t.term in allowed) or whole
        elif slot == "mechanism":
            whole = tuple(
                t
                for t in whole
                if (not people or t.aspect in for_people)
                and not _repeats(t.aspect, slots.get("material", ""))
            ) or whole
        elif allowed:
            whole = _speaks_to(whole, allowed)
        pool = _filter_by_domain(whole, domain)
        kept = carried_aspect if slot == aspect_slot else take_carried(pool_name)
        if kept is not None and kept not in {t.term for t in whole}:
            # 引き継いだ語がこのスロットの形に合わない（名詞句のスロットに
            # 疑問節が来た等）、または決まった側面に合わない。引き継ぎを
            # 諦めて引き直す。
            kept = None
        # 引いた語そのものを持っておく。仕組みは同じ名前で説明の違うものがあり、
        # 名前から引き直すと、いつも先頭の説明になる（後ろは一度も出なかった）。
        picked = _weighted_choice(
            rng, tuple(t for t in whole if t.term == kept) if kept else pool, weights
        )
        term_text = picked.term
        if slot == aspect_slot:
            allowed = {term_text}
        elif slot == "constraint":
            narrow(picked)
        slots[slot] = term_text
        used.append((pool_name, term_text))
        if slot == "mechanism":
            # 語（何の）だけでなく、一文（どうしているか）と出典を運ぶ。
            # 出典は文には出さないが、種に残す——刺さったとき辿れるように。
            slots["mechanism_how"] = picked.how
            slots["mechanism_source"] = picked.source
            # どの側面の話かを名指しする。的を言わない型は読み手に全部の
            # 仕事を投げる（CLAUDE.md「弱い型には側面がない」）。
            slots["mechanism_aspect"] = picked.aspect
            # 試し方も、その側面に合うものから引く。
            allowed = {picked.aspect} if picked.aspect else set()

    return IdeaSeed(
        template_id=template.id,
        tone=template.tone,
        slots=slots,
        domain=domain,
        mood=mood or rng.choice(lexicon.moods),
        seed=seed,
        terms=tuple(used),
        novelty=novelty,
    )
