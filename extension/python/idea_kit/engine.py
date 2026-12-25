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
    "mechanism": "mechanisms",
}
SLOT_KINDS = {"aspect": "noun", "aspect_q": "clause", "operation_v": "verb"}
SPECIAL = {"material", "finding"}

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


def _pool_for(lex, slot):
    pool = lex["pools"].get(SLOT_TO_POOL.get(slot, ""), [])
    kind = SLOT_KINDS.get(slot)
    if not kind:
        return pool
    return [t for t in pool if t.get("kind", "noun") == kind] or pool


def combine(materials=(), findings=(), weights=None, seed=None, lex=None) -> dict:
    """種を 1 つ作る。findings は {material, title, url} の並び。"""
    lex = lex or lexicon()
    materials = list(dict.fromkeys(m for m in materials if m))
    weights = weights or {}
    seed = random.randrange(2**31) if seed is None else seed
    rng = random.Random(seed)
    findings = [f for f in findings if f.get("material") in materials]
    has_mech = bool(lex["pools"].get("mechanisms"))

    def fits(t):
        needs = t["needs"]
        if ("material" in needs) != bool(materials):
            return False
        if "mechanism" in needs and not has_mech:
            return False
        if "finding" in needs and not findings:
            return False
        return all(n in SPECIAL or n in SLOT_TO_POOL for n in needs)

    candidates = [t for t in lex["templates"] if fits(t)] or [
        t for t in lex["templates"] if "material" not in t["needs"] and "finding" not in t["needs"]
    ]
    template = rng.choices(candidates, weights=[t.get("weight", 1.0) for t in candidates], k=1)[0]
    slots: dict[str, str] = {}
    terms: list[tuple[str, str]] = []
    novelty = 0.5
    if "finding" in template["needs"]:
        f = findings[min(rng.randrange(len(findings)), rng.randrange(len(findings)))]
        slots["finding"] = f["title"]
        if f.get("url"):
            slots["finding_url"] = f["url"]
        slots["material"] = f["material"]
        terms.append(("materials", f["material"]))
    elif "material" in template["needs"]:
        slots["material"] = _weighted(rng, [{"term": m} for m in materials], weights)["term"]
        terms.append(("materials", slots["material"]))
    avoid = {slots["material"]} if "material" in slots else set()

    concept_slots = [s for s in template["needs"] if SLOT_TO_POOL.get(s) == "concepts"]
    concepts = _without(lex["pools"].get("concepts", []), avoid)
    if len(concept_slots) >= 2:
        a, b = _far_pair(rng, concepts, weights)
        slots["concept_a"], slots["concept_b"] = a["term"], b["term"]
        terms += [("concepts", a["term"]), ("concepts", b["term"])]
        novelty = distance(a, b)
    elif concept_slots:
        t = _weighted(rng, concepts, weights)
        slots[concept_slots[0]] = t["term"]
        terms.append(("concepts", t["term"]))

    for slot in template["needs"]:
        if slot in slots or slot in SPECIAL:
            continue
        chosen = _weighted(rng, _without(_pool_for(lex, slot), avoid), weights)
        slots[slot] = chosen["term"]
        terms.append((SLOT_TO_POOL[slot], chosen["term"]))
        if slot == "mechanism":
            slots["mechanism_how"] = chosen.get("how", "")
            slots["mechanism_source"] = chosen.get("source", "")
            slots["mechanism_aspect"] = chosen.get("aspect", "")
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
    parts = sorted(f"{p}:{t}" for p, t in seed["terms"] if p != "probes")
    return seed["template_id"] + "|" + "|".join(parts)
