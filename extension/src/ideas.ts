/**
 * ほかの自作ツールに組み込む、アイデアの機能の本体。
 *
 *   const ideas = new Ideas({ storage: localStorage, complete: anthropic({ apiKey, browser: true }) });
 *   ideas.setTheme('予約の流れを直す', ['通知', '締切', '在庫']);
 *   ideas.learnFrom([いま開いているコード]);           // 語を自分で覚える
 *   ideas.addFindings([{ title: 'フィードの見出し', url }]); // 外の話を持ち込む
 *   const idea = await ideas.next();                    // { text, title, about, reference }
  *   await ideas.rate(idea.id, 1);                           // 評価で育つ
 *
 * 守っていること（IDEAMAN の Python 版と同じ）:
 * - AI が無くても、鍵が無くても動く。AI は文を整えるだけで、落ちても型のまま出す
 * - 誰にでも当てはまる案にしない。材料（ユーザーの語）と、それに触れた話を使う
 * - 何本か作って、遠い組・好かれた語・最近出していない組を選んで 1 本だけ出す
 * - 状態は渡された保存先（localStorage 形）に JSON で置く。ほかには何も書かない
 */
import { combine, render, signature } from './combine.ts';
import { DEFAULT_LEXICON } from './lexicon-data.ts';
import { readFeeds } from './feeds.ts';
import { think } from './think.ts';
import type { Thought } from './think.ts';
import { keywords, mentions } from './learn.ts';
import type { About, Complete, Finding, Idea, Lexicon, Seed, StorageLike } from './types.ts';

/** 1 回で作る候補の数。ここから 1 本を選ぶ。 */
export const DRAFTS = 7;
/** 最近出したものを覚えておく数。同じ組を続けて出さない。 */
export const RECENT = 30;
/** 評価の効き方（Python 版の store.py と同じ値）。 */
export const LIKE_SCALE = 4;
export const RATING_PRIOR = 3;
/** 一度に覚える語の上限。読んだ文の語で材料が埋まらないように。 */
export const LEARN_PER_CALL = 3;
/** 持ち込んだ話の上限。古いものから捨てる。 */
export const MAX_FINDINGS = 50;

/** ストックに持っておく案の数。 */
export const STOCK = 5;
/**
 * これより長くストックにいて選ばれない案は取り下げる（時間）。**鮮度を保つため短くする。**
 * 起動しっぱなしでも、朝見たら昨日の案、にならないように。
 */
export const STALE_HOURS = 2;
/** 外の情報（フィード）を取り直す間（分）。新しい話が入ったらストックを作り直す。 */
export const REFRESH_MINUTES = 60;
/** これより古い外の話は案に使わない（時間）。 */
export const FINDING_HOURS = 48;
/** 一覧に出してこの回数選ばれなかった案は取り下げる。 */
export const MAX_SHOWN = 3;

const STATE_KEY = 'ideaman.state.v1';

export const POLISH_SYSTEM = `あなたはアイデアの種を短い日本語に整える編集者です。ユーザーの質問に答えるアシスタントではありません。

守ること:
- 与えられた素材の語をすべて活かす。新しい題材を持ち込まない。
- 出力は1〜2文。前書き・解説・箇条書き・鉤括弧は禁止。
- 説明しない。断定して終わる。読み手が自分で考える余白を残す。
- 元の文の語調（お告げ／提案／問い）を保つ。
整えた文だけを出力してください。`;

interface State {
  theme?: string;
  materials: string[];
  /** 自分で覚えた語と、人が外した語（外した語は覚え直さない）。 */
  learned: string[];
  dropped: string[];
  findings: Array<Finding & { used: number; at?: number }>;
  /** 最後にフィードを読んだ時刻（ミリ秒）。 */
  refreshedAt?: number;
  rated: Record<string, { sum: number; count: number }>;
  recent: string[];
  ideas: Record<string, { terms: Array<[string, string]>; score: number }>;
  counter: number;
  /** ストック。出す前の案。`shown` は一覧に出したのに選ばれなかった回数。 */
  stock: Array<{ idea: Idea; shown: number }>;
}

function emptyState(): State {
  return { materials: [], learned: [], dropped: [], findings: [], rated: {}, recent: [], ideas: {}, counter: 0, stock: [] };
}

class MemoryStorage implements StorageLike {
  #items = new Map<string, string>();
  getItem(key: string) {
    return this.#items.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    this.#items.set(key, value);
  }
}

