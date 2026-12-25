/**
 * 語の衝突で種を作る。IDEAMAN（Python）の `engine/combinator.py` と同じ決まり:
 *
 * - 材料（ユーザーの語）を先に決め、以降の抽選から外す（「通知と通知」を出さない）
 * - 概念は何度か引いて、分野タグの遠い組を選ぶ
 * - スロットの文法の形（名詞句・疑問節・動詞句）に合う語だけを入れる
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
};

const SLOT_KINDS: Record<string, string> = { aspect: 'noun', aspect_q: 'clause', operation_v: 'verb' };

/** ここで埋めるスロット（語彙のプールから引かないもの）。 */
const SPECIAL = new Set(['material', 'finding']);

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
  const hasMechanisms = (lexicon.pools.mechanisms ?? []).length > 0;

  let candidates = lexicon.templates.filter((t) => {
    if (t.needs.includes('material') !== materials.length > 0) return false;
    if (t.needs.includes('mechanism') && !hasMechanisms) return false;
    if (t.needs.includes('finding') && findings.length === 0) return false;
    return t.needs.every((n) => SPECIAL.has(n) || n in SLOT_TO_POOL);
  });
  if (candidates.length === 0) {
    candidates = lexicon.templates.filter((t) => !t.needs.includes('material') && !t.needs.includes('finding'));
  }
  const template = weightedTemplate(rand, candidates);
  const slots: Record<string, string> = {};
  const terms: Array<[string, string]> = [];
  let novelty = 0.5;

  if (template.needs.includes('finding')) {
    // 話を先に決め、材料はその話が触れている語にする。前のほうほど新しい話。
    const at = Math.min(Math.floor(rand() * findings.length), Math.floor(rand() * findings.length));
    const f = findings[at] as Finding;
    slots.finding = f.title;
    if (f.url) slots.finding_url = f.url;
    slots.material = f.material as string;
    terms.push(['materials', slots.material]);
  } else if (template.needs.includes('material')) {
    slots.material = weighted(rand, materials.map((m) => ({ term: m, domains: [] })), weights).term;
    terms.push(['materials', slots.material]);
  }
  const avoid = new Set(slots.material ? [slots.material] : []);

  const conceptSlots = template.needs.filter((s) => SLOT_TO_POOL[s] === 'concepts');
  if (conceptSlots.length >= 2) {
    const [a, b] = farPair(rand, without(lexicon.pools.concepts ?? [], avoid), weights);
    slots.concept_a = a.term;
    slots.concept_b = b.term;
    terms.push(['concepts', a.term], ['concepts', b.term]);
    novelty = distance(a, b);
  } else if (conceptSlots.length === 1) {
    const t = weighted(rand, without(lexicon.pools.concepts ?? [], avoid), weights);
    slots[conceptSlots[0] as string] = t.term;
    terms.push(['concepts', t.term]);
  }

  for (const slot of template.needs) {
    if (slot in slots || SPECIAL.has(slot)) continue;
    const pool = without(poolFor(lexicon, slot), avoid);
    const chosen = weighted(rand, pool, weights);
    slots[slot] = chosen.term;
    terms.push([SLOT_TO_POOL[slot] as string, chosen.term]);
    if (slot === 'mechanism') {
      slots.mechanism_how = chosen.how ?? '';
      slots.mechanism_source = chosen.source ?? '';
      slots.mechanism_aspect = chosen.aspect ?? '';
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
  const parts = seed.terms.filter(([pool]) => pool !== 'probes').map(([p, t]) => `${p}:${t}`).sort();
  return `${seed.templateId}|${parts.join('|')}`;
}
