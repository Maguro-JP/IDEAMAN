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
  complete: fromEnv(),            // サーバー: ANTHROPIC_API_KEY があれば Claude、無ければ AI なし
});

ideas.setTheme('予約の流れを直す', ['通知', '締切', '在庫']);
ideas.learnFrom([いま開いているコードやメモ]);   // 語を自分で覚える（1 回に 3 語まで）
ideas.addFindings([{ title: 'フィードの見出し', url: 'https://...' }]);  // 材料に触れる話だけ残る

const idea = await ideas.next();
// { id, text, title: '通知の失敗したときの挙動', about: { theme, material, aspect, from }, reference }
ideas.rate(idea.id, 1);           // 1 / 0 / -1。次の案に効く
```

## AI のつなぎ方

AI は文を整えるだけです。無くても、落ちても、返事が遅くても、案は型のまま出ます。

| どこで | つなぎ方 |
|---|---|
| ローカル LLM（Ollama、llama-server） | `openAICompatible({ baseUrl: 'http://localhost:11434/v1', model: '...' })` |
| サーバーで Claude | `fromEnv()`（環境変数 `ANTHROPIC_API_KEY`。FX と同じ名前。モデルは `IDEAMAN_ANTHROPIC_MODEL`） |
| ブラウザで Claude | `anthropic({ apiKey, browser: true })`。鍵がページに載るので、ユーザー自身の鍵のときだけ使う |
| 組み込み先の AI | `complete: (system, prompt) => 自分の AI に頼む`（AdaptiveAIStudio の inproc など） |

## 組み込み先ごとの形

| ツール | 形 |
|---|---|
| AdaptiveAIStudio（Node.js、TypeScript） | `src/agent/ideas.ts` の代わりにこれを読む。AI は自分の送り口を `complete` に渡す |
| AIOS（端末の中、TypeScript） | `storage` に端末の置き場を渡す。材料を外に出さないので、`complete` は端末の中のモデルにする |
| Company（Python） | この部品ではなく、Python の `ideaman.embed` か MCP（`ideaman mcp`）を使う |

## 語彙

`src/lexicon-data.ts` は IDEAMAN（Python）の語彙から作ります。手で直しません。

```bash
npm run sync     # IDEAMAN の語彙を写す（Python 側のテストが一致を確かめる）
npm test         # 3000 件作って文が壊れないことなど 13 件
npm run typecheck
```
