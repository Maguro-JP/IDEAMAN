/**
 * 組み込み先が持っている文（読んでいるコード、メモ、フィードの見出し）から、
 * 材料になりそうな語を拾う。AI は使わない。
 *
 * - 日本語は、漢字かカタカナが 2 文字以上続く所
 * - 英数字は、識別子（fooBar、foo_bar）を語に分けたもの。3 文字以上
 * - **2 回以上出てきた語だけ**を候補にし、多い順に返す
 */

const STOP = new Set([
  'the', 'and', 'for', 'with', 'this', 'that', 'from', 'return', 'const', 'let', 'var', 'function',
  'import', 'export', 'class', 'new', 'null', 'true', 'false', 'undefined', 'string', 'number',
  'async', 'await', 'self', 'def', 'none', 'type', 'interface', 'default', 'value', 'data', 'test',
  '場合', 'ため', 'こと', 'もの', 'これ', 'それ', '必要', '以下', '以上', '使用', '処理', '実行',
]);

function splitIdentifier(word: string): string[] {
  return word
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .split(/[^A-Za-z0-9]+/)
    .map((w) => w.toLowerCase())
    .filter((w) => w.length >= 3 && !/^\d+$/.test(w));
}

export function keywords(texts: readonly string[], limit = 10): string[] {
  const counts = new Map<string, number>();
  const add = (w: string) => {
    if (STOP.has(w)) return;
    counts.set(w, (counts.get(w) ?? 0) + 1);
  };
  for (const text of texts) {
    for (const m of text.matchAll(/[一-鿿゠-ヿ]{2,12}/g)) add(m[0]);
    for (const m of text.matchAll(/[A-Za-z][A-Za-z0-9_]{2,40}/g)) splitIdentifier(m[0]).forEach(add);
  }
  return [...counts.entries()]
    .filter(([, n]) => n >= 2)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, limit)
    .map(([w]) => w);
}

/** 文が材料に触れているか。英数字は語の切れ目で合わせる（api が capital に当たらない）。 */
export function mentions(material: string, text: string): boolean {
  if (/^[\x00-\x7f]+$/.test(material)) {
    const esc = material.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp(`(?<![A-Za-z0-9])${esc}(?![A-Za-z0-9])`, 'i').test(text);
  }
  return text.includes(material);
}
