/**
 * 語の衝突で種を作る。IDEAMAN（Python）の `engine/combinator.py` と同じ決まり:
 *
 * - 材料（ユーザーの語）を先に決め、以降の抽選から外す（「通知と通知」を出さない）
 * - 概念は何度か引いて、分野タグの遠い組を選ぶ
 * - スロットの文法の形（名詞句・疑問節・動詞句）に合う語だけを入れる
 * - 側面と、ほかの語は組で決まる（概念・制約が側面を狭め、試し方・変え方は側面に従う）
 * - 材料が無ければ材料の型、仕組みが無ければ仕組みの型、話が無ければ話の型を選ばない
 */
import { pick, rng } from './random.ts';
import type { Finding, Lexicon, Seed, Term } from './types.ts';

export const CANDIDATE_TRIES = 6;

const SLOT_TO_POOL: Record<string, string> = {
  concept_a: 'concepts',
  concept_b: 'concepts',
  operation: 'operations',
  operation_v: 'operations',
  constraint: 'constraints',
  provocation: 'provocations',
  aspect: 'aspects',
  aspect_q: 'aspects',
  probe: 'probes',
  material: 'materials',
  mechanism: 'mechanisms',
  move: 'moves',
};

const SLOT_KINDS: Record<string, string> = { aspect: 'noun', aspect_q: 'clause', operation_v: 'verb' };

/** ここで埋めるスロット（語彙のプールから引かないもの）。 */
const SPECIAL = new Set(['material', 'finding']);

const ASPECT_SLOTS = ['aspect', 'aspect_q'];

export interface CombineOptions {
  lexicon: Lexicon;
  materials?: readonly string[];
  findings?: readonly Finding[];
  /** 語 → 重み。評価で育った値。0 の語は引かない。 */
  weights?: Record<string, number>;
  seed?: number;
}

function weighted(rand: () => number, terms: readonly Term[], weights: Record<string, number>): Term {
  const ws = terms.map((t) => Math.max(weights[t.term] ?? 1, 0));
  const total = ws.reduce((a, b) => a + b, 0);
  if (total <= 0) return pick(rand, terms);
  let r = rand() * total;
  for (let i = 0; i < terms.length; i++) {
    r -= ws[i] as number;
    if (r < 0) return terms[i] as Term;
  }
  return terms[terms.length - 1] as Term;
}

/** 2 語の遠さ。分野タグの Jaccard 距離。どちらもタグ無しなら 0.5。 */
export function distance(a: Term, b: Term): number {
  const da = new Set(a.domains);
  const db = new Set(b.domains);
  const union = new Set([...da, ...db]);
  if (union.size === 0) return 0.5;
  let both = 0;
  for (const d of da) if (db.has(d)) both++;
  return 1 - both / union.size;
}

function farPair(rand: () => number, terms: readonly Term[], weights: Record<string, number>): [Term, Term] {
  let best: [Term, Term] | undefined;
  let bestScore = -1;
  for (let i = 0; i < CANDIDATE_TRIES; i++) {
    const a = weighted(rand, terms, weights);
    const b = weighted(rand, terms, weights);
    if (a.term === b.term) continue;
    const s = distance(a, b);
    if (s > bestScore) [best, bestScore] = [[a, b], s];
  }
  if (best) return best;
  const a = pick(rand, terms);
  return [a, terms.find((t) => t.term !== a.term) ?? a];
}

function without(terms: readonly Term[], avoid: Set<string>): Term[] {
  const kept = terms.filter((t) => !avoid.has(t.term));
  return kept.length ? kept : [...terms];
}

/** 側面の候補のどれかに効く語だけに絞る。残らなければ絞らない。 */
function speaksTo(terms: readonly Term[], allowed: Set<string>): Term[] {
  const kept = terms.filter((t) => !t.aspects?.length || t.aspects.some((a) => allowed.has(a)));
  return kept.length ? kept : [...terms];
}

/** 材料が人を指す語か。語の終わりで見る。 */
export function isPeople(lexicon: Lexicon, material: string): boolean {
  const ends = (list: readonly string[] | undefined): boolean => (list ?? []).some((e) => material.endsWith(e));
  return ends(lexicon.people?.endings) && !ends(lexicon.people?.except);
}

/** 外の話が、どの側面の話かを読む。題で読めなければ要約を見る。読めなければ空。 */
/** 材料の隣に置くと同じ語が続く側面か（「記録の記録の残り方」）。 */
function repeats(aspect: string, material: string): boolean {
  return aspect !== '' && material !== '' && (material.includes(aspect) || aspect.includes(material));
}

