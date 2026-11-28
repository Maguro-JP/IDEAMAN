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
const version = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8')).version;
writeFileSync(join(to, 'VERSION'), `${version}\n写した元: IDEAMAN の extension/${lang === 'py' ? 'python/idea_kit' : 'src'}\n`);
console.log(`写しました: ${to}（${lang}、版 ${version}）`);
