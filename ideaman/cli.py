"""コマンドライン。

    python -m ideaman idea            一つ受け取る
    python -m ideaman worker          常駐して考え続ける
    python -m ideaman worker --once   1周だけ
    python -m ideaman doctor          設定を診断する
    python -m ideaman diversity       リズムの健康度を見る
    python -m ideaman chain <id>      連鎖を辿る
    python -m ideaman mechanisms <f>  文章から「仕組みの一文」を抜く
    python -m ideaman harvest         ウィキペディアから一文の候補を採る
    python -m ideaman feed            RSS と arXiv から一文の候補を採る
    python -m ideaman llm             ローカル LLM が使えるか確かめる
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import diversity, doctor, harvest, mechanism, service, sources
from .engine.lexicon import DATA_DIR
from .notify import ConsoleNotifier, QueueNotifier
from .store import Store, clean_material
from .worker import DEFAULT_STOCK, TICK_SECONDS, Worker


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def cmd_idea(args: argparse.Namespace, store: Store) -> int:
    idea = service.receive_idea(store, domain=args.domain, use_llm=not args.no_llm)
    print(f"\n  {idea.text}\n")
    if idea.reference:
        print(f"  出典: {idea.reference}")
    theme = store.theme(idea.theme_id) if idea.theme_id else None
    label = theme.name if theme else "テーマなし"
    print(f"  #{idea.id}  {label}  在庫 {store.stock_count()}")
    return 0


def cmd_worker(args: argparse.Namespace, store: Store) -> int:
    notifiers = [QueueNotifier(store, "discord")]
    if args.console:
        notifiers.append(ConsoleNotifier())

    worker = Worker(
        store,
        notifiers,
        stock=args.stock,
        use_llm=not args.no_llm,
    )
    if args.once:
        worker.tick()
        print(f"在庫 {store.stock_count()} 件")
        return 0
    try:
        worker.run(args.tick)
    except KeyboardInterrupt:
        print("\n止めました")
    return 0


def cmd_theme(args: argparse.Namespace, store: Store) -> int:
    """テーマの登録と一覧。

    テーマが無いと、システムは何について考えればいいか分からず、
    汎用の語を衝突させた警句しか作れない。ここが有益さの入口。
    """
    if args.name is None:
        # 名前なしで --add や --scan を渡されたら、一覧を出して終わってはいけない。
        # **黙って何もしないのが一番悪い。** 材料を入れたつもりの人は、
        # 出てこない理由を探すところから始めることになる。
        asked = [
            name
            for name in ("add", "drop", "scan", "note", "off", "on")
            if getattr(args, name)
        ]
        if asked:
            print(
                "どのテーマに対してかが要ります: "
                f"ideaman theme \"テーマ名\" --{asked[0]} ...",
                file=sys.stderr,
            )
            return 1
        themes = store.themes(active_only=False)
        if not themes:
            print("テーマがまだありません。\n")
            print('  ideaman theme "IDEAMANを伸ばす" --add 通知,語彙,連鎖')
            print("\n材料（あなた自身の語）を入れるほど、出てくる案が具体的になります。")
            return 0
        for theme in themes:
            mark = " " if theme.active else "×"
            materials = store.materials(theme.id)
            print(f"{mark} [{theme.id}] {theme.name}")
            if theme.note:
                print(f"      {theme.note}")
            print(f"      材料 {len(materials)}: {'、'.join(materials) or '（まだ無い）'}")
        return 0

    theme = store.add_theme(args.name, args.note)
    if args.add:
        wanted = args.add.split(",")
        added = store.add_materials(theme.id, wanted)
        print(f"材料を {added} 件足しました")
        # 黙って捨てると「入れたのに出てこない」になる。理由まで書く。
        rejected = [w.strip() for w in wanted if clean_material(w) is None]
        rejected = [w for w in rejected if w]
        if rejected:
            print(f"次は材料になりません: {'、'.join(rejected)}")
            print("  材料は**語**です。文や記号の羅列は、文中に埋め込むと壊れます。")
    if args.drop:
        dropped = store.drop_materials(theme.id, args.drop.split(","))
        print(f"材料を {dropped} 件外しました")
    if args.scan:
        found = harvest.harvest(Path(args.scan), limit=args.scan_limit)
        if not found:
            print(f"{args.scan} から材料になりそうな語が見つかりませんでした")
        else:
            for candidate in found:
                print(f"  {candidate}")
            if args.preview:
                print("\n（--preview なので登録していません）")
            else:
                added = store.add_materials(
                    theme.id,
                    [c.term for c in found],
                    weights=harvest.initial_weights(found),
                )
                print(f"\n材料を {added} 件足しました")
    if args.off:
        store.set_theme_active(theme.id, False)
        print("このテーマについては考えないようにしました")
    elif args.on:
        store.set_theme_active(theme.id, True)

    materials = store.materials(theme.id)
    print(f"[{theme.id}] {theme.name}")
    print(f"材料 {len(materials)}: {'、'.join(materials) or '（まだ無い）'}")
    if not materials:
        print("\n材料がまだありません。あなた自身の語を入れると案が具体的になります:")
        print(f'  ideaman theme "{theme.name}" --add 通知,語彙,連鎖')
    return 0


def cmd_mechanisms(args: argparse.Namespace, store: Store) -> int:
    """文章から「仕組みの一文」を抜いて見せる。

    取れ高と誤検出は**実際の文章に当てないと分からない**ので、測るための
    入口をここに置く。`-` を渡せば標準入力から読むので、取ってきた記事を
    そのまま流し込める:

        curl -s "https://.../api/rest_v1/page/html/改札" | ideaman mechanisms -
    """
    import sys

    texts: list[tuple[str, str]] = []
    for path in args.paths:
        if path == "-":
            texts.append((args.subject or "標準入力", sys.stdin.read()))
        else:
            file = Path(path)
            if not file.is_file():
                print(f"{path} が読めません", file=sys.stderr)
                return 1
            texts.append((args.subject or file.stem, file.read_text(errors="replace")))

    from collections import Counter

    sentences = found = 0
    why: Counter[str] = Counter()
    for subject, text in texts:
        pieces = mechanism.split_sentences(text)
        got = mechanism.extract(subject, text, limit=args.limit)
        sentences += len(pieces)
        found += len(got)
        for piece in pieces:
            reason = mechanism.reject_reason(piece)
            if reason:
                why[reason] += 1
        print(f"--- {subject}: 文 {len(pieces)} / 仕組み {len(got)}")
        for item in got:
            print(f"    {item.how}")

    rate = found / sentences if sentences else 0.0
    print(f"\n文 {sentences} / 仕組み {found}（{rate:.1%}）")
    print("落ちた理由（多い順）:")
    for reason, count in why.most_common():
        print(f"    {count:6d}  {reason}")
    print("\n通ったものを全部読んで、仕組みでないものが混ざっていないか見ます。")
    print("取れ高が低いときは、落ちた理由の上位が絞りすぎていないか見ます。")
    return 0


def cmd_harvest(args: argparse.Namespace, store: Store) -> int:
    """日本語版ウィキペディアから、仕組みの一文の候補を採る。

    すでに採れた記事（`mechanisms.yaml` の `source`）のリンク先を読み、
    抽出器を通った一文のうち、まだ持っていないものを YAML で出す。
    **出すのは候補で、生成には使われない。** 抽出器を通っても 2 割は仕組み
    ではないので、読んで選んだ文だけを手で `mechanisms.yaml` に足す。
    """
    import random

    import yaml

    if args.count < 1:
        print("--count は 1 以上にします", file=sys.stderr)
        return 1
    saved_path = Path(args.mechanisms) if args.mechanisms else DATA_DIR / "mechanisms.yaml"
    if not saved_path.is_file():
        print(f"{saved_path} が読めません（辿る起点の記事がここにあります）", file=sys.stderr)
        return 1
    saved = (yaml.safe_load(saved_path.read_text(encoding="utf-8")) or {}).get("mechanisms") or []
    if not any(sources.title_from_url(item.get("source", "")) for item in saved):
        print(
            f"{saved_path} にウィキペディアの記事が無いので、辿る起点がありません",
            file=sys.stderr,
        )
        return 1
    visited = Path(args.visited) if args.visited else DATA_DIR / "mechanism-visited.txt"

    result = sources.collect(
        args.count,
        wiki=sources.Wikipedia(),
        saved=saved,
        visited_path=visited,
        rng=random.Random(args.seed),
        progress=(lambda line: print(line, file=sys.stderr)) if args.verbose else None,
    )
    return _emit_candidates(result, args, "記事")


def _emit_candidates(result: sources.Harvest, args: argparse.Namespace, what: str) -> int:
    """候補の YAML と集計を出し、1 つも読めなかったら 1 を返す。"""
    document = sources.to_yaml(result.candidates)
    if args.out:
        Path(args.out).write_text(document, encoding="utf-8")
        print(f"候補を {args.out} に書きました")
        print("\n".join(result.report()))
    else:
        # 標準出力をそのまま YAML として読めるように、数字はコメントで付ける。
        print(document, end="")
        print("\n".join(f"# {line}" for line in result.report()))
    if result.articles == 0:
        # 1 つも読めなかったのに 0 を返すと、候補が無かったように見える。
        why = result.failed[0][1] if result.failed else f"読んでいない{what}が残っていない"
        print(f"{what}を 1 つも読めませんでした: {why}", file=sys.stderr)
        return 1
    return 0


def cmd_feed(args: argparse.Namespace, store: Store) -> int:
    """RSS と arXiv から、仕組みの一文の候補を採る。

    ウィキペディアの `harvest` と同じく、出すのは候補で、生成には使われ
    ない。読んで選んだ文だけを手で `mechanisms.yaml` に足す。
    """
    import random

    import yaml

    feeds: list[sources._FeedSource] = []
    for url in args.rss or []:
        feeds.append(sources.RssFeed(url))
    for query in args.arxiv or []:
        feeds.append(sources.ArxivFeed(query))
    if not feeds:
        print("--rss か --arxiv が要ります", file=sys.stderr)
        return 1
    if args.count < 1:
        print("--count は 1 以上にします", file=sys.stderr)
        return 1
    saved_path = Path(args.mechanisms) if args.mechanisms else DATA_DIR / "mechanisms.yaml"
    if not saved_path.is_file():
        print(f"{saved_path} が読めません（保存済みの一文がここにあります）", file=sys.stderr)
        return 1
    saved = (yaml.safe_load(saved_path.read_text(encoding="utf-8")) or {}).get("mechanisms") or []
    visited = Path(args.visited) if args.visited else DATA_DIR / "feed-visited.txt"

    # arXiv が 1 件も読めなかったときの代わり。話題を作るのではなく、
    # 別の本物の材料（研究の要旨が読める公開フィード）に切り替える。
    fallback_feeds: list[sources._FeedSource] = []
    if args.arxiv:
        fallback_feeds.append(sources.RssFeed(sources.SUBSTITUTE_FEED_URL))

    result = sources.collect_feed(
        args.count,
        feeds=feeds,
        saved=saved,
        visited_path=visited,
        rng=random.Random(args.seed),
        progress=(lambda line: print(line, file=sys.stderr)) if args.verbose else None,
        fallback_feeds=fallback_feeds,
    )
    return _emit_candidates(result, args, "項目")


def cmd_llm(args: argparse.Namespace, store: Store) -> int:
    """LLM が使えるか確かめる。

    選ばれた AI と、各バックエンドの状態を出す。ローカル LLM を第一に
    する `auto` のままサーバーが動いていなければ、Anthropic に回る。
    どれも使えないときは、その理由を言って 1 を返す。
    """
    from . import llm

    info = llm.status()
    print(f"使う AI: {info['provider']}")
    if info["provider"] == "off":
        print("LLM を使わない設定です。仕上げと選別はオフラインの型で行います")
        return 0
    for name, ok in info["backends"].items():
        print(f"  {name}: {'使える' if ok else '使えない'}")
    local = info["local"]
    print(f"ローカル LLM の模型: {local['model'] or '（未指定。サーバーの先頭のものを使う）'}")
    print(f"ローカル LLM の状態: {local['detail']}")
    claude = info["anthropic"]
    print(f"Claude の状態: {claude['detail']}（モデル {claude['model']}）")
    api = info["api"]
    print(f"OpenAI 互換の API の状態: {api['detail']}")
    if api["url"]:
        key = "あり" if api["key"] else "なし"
        print(f"  場所 {api['url']} / モデル {api['model'] or '（未指定）'} / 鍵 {key}")
    runner_info = info.get("runner")
    if runner_info:
        print(f"自前ランナーの状態: {runner_info['detail']}")
    if not llm.available():
        print("どの AI も使えないので、仕上げと選別はオフラインの型に落ちます")
        return 1
    return 0


def cmd_doctor(args: argparse.Namespace, store: Store) -> int:
    """設定の健康診断。

    このシステムは黙って劣化する（テーマ未登録なら警句しか出ない、DB が
    揮発する場所なら毎回記憶を失う）。どれもエラーにならないので、
    動いているように見えたまま役に立たなくなる。
    """
    result = doctor.diagnose(store)
    print(result.report())
    return 1 if result.worst == "bad" else 0


def cmd_diversity(args: argparse.Namespace, store: Store) -> int:
    print(diversity.measure(store, limit=args.limit).report())
    return 0


def cmd_chain(args: argparse.Namespace, store: Store) -> int:
    try:
        chain = store.chain(args.idea_id)
    except KeyError as exc:
        # KeyError をそのまま print すると引用符が付く（'…は存在しません'）。
        # 人に見せる文なので、中身だけ出す。
        print(exc.args[0] if exc.args else exc, file=sys.stderr)
        return 1
    for idea in chain:
        print(f"  {idea.text}")
    return 0


def cmd_watch(args: argparse.Namespace, store: Store) -> int:
    """見に行く先（コードのディレクトリ、フィード）を覚えさせる・見る・今すぐ読む。"""
    from . import observe

    wanted = [(k, v) for k in ("dir", "rss", "arxiv") for v in (getattr(args, k) or [])]
    if args.name is None:
        if wanted or args.drop:
            print(
                'どのテーマに対してかが要ります: ideaman watch "テーマ名" --dir ...',
                file=sys.stderr,
            )
            return 1
    else:
        for kind, location in wanted:
            if kind == "dir" and not Path(location).is_dir():
                print(f"{location} はディレクトリではありません", file=sys.stderr)
                return 1
            if kind == "rss" and not location.startswith("https://"):
                print(f"フィードは https:// で始まる場所にします: {location}", file=sys.stderr)
                return 1
        theme = store.add_theme(args.name)
        for kind, location in wanted:
            if kind == "dir":
                location = str(Path(location).resolve())
            added = store.add_watch(theme.id, kind, location)
            print(f"{'覚えました' if added else 'もう覚えています'}: {location}")
        for location in args.drop or []:
            dropped = store.drop_watch(theme.id, location)
            if not dropped and Path(location).exists():
                dropped = store.drop_watch(theme.id, str(Path(location).resolve()))
            if not dropped:
                print(f"{location} は覚えていません", file=sys.stderr)
                return 1
            print(f"忘れました: {location}")

    if args.now:
        for line in observe.observe(store, force=True).lines():
            print(line)
        return 0
    if args.name is not None and (wanted or args.drop):
        return 0

    themes = store.themes(active_only=False)
    if args.name is not None:
        themes = [t for t in themes if t.name == args.name]
    shown = 0
    for theme in themes:
        watches = store.watches(theme.id)
        if not watches:
            continue
        shown += 1
        print(f"[{theme.id}] {theme.name}")
        for w in watches:
            when = w["last_read_at"] or "まだ読んでいない"
            print(f"      {w['kind']:5} {w['location']}（{when}）")
            if w["last_error"]:
                print(f"            読めなかった: {w['last_error']}")
        learned = [row["term"] for row in store.learned(theme.id)]
        if learned:
            print(f"      覚えた語 {len(learned)}: {'、'.join(learned)}")
        found = store.findings(theme.id, fresh_first=False)
        if found:
            print(f"      持ち帰った話 {len(found)}:")
            for f in found[-5:]:
                print(f"            {f['title']}（{f['material']}）")
    if not shown:
        print("見に行く先がまだありません。\n")
        print('  ideaman watch "テーマ名" --dir ./src --rss https://example.com/feed.xml')
        print("\nワーカーが間をあけて読みに行き、語を覚え、材料に触れている話を持ち帰ります。")
    return 0


def cmd_mcp(args: argparse.Namespace, store: Store) -> int:
    """標準入出力で MCP として話す（追加依存なし）。相手がこれを起こす。"""
    from . import port

    return port.serve_stdio(store, sys.stdin, sys.stdout)


def cmd_connect(args: argparse.Namespace, store: Store) -> int:
    """ほかの道具から見つけられるように、登録簿に自分の口を書く。"""
    from . import connect

    if args.remove and args.url:
        print("--remove と --url は一緒に使えません", file=sys.stderr)
        return 1
    try:
        if args.remove:
            removed = connect.unregister()
            removed_aas = connect.unregister_from_aas()
            done = "消しました" if removed else "項目はありませんでした"
            print(f"登録簿: {done}（{connect.registry_path()}）")
            if removed_aas:
                print(f"AdaptiveAIStudio の設定からも消しました（{connect.aas_config_path()}）")
            return 0
        path = connect.register(store.path, args.url)
        aas = connect.register_with_aas(store.path, args.url)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    how = f"{args.url.rstrip('/')}/mcp" if args.url else " ".join(connect.mcp_command(store.path))
    print(f"登録簿に書きました: {path}")
    print(f"  相手はこれで呼びます: {how}")
    if aas:
        print(f"AdaptiveAIStudio の設定にも書きました: {aas}")
    else:
        print(
            f"AdaptiveAIStudio の設定は見つかりませんでした（{connect.aas_config_path()}）。"
            "何もしていません"
        )
    return 0


def cmd_export(args: argparse.Namespace, store: Store) -> int:
    """語彙・文型・仕組みを JSON で書き出す（Python の無い道具が読む）。"""
    from . import connect

    exported = connect.export_lexicon(with_findings=args.with_findings)
    text = json.dumps(exported, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"書き出しました: {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    # 共通フラグはサブコマンドの前後どちらに置いても効くようにする。
    # `ideaman worker --no-llm` と書けないのは地味に不便なので。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true")
    common.add_argument(
        "--no-llm",
        action="store_true",
        help="LLM 仕上げを使わない（既定でもキーが無ければ使わない）",
    )

    parser = argparse.ArgumentParser(
        prog="ideaman", description="アイデアを溜める", parents=[common]
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_idea = sub.add_parser(
        "idea", help="溜まっている考えを一つ受け取る", parents=[common]
    )
    p_idea.add_argument("--domain")
    p_idea.set_defaults(func=cmd_idea)

    p_worker = sub.add_parser("worker", help="常駐して考え続ける", parents=[common])
    p_worker.add_argument("--once", action="store_true", help="1周だけ回して終わる")
    p_worker.add_argument("--stock", type=int, default=DEFAULT_STOCK)
    p_worker.add_argument(
        "--console", action="store_true", help="配信をターミナルにも出す"
    )
    p_worker.add_argument(
        "--tick",
        type=int,
        default=TICK_SECONDS,
        help="何秒ごとに様子を見るか（既定 %(default)s）",
    )
    p_worker.set_defaults(func=cmd_worker)

    p_theme = sub.add_parser(
        "theme", help="いま取り組んでいることを登録する（有益さの入口）", parents=[common]
    )
    p_theme.add_argument("name", nargs="?", help="テーマ名。省略すると一覧")
    p_theme.add_argument("--add", help="材料をカンマ区切りで足す（例: 通知,語彙,連鎖）")
    p_theme.add_argument(
        "--drop", help="材料をカンマ区切りで外す（--scan で入った不要な語を消す）"
    )
    p_theme.add_argument(
        "--scan",
        metavar="PATH",
        help="そのディレクトリを読んで材料を自分で集める（閲覧許可を与える）",
    )
    p_theme.add_argument("--scan-limit", type=int, default=25, help="集める語の数")
    p_theme.add_argument(
        "--preview", action="store_true", help="--scan の結果を見るだけで登録しない"
    )
    p_theme.add_argument("--note", help="補足")
    p_theme.add_argument("--off", action="store_true", help="このテーマを一旦休む")
    p_theme.add_argument("--on", action="store_true", help="再開する")
    p_theme.set_defaults(func=cmd_theme)

    p_llm = sub.add_parser(
        "llm",
        help="ローカル LLM が使えるか確かめる（サーバーに問い合わせるだけ）",
        parents=[common],
    )
    p_llm.set_defaults(func=cmd_llm)

    p_doc = sub.add_parser(
        "doctor", help="設定を診断する（うまく出ないと感じたら最初にこれ）",
        parents=[common],
    )
    p_doc.set_defaults(func=cmd_doctor)

    p_mech = sub.add_parser(
        "mechanisms", help="文章から「仕組みの一文」を抜く", parents=[common]
    )
    p_mech.add_argument("paths", nargs="+", help="ファイル。`-` で標準入力")
    p_mech.add_argument("--subject", help="何の仕組みか（既定はファイル名）")
    p_mech.add_argument("--limit", type=int, default=50, help="1文書から採る上限")
    p_mech.set_defaults(func=cmd_mechanisms)

    p_harvest = sub.add_parser(
        "harvest",
        help="ウィキペディアから「仕組みの一文」の候補を採る（読んで選ぶ前の段）",
        parents=[common],
    )
    p_harvest.add_argument("--count", type=int, default=20, help="読む記事の数（既定 %(default)s）")
    p_harvest.add_argument("--out", metavar="FILE", help="候補の YAML の書き先（既定は標準出力）")
    p_harvest.add_argument(
        "--mechanisms", metavar="FILE", help="保存済みの一文（既定は同梱の mechanisms.yaml）"
    )
    p_harvest.add_argument(
        "--visited", metavar="FILE", help="読んだ題の記録（既定は同梱の mechanism-visited.txt）"
    )
    p_harvest.add_argument("--seed", type=int, help="題を選ぶ乱数の種（同じ並びで選び直すとき）")
    p_harvest.set_defaults(func=cmd_harvest)

    p_feed = sub.add_parser(
        "feed",
        help="RSS と arXiv から「仕組みの一文」の候補を採る（読んで選ぶ前の段）",
        parents=[common],
    )
    p_feed.add_argument(
        "--rss", metavar="URL", action="append", help="読む RSS / Atom フィード（繰り返し可）"
    )
    p_feed.add_argument(
        "--arxiv",
        metavar="QUERY",
        action="append",
        help="arXiv の検索条件（例: cat:cs.AI、繰り返し可）",
    )
    p_feed.add_argument("--count", type=int, default=20, help="読む項目の数（既定 %(default)s）")
    p_feed.add_argument("--out", metavar="FILE", help="候補の YAML の書き先（既定は標準出力）")
    p_feed.add_argument(
        "--mechanisms", metavar="FILE", help="保存済みの一文（既定は同梱の mechanisms.yaml）"
    )
    p_feed.add_argument(
        "--visited", metavar="FILE", help="読んだ場所の記録（既定は同梱の feed-visited.txt）"
    )
    p_feed.add_argument("--seed", type=int, help="項目を選ぶ乱数の種（同じ並びで選び直すとき）")
    p_feed.set_defaults(func=cmd_feed)

    p_div = sub.add_parser("diversity", help="リズムの健康度を見る", parents=[common])
    p_div.add_argument("--limit", type=int, default=500)
    p_div.set_defaults(func=cmd_diversity)

    p_chain = sub.add_parser("chain", help="連鎖を辿る", parents=[common])
    p_chain.add_argument("idea_id", type=int)
    p_chain.set_defaults(func=cmd_chain)

    p_watch = sub.add_parser(
        "watch", help="見に行く先（コード、フィード）を覚えさせる", parents=[common]
    )
    p_watch.add_argument("name", nargs="?", help="テーマ名（省くと一覧）")
    p_watch.add_argument("--dir", action="append", help="読むディレクトリ（語を覚える）")
    p_watch.add_argument("--rss", action="append", help="RSS / Atom の場所（https）")
    p_watch.add_argument("--arxiv", action="append", help="arXiv の検索語")
    p_watch.add_argument("--drop", action="append", help="忘れる先")
    p_watch.add_argument("--now", action="store_true", help="間をあけずに今すぐ読む")
    p_watch.set_defaults(func=cmd_watch)

    p_mcp = sub.add_parser(
        "mcp", help="MCP として話す（標準入出力。ほかの道具が起こす）", parents=[common]
    )
    p_mcp.add_argument("--db", help="保管庫の場所（省くと IDEAMAN_DB か ./ideaman.db）")
    p_mcp.set_defaults(func=cmd_mcp)

    p_connect = sub.add_parser(
        "connect", help="ほかの道具から見つけられるように登録する", parents=[common]
    )
    p_connect.add_argument(
        "--url",
        help="常駐している Web の場所（例: http://127.0.0.1:8000）。省くと相手が起こす形で登録する",
    )
    p_connect.add_argument("--remove", action="store_true", help="登録を消す")
    p_connect.set_defaults(func=cmd_connect)

    p_export = sub.add_parser(
        "export", help="語彙・文型・仕組みを JSON で書き出す", parents=[common]
    )
    p_export.add_argument("--out", help="書き出す先（省くと標準出力）")
    p_export.add_argument(
        "--with-findings",
        action="store_true",
        help="外から持ち込んだ話を使う型も入れる（話を受け取れる相手用。extension/ が使う）",
    )
    p_export.set_defaults(func=cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    from . import envfile

    envfile.load()
    args = build_parser().parse_args(argv)
    _configure_logging(args.verbose)
    store = Store(getattr(args, "db", None))
    try:
        return args.func(args, store)
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