export function readAspects(lexicon: Lexicon, finding: Finding): Set<string> {
  const material = finding.material ?? '';
  const people = isPeople(lexicon, material);
  for (const text of [finding.title, finding.summary ?? '']) {
    const rest = material ? text.split(material).join(' ') : text;
    const hit = (lexicon.pools.aspects ?? [])
      .filter((t) => (t.people || !people) && !repeats(t.term, material) && t.cues?.some((c) => rest.includes(c)))
      .map((t) => t.term);
    if (hit.length) return new Set(hit);
  }
  return new Set();
}

/** 両方にあるものだけにする。1 つも残らなければ、元のまま。 */
function both(a: Set<string>, b: Set<string>): Set<string> {
  const kept = [...a].filter((x) => b.has(x));
  return kept.length ? new Set(kept) : a;
}

function poolFor(lexicon: Lexicon, slot: string): Term[] {
  const pool = lexicon.pools[SLOT_TO_POOL[slot] ?? ''] ?? [];
  const kind = SLOT_KINDS[slot];
  if (!kind) return pool;
  const shaped = pool.filter((t) => (t.kind ?? 'noun') === kind);
  return shaped.length ? shaped : pool;
}

function weightedTemplate<T extends { weight?: number }>(rand: () => number, items: readonly T[]): T {
  const total = items.reduce((a, t) => a + (t.weight ?? 1), 0);
  let r = rand() * total;
  for (const t of items) {
    r -= t.weight ?? 1;
    if (r < 0) return t;
  }
  return items[items.length - 1] as T;
}

