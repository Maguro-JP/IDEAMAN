# 設計の全体

IDEAMAN は「行き詰まったときにきっかけを渡す」ための、思考の仕組みを設計して研究する
ところです。よくあるただの提案ではなく、ユーザーの材料（いま取り組んでいることの部品の名前）と、
外から持ち込んだ情報（フィード、読んだコード、外の世界の仕組み）をぶつけて案を作ります。
手順の中身は `docs/algorithm.md` にあります。

## 使ってもらう形は 3 つ

| 誰が | 形 | 場所 |
|---|---|---|
| 一般の人 | HP（Web の画面と API。`POST /api/idea`、`POST /api/think`） | `ideaman/app.py`、`ideaman/static/` |
| 一般の人の AI や道具 | コネクタ（MCP。`ideaman mcp`、`POST /mcp`） | `ideaman/port.py`、`ideaman/tools.py`、`docs/integration.md` |
| ユーザーが作るツール | 拡張機能。ツールの中に丸ごと入れる | `extension/`（Python 版と TypeScript 版） |

3 つとも同じ手順で動きます。研究で手順を直したら、3 つに同じ直しを入れます
（語彙の一致はテストで確かめています）。

## 層

| 層 | 何 | 場所 |
|---|---|---|
| 生成 | 語の衝突、型、遠い組の選び方。AI を使わない | `ideaman/engine/`、`extension/src/combine.ts` |
| 選定 | 連鎖を閉じて、出す価値のある 1〜2 本だけを選ぶ | `ideaman/curator.py`、`extension/src/ideas.ts` の `next` |
| 観察 | 見に行く先（コード、RSS、arXiv）を読み、語を覚え、話を持ち帰る | `ideaman/observe.py`、`extension` の `learnFrom` `addFindings` |
| 仕上げ | AI が文を整える。無くても落ちても型のまま出る | `ideaman/llm.py`、`extension/src/ai.ts` |
| 学習 | 評価で語の重みが動く。人が外した語は覚え直さない | `ideaman/store.py`、`extension` の `rate` |

## 組み込み方（自作ツールの中に入れる）

アイデアの機能は、IDEAMAN を別に動かして呼ぶものではなく、各自作ツールの中に部品として
丸ごと入れます。入れたあとは、そのツールのものです。

| ツールの言語 | 部品 | 入れ方 |
|---|---|---|
| Python（Company など） | `extension/python/idea_kit`（標準ライブラリだけ） | `node extension/scripts/vendor.mjs <ツール> --lang py` |
| TypeScript（AdaptiveAIStudio、AIOS など） | `extension/src`（依存なし） | `node extension/scripts/vendor.mjs <ツール> --lang ts` |

どちらも同じ手順・同じ語彙で、呼び方もそろえてあります（`set_theme` / `setTheme`、
`learn_from` / `learnFrom`、`refresh`、`next`、`think`、`rate`）。

## AI のつなぎ方

| AI | どこにあるか | つなぎ方 |
|---|---|---|
| ローカル LLM | ツールの中。外に出ない | ツールが持っている関数を `connectors.local(...)` で渡す |
| サーバー（Claude、自分で立てる AI サーバー） | 外 | `connectors.anthropic()`（鍵は `IDEAMAN_ANTHROPIC_API_KEY`）、`connectors.openai_compatible(...)` |

`connectors.first(ローカル, サーバー)` で、ローカルを先に試し、答えが無いときだけサーバーに頼みます。
どれも無いとき、落ちたときは、AI を通さない型のまま出します。

## 動く形（順番）

1. ローカル LLM で動くアプリ（今）: Python の IDEAMAN。Web と Discord とワーカー。AI は
   ローカル LLM が第一（`IDEAMAN_LLM=auto` の順はローカル LLM、API、Claude）
2. 拡張機能（今）: ほかの自作ツールに入れる部品
   - TypeScript のツール（AdaptiveAIStudio、AIOS）には `extension/`
   - Python のツール（Company）には `ideaman.embed`
   - プロセスの外から呼ぶなら MCP（`ideaman mcp`、`POST /mcp`）。詳しくは `docs/integration.md`
3. ブラウザとサーバー（先）: `extension/` は fetch だけで AI を呼ぶので、そのまま
   ブラウザとサーバーで動く。サーバーでの常駐と保管は、まだ作っていない

## ローカル LLM は外に出ない

外に出るのはアプリだけです（Python 版は `observe.py`、拡張機能は `refresh`）。アプリが
フィードとコードを読んで手元に溜め、その中身を LLM に渡して考えさせます（`extension/src/think.ts`）。
外に出られないときは、溜めた話と手元の語だけで動きます。LLM には URL を渡しません（開けないため）。

## 環境変数

鍵の名前は、ほかの自作ツールと同じ形にします。FX が `TRENDFX_ANTHROPIC_API_KEY` なので、IDEAMAN は
`IDEAMAN_ANTHROPIC_API_KEY` です。クラウドのセッションには `ANTHROPIC_API_KEY` という名前の変数が届きません。
一覧は `.env.example` と README の「設定」にあります。

## Python 版と TypeScript 版の違い

TypeScript 版は、連鎖（連想の流れ）、休眠、フィードの取得そのものを持ちません。
フィードを読むのは組み込み先で、読んだ見出しを `addFindings` に渡します。
語彙は Python 版から写し（`npm run sync`）、一致を Python 側のテストで確かめます。
