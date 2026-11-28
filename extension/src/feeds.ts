/**
 * フィード（RSS / Atom）を読む。**外に出るのはこの部品で、ローカル LLM ではない。**
 *
 * ローカル LLM は外に出られない（出さない）。最新の情報は、アプリが取りに行き、
 * 読んだ見出しを手元に溜め、それを LLM に渡して考えさせる。外に出られない
 * とき（オフライン、許可されていない）は、溜めておいたものだけで動く。
 *
 * 依存なし。ブラウザでもサーバーでも同じ正規表現で読む（DOMParser は Node に無い）。
 */
import type { Finding } from './types.ts';

export interface FeedItem {
  title: string;
  link: string;
  summary: string;
}

function decode(text: string): string {
  return text
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, n: string) => String.fromCodePoint(Number(n)))
    .replace(/&amp;/g, '&')
    .replace(/<[^>]+>/g, ' ') // 実体参照で包まれていたタグも落とす
    .replace(/\s+/g, ' ')
    .trim();
}

function tag(block: string, name: string): string {
  const m = block.match(new RegExp(`<${name}(?:\\s[^>]*)?>([\\s\\S]*?)</${name}>`, 'i'));
  return m ? decode(m[1] as string) : '';
}

/** RSS 2.0 と Atom の項目を読む。読めないものは飛ばす。 */
export function parseFeed(xml: string): FeedItem[] {
  const out: FeedItem[] = [];
  for (const m of xml.matchAll(/<(item|entry)(?:\s[^>]*)?>([\s\S]*?)<\/\1>/gi)) {
    const block = m[2] as string;
    let link = tag(block, 'link');
    if (!link) {
      const href = block.match(/<link\b[^>]*\bhref=["']([^"']+)["']/i);
      link = href ? (href[1] as string) : '';
    }
    const title = tag(block, 'title');
    if (!title) continue;
    out.push({ title, link: link.trim(), summary: tag(block, 'description') || tag(block, 'summary') });
  }
  return out;
}

export interface ReadResult {
  findings: Finding[];
  /** 読めなかった先と理由。読めなくても例外にしない（オフラインでも動かす）。 */
  errors: string[];
}

/** いくつかのフィードを読む。1 つ読めなくても、ほかは読む。 */
export async function readFeeds(
  urls: readonly string[],
  opts: { fetch?: typeof fetch; timeoutMs?: number } = {},
): Promise<ReadResult> {
  const doFetch = opts.fetch ?? globalThis.fetch;
  const findings: Finding[] = [];
  const errors: string[] = [];
  for (const url of urls) {
    if (!url.startsWith('https://')) {
      errors.push(`${url}: https:// で始まる場所だけを読みます`);
      continue;
    }
    try {
      const res = await doFetch(url, { signal: AbortSignal.timeout(opts.timeoutMs ?? 15_000) });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      for (const item of parseFeed(await res.text())) {
        findings.push({ title: item.title, url: item.link || undefined, summary: item.summary || undefined });
      }
    } catch (e) {
      errors.push(`${url}: ${e instanceof Error ? e.message : String(e)}`);
    }
  }
  return { findings, errors };
}