export interface IdeasOptions {
  lexicon?: Lexicon;
  storage?: StorageLike;
  /** 文を整える AI。省くと型のまま出す。 */
  complete?: Complete;
  /** AI を待つ上限（ミリ秒）。過ぎたら型のまま出す。 */
  timeoutMs?: number;
  now?: () => Date;
}

/** AI の出力を、そのまま案にしてよいか。だめなら型のまま出す。 */
export function usablePolish(polished: string, original: string): boolean {
  const text = polished.trim();
  if (!text) return false;
  if (text.length > Math.max(original.length * 2.5, 40)) return false;
  if (['<thinking', '<', '```', '- ', '* ', '1. '].some((m) => text.includes(m))) return false;
  return (text.match(/。/g) ?? []).length <= 3;
}

export class Ideas {
  readonly lexicon: Lexicon;
  #storage: StorageLike;
  #complete?: Complete;
  #timeoutMs: number;
  #now: () => Date;

  constructor(opts: IdeasOptions = {}) {
    this.lexicon = opts.lexicon ?? DEFAULT_LEXICON;
    this.#storage = opts.storage ?? new MemoryStorage();
    this.#complete = opts.complete;
    this.#timeoutMs = opts.timeoutMs ?? 30_000;
    this.#now = opts.now ?? (() => new Date());
  }

  /** 保存先に書けなかったときの写し。書けなくても、このプロセスの間は続きから動く。 */
  #unsaved?: State;

  #load(): State {
    if (this.#unsaved) return structuredClone(this.#unsaved);
    try {
      const raw = this.#storage.getItem(STATE_KEY);
      return raw ? { ...emptyState(), ...(JSON.parse(raw) as Partial<State>) } : emptyState();
    } catch {
      return emptyState(); // 壊れていたら最初から。組み込み先を巻き込まない
    }
  }

