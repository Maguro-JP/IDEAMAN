# IDEAMAN の拡張機能（TypeScript）

ほかの自作ツールに、IDEAMAN のアイデアの機能をそのまま入れるための部品です。
実行時の依存はありません。ブラウザでもサーバー（Node.js 22.6 以降）でも動きます。

## 入れ方

`extension/src` を組み込み先にそのまま置くか、`@ideaman/extension` として参照します。
Node.js は `.ts` をそのまま読めるので、ビルドは要りません。

```ts
import { Ideas, anthropic, openAICompatible, fromEnv } from './ideaman/src/index.ts';

const ideas = new Ideas({
  storage: localStorage,          // 省くとメモリだけ（閉じると消える）
  complete: fromEnv(),            // サーバー: IDEAMAN_ANTHROPIC_API_KEY があれば Claude、無ければ AI なし
});

ideas.setTheme('予約の流れを直す', ['通知', '締切', '在庫']);
ideas.learnFrom([いま開いているコードやメモ]);   // 語を自分で覚える（1 回に 3 語まで）
ideas.addFindings([{ title: 'フィードの見出し', url: 'https://...' }]);  // 材料に触れる話だけ残る

const idea = await ideas.next();
// { id, text, title: '通知の失敗したときの挙動', about: { theme, material, aspect, from }, reference }
await ideas.rate(idea.id, 1);     // 1 / 0 / -1。次の案に効く
```

## ストック

```ts
await ideas.start(['https://example.com/feed.xml']); // 起動したら必ず呼ぶ。ストックを作り直す
const list = await ideas.list();     // ストック（既定 5 本）。アイデアのタブなどに並べる
const picked = await ideas.choose(list[0].id);  // 選ぶと外れて、作り足す
await ideas.rate(list[1].id, -1);    // 不採用は取り下げ、減った分はすぐ作り足す
```

2 時間選ばれない案と、一覧に 3 回出して選ばれない案も取り下げます。
起動しっぱなしのツールは `ideas.auto(feeds)` を 1 回呼ぶと、1 時間ごとにフィードを読み直し、
新しい話が入ったらストックを作り直します（48 時間より古い話は使いません）。取り下げた案と
同じ組がまた作られるのは止めません。Python 版も同じ名前です（`start`、`list`、`choose`）。

## その場で考えさせる（ローカル LLM）

```ts
await ideas.refresh(['https://example.com/feed.xml']);  // 外に出るのはアプリ。読めなくても止まらない
const idea = await ideas.think();   // { text, why, firstStep, thought: 考えた跡 }
```

ローカル LLM は外に出られないので、最新の情報はアプリが取って渡します。手順は
`src/think.ts` の先頭に書いてあります。要点は次の 4 つです。

1. 骨組み（何と何をぶつけるか）は語の衝突で作り、LLM に白紙から考えさせない
2. 1 回の頼みごとは短く、「案／根拠／最初の一手」の 3 行の形で頼む（小さいモデル向け）
3. 答えはアプリが検品する（形、長さ、材料が入っているか、ありきたり、ほかの案との重なり）
4. 残った案から LLM に番号だけで選ばせ、選んだ 1 本の弱いところを直させる。呼ぶのは 案の数 + 2 回まで

全部だめなときは、AI を通さない型のまま出します。

## AI のつなぎ方

AI は文を整えるだけです。無くても、落ちても、返事が遅くても、案は型のまま出ます。

| どこで | つなぎ方 |
|---|---|
| ローカル LLM（Ollama、llama-server） | `openAICompatible({ baseUrl: 'http://localhost:11434/v1', model: '...' })` |
| サーバーで Claude | `fromEnv()`（環境変数 `IDEAMAN_ANTHROPIC_API_KEY`、無ければ `ANTHROPIC_API_KEY`。モデルは `IDEAMAN_ANTHROPIC_MODEL`） |
| ブラウザで Claude | `anthropic({ apiKey, browser: true })`。鍵がページに載るので、ユーザー自身の鍵のときだけ使う |
| 組み込み先の AI | `complete: (system, prompt) => 自分の AI に頼む`（AdaptiveAIStudio の inproc など） |

## 組み込み先ごとの形

| ツール | 形 |
|---|---|
| AdaptiveAIStudio（Node.js、TypeScript） | `src/agent/ideas.ts` の代わりにこれを読む。AI は自分の送り口を `complete` に渡す |
| AIOS（端末の中、TypeScript） | `storage` に端末の置き場を渡す。材料を外に出さないので、`complete` は端末の中のモデルにする |
| Company（Python） | この部品ではなく、Python の `ideaman.embed` か MCP（`ideaman mcp`）を使う |

## 写すときの注意（AdaptiveAIStudio で実際に起きたこと）

AdaptiveAIStudio は、ソースの中の決まった語の数を数える検査を持っています。語彙のデータを `.ts` の
まま写すと、語彙の中の語（地図、印鑑など）が数えられて落ちます。Node.js で動くツールには、語彙を
JSON にして写します。

```bash
node extension/scripts/vendor.mjs <ツールの場所> --lang ts --to src/vendor/idea_kit --data json
```

特定の語を含む語彙の項目を外したいときは `--drop-words 語,語` を付けます。

## 語彙

`src/lexicon-data.ts` は IDEAMAN（Python）の語彙から作ります。手で直しません。

```bash
npm run sync     # IDEAMAN の語彙を写す（Python 側のテストが一致を確かめる）
npm test         # 3000 件作って文が壊れないことなど 13 件
npm run typecheck
```
