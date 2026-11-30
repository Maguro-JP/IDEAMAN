# ほかの道具から IDEAMAN を使う

IDEAMAN は、行き詰まったときにきっかけを渡す側です。ほかの道具は、次の 4 つの口の
どれかで使います。どれも追加の依存と API キーが要りません。

| 口 | 何 | 向いている相手 |
|---|---|---|
| `ideaman mcp` | MCP（標準入出力）。相手がこのプロセスを起こす | 同じマシンで動く道具。常駐が要らない |
| `POST /mcp` | MCP（HTTP）。常駐している Web に 1 通ずつ送る | 別のマシンや、プロセスを起こせない道具 |
| `ideaman export` | 語彙・文型・仕組みの JSON | 生成の仕組みを自分の中に持っている道具 |
| `ideaman.embed` | Python の中で部品として読む | Python の道具。自分のローカル LLM を使わせたいとき |

道具は 8 つ（2026-11-29 に `ideaman_think_now` を足しました）で、どの口でも同じです（中身は `ideaman/tools.py`）。
使う順番は、`ideaman_register_theme` でテーマと材料を教え、`ideaman_receive_idea` で
1 つ受け取り、反応があれば `ideaman_rate_idea` で評価を返す、です。

## 中に組み込む（Python の道具）

同じプロセスの中で部品として使うときは、`ideaman.embed` を読みます。
要るのは PyYAML だけで、Web の FastAPI は読み込みません。

```python
from ideaman.embed import Ideaman

with Ideaman("ideas.db", complete=my_local_llm) as ideaman:
    ideaman.theme("予約の流れを直す", ["通知", "締切", "在庫"])
    idea = ideaman.idea()
    ideaman.rate(idea["id"], 1)
```

`complete(system, prompt)` に組み込み先のローカル LLM を渡すと、仕上げと選別は
それだけを使います。IDEAMAN の側で別の推論サーバーは立てません。渡さなければ、
AI なしの型のまま出ます。渡した AI が落ちても、None を返しても、アイデアは出ます。

常駐のワーカーを持たない組み込み先は、`ideaman.watch("テーマ", kind="dir", location=...)` で
見に行く先を足し、手の空いたときに `ideaman.look_around()` を呼びます。語を覚え、
材料に触れている話を持ち帰って、次の案に使います。

## 登録する

```bash
ideaman connect
```

同じ作者の道具は、互いの口を 1 つの登録簿で知らせ合います。置き場は
`MAGURO_SERVICES`、無ければ Windows は `%ProgramData%\Maguro\services.json`、
それ以外は `~/.local/share/maguro/services.json` です。`connect` は自分の項目だけを書き、
ほかの道具の項目には触りません。消すときは `ideaman connect --remove` です。

書かれるのは、このマシンの Python と保管庫の絶対パスです。保管庫を移したら、
もう一度 `ideaman connect` を実行します。

## Company から

Company は登録簿を読んで、相手の一覧に IDEAMAN を出します。設定は要りません。
Company の `/mcp` を 1 つ繋いでいる道具からは、IDEAMAN の道具もそのまま使えます。

## AdaptiveAIStudio から

`ideaman connect` は、AdaptiveAIStudio の設定（`aas.config.json`）があれば、
`mcp.servers.ideaman` を足します。設定が無いときは何もしません。
利用者が `enabled: false` にしていたら、そのままにします。

AdaptiveAIStudio は、生成の仕組みを自分の中にも持っています
（`src/agent/ideas.ts`）。その語彙は `ideaman export` の JSON と同じ形なので、
`combine({ lexicon })` にそのまま渡せます。外の世界の仕組み（`mechanisms`）も入ります。

## AIOS から

AIOS の受け口は端末の中で動くので、Python を起こせません。
使えるのは次の 2 つです。

- 語彙を持ち込む: `ideaman export` の JSON を読む
- 届く場所に IDEAMAN の Web があるとき: `POST /mcp`

AIOS は材料を端末の外に出さない決まりです。`POST /mcp` でテーマと材料を送ると
その決まりから外れるので、送るかどうかは AIOS の側で決めます。

## 公開の口で出さないもの

`POST /mcp` では、`ideaman_register_theme` の `scan_path`（ディレクトリを読んで材料にする）を
出しません。送られても断ります。Web は公開の場所で動かす前提で、任意のパスを
読ませる穴になるためです。`ideaman mcp` は相手が手元で起こすので、今までどおり使えます。

`IDEAMAN_TOKEN` を設定していれば、`POST /mcp` にもほかの API と同じ鍵が要ります。

## 確かめたこと（2026-11-28）

手元で、相手の側の実物のクライアントから呼びました。

| 相手 | 口 | 結果 |
|---|---|---|
| Company（`company/partners.py`） | 登録簿から見つけて標準入出力 | 道具 7 つを数え、テーマの登録と受け取りが通りました |
| Company | `POST /mcp` | 道具 7 つ、`scan_path` は出ず、送ると断られました |
| AdaptiveAIStudio（`src/mcp/client.ts`） | 設定から標準入出力 | 起動して受け取りが通りました |
| AdaptiveAIStudio | `POST /mcp` | 起動して道具 7 つ、一覧が通りました |
| AdaptiveAIStudio（`src/agent/ideas.ts`） | `ideaman export` の JSON | 3000 件を作って、埋まらない差し込みは 0 件、仕組みの型は 214 件でした |

確かめていないこと:

- Windows では動かしていません（登録簿と設定の置き場、Python の場所）
- AIOS の側からは呼んでいません。AIOS の受け口は語彙を受け取る形になっていません
- 相手のリポジトリは変えていません。Company と AdaptiveAIStudio の画面に出るところは見ていません