  #save(state: State): void {
    this.#unsaved = undefined;
    try {
      this.#storage.setItem(STATE_KEY, JSON.stringify(state));
    } catch {
      // 保存先がいっぱい・使えない。手元の写しで続ける（閉じたら消える）
      this.#unsaved = structuredClone(state);
    }
  }

  /** いま取り組んでいることと、その部品の名前（材料）。同じ名前なら材料を足す。 */
  setTheme(name: string, materials: readonly string[] = []): void {
    const s = this.#load();
    if (s.theme !== name) Object.assign(s, { ...emptyState(), rated: s.rated, counter: s.counter, theme: name });
    s.materials = unique([...s.materials, ...materials.map(cleanMaterial).filter((m): m is string => !!m)]);
    s.dropped = s.dropped.filter((d) => !s.materials.includes(d));
    this.#save(s);
  }

  /** 材料を外す。自分で覚えた語なら、二度と覚え直さない。 */
  dropMaterials(terms: readonly string[]): void {
    const s = this.#load();
    s.materials = s.materials.filter((m) => !terms.includes(m));
    s.dropped = unique([...s.dropped, ...terms]);
    this.#save(s);
  }

  get theme(): { name?: string; materials: string[]; learned: string[] } {
    const s = this.#load();
    return { name: s.theme, materials: [...s.materials], learned: s.learned.filter((t) => s.materials.includes(t)) };
  }

  /**
   * 組み込み先の文（開いているコード、メモ、読んだ記事）から語を覚える。
   * 1 回に覚えるのは数語まで。覚えた語を返す。
   */
  learnFrom(texts: readonly string[]): string[] {
    const s = this.#load();
    const fresh = keywords(texts, 20).filter((w) => !s.materials.includes(w) && !s.dropped.includes(w));
    const picked = fresh.map(cleanMaterial).filter((w): w is string => !!w).slice(0, LEARN_PER_CALL);
    s.materials = unique([...s.materials, ...picked]);
    s.learned = unique([...s.learned, ...picked]);
    this.#save(s);
    return picked;
  }

  /**
   * 外の話（フィードの見出しなど）を持ち込む。**材料に触れている話だけ**を残す
   * （関係の無い見出しを当てても占いになる）。残した数を返す。
   */
  addFindings(findings: readonly Finding[]): number {
    const s = this.#load();
    let kept = 0;
    for (const f of findings) {
      const title = cleanTitle(f.title);
      if (!title) continue;
      if (f.url && !f.url.startsWith('https://')) continue;
      const body = `${title} ${f.summary ?? ''}`;
      const material =
        f.material && s.materials.includes(f.material)
          ? f.material
          : s.materials.filter((m) => mentions(m, body)).sort((a, b) => b.length - a.length)[0];
      if (!material) continue;
      if (s.findings.some((x) => x.title === title || (f.url && x.url === f.url))) continue;
      const summary = f.summary ? f.summary.slice(0, 200) : undefined;
      s.findings.unshift({ material, title, url: f.url, summary, used: 0, at: this.#now().getTime() });
      kept++;
    }
    s.findings = s.findings.slice(0, MAX_FINDINGS);
    this.#save(s);
    return kept;
  }

  /**
   * フィードを読んで、材料に触れている話を溜める。**外に出るのはここだけ。**
   * ローカル LLM は外に出ないので、最新の情報はここで取って渡す。外に出られない
   * ときは何も足さずに終わり、溜めておいた話で案を作り続ける。
   */
  async refresh(feeds: readonly string[], opts: { fetch?: typeof fetch } = {}) {
    const { findings, errors } = await readFeeds(feeds, opts);
    const kept = this.addFindings(findings);
    const s = this.#load();
    s.refreshedAt = this.#now().getTime();
    this.#save(s);
    return { kept, read: findings.length, errors };
  }

  /**
   * 起動したときに呼ぶ。**ストックは必ず作り直す**（前に作った案は取り下げ、
   * いまの材料と外の話で作る）。フィードを渡せば先に読む（読めなくても止まらない）。
   */
  async start(feeds: readonly string[] = [], opts: { fetch?: typeof fetch } = {}) {
    const refreshed = feeds.length ? await this.refresh(feeds, opts) : undefined;
    const s = this.#load();
    const withdrawn = s.stock.length;
    s.stock = [];
    this.#save(s);
    await this.fill();
    return { withdrawn, stock: this.#load().stock.length, refreshed };
  }

  /**
   * ストックを満たす。その前に、長くいて選ばれない案と、何度も見せて選ばれなかった
   * 案を取り下げる。**取り下げた案がまた作られるのは止めない**（そのときは仕方ない）。
   */
  async fill(): Promise<number> {
    const s = this.#load();
    const now = this.#now().getTime();
    const before = s.stock.length;
    s.stock = s.stock.filter(
      (x) => x.shown < MAX_SHOWN && now - Date.parse(x.idea.createdAt) < STALE_HOURS * 3_600_000,
    );
    const withdrawn = before - s.stock.length;
    while (s.stock.length < STOCK) s.stock.push({ idea: await this.#compose(s), shown: 0 });
    this.#save(s);
    return withdrawn;
  }

  /**
   * 定期的に呼ぶ（起動しっぱなしのツール用）。時間が来ていればフィードを読み直し、
   * **新しい話が入ったらストックを作り直す**。そのあと古い案を取り下げて作り足す。
   */
  async tick(feeds: readonly string[] = [], opts: { fetch?: typeof fetch } = {}) {
    const s = this.#load();
    const now = this.#now().getTime();
    let refreshed: Awaited<ReturnType<Ideas['refresh']>> | undefined;
    if (feeds.length && (!s.refreshedAt || now - s.refreshedAt >= REFRESH_MINUTES * 60_000)) {
      refreshed = await this.refresh(feeds, opts);
      if (refreshed.kept > 0) {
        const t = this.#load();
        t.stock = [];
        this.#save(t);
      }
    }
    const withdrawn = await this.fill();
    return { refreshed, withdrawn };
  }

  /**
   * `tick` を一定の間で回す。止める関数を返す。既定は 5 分ごと（フィードを読むのは
   * `REFRESH_MINUTES` ごと）。ブラウザでもサーバーでも動く。
   */
  auto(
    feeds: readonly string[] = [],
    opts: { everyMs?: number; fetch?: typeof fetch; onError?: (error: unknown) => void } = {},
  ): () => void {
    // 落ちた理由は捨てない。組み込み先に渡す（渡し先が無ければ console に出す）。
    const report = opts.onError ?? ((error: unknown) => console.warn('idea_kit: 定期の更新が落ちました', error));
    let running = false;
    const run = async () => {
      if (running) return;
      running = true;
      try {
        await this.tick(feeds, opts);
      } catch (error) {
        report(error); // 次の回に持ち越す
      } finally {
        running = false;
      }
    };
    const timer = setInterval(run, opts.everyMs ?? 5 * 60_000);
    run().catch(report);
    return () => clearInterval(timer);
  }

  /** ストックを一覧で見る（アイデアのタブなど）。見せた回数を数える。 */
  async list(): Promise<Idea[]> {
    await this.fill();
    const s = this.#load();
    for (const x of s.stock) x.shown += 1;
    this.#save(s);
    return s.stock.map((x) => x.idea);
  }

  /** ストックから案を選ぶ（採用）。ストックから外し、空いた分を作り足す。 */
  async choose(id: string): Promise<Idea> {
    const s = this.#load();
    const at = s.stock.findIndex((x) => x.idea.id === id);
    if (at < 0) throw new RangeError(`案 ${id} はストックにありません（取り下げたか、もう選んだ）`);
    const [taken] = s.stock.splice(at, 1);
    this.#save(s);
    await this.fill();
    return (taken as { idea: Idea }).idea;
  }

  /** 案を 1 本出す。ストックの先頭（いちばん点の高いもの）を渡し、作り足す。 */
  async next(): Promise<Idea> {
    await this.fill();
    const first = this.#load().stock[0] as { idea: Idea };
    return this.choose(first.idea.id);
  }

  /** 案を 1 本作る（ストックに入れる前）。何本か作って選び、AI があれば整える。 */
  async #compose(s: State): Promise<Idea> {
    const weights = this.#weights(s);
    // 古い話は使わない。新しい話、使った回数の少ない話を先に。
    const fresh = this.#now().getTime() - FINDING_HOURS * 3_600_000;
    const findings = s.findings
      .filter((f) => (f.at ?? 0) >= fresh || f.at === undefined)
      .sort((a, b) => a.used - b.used || (b.at ?? 0) - (a.at ?? 0));
    const recent = new Set(s.recent);
    let best: { seed: Seed; score: number } | undefined;
    for (let i = 0; i < DRAFTS; i++) {
      const seed = combine({ lexicon: this.lexicon, materials: s.materials, findings, weights });
      const sig = signature(seed);
      const liked = seed.terms.reduce((acc, [, t]) => acc + Math.log(weights[t] ?? 1), 0) / seed.terms.length;
      const score = 0.5 * seed.novelty + 0.3 * Math.tanh(liked) + (recent.has(sig) ? -1 : 0.2) + (seed.slots.finding ? 0.1 : 0);
      if (!best || score > best.score) best = { seed, score };
    }
    const seed = (best as { seed: Seed }).seed;
    const plain = render(seed, this.lexicon);
    let text = plain;
    let source: Idea['source'] = 'engine';
    const finding = s.findings.find((f) => f.title === seed.slots.finding);
    const polished = await this.#polish(seed, plain, finding?.summary);
    if (polished && usablePolish(polished, plain)) [text, source] = [polished.trim(), 'ai'];

    s.counter += 1;
    const id = `i${s.counter}`;
    s.recent = [signature(seed), ...s.recent].slice(0, RECENT);
    s.ideas[id] = { terms: seed.terms, score: 0 };
    const ids = Object.keys(s.ideas);
    if (ids.length > 200) for (const old of ids.slice(0, ids.length - 200)) delete s.ideas[old];
    if (seed.slots.finding) {
      const used = s.findings.find((f) => f.title === seed.slots.finding);
      if (used) used.used += 1;
    }

    const about = aboutOf(seed, s.theme);
    const reference = seed.slots.mechanism_source || seed.slots.finding_url || '';
    return {
      id,
      text,
      title: about.material && about.aspect ? `${about.material}の${about.aspect}` : about.material ?? about.from ?? '',
      about,
      reference: reference.startsWith('https://') ? reference : undefined,
      templateId: seed.templateId,
      source,
      createdAt: this.#now().toISOString(),
      score: 0,
    };
  }

  /**
   * その場でローカル LLM に考えさせる（`think.ts`）。材料と取ってきた話を
   * アプリが渡し、LLM は「案／根拠／最初の一手」を書き、アプリが検品して選ぶ。
   * AI が無いとき・全部だめなときは `next()` と同じく型のまま出す。
   */
  async think(opts: { drafts?: number } = {}): Promise<Idea & { why?: string; firstStep?: string; thought?: Thought }> {
    if (!this.#complete) return this.next();
    const s = this.#load();
    const thought = await think({
      lexicon: this.lexicon,
      complete: this.#complete,
      theme: s.theme,
      materials: s.materials,
      findings: s.findings,
      weights: this.#weights(s),
      drafts: opts.drafts,
    });
    const seed = thought.chosen.seed;
    s.counter += 1;
    const id = `i${s.counter}`;
    s.recent = [signature(seed), ...s.recent].slice(0, RECENT);
    s.ideas[id] = { terms: seed.terms, score: 0 };
    if (seed.slots.finding) {
      const used = s.findings.find((f) => f.title === seed.slots.finding);
      if (used) used.used += 1;
    }
    this.#save(s);
    const about = aboutOf(seed, s.theme);
    const reference = seed.slots.mechanism_source || seed.slots.finding_url || '';
    return {
      id,
      text: thought.text,
      why: thought.why,
      firstStep: thought.firstStep,
      title: about.material && about.aspect ? `${about.material}の${about.aspect}` : about.material ?? about.from ?? '',
      about,
      reference: reference.startsWith('https://') ? reference : undefined,
      templateId: seed.templateId,
      source: thought.source === 'thought' ? 'ai' : 'engine',
      createdAt: this.#now().toISOString(),
      score: 0,
      thought,
    };
  }

  /**
   * 評価（1 / 0 / -1）。その案に使った語の重みが動き、次の案に効く。
   * 不採用（-1）の案はストックから取り下げ、**減った分はすぐ作り足す**。
   */
  async rate(id: string, score: -1 | 0 | 1): Promise<void> {
    if (![-1, 0, 1].includes(score)) throw new RangeError('評価は 1 / 0 / -1 のどれかです');
    const s = this.#load();
    const idea = s.ideas[id];
    if (!idea) throw new RangeError(`案 ${id} はありません（古い案は 200 件を超えると忘れます）`);
    const delta = score - idea.score;
    idea.score = score;
    // 不採用の案は、ストックにあれば取り下げる。
    if (score < 0) s.stock = s.stock.filter((x) => x.idea.id !== id);
    for (const [pool, term] of idea.terms) {
      if (pool === 'probes') continue; // 試し方は評価しない（Python 版と同じ）
      const r = (s.rated[term] ??= { sum: 0, count: 0 });
      r.sum += delta;
      if (delta !== 0 && r.count === 0) r.count = 1;
      else if (delta !== 0) r.count += 1;
    }
    this.#save(s);
    await this.fill();
  }

  #weights(s: State): Record<string, number> {
    const out: Record<string, number> = {};
    for (const [term, r] of Object.entries(s.rated)) {
      const mean = r.sum / (r.count + RATING_PRIOR);
      out[term] = mean >= 0 ? 1 + LIKE_SCALE * mean : 1 / (1 - LIKE_SCALE * mean);
    }
    return out;
  }

  async #polish(seed: Seed, text: string, context?: string): Promise<string | null> {
    if (!this.#complete) return null;
    const slots = Object.entries(seed.slots)
      .filter(([k]) => !k.endsWith('_source') && !k.endsWith('_url'))
      .map(([k, v]) => `- ${k}: ${v}`)
      .join('\n');
    // ローカル LLM は外を見られない。持ち込んだ話の中身は、ここで渡す。
    const outside = context ? `\n\n外の話の中身（アプリが取ってきたもの）:\n${context}` : '';
    const prompt = `素材:\n${slots}${outside}\n\n語調: ${seed.tone}\n気分: ${seed.mood}\n\n整える前の文:\n${text}`;
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const timeout = new Promise<null>((resolve) => {
        timer = setTimeout(() => resolve(null), this.#timeoutMs);
      });
      return (await Promise.race([this.#complete(POLISH_SYSTEM, prompt), timeout])) ?? null;
    } catch {
      return null; // AI が落ちても、案は型のまま出す
    } finally {
      clearTimeout(timer);
    }
  }
}

function aboutOf(seed: Seed, theme: string | undefined): About {
  const s = seed.slots;
  const about: About = {
    theme,
    material: s.material,
    aspect: s.aspect || s.mechanism_aspect,
    from: s.mechanism || s.finding || s.concept_a,
  };
  return Object.fromEntries(Object.entries(about).filter(([, v]) => v)) as About;
}

function unique(items: readonly string[]): string[] {
  return [...new Set(items)];
}

/** 材料は「語」。文や記号の並びは文の中に入れると壊れるので受けない。 */
export function cleanMaterial(raw: string): string | null {
  const term = raw.trim();
  if (!term || /[\s{}「」。、,.!?！？()（）]/.test(term)) return null;
  const ascii = /^[\x00-\x7f]+$/.test(term);
  if (term.length > (ascii ? 24 : 12)) return null;
  return term;
}

/** 外の話の題を、「」で引ける形にする。使えなければ null。 */
export function cleanTitle(raw: string): string | null {
  const title = raw
    .replace(/\s+/g, ' ')
    .replace(/「/g, '『')
    .replace(/」/g, '』')
    .replace(/[{}\x00-\x1f]/g, '')
    .trim()
    .replace(/^[ 。.]+|[ 。.]+$/g, '');
  return title.length >= 8 && title.length <= 60 ? title : null;
}
