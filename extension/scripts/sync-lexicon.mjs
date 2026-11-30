// IDEAMAN の語彙（`ideaman export` の JSON）を、この部品の中に写す。
// 手で写すと古くなるので、必ずこれで作る。Python 側のテストが一致を確かめる。
//   node scripts/sync-lexicon.mjs [lexicon.json]   引数を省くと ideaman export を呼ぶ
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const raw = process.argv[2]
  ? readFileSync(process.argv[2], 'utf8')
  : execFileSync(process.env.IDEAMAN_PYTHON ?? 'python3', ['-m', 'ideaman', 'export', '--with-findings'], {
      cwd: `${here}/../..`,
      encoding: 'utf8',
    });
const data = JSON.parse(raw);
const body =
  '// 自動で作るファイル。手で直さない（npm run sync）。\n' +
  "import type { Lexicon } from './types.ts';\n\n" +
  `export const DEFAULT_LEXICON: Lexicon = ${JSON.stringify(data, null, 1)};\n`;
writeFileSync(`${here}/../src/lexicon-data.ts`, body);
console.log(`書きました: src/lexicon-data.ts（型 ${data.templates.length}、仕組み ${data.pools.mechanisms.length}）`);
