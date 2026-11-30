/**
 * AI のつなぎ方。ローカル LLM はツールの中、サーバー（Claude など）は外。
 *
 * - `local(fn)`: ツールの中のローカル LLM。外には出ない
 * - `anthropic(...)` / `openAICompatible(...)`（ai.ts）: 外のサーバーへの口
 * - `first(local, server)`: ローカルを先に試し、答えが無いときだけサーバーに頼む
 */
import type { Complete } from './types.ts';

export function local(fn: (system: string, prompt: string) => Promise<string | null | undefined> | string | null | undefined): Complete {
  return async (system, prompt) => {
    try {
      const text = await fn(system, prompt);
      return typeof text === 'string' && text.trim() ? text.trim() : null;
    } catch {
      return null;
    }
  };
}

export function first(...connectors: Array<Complete | undefined | null>): Complete | undefined {
  const chain = connectors.filter((c): c is Complete => !!c);
  if (!chain.length) return undefined;
  return async (system, prompt) => {
    for (const c of chain) {
      try {
        const text = await c(system, prompt);
        if (text) return text;
      } catch {
        // 次の口へ
      }
    }
    return null;
  };
}
