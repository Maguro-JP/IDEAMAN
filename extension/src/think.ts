/**
 * その場で、ローカル LLM に考えさせる。
 *
 * 前提: ローカル LLM は小さく、文脈が短く、外に出られない。だから
 * - 集めるのはアプリ（材料、覚えた語、取ってきた外の話、外の世界の仕組み）
 * - 骨組み（何と何をぶつけるか）は語の衝突で作る。LLM に白紙から考えさせない
 * - 1 回の頼みごとは短く、答えの形を決めて頼む（小さいモデルは形が崩れやすい）
 * - 答えはアプリが検品する。通らなければ捨てる。全部だめなら型のまま出す
 *
 * 手順（呼ぶ回数は 案の数 + 2 回まで）:
 *   1. 集める   アプリ。テーマ・材料・外の話（要約つき）を、短い束にまとめる
 *   2. 種       アプリ。遠い組を何本か作る（combine）
 *   3. 展開     LLM。種 1 本ごとに「案／根拠／最初の一手」の 3 行で書かせる
 *   4. 検品     アプリ。形・長さ・材料が入っているか・ありきたりの言い回し・重なりを見る
 *   5. 比べる   LLM。残った案から番号だけを答えさせる。答えが読めなければアプリの点で選ぶ
 *   6. 直す     LLM。選んだ 1 本の弱いところを言わせ、直した 1 行を書かせる。検品を通れば使う
 *   7. 残す     考えた跡（種、展開、捨てた理由）を返す。見たい人だけが開く
 */
import { combine, render } from './combine.ts';
import type { Complete, Finding, Lexicon, Seed } from './types.ts';

export const THINK_SYSTEM = `あなたは発想を手伝う相棒です。質問に答えるアシスタントではありません。
渡された材料と外の話だけを使い、新しい事実を作りません。
決められた形で、短く答えます。前書きと説明はしません。`;

/** 1 本の展開に使う文字数の上限（小さいモデルの文脈に収める）。 */
export const CONTEXT_CHARS = 900;
/** よくある、中身の無い言い回し。これだけで終わる案は捨てる。 */
export const VAGUE = ['検討する', '改善する', '見直す', '工夫する', '最適化する', '強化する', '向上させる', '活用する'];

export interface Draft {
  seed: Seed;
  /** 型のままの文（LLM に渡す骨組み）。 */
  sketch: string;
  idea?: string;
  why?: string;
  firstStep?: string;
  rejected?: string;
}

export interface Thought {
  /** 出す案。LLM が考えたものか、だめなら型のまま。 */
  text: string;
  why?: string;
  firstStep?: string;
  source: 'thought' | 'engine';
  chosen: Draft;
  drafts: Draft[];
  calls: number;
}

export interface ThinkInput {
  lexicon: Lexicon;
  complete: Complete;
  theme?: string;
  materials: readonly string[];
  findings?: readonly Finding[];
  weights?: Record<string, number>;
  /** 作る種の数。多いほど良い案が残りやすいが、呼ぶ回数が増える。 */
  drafts?: number;
  seed?: number;
}

/** 1. 集める: 種 1 本に効く文脈だけを、短い束にする。 */
export function brief(input: ThinkInput, seed: Seed): string {
  const lines: string[] = [];
  if (input.theme) lines.push(`いま取り組んでいること: ${input.theme}`);
  if (input.materials.length) lines.push(`部品の名前: ${input.materials.slice(0, 12).join('、')}`);
  const material = seed.slots.material;
  const related = (input.findings ?? []).filter((f) => f.material === material || f.title === seed.slots.finding);
  for (const f of related.slice(0, 2)) lines.push(`外の話: ${f.title}${f.summary ? `（${f.summary}）` : ''}`);
  if (seed.slots.mechanism_how) lines.push(`よその仕組み: ${seed.slots.mechanism_how}（${seed.slots.mechanism}）`);
  else if (seed.slots.concept_how) lines.push(`よその仕組み: ${seed.slots.concept_how}（${seed.slots.concept_a}）`);
  let text = lines.join('\n');
  if (text.length > CONTEXT_CHARS) text = `${text.slice(0, CONTEXT_CHARS)}…`;
  return text;
}

function expandPrompt(context: string, sketch: string, material: string | undefined): string {
  return `${context}

きっかけ: ${sketch}

このきっかけを${material ? `「${material}」についての` : ''}具体的な案にしてください。次の 3 行だけで答えます。
案: （1 文。何をどう変えるか）
根拠: （1 文。上の材料か外の話のどれに基づくか）
最初の一手: （1 文。明日 30 分でできること）`;
}

/** 3 行の答えを読む。読めなければ null。 */
/**
 * 答えの欄の見出しの後ろ。中身は次の行に書かれていてもよいが、その行が別の欄の
 * 見出し（字下げや箇条書きも）なら、欄は空だと読む。太字の印は、先に外す。
 */
const VALUE =
  '\\s*[:：][^\\S\\n]*(?:\\n\\s*(?=\\S)(?![-*・#\\d.\\s]*' +
  '(?:弱いところ|直した案|主語|対象|案|根拠|良くなる点|最初の一手)[\\s*]*[:：]))?(\\S.*)';

export function parseExpansion(reply: string, ideaLabel = '案'): { idea: string; why: string; firstStep: string } | null {
  const get = (label: string) => {
    const m = reply.replaceAll('**', '').match(new RegExp(`${label}${VALUE}`));
    return m ? (m[1] as string).trim().replace(/^[「『]|[」』]$/g, '') : '';
  };
  const idea = get(ideaLabel);
  const why = get('根拠');
  const firstStep = get('最初の一手');
  return idea && why && firstStep ? { idea, why, firstStep } : null;
}

