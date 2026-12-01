// アイデアの機能を、自作ツールの中に写す。写したあとは、そのツールのものになる。
//   node extension/scripts/vendor.mjs <ツールの場所> --lang py|ts [--to vendor/idea_kit]
// 写すのは部品のファイルだけ（テストや開発用の依存は写さない）。版を VERSION に残す。
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('..', import.meta.url));
const [target, ...rest] = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = rest.indexOf(name);
  return i >= 0 ? rest[i + 1] : fallback;
};
const lang = opt('--lang');
if (!target || !['py', 'ts'].includes(lang)) {
  console.error('使い方: vendor.mjs <ツールの場所> --lang py|ts [--to vendor/idea_kit]');
  process.exit(1);
}
if (!existsSync(target)) {
  console.error(`${target} がありません`);
  process.exit(1);
}
const to = resolve(target, opt('--to', 'vendor/idea_kit'));
const from = lang === 'py' ? join(here, 'python', 'idea_kit') : join(here, 'src');
rmSync(to, { recursive: true, force: true });
mkdirSync(to, { recursive: true });
cpSync(from, to, { recursive: true, filter: (p) => !p.includes('__pycache__') && !p.endsWith('.pyc') });
// 写す先のツールが「この語を増やさない」と決めているとき（AdaptiveAIStudio の wording の試験など）、
// その語を含む語彙の項目を、写した側からだけ外す。  --drop-words 窓,地図,検査
const dropWords = (opt('--drop-words', '') || '').split(',').filter(Boolean);
if (dropWords.length) {
  const hit = (entry) => dropWords.some((w) => JSON.stringify(entry).includes(w));
  const prune = (lex) => {
    let dropped = 0;
    for (const [name, terms] of Object.entries(lex.pools)) {
      const kept = terms.filter((e) => !hit(e));
      dropped += terms.length - kept.length;
      lex.pools[name] = kept;
    }
    const before = lex.templates.length;
    lex.templates = lex.templates.filter((e) => !hit(e));
    return dropped + before - lex.templates.length;
  };
  if (lang === 'py') {
    const p = join(to, 'lexicon.json');
    const lex = JSON.parse(readFileSync(p, 'utf8'));
    const n = prune(lex);
    writeFileSync(p, JSON.stringify(lex, null, 1));
    console.log(`語彙から外しました: ${n} 件（${dropWords.join('、')}）`);
  } else {
    const p = join(to, 'lexicon-data.ts');
    const src = readFileSync(p, 'utf8');
    const at = src.indexOf('= {') + 2;
    const lex = JSON.parse(src.slice(at, src.lastIndexOf('}') + 1));
    const n = prune(lex);
    writeFileSync(p, `${src.slice(0, at)}${JSON.stringify(lex, null, 1)};\n`);
    console.log(`語彙から外しました: ${n} 件（${dropWords.join('、')}）`);
  }
}
// TypeScript 版の語彙を、.ts ではなく JSON のファイルにして写す（Node.js で動くツール用）。
// 写す先がソースの語を数える検査を持っているとき、語彙のデータが数えられないようにする。  --data json
if (lang === 'ts' && opt('--data', 'ts') === 'json') {
  const p = join(to, 'lexicon-data.ts');
  const src = readFileSync(p, 'utf8');
  const at = src.indexOf('= {') + 2;
  writeFileSync(join(to, 'lexicon.json'), `${src.slice(at, src.lastIndexOf('}') + 1)}\n`);
  writeFileSync(
    p,
    '// 自動で作るファイル。語彙は隣の lexicon.json にある（Node.js 用）。\n' +
      "import { readFileSync } from 'node:fs';\n" +
      "import type { Lexicon } from './types.ts';\n\n" +
      'export const DEFAULT_LEXICON: Lexicon = JSON.parse(\n' +
      "  readFileSync(new URL('./lexicon.json', import.meta.url), 'utf8'),\n" +
      ') as Lexicon;\n',
  );
  console.log('語彙を lexicon.json にしました');
}
const version = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8')).version;
writeFileSync(join(to, 'VERSION'), `${version}\n写した元: IDEAMAN の extension/${lang === 'py' ? 'python/idea_kit' : 'src'}\n`);
console.log(`写しました: ${to}（${lang}、版 ${version}）`);
