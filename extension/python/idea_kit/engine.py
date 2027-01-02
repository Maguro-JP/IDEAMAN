"""語の衝突で種を作る（IDEAMAN の engine と同じ決まり）。標準ライブラリだけ。"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

CANDIDATE_TRIES = 6
SLOT_TO_POOL = {
    "concept_a": "concepts", "concept_b": "concepts", "operation": "operations",
    "operation_v": "operations", "constraint": "constraints", "provocation": "provocations",
    "aspect": "aspects", "aspect_q": "aspects", "probe": "probes", "material": "materials",
    "mechanism": "mechanisms", "move": "moves",
}
SLOT_KINDS = {"aspect": "noun", "aspect_q": "clause", "operation_v": "verb"}
SPECIAL = {"material", "finding"}
ASPECT_SLOTS = ("aspect", "aspect_q")

_LEXICON: dict | None = None


def lexicon() -> dict:
    """同梱の語彙（`lexicon.json`）。IDEAMAN から写したもの。"""
    global _LEXICON
    if _LEXICON is None:
        _LEXICON = json.loads((Path(__file__).parent / "lexicon.json").read_text(encoding="utf-8"))
    return _LEXICON


def _weighted(rng: random.Random, terms: list[dict], weights: dict[str, float]) -> dict:
    ws = [max(weights.get(t["term"], 1.0), 0.0) for t in terms]
    if sum(ws) <= 0:
        return rng.choice(terms)
    return rng.choices(terms, weights=ws, k=1)[0]


def distance(a: dict, b: dict) -> float:
    da, db = set(a.get("domains") or ()), set(b.get("domains") or ())
    union = da | db
    return 0.5 if not union else 1.0 - len(da & db) / len(union)


def _far_pair(rng, terms, weights):
    best, score = None, -1.0
    for _ in range(CANDIDATE_TRIES):
        a, b = _weighted(rng, terms, weights), _weighted(rng, terms, weights)
        if a["term"] != b["term"] and distance(a, b) > score:
            best, score = (a, b), distance(a, b)
    return best or tuple(rng.sample(terms, 2))


def _without(terms, avoid):
    kept = [t for t in terms if t["term"] not in avoid]
    return kept or list(terms)


def _speaks_to(terms, allowed):
    """側面の候補のどれかに効く語だけに絞る。残らなければ絞らない。"""
    kept = [t for t in terms if not t.get("aspects") or allowed & set(t["aspects"])]
    return kept or list(terms)


def is_people(lex: dict, material: str) -> bool:
    """材料が人を指す語か。語の終わりで見る。"""
    people = lex.get("people") or {}
    return material.endswith(tuple(people.get("endings") or ())) and not material.endswith(
        tuple(people.get("except") or ())
    )


def _repeats(aspect: str, material: str) -> bool:
    """材料の隣に置くと同じ語が続く側面か（「記録の記録の残り方」）。"""
    return bool(aspect and material) and (aspect in material or material in aspect)


def read_aspects(lex: dict, finding: dict) -> set[str]:
    """外の話が、どの側面の話かを読む。題で読めなければ要約を見る。読めなければ空。"""
    material = finding["material"]
    people = is_people(lex, material)
    for text in (finding["title"], finding.get("summary")):
        rest = (text or "").replace(material, " ")
        hit = {
            t["term"] for t in lex["pools"].get("aspects", [])
            if (t.get("people") or not people) and not _repeats(t["term"], material)
            and any(c in rest for c in t.get("cues") or ())
        }
        if hit:
            return hit
    return set()


def _pool_for(lex, slot):
    pool = lex["pools"].get(SLOT_TO_POOL.get(slot, ""), [])
    kind = SLOT_KINDS.get(slot)
    if not kind:
        return pool
    return [t for t in pool if t.get("kind", "noun") == kind] or pool


def combine(materials=(), findings=(), weights=None, seed=None, lex=None) -> dict:
    """種を 1 つ作る。findings は {material, title, url, summary} の並び。"""
    lex = lex or lexicon()
    materials = list(dict.fromkeys(m for m in materials if m))
    weights = weights or {}
    seed = random.randrange(2**31) if seed is None else seed
    rng = random.Random(seed)
    findings = [f for f in findings if f.get("material") in materials]
    readable = [f for f in findings if read_aspects(lex, f)]
    has_mech = bool(lex["pools"].get("mechanisms"))

    def fits(t):
        needs = t["needs"]
        if ("material" in needs) != bool(materials):
            return False
        if "mechanism" in needs and not has_mech:
            return False
        # 側面を読めない話しか無いときは、問いの型だけにする。
        if "finding" in needs and not (
            readable or (findings and t["tone"] == "question")
        ):
            return False
        return all(n in SPECIAL or n in SLOT_TO_POOL for n in needs)

    candidates = [t for t in lex["templates"] if fits(t)] or [
        t for t in lex["templates"] if "material" not in t["needs"] and "finding" not in t["needs"]
    ]

    def weigh(t):
        # 読める話が少ないほど、話で言い切る型を選びにくくする（同じ話が続かないように）。
        if "finding" in t["needs"] and t["tone"] != "question":
            return t.get("weight", 1.0) * len(readable) / len(findings)
        return t.get("weight", 1.0)

    template = rng.choices(candidates, weights=[weigh(t) for t in candidates], k=1)[0]
    f = None
    if "finding" in template["needs"]:
        usable = findings if template["tone"] == "question" else readable
        f = usable[min(rng.randrange(len(usable)), rng.randrange(len(usable)))]
    slots: dict[str, str] = {}
    terms: list[tuple[str, str]] = []
    novelty = 0.5
    about: set[str] = set()
    if f is not None:
        about = read_aspects(lex, f)
        slots["finding"] = f["title"]
        if f.get("url"):
            slots["finding_url"] = f["url"]
        slots["material"] = f["material"]
        terms.append(("materials", f["material"]))
    elif "material" in template["needs"]:
        slots["material"] = _weighted(rng, [{"term": m} for m in materials], weights)["term"]
        terms.append(("materials", slots["material"]))
    avoid = {slots["material"]} if "material" in slots else set()

    # 側面は後で引く。それまでは使ってよい側面の集合を持ち回り、概念や制約が
    # 選ばれるたびに、その語が効く側面へ狭める。
    aspect_slot = next((s for s in template["needs"] if s in ASPECT_SLOTS), None)
    allowed: set[str] = set()
    people = is_people(lex, slots.get("material", ""))
    fits_people = {t["term"] for t in lex["pools"].get("aspects", []) if t.get("people")}
    if aspect_slot:
        only = template.get("aspects")
        allowed = {
            t["term"] for t in _without(_pool_for(lex, aspect_slot), avoid)
            if (not only or t["term"] in only) and not _repeats(t["term"], slots.get("material", ""))
        }
        if people:
            allowed = allowed & fits_people or allowed
        allowed = allowed & about or allowed

    def narrow(term):
        nonlocal allowed
        both = allowed & set(term.get("aspects") or ())
        allowed = both or allowed

    concept_slots = [s for s in template["needs"] if SLOT_TO_POOL.get(s) == "concepts"]
    concepts = lex["pools"].get("concepts", [])
    carries_how = "{concept_how}" in template["text"]
    if carries_how:
        concepts = [t for t in concepts if t.get("how")] or concepts
    concepts = _without(_speaks_to(concepts, allowed), avoid)
    if len(concept_slots) >= 2:
        a, b = _far_pair(rng, concepts, weights)
        slots["concept_a"], slots["concept_b"] = a["term"], b["term"]
        terms += [("concepts", a["term"]), ("concepts", b["term"])]
        novelty = distance(a, b)
        narrow(a)
        if carries_how:
            slots["concept_how"] = a.get("how", "")
    elif concept_slots:
        t = _weighted(rng, concepts, weights)
        slots[concept_slots[0]] = t["term"]
        terms.append(("concepts", t["term"]))
        narrow(t)
        if carries_how:
            slots["concept_how"] = t.get("how", "")

    # 側面を狭める語（制約）、側面、側面に従う語（試し方・変え方）の順。
    order = [s for s in template["needs"] if s == "constraint"]
    order += [aspect_slot] if aspect_slot else []
    order += [s for s in template["needs"] if s not in order]
    for slot in order:
        if slot in slots or slot in SPECIAL:
            continue
        pool = _without(_pool_for(lex, slot), avoid)
        if slot == aspect_slot:
            pool = [t for t in pool if t["term"] in allowed] or pool
        elif slot == "mechanism":
            pool = [
                t for t in pool
                if (not people or t.get("aspect") in fits_people)
                and not _repeats(t.get("aspect") or "", slots.get("material", ""))
            ] or pool
        elif allowed:
            pool = _speaks_to(pool, allowed)
        chosen = _weighted(rng, pool, weights)
        slots[slot] = chosen["term"]
        if slot == aspect_slot:
            allowed = {chosen["term"]}
        elif slot == "constraint":
            narrow(chosen)
        terms.append((SLOT_TO_POOL[slot], chosen["term"]))
        if slot == "mechanism":
            slots["mechanism_how"] = chosen.get("how", "")
            slots["mechanism_source"] = chosen.get("source", "")
            slots["mechanism_aspect"] = chosen.get("aspect", "")
            allowed = {chosen["aspect"]} if chosen.get("aspect") else set()
    return {
        "template_id": template["id"], "tone": template["tone"],
        "mood": rng.choice(lex.get("moods") or ["静穏"]), "seed": seed,
        "slots": slots, "terms": terms, "novelty": novelty,
    }


def render(seed: dict, lex=None) -> str:
    lex = lex or lexicon()
    template = next(t for t in lex["templates"] if t["id"] == seed["template_id"])

    def fill(m: re.Match) -> str:
        value = seed["slots"].get(m.group(1))
        if not value:
            raise KeyError(f"型 {template['id']} の {{{m.group(1)}}} が埋まりません")
        return value

    return re.sub(r"\{(\w+)\}", fill, template["text"])


def signature(seed: dict) -> str:
    # 仕組みは、同じ名前でも説明が違えば別の発想。
    how = seed["slots"].get("mechanism_how", "")
    parts = sorted(
        f"{p}:{t}:{how}" if p == "mechanisms" else f"{p}:{t}"
        for p, t in seed["terms"]
        if p != "probes"
    )
    if seed["slots"].get("finding"):  # 話が違えば別の発想
        parts.append("findings:" + seed["slots"]["finding"])
    return seed["template_id"] + "|" + "|".join(parts)
