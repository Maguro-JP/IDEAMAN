/** 語彙の 1 語。`ideaman export` の形と同じ。 */
export interface Term {
  term: string;
  domains: string[];
  /** aspects でだけ意味を持つ。noun（既定）/ clause（疑問節）/ verb など。 */
  kind?: string;
  /** mechanisms と concepts のやり方の一文。出典と側面は mechanisms だけ。 */
  how?: string;
  source?: string;
  aspect?: string;
  /** その語が効く側面。空なら、どの側面とも組める。 */
  aspects?: string[];
  /** aspects でだけ使う。外の話の題にあれば、この側面の話だと読む語。 */
  cues?: string[];
  /** aspects でだけ使う。材料が人のときにも使える側面か。 */
  people?: boolean;
}

export interface Template {
  id: string;
  tone: string;
  needs: string[];
  text: string;
  /** 選ぶ重み（省くと 1）。出力を型ごとに読んで決めた値。 */
  weight?: number;
  /** その型で使ってよい側面。省くと全部。 */
  aspects?: string[];
}

export interface Lexicon {
  format?: number;
  from?: string;
  pools: Record<string, Term[]>;
  moods: string[];
  /** 材料が人だと見る語尾と、語尾が同じでも人ではない語。 */
  people?: { endings: string[]; except: string[] };
  templates: Template[];
}

/** 組み込み先が渡す、外の話（フィードの見出し、読んだ記事など）。 */
export interface Finding {
  /** その話が触れている材料。省くと、本文から材料を探して当てる。 */
  material?: string;
  title: string;
  url?: string;
  /** 本文の要約。材料に触れているかの判定と、ローカル LLM に渡す文脈に使う。 */
  summary?: string;
}

/** 文章化する前の種。同じ語彙・同じ seed なら同じものになる。 */
export interface Seed {
  templateId: string;
  tone: string;
  mood: string;
  seed: number;
  slots: Record<string, string>;
  /** 使った語（プール名, 語）。評価はこれに返る。 */
  terms: Array<[string, string]>;
  /** 引いた概念どうしの遠さ（0〜1）。測れないときは 0.5。 */
  novelty: number;
}

/** なぜこの案が来たか。画面でカードにするためのもの。 */
export interface About {
  theme?: string;
  material?: string;
  aspect?: string;
  /** 遠い側。外の世界の仕組み、持ち込んだ話、ぶつけた概念のどれか。 */
  from?: string;
}

export interface Idea {
  id: string;
  text: string;
  /** 一覧に並べる短い見出し（材料の側面）。 */
  title: string;
  about: About;
  /** 出典。https のものだけ。 */
  reference?: string;
  templateId: string;
  /** engine = 型のまま、ai = AI が整えた。 */
  source: 'engine' | 'ai';
  createdAt: string;
  score: number;
}

/**
 * 組み込み先の AI。`(system, prompt) => 文 | null`。
 * ローカル LLM でも API でもよい。落ちても null でも、案は型のまま出る。
 */
export type Complete = (system: string, prompt: string) => Promise<string | null | undefined>;

/** 状態の保存先。localStorage と同じ形（getItem / setItem）なら何でもよい。 */
export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}