function bigrams(text: string): Set<string> {
  const s = text.replace(/\s/g, '');
  const out = new Set<string>();
  for (let i = 0; i < s.length - 1; i++) out.add(s.slice(i, i + 2));
  return out;
}

/** 2 つの文の重なり（文字の 2 つ組の Jaccard）。 */
export function overlap(a: string, b: string): number {
  const x = bigrams(a);
  const y = bigrams(b);
  if (!x.size || !y.size) return 0;
  let both = 0;
  for (const g of x) if (y.has(g)) both++;
  return both / (x.size + y.size - both);
}

/** 4. 検品。捨てる理由を返す。通れば null。 */
export function inspect(d: { idea: string; why: string; firstStep: string }, material: string | undefined, kept: readonly Draft[]): string | null {
  const all = `${d.idea}${d.why}${d.firstStep}`;
  if (d.idea.length > 80 || d.firstStep.length > 80) return '長すぎる';
  if (d.idea.length < 8) return '短すぎる';
  if (/https?:\/\/|<|```/.test(all)) return '場所や記号が混ざった';
  if (material && !all.includes(material)) return '材料が入っていない';
  const stripped = VAGUE.reduce((t, v) => t.replace(v, ''), d.idea).replace(material ?? '', '');
  if (VAGUE.some((v) => d.idea.includes(v)) && stripped.replace(/[をのにはがと、。]/g, '').length < 6) return 'ありきたり';
  if (kept.some((k) => k.idea && overlap(k.idea, d.idea) > 0.5)) return 'ほかの案と同じ';
  return null;
}

function pickPrompt(drafts: readonly Draft[]): string {
  const list = drafts.map((d, i) => `${i + 1}. ${d.idea}（最初の一手: ${d.firstStep}）`).join('\n');
  return `${list}\n\n明日いちばん試しやすく、いちばん意外なのはどれですか。番号だけを答えてください。`;
}

function revisePrompt(context: string, d: Draft): string {
  return `${context}

案: ${d.idea}

この案のいちばん弱いところを一言で言い、それを直した案を 1 文で書いてください。
根拠と最初の一手も、直した案に合わせて書き直します。次の 4 行だけで答えます。
弱いところ: （一言）
直した案: （1 文）
根拠: （1 文）
最初の一手: （1 文。明日 30 分でできること）`;
}

function appScore(d: Draft): number {
  // 点は、遠さ（衝突の距離）と、最初の一手の具体さ（数字か動詞の終わり）。
  const concrete = /\d|まず|だけ|1つ|一つ/.test(d.firstStep ?? '') ? 0.2 : 0;
  return d.seed.novelty + concrete;
}

async function ask(complete: Complete, prompt: string): Promise<string | null> {
  try {
    return (await complete(THINK_SYSTEM, prompt)) ?? null;
  } catch {
    return null;
  }
}

/** その場で考える。LLM が全部だめでも、型のままの案を返す。 */
export async function think(input: ThinkInput): Promise<Thought> {
  const count = Math.max(1, input.drafts ?? 4);
  const drafts: Draft[] = [];
  let calls = 0;
  for (let i = 0; i < count; i++) {
    const seed = combine({
      lexicon: input.lexicon,
      materials: input.materials,
      findings: input.findings,
      weights: input.weights,
      seed: input.seed === undefined ? undefined : input.seed + i,
    });
    drafts.push({ seed, sketch: render(seed, input.lexicon) });
  }

  // 3. 展開と 4. 検品
  const kept: Draft[] = [];
  for (const d of drafts) {
    const reply = await ask(input.complete, expandPrompt(brief(input, d.seed), d.sketch, d.seed.slots.material));
    calls++;
    const parsed = reply ? parseExpansion(reply) : null;
    if (!parsed) {
      d.rejected = reply ? '形が崩れた' : 'AI が答えなかった';
      continue;
    }
    Object.assign(d, parsed);
    const why = inspect(parsed, d.seed.slots.material, kept);
    if (why) d.rejected = why;
    else kept.push(d);
  }
  if (kept.length === 0) {
    const best = [...drafts].sort((a, b) => b.seed.novelty - a.seed.novelty)[0] as Draft;
    return { text: best.sketch, source: 'engine', chosen: best, drafts, calls };
  }

  // 5. 比べる
  let chosen = [...kept].sort((a, b) => appScore(b) - appScore(a))[0] as Draft;
  if (kept.length > 1) {
    const reply = await ask(input.complete, pickPrompt(kept));
    calls++;
    const n = Number((reply ?? '').match(/\d+/)?.[0]);
    if (n >= 1 && n <= kept.length) chosen = kept[n - 1] as Draft;
  }

  // 6. 直す（通らなければ直す前のまま）
  const reply = await ask(input.complete, revisePrompt(brief(input, chosen.seed), chosen));
  calls++;
  // 案だけ差し替えると、根拠と最初の一手が直す前の案のまま残り、話が食い違う。
  // そろって返ったときだけ直し、欠けていたら直す前の一式のままにする。
  // 元の案を写してから答える AI がいるので、読むのは「直した案」の行だけ。
  const revised = reply ? parseExpansion(reply, '直した案') : null;
  if (revised) {
    const others = kept.filter((k) => k !== chosen);
    if (!inspect(revised, chosen.seed.slots.material, others)) Object.assign(chosen, revised);
  }

  return {
    text: chosen.idea as string,
    why: chosen.why,
    firstStep: chosen.firstStep,
    source: 'thought',
    chosen,
    drafts,
    calls,
  };
}