/** 種を 1 つ作る。 */
export function combine(opts: CombineOptions): Seed {
  const { lexicon } = opts;
  const materials = [...new Set(opts.materials ?? [])].filter(Boolean);
  const weights = opts.weights ?? {};
  const seed = opts.seed ?? Math.floor(Math.random() * 2 ** 31);
  const rand = rng(seed);
  const findings = (opts.findings ?? []).filter((f) => f.material && materials.includes(f.material));
  const readable = findings.filter((f) => readAspects(lexicon, f).size > 0);
  const hasMechanisms = (lexicon.pools.mechanisms ?? []).length > 0;

  let candidates = lexicon.templates.filter((t) => {
    if (t.needs.includes('material') !== materials.length > 0) return false;
    if (t.needs.includes('mechanism') && !hasMechanisms) return false;
    if (t.needs.includes('finding')) {
      // 側面を読めない話しか無いときは、問いの型だけにする。
      if (readable.length === 0 && (findings.length === 0 || t.tone !== 'question')) return false;
    }
    return t.needs.every((n) => SPECIAL.has(n) || n in SLOT_TO_POOL);
  });
  if (candidates.length === 0) {
    candidates = lexicon.templates.filter((t) => !t.needs.includes('material') && !t.needs.includes('finding'));
  }
  // 読める話が少ないほど、話で言い切る型を選びにくくする（同じ話が続かないように）。
  const share = findings.length ? readable.length / findings.length : 0;
  const weighed = candidates.map((t) => ({
    template: t,
    weight: (t.weight ?? 1) * (t.needs.includes('finding') && t.tone !== 'question' ? share : 1),
  }));
  const template = weightedTemplate(rand, weighed).template;
  let finding: Finding | undefined;
  if (template.needs.includes('finding')) {
    // 前のほうほど新しい話。
    const usable = template.tone === 'question' ? findings : readable;
    finding = usable[Math.min(Math.floor(rand() * usable.length), Math.floor(rand() * usable.length))] as Finding;
  }
  const slots: Record<string, string> = {};
  const terms: Array<[string, string]> = [];
  let novelty = 0.5;

  let about = new Set<string>();
  if (finding) {
    // 材料は、その話が触れている語にする。
    about = readAspects(lexicon, finding);
    slots.finding = finding.title;
    if (finding.url) slots.finding_url = finding.url;
    slots.material = finding.material as string;
    terms.push(['materials', slots.material]);
  } else if (template.needs.includes('material')) {
    slots.material = weighted(rand, materials.map((m) => ({ term: m, domains: [] })), weights).term;
    terms.push(['materials', slots.material]);
  }
  const avoid = new Set(slots.material ? [slots.material] : []);

  // 側面は後で引く。それまでは使ってよい側面の集合を持ち回り、概念や制約が
  // 選ばれるたびに、その語が効く側面へ狭める。
  const aspectSlot = template.needs.find((s) => ASPECT_SLOTS.includes(s));
  const people = isPeople(lexicon, slots.material ?? '');
  const fitsPeople = new Set((lexicon.pools.aspects ?? []).filter((t) => t.people).map((t) => t.term));
  let allowed = new Set<string>();
  if (aspectSlot) {
    const only = template.aspects ?? [];
    allowed = new Set(
      without(poolFor(lexicon, aspectSlot), avoid)
        .map((t) => t.term)
        .filter((t) => (only.length === 0 || only.includes(t)) && !repeats(t, slots.material ?? '')),
    );
    if (people) allowed = both(allowed, fitsPeople);
    allowed = both(allowed, about);
  }
  const narrow = (term: Term): void => {
    allowed = both(allowed, new Set(term.aspects ?? []));
  };

  const conceptSlots = template.needs.filter((s) => SLOT_TO_POOL[s] === 'concepts');
  const carriesHow = template.text.includes('{concept_how}');
  let concepts = lexicon.pools.concepts ?? [];
  if (carriesHow && concepts.some((t) => t.how)) concepts = concepts.filter((t) => t.how);
  concepts = without(speaksTo(concepts, allowed), avoid);
  if (conceptSlots.length >= 2) {
    const [a, b] = farPair(rand, concepts, weights);
    slots.concept_a = a.term;
    slots.concept_b = b.term;
    terms.push(['concepts', a.term], ['concepts', b.term]);
    novelty = distance(a, b);
    narrow(a);
    if (carriesHow) slots.concept_how = a.how ?? '';
  } else if (conceptSlots.length === 1) {
    const t = weighted(rand, concepts, weights);
    slots[conceptSlots[0] as string] = t.term;
    terms.push(['concepts', t.term]);
    narrow(t);
    if (carriesHow) slots.concept_how = t.how ?? '';
  }

  // 側面を狭める語（制約）、側面、側面に従う語（試し方・変え方）の順。
  const rank = (s: string): number => (s === 'constraint' ? 0 : s === aspectSlot ? 1 : 2);
  const order = [...template.needs].sort((a, b) => rank(a) - rank(b));
  for (const slot of order) {
    if (slot in slots || SPECIAL.has(slot)) continue;
    let pool = without(poolFor(lexicon, slot), avoid);
    if (slot === aspectSlot) {
      const fits = pool.filter((t) => allowed.has(t.term));
      if (fits.length) pool = fits;
    } else if (slot === 'mechanism') {
      const fits = pool.filter(
        (t) => (!people || fitsPeople.has(t.aspect ?? '')) && !repeats(t.aspect ?? '', slots.material ?? ''),
      );
      if (fits.length) pool = fits;
    } else if (allowed.size > 0) {
      pool = speaksTo(pool, allowed);
    }
    const chosen = weighted(rand, pool, weights);
    slots[slot] = chosen.term;
    if (slot === aspectSlot) allowed = new Set([chosen.term]);
    else if (slot === 'constraint') narrow(chosen);
    terms.push([SLOT_TO_POOL[slot] as string, chosen.term]);
    if (slot === 'mechanism') {
      slots.mechanism_how = chosen.how ?? '';
      slots.mechanism_source = chosen.source ?? '';
      slots.mechanism_aspect = chosen.aspect ?? '';
      allowed = new Set(chosen.aspect ? [chosen.aspect] : []);
    }
  }

  return {
    templateId: template.id,
    tone: template.tone,
    mood: pick(rand, lexicon.moods.length ? lexicon.moods : ['静穏']),
    seed,
    slots,
    terms,
    novelty,
  };
}

/** 種を文にする。埋まらない差し込みがあれば例外（壊れた文を出さない）。 */
export function render(seed: Seed, lexicon: Lexicon): string {
  const template = lexicon.templates.find((t) => t.id === seed.templateId);
  if (!template) throw new Error(`型 ${seed.templateId} がありません`);
  return template.text.replace(/\{(\w+)\}/g, (_, name: string) => {
    const value = seed.slots[name];
    if (value === undefined || value === '') throw new Error(`型 ${template.id} の {${name}} が埋まりません`);
    return value;
  });
}

/** 同じ発想に戻ってきたかを見る署名。語順と、試し方（probes）は含めない。 */
export function signature(seed: Seed): string {
  // 仕組みは、同じ名前でも説明が違えば別の発想。
  const how = seed.slots.mechanism_how ?? '';
  const parts = seed.terms.filter(([pool]) => pool !== 'probes').map(([p, t]) => (p === 'mechanisms' ? `${p}:${t}:${how}` : `${p}:${t}`)).sort();
  if (seed.slots.finding) parts.push(`findings:${seed.slots.finding}`); // 話が違えば別の発想
  return `${seed.templateId}|${parts.join('|')}`;
}
