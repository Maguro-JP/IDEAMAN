"""その場で、ローカル LLM に考えさせる（`extension/src/think.ts` と同じ手順）。

前提: ローカル LLM は小さく、文脈が短く、外に出られない。だから

- 集めるのはアプリ（材料、覚えた語、取ってきた外の話、外の世界の仕組み）
- 骨組み（何と何をぶつけるか）は語の衝突で作る。LLM に白紙から考えさせない
- 1 回の頼みごとは短く、答えの形を決めて頼む（小さいモデルは形が崩れやすい）
- 答えはアプリが検品する。通らなければ捨てる。全部だめなら型のまま出す

手順（呼ぶのは 案の数 + 2 回まで）: 集める → 種 → 展開（主語／対象／案／根拠／
良くなる点／最初の一手）→ 検品 → 比べる（番号だけ）→ 直す（1 本だけ）→ 考えた跡を残す。

主語・対象（何についての案か）・良くなる点は必須の欄。どれか 1 つでも欠けた
展開は、検品の前に生成の関門で止める（先へ進ませない）。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .engine import templates
from .engine.combinator import IdeaSeed, combine
from .engine.lexicon import Lexicon, default_lexicon

Complete = Callable[[str, str], "str | None"]

SYSTEM = (
    "あなたは発想を手伝う相棒です。質問に答えるアシスタントではありません。\n"
    "渡された材料と外の話だけを使い、新しい事実を作りません。\n"
    "決められた形で、短く答えます。前書きと説明はしません。"
)

#: 1 本の展開に使う文字数の上限（小さいモデルの文脈に収める）。
CONTEXT_CHARS = 900
#: よくある、中身の無い言い回し。これだけで終わる案は捨てる。
VAGUE = (
    "検討する",
    "改善する",
    "見直す",
    "工夫する",
    "最適化する",
    "強化する",
    "向上させる",
    "活用する",
)
DEFAULT_DRAFTS = 4


@dataclass
class Draft:
    seed: IdeaSeed
    sketch: str
    subject: str = ""
    about: str = ""
    idea: str = ""
    why: str = ""
    improvement: str = ""
    first_step: str = ""
    rejected: str = ""


@dataclass
class Thought:
    text: str
    source: str  # thought = LLM が考えた / engine = 型のまま
    chosen: Draft
    drafts: list[Draft] = field(default_factory=list)
    calls: int = 0

    @property
    def why(self) -> str:
        return self.chosen.why if self.source == "thought" else ""

    @property
    def first_step(self) -> str:
        return self.chosen.first_step if self.source == "thought" else ""

    @property
    def subject(self) -> str:
        return self.chosen.subject if self.source == "thought" else ""

    @property
    def about(self) -> str:
        return self.chosen.about if self.source == "thought" else ""

    @property
    def improvement(self) -> str:
        return self.chosen.improvement if self.source == "thought" else ""


def brief(
    seed: IdeaSeed,
    *,
    theme: str | None,
    materials: Sequence[str],
    findings: Sequence[tuple[str, str, str, str]],
) -> str:
    """種 1 本に効く文脈だけを、短い束にする。findings は (材料, 題, 場所, 要約)。"""
    lines = []
    if theme:
        lines.append(f"いま取り組んでいること: {theme}")
    if materials:
        lines.append(f"部品の名前: {'、'.join(materials[:12])}")
    material = seed.slots.get("material")
    related = [f for f in findings if f[0] == material or f[1] == seed.slots.get("finding")]
    for _, title, _, summary in related[:2]:
        lines.append(f"外の話: {title}" + (f"（{summary}）" if summary else ""))
    if seed.slots.get("mechanism_how"):
        lines.append(f"よその仕組み: {seed.slots['mechanism_how']}（{seed.slots['mechanism']}）")
    elif seed.slots.get("concept_how"):
        lines.append(f"よその仕組み: {seed.slots['concept_how']}（{seed.slots['concept_a']}）")
    text = "\n".join(lines)
    return text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS] + "…"


def _expand_prompt(context: str, sketch: str, material: str | None) -> str:
    about = f"「{material}」についての" if material else ""
    return (
        f"{context}\n\nきっかけ: {sketch}\n\n"
        f"このきっかけを{about}具体的な案にしてください。次の 6 行だけで答えます。\n"
        "主語: （何が・誰が。この案の主語を 1 つ）\n"
        "対象: （何についての案か。材料の名前を含める）\n"
        "案: （1 文。主語が何をどう変えるか）\n"
        "根拠: （1 文。上の材料か外の話のどれに基づくか）\n"
        "良くなる点: （1 文。何がどう良くなるか）\n"
        "最初の一手: （1 文。明日 30 分でできること）"
    )


#: 答えの欄の見出しの後ろ。中身は次の行に書かれていてもよいが、その行が別の欄の
#: 見出し（字下げや箇条書きも）なら、欄は空だと読む。太字の印は、先に外す。
_VALUE = (
    r"\s*[:：][^\S\n]*(?:\n\s*(?=\S)(?![-*・#\d.\s]*"
    r"(?:弱いところ|直した案|主語|対象|案|根拠|良くなる点|最初の一手)[\s*]*[:：]))?(\S.*)"
)


def parse_expansion(reply: str, label: str = "案") -> tuple[str, str, str] | None:
    def get(label: str) -> str:
        m = re.search(rf"{label}{_VALUE}", reply.replace("**", ""))
        return m.group(1).strip().strip("「」『』") if m else ""

    idea, why, step = get(label), get("根拠"), get("最初の一手")
    return (idea, why, step) if idea and why and step else None


def read_required(reply: str) -> tuple[str, str, str]:
    """必須の 3 欄（主語／対象／良くなる点）を答えから読む。欠けた欄は空で返す。"""

    def get(label: str) -> str:
        m = re.search(rf"{label}{_VALUE}", reply.replace("**", ""))
        return m.group(1).strip().strip("「」『』") if m else ""

    return get("主語"), get("対象"), get("良くなる点")


def required_rejection(subject: str, about: str, improvement: str) -> str | None:
    """生成の関門。必須の欄が欠けていれば、その欄の名前を理由として返す。

    主語・対象（何についての案か）・良くなる点のどれか 1 つでも欠けた案は、
    検品へも比べる段階へも進ませない。そろえば None。
    """
    missing = [
        name
        for name, value in (
            ("主語", subject),
            ("対象", about),
            ("良くなる点", improvement),
        )
        if not value
    ]
    return f"{'・'.join(missing)}が欠けた" if missing else None


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"\s", "", text)
    return {s[i : i + 2] for i in range(len(s) - 1)}


def overlap(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    if not x or not y:
        return 0.0
    return len(x & y) / len(x | y)


def inspect(
    idea: str, why: str, step: str, material: str | None, kept: Sequence[Draft]
) -> str | None:
    """捨てる理由を返す。通れば None。"""
    joined = idea + why + step
    if len(idea) > 80 or len(step) > 80:
        return "長すぎる"
    if len(idea) < 8:
        return "短すぎる"
    if re.search(r"https?://|<|```", joined):
        return "場所や記号が混ざった"
    if material and material not in joined:
        return "材料が入っていない"
    stripped = idea
    for v in VAGUE:
        stripped = stripped.replace(v, "")
    stripped = re.sub(r"[をのにはがと、。]", "", stripped.replace(material or "", ""))
    if any(v in idea for v in VAGUE) and len(stripped) < 6:
        return "ありきたり"
    if any(k.idea and overlap(k.idea, idea) > 0.5 for k in kept):
        return "ほかの案と同じ"
    return None


def _ask(complete: Complete, prompt: str) -> str | None:
    try:
        return complete(SYSTEM, prompt)
    except Exception:
        return None


def _app_score(d: Draft) -> float:
    concrete = 0.2 if re.search(r"\d|まず|だけ|1つ|一つ", d.first_step) else 0.0
    return d.seed.novelty + concrete


def think(
    complete: Complete,
    *,
    materials: Sequence[str],
    theme: str | None = None,
    findings: Sequence[tuple[str, str, str, str]] = (),
    weights: dict[str, float] | None = None,
    drafts: int = DEFAULT_DRAFTS,
    lexicon: Lexicon | None = None,
    seed: int | None = None,
) -> Thought:
    """その場で考える。LLM が全部だめでも、型のままの案を返す。"""
    lexicon = lexicon or default_lexicon()
    all_drafts: list[Draft] = []
    for i in range(max(1, drafts)):
        s = combine(
            lexicon=lexicon,
            materials=materials,
            findings=findings,
            weights=weights,
            seed=None if seed is None else seed + i,
        )
        all_drafts.append(Draft(seed=s, sketch=templates.render(s, lexicon)))

    calls = 0
    kept: list[Draft] = []
    for d in all_drafts:
        material = d.seed.slots.get("material")
        context = brief(d.seed, theme=theme, materials=materials, findings=findings)
        reply = _ask(complete, _expand_prompt(context, d.sketch, material))
        calls += 1
        parsed = parse_expansion(reply) if reply else None
        if parsed is None:
            d.rejected = "形が崩れた" if reply else "AI が答えなかった"
            continue
        d.idea, d.why, d.first_step = parsed
        d.subject, d.about, d.improvement = read_required(reply)
        reason = required_rejection(d.subject, d.about, d.improvement)
        if reason is None:
            reason = inspect(d.idea, d.why, d.first_step, material, kept)
        if reason:
            d.rejected = reason
        else:
            kept.append(d)

    if not kept:
        best = max(all_drafts, key=lambda d: d.seed.novelty)
        return Thought(
            text=best.sketch, source="engine", chosen=best, drafts=all_drafts, calls=calls
        )

    chosen = max(kept, key=_app_score)
    if len(kept) > 1:
        listing = "\n".join(
            f"{i + 1}. {d.idea}（最初の一手: {d.first_step}）" for i, d in enumerate(kept)
        )
        reply = _ask(
            complete,
            f"{listing}\n\n明日いちばん試しやすく、いちばん意外なのはどれですか。番号だけを答えてください。",
        )
        calls += 1
        m = re.search(r"\d+", reply or "")
        if m and 1 <= int(m.group()) <= len(kept):
            chosen = kept[int(m.group()) - 1]

    context = brief(chosen.seed, theme=theme, materials=materials, findings=findings)
    reply = _ask(
        complete,
        f"{context}\n\n案: {chosen.idea}\n\n"
        "この案のいちばん弱いところを一言で言い、それを直した案を 1 文で書いてください。"
        "根拠と最初の一手も、直した案に合わせて書き直します。次の 5 行だけで答えます。\n"
        "弱いところ: （一言）\n直した案: （1 文）\n根拠: （1 文）\n"
        "良くなる点: （1 文。何がどう良くなるか）\n"
        "最初の一手: （1 文。明日 30 分でできること）",
    )
    calls += 1
    # 案だけ差し替えると、根拠と最初の一手が直す前の案のまま残り、話が食い違う。
    # そろって返ったときだけ直し、欠けていたら直す前の一式のままにする。
    # 元の案を写してから答える AI がいるので、読むのは「直した案」の行だけ。
    revised = parse_expansion(reply or "", "直した案")
    better = read_required(reply or "")[2]
    if revised and better:
        idea, why, step = revised
        others = [k for k in kept if k is not chosen]
        if (
            inspect(idea, why, step, chosen.seed.slots.get("material"), others) is None
        ):
            chosen.idea, chosen.why, chosen.first_step = idea, why, step
            chosen.improvement = better

    return Thought(
        text=chosen.idea, source="thought", chosen=chosen, drafts=all_drafts, calls=calls
    )
