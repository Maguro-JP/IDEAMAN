/**
 * AI につなぐ。どれも fetch だけで動く（ブラウザでもサーバーでも）。
 *
 * 環境変数は `IDEAMAN_ANTHROPIC_API_KEY`、無ければ `ANTHROPIC_API_KEY`。クラウドのセッションには
 * `ANTHROPIC_API_KEY` という名前の変数が届かないので、ツールの名前を前に付けた名前を先に見る
 * （FX の `TRENDFX_ANTHROPIC_API_KEY` と同じ形）。
 * ブラウザでは環境変数が無いので、組み込み先が鍵を渡す。
 */
import type { Complete } from './types.ts';

export interface AnthropicOptions {
  apiKey: string;
  model?: string;
  baseUrl?: string;
  maxTokens?: number;
  /**
   * ブラウザから直に呼ぶとき true。Anthropic はこの見出しが無いブラウザからの
   * 呼び出しを断る。**鍵がページに載るので、利用者自身の鍵のときだけ使う。**
   */
  browser?: boolean;
  fetch?: typeof fetch;
}

/** Claude API（Messages API）。 */
export function anthropic(opts: AnthropicOptions): Complete {
  const base = (opts.baseUrl ?? 'https://api.anthropic.com').replace(/\/$/, '');
  const doFetch = opts.fetch ?? fetch;
  return async (system, prompt) => {
    const headers: Record<string, string> = {
      'content-type': 'application/json',
      'x-api-key': opts.apiKey,
      'anthropic-version': '2023-06-01',
    };
    if (opts.browser) headers['anthropic-dangerous-direct-browser-access'] = 'true';
    const res = await doFetch(`${base}/v1/messages`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        model: opts.model ?? 'claude-opus-5',
        max_tokens: opts.maxTokens ?? 512,
        system,
        messages: [{ role: 'user', content: prompt }],
      }),
    });
    // 失敗の本文は出さない（鍵が写ることがある）。番号だけで十分。
    if (!res.ok) throw new Error(`Claude API が HTTP ${res.status} を返しました`);
    const json = (await res.json()) as { content?: Array<{ type: string; text?: string }> };
    return (json.content ?? []).filter((b) => b.type === 'text').map((b) => b.text ?? '').join('').trim() || null;
  };
}

export interface OpenAICompatibleOptions {
  /** 例: http://localhost:11434/v1（Ollama）、http://127.0.0.1:8080/v1（llama-server） */
  baseUrl: string;
  model: string;
  apiKey?: string;
  maxTokens?: number;
  fetch?: typeof fetch;
}

/** OpenAI 互換の chat completions。手元のローカル LLM（Ollama、llama-server）の多くがこれを話す。 */
export function openAICompatible(opts: OpenAICompatibleOptions): Complete {
  const base = opts.baseUrl.replace(/\/$/, '');
  const doFetch = opts.fetch ?? fetch;
  return async (system, prompt) => {
    const headers: Record<string, string> = { 'content-type': 'application/json' };
    if (opts.apiKey) headers.authorization = `Bearer ${opts.apiKey}`;
    const res = await doFetch(`${base}/chat/completions`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        model: opts.model,
        max_tokens: opts.maxTokens ?? 512,
        messages: [
          { role: 'system', content: system },
          { role: 'user', content: prompt },
        ],
      }),
    });
    if (!res.ok) throw new Error(`AI が HTTP ${res.status} を返しました`);
    const json = (await res.json()) as { choices?: Array<{ message?: { content?: string } }> };
    return json.choices?.[0]?.message?.content?.trim() || null;
  };
}

/** 鍵を読む環境変数の名前。前から順に見る。組み込み先は自分の名前を先頭に足せる。 */
export const KEY_NAMES = ['IDEAMAN_ANTHROPIC_API_KEY', 'ANTHROPIC_API_KEY'];

/** サーバーで、環境変数から Claude をつなぐ。鍵が無ければ undefined（AI なしで動く）。 */
export function fromEnv(env: Record<string, string | undefined> = globalThis.process?.env ?? {}): Complete | undefined {
  const apiKey = KEY_NAMES.map((n) => env[n]?.trim()).find(Boolean);
  if (!apiKey) return undefined;
  return anthropic({ apiKey, model: env.IDEAMAN_ANTHROPIC_MODEL || undefined });
}
