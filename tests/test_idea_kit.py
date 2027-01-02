"""自作ツールの中に入れる Python 版の部品（`extension/python/idea_kit`）。

**IDEAMAN 本体にも、PyYAML にも頼らないこと**を、本当に読めない状態で確かめる。
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ideaman import connect

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "extension" / "python"
sys.path.insert(0, str(KIT))

from idea_kit import Ideas, connectors, keywords, parse_feed  # noqa: E402
from idea_kit.engine import combine, render  # noqa: E402

RSS = (
    "<rss><channel><item><title>通知を一日一回にまとめたら解約が減った</title>"
    "<link>https://example.com/a</link><description>&lt;p&gt;まとめて送る。&lt;/p&gt;</description></item>"
    "<item><title>駅ビルが来春に開業する予定です</title><link>https://example.com/b</link></item>"
    "</channel></rss>"
).encode()


#: 「直す」段の答え。案に合わせて、根拠と最初の一手も書き直してくる。
REVISED = (
    "弱いところ: 続かない\n"
    "直した案: 通知を一日一回にまとめ、件数を件名に出す。\n"
    "根拠: 件数が分かれば開かずに済む\n"
    "最初の一手: 昨日の通知の件数を 1 日ぶん数える"
)


def fake_local(prompts):
    def llm(system, prompt):
        prompts.append(prompt)
        if "番号だけ" in prompt:
            return "1"
        if "直した案" in prompt:
            return REVISED
        return (
            f"案: 通知を一日一回の便にまとめる（{len(prompts)}）\n"
            "根拠: 外の話\n最初の一手: まず通知の記録を数える"
        )

    return llm


def test_it_needs_nothing_but_the_standard_library(tmp_path):
    script = textwrap.dedent(
        """
        import sys
        class Block:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in ("yaml", "ideaman", "fastapi", "pydantic", "mcp"):
                    raise ImportError(name)
        sys.meta_path.insert(0, Block())
        sys.path.insert(0, sys.argv[1])
        from idea_kit import Ideas
        x = Ideas(sys.argv[2])
        x.set_theme("予約", ["通知"])
        print(x.next()["text"])
        """
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", script, str(KIT), str(tmp_path / "s.json")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip()


def test_the_kit_carries_the_current_lexicon():
    carried = json.loads((KIT / "idea_kit" / "lexicon.json").read_text(encoding="utf-8"))
    assert carried == connect.export_lexicon(with_findings=True), (
        "idea_kit の語彙が古い: ideaman export --with-findings "
        "--out extension/python/idea_kit/lexicon.json"
    )


def test_3000_sentences_are_not_broken():
    findings = [
        {"material": "通知", "title": "通知をまとめたら解約が減った話", "url": "https://e.com/a"}
    ]
    for seed in range(3000):
        for materials in (["通知", "在庫"], []):
            s = combine(materials, findings if materials else [], seed=seed)
            text = render(s)
            assert "{" not in text and "通知と通知" not in text, text
            assert text.count("「") == text.count("」"), text


def test_the_whole_use_inside_a_tool(tmp_path):
    ideas = Ideas(tmp_path / "state.json", fetch=lambda url: RSS)
    ideas.set_theme("予約", ["通知", "在庫"])
    assert 1 <= len(ideas.learn_from(["notifyQueue.flush() notifyQueue 予約枠 予約枠"])) <= 3
    assert ideas.refresh(["https://example.com/feed"]) == {"read": 2, "kept": 1, "errors": []}
    idea = ideas.next()
    assert idea["text"] and idea["about"]["theme"] == "予約"
    ideas.rate(idea["id"], 1)
    again = Ideas(tmp_path / "state.json")  # 作り直しても続きから
    assert again.theme["materials"][:2] == ["通知", "在庫"]


def test_offline_keeps_working_with_what_was_kept(tmp_path):
    def offline(url):
        raise OSError("外に出られない")

    ideas = Ideas(tmp_path / "s.json", fetch=lambda url: RSS)
    ideas.set_theme("予約", ["通知"])
    ideas.refresh(["https://example.com/feed"])
    cut = Ideas(tmp_path / "s.json", fetch=offline)
    r = cut.refresh(["https://example.com/feed", "http://example.com/plain"])
    assert r["kept"] == 0 and len(r["errors"]) == 2
    assert any(cut.next()["template_id"].startswith("news_") for _ in range(100))


def test_think_uses_the_tools_local_llm_and_hands_over_the_outside():
    prompts = []
    ideas = Ideas(complete=connectors.local(fake_local(prompts)), fetch=lambda url: RSS)
    ideas.set_theme("予約", ["通知"])
    ideas.refresh(["https://example.com/feed"])
    idea = ideas.think(drafts=3)
    assert idea["source"] == "ai" and idea["first_step"]
    assert all("https://" not in p for p in prompts)


def test_local_first_then_the_server():
    asked = []

    def local_down(system, prompt):
        asked.append("local")
        raise RuntimeError("落ちた")

    def server(system, prompt):
        asked.append("server")
        return "サーバーの答え"

    ai = connectors.first(connectors.local(local_down), server)
    assert ai("s", "p") == "サーバーの答え" and asked == ["local", "server"]
    asked.clear()
    ai = connectors.first(connectors.local(lambda s, p: "手元の答え"), server)
    assert ai("s", "p") == "手元の答え" and asked == []
    assert connectors.first(None, None) is None


def test_the_server_connector_needs_the_same_key_name(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("IDEAMAN_ANTHROPIC_API_KEY", raising=False)
    assert connectors.anthropic() is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    assert connectors.anthropic() is not None
    with pytest.raises(ValueError):
        connectors._post("http://api.example.com/x", {}, {}, 1)


def test_parse_feed_and_keywords():
    items = parse_feed(RSS.decode())
    assert items[0]["summary"] == "まとめて送る。"
    words = keywords(["fetchUserProfile() fetchUserProfile() 予約枠 予約枠"])
    assert {"fetch", "user", "profile", "予約枠"} <= set(words)


def test_vendor_copies_only_the_kit(tmp_path):
    for lang, probe in (("py", "kit.py"), ("ts", "ideas.ts")):
        tool = tmp_path / lang
        tool.mkdir()
        done = subprocess.run(
            ["node", str(ROOT / "extension" / "scripts" / "vendor.mjs"), str(tool), "--lang", lang],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        assert done.returncode == 0, done.stderr
        out = tool / "vendor" / "idea_kit"
        assert (out / probe).exists() and (out / "VERSION").exists()
        assert not list(out.rglob("__pycache__")) and not list(out.rglob("*.test.ts"))


def test_stock_is_kept_and_rebuilt_on_every_start(tmp_path):
    from idea_kit.kit import STOCK

    path = tmp_path / "s.json"
    a = Ideas(path)
    a.set_theme("予約", ["通知", "在庫", "締切"])
    first = a.list()
    assert len(first) == STOCK and len({i["id"] for i in first}) == STOCK
    b = Ideas(path)  # 次の起動
    r = b.start()
    assert r["withdrawn"] == STOCK and r["stock"] == STOCK
    assert not {i["id"] for i in b.list()} & {i["id"] for i in first}


def test_chosen_rejected_stale_and_ignored_ideas_leave_the_stock():
    from idea_kit.kit import MAX_SHOWN, STALE_HOURS, STOCK

    clock = [1_800_000_000.0]
    ideas = Ideas(now=lambda: clock[0])
    ideas.set_theme("予約", ["通知", "在庫"])
    listed = ideas.list()
    assert ideas.choose(listed[0]["id"])["id"] == listed[0]["id"]
    ideas.rate(listed[1]["id"], -1)
    after = {i["id"] for i in ideas.list()}
    assert len(after) == STOCK and not after & {listed[0]["id"], listed[1]["id"]}
    with pytest.raises(KeyError):
        ideas.choose(listed[1]["id"])

    for _ in range(MAX_SHOWN - 1):  # after で 1 回見せている
        ideas.list()
    assert not {i["id"] for i in ideas.list()} & after  # 何度見せても選ばれない案は下げる

    kept = {i["id"] for i in ideas.list()}
    clock[0] += (STALE_HOURS + 1) * 3600
    assert ideas.fill() >= 1
    assert not {i["id"] for i in ideas.list()} & kept


def test_freshness_reread_rebuild_and_old_findings(tmp_path):
    from idea_kit.kit import FINDING_HOURS, REFRESH_MINUTES, STALE_HOURS

    clock = [1_800_000_000.0]
    feed = [RSS]
    reads = []

    def fetch(url):
        reads.append(url)
        return feed[0]

    ideas = Ideas(fetch=fetch, now=lambda: clock[0])
    ideas.set_theme("予約", ["通知", "締切"])
    ideas.start(["https://example.com/feed"])
    before = {i["id"] for i in ideas.list()}
    clock[0] += (REFRESH_MINUTES - 1) * 60
    ideas.tick(["https://example.com/feed"])
    assert len(reads) == 1  # 間をあけずには読まない
    feed[0] = (
        "<feed><entry><title>締切を前倒しにした開発チームの話</title>"
        '<link href="https://example.com/d"/></entry></feed>'
    ).encode()
    clock[0] += 2 * 60
    r = ideas.tick(["https://example.com/feed"])
    assert len(reads) == 2 and r["refreshed"]["kept"] == 1
    assert not {i["id"] for i in ideas.list()} & before  # 新しい話で作り直した
    assert STALE_HOURS <= 3
    clock[0] += (FINDING_HOURS + 1) * 3600
    ideas.fill()
    assert not any(ideas.next()["template_id"].startswith("news_") for _ in range(60))


def test_stock_is_topped_up_after_any_choice_or_rejection(tmp_path):
    """採用でも不採用でも、減ったらすぐ作り足す（どの操作のあとも本数は同じ）。"""
    from idea_kit.kit import STOCK

    path = tmp_path / "s.json"
    ideas = Ideas(path)
    ideas.set_theme("予約", ["通知", "在庫", "締切"])
    ideas.start()

    def count():
        return len(json.loads(path.read_text(encoding="utf-8"))["stock"])

    assert count() == STOCK
    for i in range(20):
        a, b = ideas.list()[:2]
        if i % 3 == 0:
            ideas.choose(a["id"])
        elif i % 3 == 1:
            ideas.rate(b["id"], -1)
        else:
            ideas.next()
        assert count() == STOCK, f"{i} 回目のあとに減ったまま"


def test_vendor_can_ship_the_lexicon_as_json_or_drop_words(tmp_path):
    """写す先がソースの語を数える検査を持っているとき用（AdaptiveAIStudio で実際に落ちた）。"""
    script = str(ROOT / "extension" / "scripts" / "vendor.mjs")
    tool = tmp_path / "ts"
    tool.mkdir()
    done = subprocess.run(
        ["node", script, str(tool), "--lang", "ts", "--data", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    out = tool / "vendor" / "idea_kit"
    carried = json.loads((out / "lexicon.json").read_text(encoding="utf-8"))
    assert carried == connect.export_lexicon(with_findings=True)
    assert "地図" not in (out / "lexicon-data.ts").read_text(encoding="utf-8")
    run = subprocess.run(
        [
            "node",
            "--experimental-strip-types",
            "--no-warnings",
            "-e",
            "import(process.argv[1]).then(async m => { const x = new m.Ideas();"
            " x.setTheme('t', ['通知']); console.log((await x.next()).text); })",
            str(out / "index.ts"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0 and run.stdout.strip(), run.stderr

    tool = tmp_path / "py"
    tool.mkdir()
    done = subprocess.run(
        ["node", script, str(tool), "--lang", "py", "--drop-words", "地図,印"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    text = (tool / "vendor" / "idea_kit" / "lexicon.json").read_text(encoding="utf-8")
    assert "地図" not in text and "印" not in text


def test_a_falling_server_is_skipped():
    def down(system, prompt):
        raise RuntimeError("落ちた")

    assert connectors.first(down, lambda system, prompt: "答え")("s", "p") == "答え"


def test_the_news_is_read_the_same_way_as_in_ideaman():
    """外の話の側面と、人かどうかの読み方が、本体と同じであること。"""
    from idea_kit import engine

    from ideaman.engine.combinator import read_aspects
    from ideaman.engine.lexicon import default_lexicon

    lex, core = engine.lexicon(), default_lexicon()
    for material, title, summary in (
        ("通知", "通信障害で通知が届かない", ""),
        ("参加者", "参加者の録音の保存を禁止", ""),
        ("通知", "ある会社の話", "手数料を値上げした"),
        ("集客", "集客のデザイン刷新", ""),
        ("通知", "ある会社の話", ""),
        ("病院の待ち時間", "病院の待ち時間、混雑で最長に", ""),
    ):
        mine = engine.read_aspects(lex, {"material": material, "title": title, "summary": summary})
        assert mine == read_aspects(core, (material, title, "", summary)), title


def test_the_rules_hold_in_the_kit_too():
    """本体と同じ: 材料に入っている側面を重ねない、話が違えば別の案、空の欄を埋めない。"""
    from idea_kit import engine
    from idea_kit.think import parse_expansion

    signs = {}
    for title in ("レジのシステム障害で現金のみ", "レジの不具合で二重決済"):
        made = [
            combine(["レジ"], [{"material": "レジ", "title": title}], seed=n) for n in range(600)
        ]
        signs[title] = {engine.signature(s) for s in made if "finding" in s["slots"]}
    a, b = signs.values()
    assert a and b and not a & b
    for seed in range(1500):
        slots = combine(["待ち時間"], [], seed=seed)["slots"]
        assert "待ち時間" not in (slots.get("aspect"), slots.get("mechanism_aspect")), slots
    assert parse_expansion("案: x\n根拠:\n最初の一手: y") is None
