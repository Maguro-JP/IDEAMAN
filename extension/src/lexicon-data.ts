// 自動で作るファイル。手で直さない（npm run sync）。
import type { Lexicon } from './types.ts';

export const DEFAULT_LEXICON: Lexicon = {
 "format": 1,
 "from": "ideaman",
 "pools": {
  "concepts": [
   {
    "term": "手紙",
    "domains": [
     "communication",
     "analog"
    ],
    "how": "言いたいことを溜めて、一通にまとめてから送る",
    "aspects": [
     "頻度",
     "単位",
     "待ち時間"
    ]
   },
   {
    "term": "地図",
    "domains": [
     "space",
     "information"
    ],
    "how": "目的に要らないものを消してから、縮めて描く",
    "aspects": [
     "見た目",
     "手数",
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "検針",
    "domains": [
     "physical",
     "rule"
    ],
    "how": "使った量を、決まった日に現地のメーターで確かめる",
    "aspects": [
     "頻度",
     "記録の残り方",
     "誰も見ていない部分"
    ]
   },
   {
    "term": "砂時計",
    "domains": [
     "time",
     "ux"
    ],
    "how": "残りを数字ではなく、減っていく量で見せる",
    "aspects": [
     "待ち時間",
     "見た目",
     "終わり方"
    ]
   },
   {
    "term": "衣替え",
    "domains": [
     "memory",
     "daily"
    ],
    "how": "当分使わないものを奥へしまい、いま使うものを手前に出す",
    "aspects": [
     "誰も使っていない部分",
     "一番よく使う部分",
     "順番",
     "初期状態"
    ]
   },
   {
    "term": "台所",
    "domains": [
     "daily",
     "space"
    ],
    "how": "よく使う道具ほど、手を伸ばすだけで届く所に置く",
    "aspects": [
     "一番よく使う部分",
     "手数",
     "順番"
    ]
   },
   {
    "term": "改札",
    "domains": [
     "city",
     "system"
    ],
    "how": "全員の切符を機械でさっと確かめ、通れない人だけを止めて窓口へ回す",
    "aspects": [
     "例外の扱い",
     "入り口",
     "境界",
     "一番遅いところ"
    ]
   },
   {
    "term": "回覧板",
    "domains": [
     "social",
     "information"
    ],
    "how": "読んだ人が印を付けて、次の人へ手で渡す",
    "aspects": [
     "終わり方",
     "記録の残り方",
     "順番"
    ]
   },
   {
    "term": "図書館",
    "domains": [
     "knowledge",
     "space"
    ],
    "how": "貸すときに返す日を決め、延ばしたい人には申し出てもらう",
    "aspects": [
     "終わり方",
     "例外の扱い",
     "記録の残り方"
    ]
   },
   {
    "term": "名札",
    "domains": [
     "identity",
     "language"
    ],
    "how": "覚えてもらうのをやめて、見える所に書いて付ける",
    "aspects": [
     "名前",
     "入り口",
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "行列",
    "domains": [
     "city",
     "system"
    ],
    "how": "来た順だけを守り、理由や事情は聞かない",
    "aspects": [
     "順番",
     "例外の扱い",
     "待ち時間"
    ]
   },
   {
    "term": "定員",
    "domains": [
     "rule",
     "space"
    ],
    "how": "入れる数を先に決め、一人出るまで次を入れない",
    "aspects": [
     "境界",
     "入り口",
     "待ち時間"
    ]
   },
   {
    "term": "賞味期限",
    "domains": [
     "time",
     "daily"
    ],
    "how": "作った時点で終わりの日を刷り、過ぎたものから下げる",
    "aspects": [
     "終わり方",
     "初期状態",
     "誰も使っていない部分"
    ]
   },
   {
    "term": "名簿",
    "domains": [
     "social",
     "information"
    ],
    "how": "一人を一行にして、同じ項目を同じ順で並べる",
    "aspects": [
     "単位",
     "記録の残り方",
     "見た目"
    ]
   },
   {
    "term": "迷子札",
    "domains": [
     "space",
     "emotion"
    ],
    "how": "はぐれる前提で、連絡先を本人に持たせておく",
    "aspects": [
     "失敗したときの挙動",
     "初期状態",
     "例外の扱い"
    ]
   },
   {
    "term": "目次",
    "domains": [
     "information",
     "structure"
    ],
    "how": "中身を読ませる前に、どこに何があるかだけを見せる",
    "aspects": [
     "入り口",
     "説明が一番長くなる部分",
     "見た目"
    ]
   },
   {
    "term": "議事録",
    "domains": [
     "language",
     "memory"
    ],
    "how": "話した順ではなく、決まったことと次にやる人だけを残す",
    "aspects": [
     "記録の残り方",
     "終わり方",
     "順番"
    ]
   },
   {
    "term": "しおり",
    "domains": [
     "memory",
     "structure"
    ],
    "how": "やめた所に目印を挟み、次はそこから始める",
    "aspects": [
     "終わり方",
     "入り口",
     "初期状態"
    ]
   },
   {
    "term": "火災報知器",
    "domains": [
     "system",
     "communication"
    ],
    "how": "ふだんは黙り、危ない値を超えたときだけ全員に鳴らす",
    "aspects": [
     "頻度",
     "境界",
     "例外の扱い"
    ]
   },
   {
    "term": "待合室",
    "domains": [
     "space",
     "time"
    ],
    "how": "待つ人に、座る場所とすることを用意しておく",
    "aspects": [
     "待ち時間",
     "一番遅いところ"
    ]
   },
   {
    "term": "方言",
    "domains": [
     "language",
     "culture"
    ],
    "how": "土地ごとの言い方を直さず、その土地ではそのまま通す",
    "aspects": [
     "名前",
     "例外の扱い",
     "境界"
    ]
   },
   {
    "term": "引き出し",
    "domains": [
     "daily",
     "structure"
    ],
    "how": "種類ごとに仕切り、開けるまで中身を見せない",
    "aspects": [
     "見た目",
     "境界",
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "時刻表",
    "domains": [
     "time",
     "structure"
    ],
    "how": "来た人に合わせず、決めた時刻に出る",
    "aspects": [
     "頻度",
     "待ち時間",
     "順番"
    ]
   },
   {
    "term": "貼り紙",
    "domains": [
     "language",
     "space"
    ],
    "how": "間違える人が多い、ちょうどその場所に一言だけ書く",
    "aspects": [
     "説明が一番長くなる部分",
     "失敗したときの挙動",
     "見た目"
    ]
   },
   {
    "term": "定食屋",
    "domains": [
     "daily",
     "culture"
    ],
    "how": "組み合わせを先に決めておき、番号一つで頼めるようにする",
    "aspects": [
     "手数",
     "初期状態",
     "単位",
     "入り口"
    ]
   },
   {
    "term": "補助輪",
    "domains": [
     "learning",
     "physical"
    ],
    "how": "慣れるまで付けておき、乗れるようになったら外す",
    "aspects": [
     "初期状態",
     "手数",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "交差点",
    "domains": [
     "city",
     "space"
    ],
    "how": "同時に通さず、向きごとに交代で流す",
    "aspects": [
     "順番",
     "境界",
     "一番遅いところ"
    ]
   },
   {
    "term": "訃報",
    "domains": [
     "social",
     "emotion"
    ],
    "how": "知らせる相手の順を決めておき、用件は決まり文句で短く伝える",
    "aspects": [
     "順番",
     "説明が一番長くなる部分",
     "手数"
    ]
   },
   {
    "term": "潮見表",
    "domains": [
     "nature",
     "time",
     "information"
    ],
    "how": "変えられない潮の満ち引きを先に調べ、自分の出る時間を合わせる",
    "aspects": [
     "待ち時間",
     "頻度",
     "一番遅いところ"
    ]
   },
   {
    "term": "予約席",
    "domains": [
     "rule",
     "space"
    ],
    "how": "使う人が来る前から、空けたまま押さえておく",
    "aspects": [
     "初期状態",
     "例外の扱い",
     "境界"
    ]
   },
   {
    "term": "予報",
    "domains": [
     "time",
     "information"
    ],
    "how": "外れる前提で、当たる見込みを割合で添えて出す",
    "aspects": [
     "失敗したときの挙動",
     "見た目",
     "待ち時間"
    ]
   },
   {
    "term": "相槌",
    "domains": [
     "communication",
     "social"
    ],
    "how": "中身には答えず、聞いていることだけをすぐ返す",
    "aspects": [
     "待ち時間",
     "頻度",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "廃線",
    "domains": [
     "city",
     "memory"
    ],
    "how": "乗る人を数え、代わりのバスを用意してから止める",
    "aspects": [
     "誰も使っていない部分",
     "終わり方",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "仕込み",
    "domains": [
     "time",
     "food"
    ],
    "how": "客が来る前に、手間のかかる所だけ済ませておく",
    "aspects": [
     "一番遅いところ",
     "待ち時間",
     "順番",
     "一番よく使う部分"
    ]
   },
   {
    "term": "索引",
    "domains": [
     "knowledge",
     "structure"
    ],
    "how": "本文の順番とは別に、言葉から引ける入り口を作る",
    "aspects": [
     "入り口",
     "名前",
     "記録の残り方"
    ]
   },
   {
    "term": "非常電源",
    "domains": [
     "system",
     "emotion"
    ],
    "how": "全部は守らず、止まると困るものだけにつなぐ",
    "aspects": [
     "失敗したときの挙動",
     "やり直しのきかない部分",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "迂回路",
    "domains": [
     "space",
     "play"
    ],
    "how": "直している間だけ別の道を通し、終わったら元へ戻す",
    "aspects": [
     "失敗したときの挙動",
     "例外の扱い",
     "一番遅いところ"
    ]
   },
   {
    "term": "見習い",
    "domains": [
     "social",
     "learning"
    ],
    "how": "隣で見せてから、失敗しても困らない仕事だけを任せる",
    "aspects": [
     "やり直しのきかない部分",
     "初期状態",
     "順番"
    ]
   },
   {
    "term": "実習",
    "domains": [
     "learning",
     "social"
    ],
    "how": "本物の現場に立たせ、責任は付き添いの人が持つ",
    "aspects": [
     "失敗したときの挙動",
     "やり直しのきかない部分",
     "入り口"
    ]
   },
   {
    "term": "借り物",
    "domains": [
     "social",
     "economy"
    ],
    "how": "要るときだけ手元に置き、使い終えたら持ち主へ返す",
    "aspects": [
     "一番お金がかかっている部分",
     "終わり方",
     "誰も使っていない部分"
    ]
   },
   {
    "term": "早送り",
    "domains": [
     "time",
     "ux"
    ],
    "how": "中身は変えず、知っている所だけを速く通り過ぎる",
    "aspects": [
     "手数",
     "一番遅いところ",
     "一番よく使う部分"
    ]
   },
   {
    "term": "剪定",
    "domains": [
     "nature",
     "rule"
    ],
    "how": "伸ばす枝を決め、残りは元気でも切る",
    "aspects": [
     "誰も使っていない部分",
     "一番お金がかかっている部分",
     "手数"
    ]
   },
   {
    "term": "合鍵",
    "domains": [
     "trust",
     "physical"
    ],
    "how": "本人がいなくても、信じた相手なら一人で開けられるようにする",
    "aspects": [
     "入り口",
     "例外の扱い",
     "境界"
    ]
   },
   {
    "term": "給水塔",
    "domains": [
     "city",
     "system"
    ],
    "how": "空いている時間に汲み上げておき、混む時間は落とすだけにする",
    "aspects": [
     "一番遅いところ",
     "待ち時間",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "当番表",
    "domains": [
     "social",
     "rule",
     "time"
    ],
    "how": "向き不向きを問わず、全員へ順番に回す",
    "aspects": [
     "順番",
     "頻度",
     "誰も見ていない部分"
    ]
   },
   {
    "term": "端数",
    "domains": [
     "economy",
     "structure"
    ],
    "how": "割り切れない分をどちらが持つか、先に決めておく",
    "aspects": [
     "例外の扱い",
     "単位",
     "境界"
    ]
   },
   {
    "term": "手順書",
    "domains": [
     "rule",
     "learning"
    ],
    "how": "考えずに済むように、次の一手だけを順に書く",
    "aspects": [
     "説明が一番長くなる部分",
     "順番",
     "手数"
    ]
   },
   {
    "term": "校歌",
    "domains": [
     "culture",
     "memory"
    ],
    "how": "意味が分からなくても、節目のたびに全員で同じものを繰り返す",
    "aspects": [
     "頻度",
     "入り口",
     "終わり方"
    ]
   },
   {
    "term": "発酵",
    "domains": [
     "nature",
     "time"
    ],
    "how": "条件だけ整えたら、手を出さずに時間に任せる",
    "aspects": [
     "待ち時間",
     "手数",
     "初期状態"
    ]
   },
   {
    "term": "非常口",
    "domains": [
     "system",
     "space"
    ],
    "how": "ふだん使わない出口を、いつでも見える所に光らせておく",
    "aspects": [
     "失敗したときの挙動",
     "終わり方",
     "誰も使っていない部分"
    ]
   },
   {
    "term": "折り返し地点",
    "domains": [
     "time",
     "structure"
    ],
    "how": "終わりを待たずに、半分まで来たことを知らせる",
    "aspects": [
     "終わり方",
     "単位",
     "待ち時間"
    ]
   },
   {
    "term": "常連",
    "domains": [
     "social",
     "daily"
    ],
    "how": "毎回聞かずに、いつものものを黙って出す",
    "aspects": [
     "手数",
     "一番よく使う部分",
     "初期状態"
    ]
   },
   {
    "term": "見出し",
    "domains": [
     "information",
     "language"
    ],
    "how": "一番言いたいことを、先を読まない人にも分かる一行で出す",
    "aspects": [
     "説明が一番長くなる部分",
     "見た目",
     "順番"
    ]
   },
   {
    "term": "下足札",
    "domains": [
     "physical",
     "identity"
    ],
    "how": "預かった物と同じ番号の札を渡し、札と引き換えに返す",
    "aspects": [
     "記録の残り方",
     "入り口"
    ]
   },
   {
    "term": "番号札",
    "domains": [
     "system",
     "social"
    ],
    "how": "並ばせずに番号だけ渡し、呼ぶまで好きに過ごしてもらう",
    "aspects": [
     "待ち時間",
     "順番",
     "入り口"
    ]
   },
   {
    "term": "下書き",
    "domains": [
     "creation",
     "structure"
    ],
    "how": "人に見せない場所で、間違えたまま最後まで書く",
    "aspects": [
     "やり直しのきかない部分",
     "初期状態",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "空き家",
    "domains": [
     "city",
     "memory"
    ],
    "how": "使わなくなっても、ときどき窓を開けて風を通す",
    "aspects": [
     "誰も使っていない部分",
     "誰も見ていない部分",
     "頻度"
    ]
   },
   {
    "term": "口約束",
    "domains": [
     "trust",
     "communication"
    ],
    "how": "書面を作らず、破ったら信用を失うことだけで守らせる",
    "aspects": [
     "手数",
     "記録の残り方",
     "境界"
    ]
   },
   {
    "term": "目覚まし",
    "domains": [
     "time",
     "daily"
    ],
    "how": "朝の自分を当てにせず、起きる時刻を前の晩のうちに決めて鳴らす",
    "aspects": [
     "初期状態",
     "頻度",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "相部屋",
    "domains": [
     "social",
     "space"
    ],
    "how": "知らない人どうしで、使う場所と時間の線だけ引いて分ける",
    "aspects": [
     "境界",
     "一番お金がかかっている部分",
     "単位"
    ]
   },
   {
    "term": "校正",
    "domains": [
     "language",
     "rule"
    ],
    "how": "書いた本人ではない人が、決まった記号で直しを入れる",
    "aspects": [
     "誰も見ていない部分",
     "やり直しのきかない部分",
     "記録の残り方"
    ]
   },
   {
    "term": "引っ越し",
    "domains": [
     "space",
     "emotion"
    ],
    "how": "全部を一度箱に入れ、開けなかった箱は手放す",
    "aspects": [
     "誰も使っていない部分",
     "初期状態",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "献立",
    "domains": [
     "daily",
     "structure"
    ],
    "how": "一食ごとに悩まず、一週間分をまとめて決める",
    "aspects": [
     "単位",
     "頻度",
     "手数"
    ]
   },
   {
    "term": "覆面調査",
    "domains": [
     "identity",
     "trust"
    ],
    "how": "客のふりをして、いつもどおりの扱いを受けて確かめる",
    "aspects": [
     "誰も見ていない部分",
     "一番よく使う部分",
     "入り口"
    ]
   },
   {
    "term": "棚卸し",
    "domains": [
     "economy",
     "time"
    ],
    "how": "帳簿を信じずに現物を数え、ずれた分だけを直す",
    "aspects": [
     "記録の残り方",
     "誰も見ていない部分",
     "例外の扱い"
    ]
   },
   {
    "term": "中古品",
    "domains": [
     "economy",
     "memory"
    ],
    "how": "傷を隠さず先に書き、その分だけ安くする",
    "aspects": [
     "見た目",
     "説明が一番長くなる部分",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "待ち合わせ",
    "domains": [
     "social",
     "space"
    ],
    "how": "場所と時刻だけを決め、そこまでの道は任せる",
    "aspects": [
     "手数",
     "境界",
     "終わり方"
    ]
   },
   {
    "term": "検温",
    "domains": [
     "physical",
     "rule"
    ],
    "how": "事情を聞く前に、全員を同じ一つの数字で見る",
    "aspects": [
     "入り口",
     "単位"
    ]
   },
   {
    "term": "敬語",
    "domains": [
     "language",
     "social"
    ],
    "how": "同じ用件でも、相手との距離で言い方だけを変える",
    "aspects": [
     "名前",
     "見た目",
     "例外の扱い"
    ]
   }
  ],
  "operations": [
   {
    "term": "反転させる",
    "domains": [
     "structure"
    ],
    "kind": "verb"
   },
   {
    "term": "半分に削る",
    "domains": [
     "structure"
    ],
    "kind": "verb"
   },
   {
    "term": "逆順で始める",
    "domains": [
     "time",
     "structure"
    ],
    "kind": "verb"
   },
   {
    "term": "誰か他人に委ねる",
    "domains": [
     "social"
    ],
    "kind": "verb"
   },
   {
    "term": "一切見えなくする",
    "domains": [
     "sense"
    ],
    "kind": "verb"
   },
   {
    "term": "一度だけ許す",
    "domains": [
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "十年後に届ける",
    "domains": [
     "time"
    ],
    "kind": "verb"
   },
   {
    "term": "音だけで表す",
    "domains": [
     "sense",
     "sound"
    ],
    "kind": "verb"
   },
   {
    "term": "わざと失敗させる",
    "domains": [
     "play",
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "全部公開する",
    "domains": [
     "trust",
     "social"
    ],
    "kind": "verb"
   },
   {
    "term": "数を数えるのをやめる",
    "domains": [
     "rule",
     "information"
    ],
    "kind": "phrase"
   },
   {
    "term": "引き継げるようにする",
    "domains": [
     "social",
     "time"
    ],
    "kind": "verb"
   },
   {
    "term": "使い捨てにする",
    "domains": [
     "economy",
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "自動で忘れさせる",
    "domains": [
     "memory",
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "二人でないと動かなくする",
    "domains": [
     "social",
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "遅延させる",
    "domains": [
     "time",
     "ux"
    ],
    "kind": "verb"
   },
   {
    "term": "手で触れるようにする",
    "domains": [
     "physical",
     "sense"
    ],
    "kind": "verb"
   },
   {
    "term": "増殖させる",
    "domains": [
     "structure"
    ],
    "kind": "verb"
   },
   {
    "term": "一行だけにする",
    "domains": [
     "structure",
     "language"
    ],
    "kind": "verb"
   },
   {
    "term": "場所に縛りつける",
    "domains": [
     "space",
     "rule"
    ],
    "kind": "verb"
   },
   {
    "term": "天気に連動させる",
    "domains": [
     "nature",
     "system"
    ],
    "kind": "verb"
   },
   {
    "term": "順番待ちを可視化する",
    "domains": [
     "system",
     "ux"
    ],
    "kind": "phrase"
   },
   {
    "term": "主役と脇役を入れ替える",
    "domains": [
     "story",
     "structure"
    ],
    "kind": "phrase"
   },
   {
    "term": "未完成のまま渡す",
    "domains": [
     "creation",
     "social"
    ],
    "kind": "verb"
   },
   {
    "term": "声に出させる",
    "domains": [
     "sound",
     "social"
    ],
    "kind": "verb"
   },
   {
    "term": "毎回違う姿にする",
    "domains": [
     "identity",
     "play"
    ],
    "kind": "verb"
   },
   {
    "term": "誰のものでもなくする",
    "domains": [
     "economy",
     "trust"
    ],
    "kind": "verb"
   },
   {
    "term": "途中から参加できるようにする",
    "domains": [
     "time",
     "social"
    ],
    "kind": "verb"
   }
  ],
  "constraints": [
   {
    "term": "十秒以内で終わる形で",
    "domains": [
     "time"
    ],
    "aspects": [
     "手数",
     "入り口",
     "順番",
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "一人きりで回す前提で",
    "domains": [
     "social"
    ],
    "aspects": [
     "手数",
     "失敗したときの挙動",
     "誰も見ていない部分"
    ]
   },
   {
    "term": "声だけで",
    "domains": [
     "sound",
     "sense"
    ],
    "aspects": [
     "入り口",
     "名前",
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "予算ゼロで",
    "domains": [
     "economy"
    ],
    "aspects": [
     "一番お金がかかっている部分",
     "誰も使っていない部分",
     "一番よく使う部分"
    ]
   },
   {
    "term": "紙の上だけで",
    "domains": [
     "analog",
     "physical"
    ],
    "aspects": [
     "記録の残り方",
     "見た目",
     "例外の扱い"
    ]
   },
   {
    "term": "文字を使わずに",
    "domains": [
     "language"
    ],
    "aspects": [
     "見た目",
     "説明が一番長くなる部分",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "一日一回しか使えない形で",
    "domains": [
     "time",
     "rule"
    ],
    "aspects": [
     "頻度",
     "待ち時間",
     "単位"
    ]
   },
   {
    "term": "見知らぬ人と一緒に使う前提で",
    "domains": [
     "social",
     "trust"
    ],
    "aspects": [
     "境界",
     "入り口",
     "やり直しのきかない部分"
    ]
   },
   {
    "term": "説明書なしで",
    "domains": [
     "ux",
     "learning"
    ],
    "aspects": [
     "入り口",
     "初期状態",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "三つの部品だけで",
    "domains": [
     "structure"
    ],
    "aspects": [
     "一番よく使う部分",
     "境界"
    ]
   },
   {
    "term": "誰にも見られない形で",
    "domains": [
     "trust",
     "identity"
    ],
    "aspects": [
     "記録の残り方",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "十年続く前提で",
    "domains": [
     "time"
    ],
    "aspects": [
     "名前",
     "記録の残り方",
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "子どもにも分かる形で",
    "domains": [
     "learning",
     "language"
    ],
    "aspects": [
     "名前",
     "見た目",
     "失敗したときの挙動"
    ]
   },
   {
    "term": "手放すことを前提に",
    "domains": [
     "economy",
     "emotion"
    ],
    "aspects": [
     "終わり方",
     "記録の残り方",
     "誰も使っていない部分"
    ]
   },
   {
    "term": "立ったまま終わる速さで",
    "domains": [
     "time",
     "physical"
    ],
    "aspects": [
     "手数",
     "順番",
     "待ち時間"
    ]
   },
   {
    "term": "調子の悪い日でも回る形で",
    "domains": [
     "rule",
     "nature"
    ],
    "aspects": [
     "失敗したときの挙動",
     "手数",
     "例外の扱い",
     "頻度"
    ]
   },
   {
    "term": "自動化を一切使わずに",
    "domains": [
     "physical",
     "economy"
    ],
    "aspects": [
     "頻度",
     "一番遅いところ",
     "手数"
    ]
   },
   {
    "term": "いつでも後戻りできる形で",
    "domains": [
     "rule"
    ],
    "aspects": [
     "やり直しのきかない部分",
     "初期状態",
     "終わり方"
    ]
   },
   {
    "term": "明日引き継ぐ前提で",
    "domains": [
     "social",
     "learning"
    ],
    "aspects": [
     "記録の残り方",
     "名前",
     "説明が一番長くなる部分",
     "例外の扱い"
    ]
   },
   {
    "term": "半分の手間で済む形で",
    "domains": [
     "economy",
     "ux"
    ],
    "aspects": [
     "手数",
     "頻度",
     "一番よく使う部分",
     "一番遅いところ"
    ]
   },
   {
    "term": "失敗しても誰も困らない形で",
    "domains": [
     "rule",
     "trust"
    ],
    "aspects": [
     "失敗したときの挙動",
     "境界",
     "やり直しのきかない部分"
    ]
   }
  ],
  "provocations": [
   {
    "term": "それは本当に必要か",
    "domains": [
     "rule"
    ]
   },
   {
    "term": "誰も損をしないか",
    "domains": [
     "social",
     "economy"
    ]
   },
   {
    "term": "逆に不便にしたらどうなるか",
    "domains": [
     "ux",
     "play"
    ]
   },
   {
    "term": "百年前ならどうしていたか",
    "domains": [
     "time",
     "culture"
    ]
   },
   {
    "term": "失われたら誰が困るか",
    "domains": [
     "social",
     "emotion"
    ]
   },
   {
    "term": "なぜ今まで誰もやらなかったのか",
    "domains": [
     "creation"
    ]
   },
   {
    "term": "最初の一人はどう始めるか",
    "domains": [
     "social",
     "learning"
    ]
   },
   {
    "term": "途中でやめたらどうなるか",
    "domains": [
     "time",
     "rule"
    ]
   },
   {
    "term": "それを嫌う人は何を守っているのか",
    "domains": [
     "social",
     "emotion"
    ]
   },
   {
    "term": "数えられないものは何か",
    "domains": [
     "information",
     "mind"
    ]
   },
   {
    "term": "静かにやる方法はあるか",
    "domains": [
     "sound",
     "social"
    ]
   },
   {
    "term": "一番安い版はどんな形か",
    "domains": [
     "economy",
     "structure"
    ]
   }
  ],
  "aspects": [
   {
    "term": "順番",
    "domains": [
     "structure"
    ],
    "cues": [
     "優先",
     "先行販売",
     "先行予約",
     "先行受付",
     "先行公開",
     "順次",
     "抽選",
     "先着",
     "順番"
    ]
   },
   {
    "term": "頻度",
    "domains": [
     "time"
    ],
    "cues": [
     "毎日の",
     "毎週",
     "毎月",
     "回数",
     "定期的",
     "定期便",
     "定期開催",
     "24時間営業"
    ]
   },
   {
    "term": "入り口",
    "domains": [
     "ux"
    ],
    "cues": [
     "申し込み",
     "受付開始",
     "入会金",
     "入会手続",
     "入場に",
     "入場料",
     "入場制限",
     "入場規制",
     "本人確認",
     "会員登録",
     "新規登録",
     "認証"
    ],
    "people": true
   },
   {
    "term": "終わり方",
    "domains": [
     "ux"
    ],
    "cues": [
     "終了",
     "廃止",
     "撤退",
     "閉店",
     "閉鎖",
     "解散",
     "打ち切り",
     "最終日"
    ]
   },
   {
    "term": "待ち時間",
    "domains": [
     "time",
     "ux"
    ],
    "cues": [
     "行列",
     "混雑",
     "遅延",
     "遅れ",
     "待ち時間",
     "延期",
     "即日",
     "渋滞"
    ],
    "people": true
   },
   {
    "term": "初期状態",
    "domains": [
     "structure"
    ],
    "cues": [
     "初期設定",
     "標準で",
     "デフォルト",
     "既定で",
     "自動で有効",
     "初心者"
    ]
   },
   {
    "term": "失敗したときの挙動",
    "domains": [
     "rule"
    ],
    "cues": [
     "システム障害",
     "通信障害",
     "大規模障害",
     "障害発生",
     "不具合",
     "停止",
     "誤送信",
     "誤って",
     "漏えい",
     "漏洩",
     "情報流出",
     "情報が流出",
     "情報の流出",
     "データ流出",
     "復旧",
     "システムエラー",
     "通信エラー",
     "エラー表示",
     "エラー多発",
     "エラーが発生",
     "エラー発生",
     "でエラー、",
     "来なくな",
     "届かな",
     "つながら",
     "誤配"
    ]
   },
   {
    "term": "名前",
    "domains": [
     "language"
    ],
    "cues": [
     "改称",
     "改名",
     "名称",
     "呼称",
     "呼び名",
     "商標"
    ]
   },
   {
    "term": "単位",
    "domains": [
     "structure"
    ],
    "cues": [
     "一人用",
     "一人分",
     "お一人様",
     "まとめ売り",
     "単位",
     "個別",
     "定額",
     "バラ売り",
     "小分け"
    ]
   },
   {
    "term": "見た目",
    "domains": [
     "art",
     "ux"
    ],
    "cues": [
     "デザイン",
     "刷新",
     "リニューアル",
     "画面表示",
     "表示方法",
     "非表示",
     "配色",
     "新ロゴ",
     "ロゴを",
     "ロゴマーク",
     "見た目"
    ]
   },
   {
    "term": "手数",
    "domains": [
     "ux"
    ],
    "cues": [
     "自動化",
     "ワンタップ",
     "省力化",
     "手間が",
     "手間を省",
     "手間を減",
     "手間いらず",
     "一括",
     "効率化",
     "セルフレジ",
     "セルフサービス",
     "セルフ化",
     "無人"
    ],
    "people": true
   },
   {
    "term": "記録の残り方",
    "domains": [
     "memory",
     "information"
    ],
    "cues": [
     "履歴",
     "議事録",
     "保存期間",
     "保存先",
     "自動保存",
     "保存を",
     "の保存が",
     "録音",
     "アーカイブ",
     "改ざん",
     "記録を残"
    ]
   },
   {
    "term": "例外の扱い",
    "domains": [
     "rule"
    ],
    "cues": [
     "例外",
     "免除",
     "特例",
     "対象外",
     "無断"
    ],
    "people": true
   },
   {
    "term": "境界",
    "domains": [
     "structure",
     "space"
    ],
    "cues": [
     "制限",
     "禁止",
     "規制",
     "限定",
     "解禁",
     "締め出"
    ]
   },
   {
    "term": "一番よく使う部分",
    "domains": [
     "ux"
    ],
    "cues": [
     "最も使われ",
     "最多",
     "ランキング",
     "売れ筋",
     "利用率"
    ]
   },
   {
    "term": "誰も見ていない部分",
    "domains": [
     "structure"
    ]
   },
   {
    "term": "一番お金がかかっている部分",
    "domains": [
     "economy"
    ],
    "cues": [
     "値上げ",
     "値下げ",
     "無料",
     "有料化",
     "有料に",
     "有料会員",
     "有料プラン",
     "料金",
     "手数料",
     "赤字",
     "コスト削減",
     "コスト増",
     "費用",
     "補助金",
     "請求"
    ]
   },
   {
    "term": "一番遅いところ",
    "domains": [
     "time"
    ],
    "cues": [
     "高速化",
     "速度",
     "時間短縮",
     "時短"
    ]
   },
   {
    "term": "やり直しのきかない部分",
    "domains": [
     "rule"
    ],
    "cues": [
     "取り消し",
     "返金",
     "失効",
     "解約",
     "削除"
    ]
   },
   {
    "term": "説明が一番長くなる部分",
    "domains": [
     "language",
     "ux"
    ],
    "cues": [
     "分かりにく",
     "わかりにく",
     "誤解",
     "説明",
     "規約",
     "使い方"
    ],
    "people": true
   },
   {
    "term": "誰も使っていない部分",
    "domains": [
     "ux"
    ],
    "cues": [
     "使われない",
     "使われず",
     "利用低迷",
     "活用できて",
     "休眠"
    ]
   },
   {
    "term": "何かを変えるとき誰が決めるか",
    "domains": [
     "social",
     "rule"
    ],
    "kind": "clause"
   },
   {
    "term": "誰が得をしているか",
    "domains": [
     "social",
     "economy"
    ],
    "kind": "clause",
    "people": true
   },
   {
    "term": "誰が損をしているか",
    "domains": [
     "social",
     "economy"
    ],
    "kind": "clause",
    "people": true
   },
   {
    "term": "何が一番よく壊れるか",
    "domains": [
     "rule"
    ],
    "kind": "clause"
   },
   {
    "term": "何が一番時間を食っているか",
    "domains": [
     "time"
    ],
    "kind": "clause",
    "people": true
   },
   {
    "term": "なぜ二度手間になっているか",
    "domains": [
     "ux",
     "structure"
    ],
    "kind": "clause"
   },
   {
    "term": "何を諦めて今の形になったか",
    "domains": [
     "rule",
     "memory"
    ],
    "kind": "clause"
   }
  ],
  "probes": [
   {
    "term": "直近の1日ぶんを手で数えてみる",
    "domains": [
     "information"
    ],
    "aspects": [
     "頻度",
     "単位",
     "手数"
    ]
   },
   {
    "term": "使っている人の横で、5分だけ黙って見る",
    "domains": [
     "social"
    ],
    "aspects": [
     "入り口",
     "手数",
     "一番よく使う部分",
     "見た目"
    ]
   },
   {
    "term": "初めての人に試してもらい、最初に迷った所を書き留める",
    "domains": [
     "social",
     "learning"
    ],
    "aspects": [
     "入り口",
     "初期状態",
     "説明が一番長くなる部分",
     "名前",
     "見た目"
    ]
   },
   {
    "term": "直近の10件を並べて、当てはまらないものに印を付ける",
    "domains": [
     "information",
     "rule"
    ],
    "aspects": [
     "例外の扱い",
     "境界",
     "単位"
    ]
   },
   {
    "term": "直近の失敗を3件選び、そのとき何が見えていたかを書き出す",
    "domains": [
     "memory",
     "rule"
    ],
    "aspects": [
     "失敗したときの挙動",
     "やり直しのきかない部分",
     "例外の扱い"
    ]
   },
   {
    "term": "わざと1回失敗させて、何が起きるかを見る",
    "domains": [
     "play"
    ],
    "aspects": [
     "失敗したときの挙動"
    ]
   },
   {
    "term": "本番ではない偽物を1つ用意して、最後まで通してみる",
    "domains": [
     "creation"
    ],
    "aspects": [
     "やり直しのきかない部分",
     "終わり方",
     "順番"
    ]
   },
   {
    "term": "始まりから終わりまでを、区切りごとに1回だけ時計で計る",
    "domains": [
     "time"
    ],
    "aspects": [
     "待ち時間",
     "一番遅いところ"
    ]
   },
   {
    "term": "始まりから終わりまでの手を、紙に1行ずつ書き出す",
    "domains": [
     "analog",
     "structure"
    ],
    "aspects": [
     "手数",
     "順番",
     "終わり方"
    ]
   },
   {
    "term": "先月払った額を、多い順に3つ並べる",
    "domains": [
     "economy"
    ],
    "aspects": [
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "請求書を1枚開いて、説明できない項目に印を付ける",
    "domains": [
     "economy",
     "information"
    ],
    "aspects": [
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "それが無い1日を過ごして、困った回数を数える",
    "domains": [
     "time"
    ],
    "aspects": [
     "誰も使っていない部分",
     "一番お金がかかっている部分",
     "一番よく使う部分"
    ]
   },
   {
    "term": "最後に触った人と日付を調べる",
    "domains": [
     "information",
     "memory"
    ],
    "aspects": [
     "誰も見ていない部分",
     "誰も使っていない部分",
     "記録の残り方"
    ]
   },
   {
    "term": "半年前の記録を1つ開いて、いま読んで分かるか試す",
    "domains": [
     "memory"
    ],
    "aspects": [
     "記録の残り方",
     "名前"
    ]
   },
   {
    "term": "どちらとも言えないものを3つ挙げて、どちら側かを決めてみる",
    "domains": [
     "structure"
    ],
    "aspects": [
     "境界",
     "例外の扱い"
    ]
   },
   {
    "term": "1枚だけ絵に描いて、説明なしで誰かに見せる",
    "domains": [
     "analog",
     "art"
    ],
    "aspects": [
     "見た目",
     "説明が一番長くなる部分",
     "入り口"
    ]
   },
   {
    "term": "口で1回説明して、言い直した所に印を付ける",
    "domains": [
     "language"
    ],
    "aspects": [
     "説明が一番長くなる部分",
     "名前"
    ]
   },
   {
    "term": "終わった直後の10分に何をしているか、1回だけ追いかける",
    "domains": [
     "time",
     "ux"
    ],
    "aspects": [
     "終わり方",
     "記録の残り方"
    ]
   },
   {
    "term": "一番使っている人に、消えたら困るものを1つだけ聞く",
    "domains": [
     "social"
    ],
    "aspects": [
     "一番よく使う部分"
    ]
   },
   {
    "term": "何も手を加えず、最初のままで1日使ってみる",
    "domains": [
     "ux"
    ],
    "aspects": [
     "初期状態"
    ]
   },
   {
    "term": "誰も見ていない所を、15分だけ端から見て回る",
    "domains": [
     "time"
    ],
    "aspects": [
     "誰も見ていない部分",
     "誰も使っていない部分"
    ]
   },
   {
    "term": "取り消したくなった場面を3つ思い出して書く",
    "domains": [
     "memory"
    ],
    "aspects": [
     "やり直しのきかない部分"
    ]
   },
   {
    "term": "一番長く待った所と、その間に何をしていたかを、1人に聞く",
    "domains": [
     "social"
    ],
    "aspects": [
     "待ち時間",
     "一番遅いところ"
    ]
   },
   {
    "term": "1か月に1回しか起きないことを3つ書き出す",
    "domains": [
     "rule"
    ],
    "aspects": [
     "例外の扱い",
     "頻度",
     "誰も見ていない部分"
    ]
   },
   {
    "term": "逆の順番で1回だけやってみる",
    "domains": [
     "play",
     "structure"
    ],
    "aspects": [
     "順番"
    ]
   },
   {
    "term": "直近の3件で、最後に決めた人の名前を書き出す",
    "domains": [
     "social"
    ],
    "aspects": [
     "何かを変えるとき誰が決めるか"
    ]
   },
   {
    "term": "決めた人に、迷った案を1つだけ聞く",
    "domains": [
     "social"
    ],
    "aspects": [
     "何かを変えるとき誰が決めるか",
     "何を諦めて今の形になったか"
    ]
   },
   {
    "term": "明日止めたら最初に文句を言う人を、1人名指しする",
    "domains": [
     "social"
    ],
    "aspects": [
     "誰が得をしているか"
    ]
   },
   {
    "term": "黙って手間をかぶっている人を1人探して、話を聞く",
    "domains": [
     "social"
    ],
    "aspects": [
     "誰が損をしているか",
     "なぜ二度手間になっているか"
    ]
   },
   {
    "term": "お金と手間が誰から誰へ動くか、矢印で1枚に描く",
    "domains": [
     "economy",
     "analog"
    ],
    "aspects": [
     "誰が得をしているか",
     "誰が損をしているか"
    ]
   },
   {
    "term": "うまくいかなかった直近の5件を並べて、同じ所に印を付ける",
    "domains": [
     "information"
    ],
    "aspects": [
     "何が一番よく壊れるか"
    ]
   },
   {
    "term": "壊れたときに最初に気づく人に、最近の3件を聞く",
    "domains": [
     "social"
    ],
    "aspects": [
     "何が一番よく壊れるか"
    ]
   },
   {
    "term": "今日1日、何にかかった時間かを15分ごとに書き留める",
    "domains": [
     "time"
    ],
    "aspects": [
     "何が一番時間を食っているか"
    ]
   },
   {
    "term": "一番長く待った1件を選び、止まっていた場所を地図のように描く",
    "domains": [
     "analog"
    ],
    "aspects": [
     "何が一番時間を食っているか"
    ]
   },
   {
    "term": "同じことを2回やっている所を、1つだけ見つける",
    "domains": [
     "information"
    ],
    "aspects": [
     "なぜ二度手間になっているか"
    ]
   },
   {
    "term": "前の形が分かるものを1つ見つけて、いまは無いものを書き出す",
    "domains": [
     "memory"
    ],
    "aspects": [
     "何を諦めて今の形になったか"
    ]
   }
  ],
  "moves": [
   {
    "term": "最後にやっていることを、最初に持ってくる",
    "domains": [
     "structure"
    ],
    "aspects": [
     "順番"
    ]
   },
   {
    "term": "一番嫌がられる所を先頭に置く",
    "domains": [
     "emotion"
    ],
    "aspects": [
     "順番"
    ]
   },
   {
    "term": "毎回をやめて、変わったときだけにする",
    "domains": [
     "time"
    ],
    "aspects": [
     "頻度"
    ]
   },
   {
    "term": "何度もやるのをやめて、一日に一度だけにまとめる",
    "domains": [
     "time"
    ],
    "aspects": [
     "頻度"
    ]
   },
   {
    "term": "入り口を一つだけ残して、ほかを塞ぐ",
    "domains": [
     "ux"
    ],
    "aspects": [
     "入り口"
    ]
   },
   {
    "term": "何も用意しなくても、とりあえず始められるようにする",
    "domains": [
     "ux"
    ],
    "aspects": [
     "入り口"
    ]
   },
   {
    "term": "何もしなければ、勝手に終わるようにする",
    "domains": [
     "rule"
    ],
    "aspects": [
     "終わり方"
    ]
   },
   {
    "term": "終わったかどうかを、使った本人に決めてもらう",
    "domains": [
     "social"
    ],
    "aspects": [
     "終わり方"
    ]
   },
   {
    "term": "待たせる長さを、始める前に見せる",
    "domains": [
     "ux"
    ],
    "aspects": [
     "待ち時間"
    ]
   },
   {
    "term": "待たせている間に、次の用事を先に済ませてもらう",
    "domains": [
     "time"
    ],
    "aspects": [
     "待ち時間"
    ]
   },
   {
    "term": "空っぽではなく、埋まった見本から始める",
    "domains": [
     "creation"
    ],
    "aspects": [
     "初期状態"
    ]
   },
   {
    "term": "いつも、前回の終わりから始める",
    "domains": [
     "memory"
    ],
    "aspects": [
     "初期状態"
    ]
   },
   {
    "term": "止めずに、途中まででも渡す",
    "domains": [
     "rule"
    ],
    "aspects": [
     "失敗したときの挙動"
    ]
   },
   {
    "term": "黙って直さず、何をどう直せばよいかを本人に見せる",
    "domains": [
     "communication"
    ],
    "aspects": [
     "失敗したときの挙動"
    ]
   },
   {
    "term": "作った側の呼び名を捨て、使う人が口にした言葉に替える",
    "domains": [
     "language"
    ],
    "aspects": [
     "名前"
    ]
   },
   {
    "term": "名前を付けるのをやめて、番号と日付だけにする",
    "domains": [
     "structure"
    ],
    "aspects": [
     "名前"
    ]
   },
   {
    "term": "一件ずつをやめて、一日ぶんを一つと数える",
    "domains": [
     "time"
    ],
    "aspects": [
     "単位"
    ]
   },
   {
    "term": "半分に割った大きさで、一つだけ出す",
    "domains": [
     "structure"
    ],
    "aspects": [
     "単位"
    ]
   },
   {
    "term": "文字を全部消して、形と位置だけで分かるようにする",
    "domains": [
     "art"
    ],
    "aspects": [
     "見た目"
    ]
   },
   {
    "term": "一度に見せるものを一つだけにする",
    "domains": [
     "ux"
    ],
    "aspects": [
     "見た目"
    ]
   },
   {
    "term": "確かめる手順を全部外し、あとから戻せるようにする",
    "domains": [
     "rule"
    ],
    "aspects": [
     "手数"
    ]
   },
   {
    "term": "いつも同じ答えの所は、もう聞かない",
    "domains": [
     "ux"
    ],
    "aspects": [
     "手数"
    ]
   },
   {
    "term": "結果ではなく、迷った所だけを残す",
    "domains": [
     "memory"
    ],
    "aspects": [
     "記録の残り方"
    ]
   },
   {
    "term": "ためずに、次に使う人へその場で渡す",
    "domains": [
     "social"
    ],
    "aspects": [
     "記録の残り方"
    ]
   },
   {
    "term": "例外を断るのをやめて、別の口で受ける",
    "domains": [
     "rule"
    ],
    "aspects": [
     "例外の扱い"
    ]
   },
   {
    "term": "例外のほうを標準にして、標準をその一種にする",
    "domains": [
     "structure"
    ],
    "aspects": [
     "例外の扱い"
    ]
   },
   {
    "term": "中と外の線を、一歩だけ外側に引き直す",
    "domains": [
     "space"
    ],
    "aspects": [
     "境界"
    ]
   },
   {
    "term": "線を引くのをやめて、混ざったまま通す",
    "domains": [
     "space"
    ],
    "aspects": [
     "境界"
    ]
   },
   {
    "term": "そこだけを切り出して、単体で使えるようにする",
    "domains": [
     "structure"
    ],
    "aspects": [
     "一番よく使う部分"
    ]
   },
   {
    "term": "そこから飾りを全部外す",
    "domains": [
     "art"
    ],
    "aspects": [
     "一番よく使う部分"
    ]
   },
   {
    "term": "見る人を一人だけ決めて、週に一度見てもらう",
    "domains": [
     "social"
    ],
    "aspects": [
     "誰も見ていない部分"
    ]
   },
   {
    "term": "一番目立つ所に出してしまう",
    "domains": [
     "ux"
    ],
    "aspects": [
     "誰も見ていない部分"
    ]
   },
   {
    "term": "一週間だけ止めて、誰が困るかを見る",
    "domains": [
     "economy"
    ],
    "aspects": [
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "使った人に、かかった額をその場で見せる",
    "domains": [
     "economy"
    ],
    "aspects": [
     "一番お金がかかっている部分"
    ]
   },
   {
    "term": "速くするのを諦めて、先に始めておく",
    "domains": [
     "time"
    ],
    "aspects": [
     "一番遅いところ"
    ]
   },
   {
    "term": "そこを通らない道を一本だけ作る",
    "domains": [
     "space"
    ],
    "aspects": [
     "一番遅いところ"
    ]
   },
   {
    "term": "実行の前に、取り消せる間を10分だけ置く",
    "domains": [
     "time"
    ],
    "aspects": [
     "やり直しのきかない部分"
    ]
   },
   {
    "term": "本番の前に、同じことを偽物で一度やってもらう",
    "domains": [
     "play"
    ],
    "aspects": [
     "やり直しのきかない部分"
    ]
   },
   {
    "term": "説明を消して、間違えた人にだけ出す",
    "domains": [
     "ux"
    ],
    "aspects": [
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "説明の代わりに、やってみせた見本を一つ置く",
    "domains": [
     "learning"
    ],
    "aspects": [
     "説明が一番長くなる部分"
    ]
   },
   {
    "term": "捨てる日を先に貼り出して、止める人が出るかを待つ",
    "domains": [
     "social"
    ],
    "aspects": [
     "誰も使っていない部分"
    ]
   },
   {
    "term": "一番目立つ所に置き直して、一週間だけ様子を見る",
    "domains": [
     "time"
    ],
    "aspects": [
     "誰も使っていない部分"
    ]
   },
   {
    "term": "頼まれた順をやめて、終わりやすいものから片付ける",
    "domains": [
     "time"
    ],
    "aspects": [
     "順番"
    ]
   },
   {
    "term": "決まった曜日をやめて、溜まった量で始める",
    "domains": [
     "time"
    ],
    "aspects": [
     "頻度"
    ]
   },
   {
    "term": "最初の一歩だけを、外からも見える所に出す",
    "domains": [
     "ux"
    ],
    "aspects": [
     "入り口"
    ]
   },
   {
    "term": "終わりに、次の一歩を一つだけ書き残す",
    "domains": [
     "memory"
    ],
    "aspects": [
     "終わり方"
    ]
   },
   {
    "term": "全員を待つのをやめて、そろった人から始める",
    "domains": [
     "time"
    ],
    "aspects": [
     "待ち時間"
    ]
   },
   {
    "term": "始めるのに要るものを、三つまでに絞る",
    "domains": [
     "ux"
    ],
    "aspects": [
     "初期状態"
    ]
   },
   {
    "term": "うまくいかないときの行き先を、先に一つ決めておく",
    "domains": [
     "structure"
    ],
    "aspects": [
     "失敗したときの挙動"
    ]
   },
   {
    "term": "中身ではなく、終わったあとにどうなるかを名前にする",
    "domains": [
     "identity"
    ],
    "aspects": [
     "名前"
    ]
   },
   {
    "term": "三回に分けていたことを、一回で受け取る",
    "domains": [
     "ux"
    ],
    "aspects": [
     "手数"
    ]
   },
   {
    "term": "急ぎのものだけ、形を変える",
    "domains": [
     "ux"
    ],
    "aspects": [
     "見た目"
    ]
   },
   {
    "term": "決めた理由を、結果の横に一行だけ書く",
    "domains": [
     "memory"
    ],
    "aspects": [
     "記録の残り方"
    ]
   },
   {
    "term": "毎回出てくる例外を一つだけ選び、先に受け口を作る",
    "domains": [
     "structure"
    ],
    "aspects": [
     "例外の扱い"
    ]
   }
  ],
  "mechanisms": [
   {
    "term": "エレベーター",
    "domains": [
     "city",
     "physical"
    ],
    "how": "挟まれによる事故を防ぐため、かごドアの端部に棒状の安全スイッチが取り付けられている",
    "source": "https://ja.wikipedia.org/wiki/エレベーター",
    "aspect": "失敗したときの挙動"
   },
   {
    "term": "ラウンドアバウト",
    "domains": [
     "city",
     "rule"
    ],
    "how": "交錯箇所を減らすことで、交差点内での衝突リスクを低下させる",
    "source": "https://ja.wikipedia.org/wiki/ラウンドアバウト",
    "aspect": "失敗したときの挙動"
   },
   {
    "term": "冷蔵庫",
    "domains": [
     "daily",
     "physical"
    ],
    "how": "使用済み冷蔵庫を廃棄する場合、庫内への幼児閉じ込め事故を防ぐためドアパッキンを必ず外しておく",
    "source": "https://ja.wikipedia.org/wiki/冷蔵庫",
    "aspect": "終わり方"
   },
   {
    "term": "回転寿司",
    "domains": [
     "food",
     "system"
    ],
    "how": "注文した品はどの客のものか分かるように、席を示す色や番号が表示された器に載せてレーン上を運ばれてくる",
    "source": "https://ja.wikipedia.org/wiki/回転寿司",
    "aspect": "名前"
   },
   {
    "term": "灌漑",
    "domains": [
     "nature",
     "system"
    ],
    "how": "点滴灌漑では、適当な間隔で若干水を多めに流すことで蓄積した塩分を流すという方法がよく使われる",
    "source": "https://ja.wikipedia.org/wiki/灌漑",
    "aspect": "頻度"
   },
   {
    "term": "緊急地震速報",
    "domains": [
     "time",
     "information"
    ],
    "how": "「緊急地震速報」は、まず地震が発生したことをいち早く知らせるための第1報を優先的に発表する",
    "source": "https://ja.wikipedia.org/wiki/緊急地震速報",
    "aspect": "順番"
   },
   {
    "term": "金庫",
    "domains": [
     "trust",
     "physical"
    ],
    "how": "西洋の金庫では破錠を防ぐために錠を厚い鉄の壁の内部に収めているものが多い",
    "source": "https://ja.wikipedia.org/wiki/金庫",
    "aspect": "境界"
   },
   {
    "term": "閘門",
    "domains": [
     "space",
     "system"
    ],
    "how": "閘室の側面に多数分散させて閘渠の口を設けることで、水の勢いを分散させる",
    "source": "https://ja.wikipedia.org/wiki/閘門",
    "aspect": "入り口"
   },
   {
    "term": "閘門",
    "domains": [
     "space",
     "system"
    ],
    "how": "閘室の側壁を共用にすることで建設費を抑えることができる",
    "source": "https://ja.wikipedia.org/wiki/閘門",
    "aspect": "一番お金がかかっている部分"
   },
   {
    "term": "シートベルト",
    "domains": [
     "physical",
     "rule"
    ],
    "how": "引き出したベルトを任意の位置で停止させることで自動的にロックする",
    "source": "https://ja.wikipedia.org/wiki/シートベルト",
    "aspect": "失敗したときの挙動"
   },
   {
    "term": "シートベルト",
    "domains": [
     "physical",
     "rule"
    ],
    "how": "単にベルトをロックするのではなく、積極的に巻き取って乗員を座席に固定することを目的とする",
    "source": "https://ja.wikipedia.org/wiki/シートベルト",
    "aspect": "失敗したときの挙動"
   },
   {
    "term": "マークシート",
    "domains": [
     "information",
     "rule"
    ],
    "how": "読み取り時の光の乱反射による誤読を防ぐために白色度の低い紙が用いられる",
    "source": "https://ja.wikipedia.org/wiki/マークシート",
    "aspect": "失敗したときの挙動"
   },
   {
    "term": "人工呼吸器",
    "domains": [
     "physical",
     "system"
    ],
    "how": "駆動部をなくすことで、性能の信頼性を高め、メンテナンスを最小限に抑えることができた",
    "source": "https://ja.wikipedia.org/wiki/人工呼吸器",
    "aspect": "手数"
   },
   {
    "term": "人工呼吸器",
    "domains": [
     "physical",
     "system"
    ],
    "how": "可動部を減らすことで製造コストを削減し、耐久性も向上させた",
    "source": "https://ja.wikipedia.org/wiki/人工呼吸器",
    "aspect": "一番お金がかかっている部分"
   },
   {
    "term": "印鑑",
    "domains": [
     "identity",
     "trust"
    ],
    "how": "文書に押して特有の痕跡を残すことにより、その責任や権威を証明する",
    "source": "https://ja.wikipedia.org/wiki/印鑑",
    "aspect": "記録の残り方"
   },
   {
    "term": "印鑑",
    "domains": [
     "identity",
     "trust"
    ],
    "how": "古くは、印影と印章の所有者を一致させるために、印影を登録させた",
    "source": "https://ja.wikipedia.org/wiki/印鑑",
    "aspect": "記録の残り方"
   },
   {
    "term": "心肺蘇生法",
    "domains": [
     "rule",
     "physical"
    ],
    "how": "二次災害を防ぐため、まず周囲の安全を確認する",
    "source": "https://ja.wikipedia.org/wiki/心肺蘇生法",
    "aspect": "順番"
   },
   {
    "term": "火消",
    "domains": [
     "city",
     "social"
    ],
    "how": "江戸市中の再建では、大名屋敷・旗本屋敷や寺社の一部を郊外に移転させ、延焼を防ぐための火除地を確保した",
    "source": "https://ja.wikipedia.org/wiki/火消",
    "aspect": "境界"
   },
   {
    "term": "聴診器",
    "domains": [
     "physical",
     "information"
    ],
    "how": "皮膚に接触する際に冷たくないように、ゴムのリングが金属製の円形部を囲んでいるものが多い",
    "source": "https://ja.wikipedia.org/wiki/聴診器",
    "aspect": "入り口"
   },
   {
    "term": "鷹狩",
    "domains": [
     "nature",
     "rule"
    ],
    "how": "獲物の減少を防ぐため、一般の出入りを制限する禁猟区が設けられた",
    "source": "https://ja.wikipedia.org/wiki/鷹狩",
    "aspect": "境界"
   },
   {
    "term": "ICカード乗車券",
    "domains": [
     "system",
     "rule"
    ],
    "how": "不正乗車を防ぐため、入場処理と出場処理を交互に行わなければ改札機を通過できなくしている",
    "source": "https://ja.wikipedia.org/wiki/ICカード乗車券",
    "aspect": "順番"
   },
   {
    "term": "トイレ",
    "domains": [
     "daily",
     "space"
    ],
    "how": "ドアも完全に視線を遮るものではなく、足の部分は外部から見える形式のものが多い",
    "source": "https://ja.wikipedia.org/wiki/トイレ",
    "aspect": "見た目"
   },
   {
    "term": "トランプ",
    "domains": [
     "play",
     "structure"
    ],
    "how": "上下逆に持ったときにひっくり返す手間を省くため、絵札には上下に2つの半身像が描かれていることが多い",
    "source": "https://ja.wikipedia.org/wiki/トランプ",
    "aspect": "手数"
   },
   {
    "term": "歌舞伎",
    "domains": [
     "culture",
     "space"
    ],
    "how": "手前側と向こう側に2つの場面の装置を仕込んでおき、回転させることによって素早く場面転換ができる",
    "source": "https://ja.wikipedia.org/wiki/歌舞伎",
    "aspect": "待ち時間"
   }
  ]
 },
 "moods": [
  "静穏",
  "挑発",
  "郷愁",
  "実務",
  "夢想",
  "逆説"
 ],
 "people": {
  "endings": [
   "者",
   "客",
   "員",
   "師",
   "学生",
   "受講生",
   "生徒",
   "先生",
   "担当",
   "家族",
   "友人",
   "友だち",
   "友達",
   "新人",
   "個人",
   "本人",
   "他人",
   "職人",
   "外国人",
   "大人",
   "常連",
   "同僚",
   "上司",
   "部下",
   "子ども",
   "子供",
   "お客さん",
   "お客様",
   "患者さん",
   "ユーザー",
   "メンバー",
   "スタッフ",
   "リーダー",
   "オーナー",
   "ゲスト",
   "アルバイト"
  ],
  "except": [
   "集客",
   "接客",
   "誘客",
   "送客",
   "前者",
   "後者",
   "定員",
   "増員",
   "動員",
   "満員",
   "減員",
   "人員",
   "欠員",
   "幅員",
   "カードリーダー",
   "コードリーダー",
   "RSSリーダー"
  ]
 },
 "templates": [
  {
   "id": "swap_aspect",
   "tone": "proposal",
   "needs": [
    "material",
    "aspect",
    "operation_v",
    "probe"
   ],
   "text": "{material}の{aspect}を{operation_v}。まず{probe}。",
   "weight": 0.05
  },
  {
   "id": "borrow_from",
   "tone": "proposal",
   "needs": [
    "material",
    "concept_a",
    "aspect",
    "probe"
   ],
   "text": "{concept_a}のやり方を、{material}の{aspect}に持ち込む。{concept_how}。まず{probe}。",
   "weight": 3
  },
  {
   "id": "move_aspect",
   "tone": "proposal",
   "needs": [
    "material",
    "aspect",
    "move",
    "probe"
   ],
   "text": "{material}の{aspect}を変える。{move}。まず{probe}。"
  },
  {
   "id": "mechanism_transfer",
   "tone": "proposal",
   "needs": [
    "material",
    "mechanism",
    "probe"
   ],
   "text": "{mechanism_how}（{mechanism}）。{material}の{mechanism_aspect}で同じことをするなら、何が要るか。まず{probe}。"
  },
  {
   "id": "news_link",
   "tone": "question",
   "needs": [
    "material",
    "finding",
    "aspect",
    "probe"
   ],
   "text": "「{finding}」という話がある。こちらの{material}の{aspect}は、今のままでよいか。まず{probe}。"
  },
  {
   "id": "news_move",
   "tone": "proposal",
   "needs": [
    "material",
    "finding",
    "aspect",
    "move"
   ],
   "text": "「{finding}」という話がある。これを機に、こちらの{material}の{aspect}を変える。{move}。"
  },
  {
   "id": "news_borrow",
   "tone": "proposal",
   "needs": [
    "material",
    "finding",
    "concept_a",
    "aspect"
   ],
   "text": "「{finding}」という話がある。こちらの{material}の{aspect}には、{concept_a}のやり方を持ち込む。{concept_how}。",
   "weight": 2
  },
  {
   "id": "constrained_rebuild",
   "tone": "proposal",
   "needs": [
    "material",
    "constraint",
    "aspect",
    "move"
   ],
   "text": "{material}の{aspect}を、{constraint}考え直す。たとえば、{move}。"
  },
  {
   "id": "remove_and_see",
   "tone": "proposal",
   "needs": [
    "material",
    "aspect"
   ],
   "text": "{material}から{aspect}を丸ごと取り除く。困る人がいれば、そこが本体。",
   "weight": 2,
   "aspects": [
    "待ち時間",
    "名前",
    "例外の扱い",
    "手数",
    "入り口",
    "一番よく使う部分",
    "一番お金がかかっている部分",
    "一番遅いところ",
    "説明が一番長くなる部分",
    "やり直しのきかない部分"
   ]
  },
  {
   "id": "exaggerate",
   "tone": "proposal",
   "needs": [
    "material",
    "aspect",
    "operation"
   ],
   "text": "{material}の{aspect}だけを極端にする。{operation}くらいまで。",
   "weight": 0.05
  },
  {
   "id": "for_one_person",
   "tone": "proposal",
   "needs": [
    "material",
    "aspect",
    "move"
   ],
   "text": "いちばんよく使う一人のためだけに、{material}の{aspect}を変える。たとえば、{move}。",
   "aspects": [
    "順番",
    "頻度",
    "入り口",
    "終わり方",
    "初期状態",
    "名前",
    "単位",
    "見た目",
    "手数",
    "例外の扱い"
   ]
  },
  {
   "id": "question_aspect",
   "tone": "question",
   "needs": [
    "material",
    "aspect",
    "provocation"
   ],
   "text": "{material}の{aspect}について——{provocation}。",
   "weight": 0.05
  },
  {
   "id": "question_assumption",
   "tone": "question",
   "needs": [
    "material",
    "aspect",
    "probe"
   ],
   "text": "{material}の{aspect}は、なぜ今の形なのか。まず{probe}。"
  },
  {
   "id": "question_clause",
   "tone": "question",
   "needs": [
    "material",
    "aspect_q"
   ],
   "text": "{material}について、{aspect_q}。いま答えられるか。",
   "weight": 0.2
  },
  {
   "id": "question_clause_probe",
   "tone": "question",
   "needs": [
    "material",
    "aspect_q",
    "probe"
   ],
   "text": "{material}で{aspect_q}。まず{probe}。",
   "weight": 2
  },
  {
   "id": "question_absence",
   "tone": "question",
   "needs": [
    "material",
    "concept_a",
    "aspect"
   ],
   "text": "{concept_how}（{concept_a}）。{material}の{aspect}に、これに当たるものはあるか。",
   "weight": 0.5
  },
  {
   "id": "question_constrained",
   "tone": "question",
   "needs": [
    "material",
    "constraint",
    "provocation"
   ],
   "text": "{constraint}{material}を扱うとする。{provocation}。",
   "weight": 0.05
  },
  {
   "id": "bare_collision",
   "tone": "proposal",
   "needs": [
    "concept_a",
    "concept_b",
    "aspect",
    "probe"
   ],
   "text": "{concept_a}のやり方を、{concept_b}の{aspect}に持ち込む。{concept_how}。まず{probe}。"
  },
  {
   "id": "bare_move",
   "tone": "proposal",
   "needs": [
    "concept_a",
    "aspect",
    "move"
   ],
   "text": "{concept_a}の{aspect}を変えるとしたら。{move}。"
  },
  {
   "id": "bare_swap",
   "tone": "proposal",
   "needs": [
    "concept_a",
    "aspect",
    "operation_v",
    "probe"
   ],
   "text": "{concept_a}の{aspect}を{operation_v}。何が変わるか。まず{probe}。"
  },
  {
   "id": "bare_constrained",
   "tone": "question",
   "needs": [
    "concept_a",
    "constraint",
    "aspect"
   ],
   "text": "{constraint}{concept_a}を作り直すとしたら、{aspect}はどうなるか。"
  },
  {
   "id": "bare_question",
   "tone": "question",
   "needs": [
    "concept_a",
    "aspect",
    "provocation"
   ],
   "text": "{concept_a}の{aspect}について——{provocation}。"
  }
 ]
};
