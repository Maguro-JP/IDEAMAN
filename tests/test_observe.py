"""外を見に行って、語と話を持ち帰る（`observe.py`）。"""

import json
from datetime import UTC, datetime, timedelta

import pytest

from ideaman import connect, observe, service
from ideaman import store as store_module
from ideaman.cli import main
from ideaman.engine import templates
from ideaman.engine.combinator import combine
from ideaman.engine.lexicon import default_lexicon
from ideaman.worker import Worker

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>t</title>
<item><title>通知を一日一回にまとめたら解約が減った話</title>
  <link>https://example.com/a</link><description>まとめて送る。</description></item>
<item><title>新しい駅ビルが来春に開業する</title>
  <link>https://example.com/b</link><description>関係の無い話。</description></item>
<item><title>在庫の数え方を変えた小さな店の一年</title>
  <link>http://example.com/c</link><description>https ではない。</description></item>
<item><title>締切</title>
  <link>https://example.com/d</link><description>題が短すぎる。</description></item>
<item><title>How a small API change cut support tickets</title>
  <link>https://example.com/e</link><description>about an api.</description></item>
<item><title>Venture capital flows into new markets this year</title>
  <link>https://example.com/f</link><description>capital only.</description></item>
</channel></rss>""".encode()


def fake_fetch(url):
    if "broken" in url:
        raise OSError("つながらない")
    return RSS


@pytest.fixture
def theme(store):
    t = store.add_theme("予約")
    store.add_materials(t.id, ["通知", "在庫", "締切", "api"])
    return t


def make_code(root):
    """語が 2 つ以上のファイルに出てくる、小さなコードの置き場を作る。"""
    for name in ("a.md", "b.md", "c.md"):
        (root / name).write_text(
            "予約枠 予約枠 予約枠 キャンセル キャンセル 待機列 待機列 待機列 督促 督促\n" * 4,
            encoding="utf-8",
        )
    return root


def test_only_items_that_touch_a_material_are_kept(store, theme):
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    report = observe.observe(store, fetch=fake_fetch)
    kept = {f["url"]: f["material"] for f in store.findings(theme.id)}
    assert kept == {
        "https://example.com/a": "通知",
        # 英数字の材料は語の切れ目で合わせる。capital の中の api には当たらない
        "https://example.com/e": "api",
    }
    assert len(report.found) == 2 and not report.errors


def test_the_same_item_is_not_brought_back_twice(store, theme):
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    observe.observe(store, fetch=fake_fetch)
    again = observe.observe(store, fetch=fake_fetch, force=True)
    assert again.found == [] and len(store.findings(theme.id)) == 2


def test_a_place_is_not_read_again_too_soon(store, theme):
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    start = datetime(2026, 11, 28, 3, 0, tzinfo=UTC)
    calls = []

    def counting(url):
        calls.append(url)
        return RSS

    try:
        gap = observe.REREAD_HOURS
        steps = ((0, 1), (gap * 0.25, 1), (gap * 0.9, 1), (gap, 2), (gap * 1.5, 2))
        for hours, expected in steps:
            store_module.set_clock(lambda h=hours: start + timedelta(hours=h))
            observe.observe(store, fetch=counting)
            assert len(calls) == expected, hours
    finally:
        store_module.set_clock(None)


def test_one_broken_place_does_not_stop_the_others(store, theme):
    store.add_watch(theme.id, "rss", "https://broken.example.com/feed")
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    report = observe.observe(store, fetch=fake_fetch)
    assert report.read == 2 and len(report.errors) == 1
    assert len(store.findings(theme.id)) == 2
    broken = store.watches(theme.id)[0]
    # 読めなくても時刻は進める（落ちている先を毎回叩かない）。理由は残す
    assert broken["last_read_at"] and "つながらない" in broken["last_error"]


def test_words_are_learned_a_few_at_a_time(store, theme, tmp_path):
    store.add_watch(theme.id, "dir", str(make_code(tmp_path)))
    before = set(store.materials(theme.id))
    report = observe.observe(store)
    learned = [term for _, term in report.learned]
    assert 1 <= len(learned) <= observe.LEARN_PER_READ
    assert set(store.materials(theme.id)) == before | set(learned)
    assert [row["term"] for row in store.learned(theme.id)] == learned


def test_a_word_the_user_removed_is_not_learned_again(store, theme, tmp_path):
    """人が外した語を、次に読んだとき黙って戻さない。"""
    store.add_watch(theme.id, "dir", str(make_code(tmp_path)))
    first = [term for _, term in observe.observe(store).learned]
    store.drop_materials(theme.id, first)
    for _ in range(4):
        again = [term for _, term in observe.observe(store, force=True).learned]
        assert not set(again) & set(first)
    assert not set(store.materials(theme.id)) & set(first)


def test_titles_are_made_safe_to_quote():
    raw = "  通知を\n まとめた「実験」の {結果}。 "
    assert observe.clean_title(raw) == "通知を まとめた『実験』の 結果"
    assert observe.clean_title("短い") is None
    assert observe.clean_title("長" * (observe.TITLE_MAX + 1)) is None


def test_a_finding_becomes_an_idea_about_the_material_it_touches(store, theme):
    """持ち帰った話は、それが触れている材料に当てて案になる。出典も辿れる。

    乱数で型が変わるので、何度も作って確かめる。
    """
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    observe.observe(store, fetch=fake_fetch)
    by_title = {f["title"]: f for f in store.findings(theme.id)}
    made = 0
    for _ in range(400):
        idea = service.generate_idea(store, use_llm=False)
        if not idea.template_id.startswith("news_"):
            continue
        made += 1
        about = store.idea_context(idea.id)
        finding = by_title[about["from"]]
        assert about["material"] == finding["material"], idea.text
        assert idea.reference == finding["url"]
        assert f"「{finding['title']}」" in idea.text and "{" not in idea.text
    assert made, "持ち帰った話を使う案が一度も出なかった"
    used = [f["used_count"] for f in store.findings(theme.id)]
    assert sum(used) == made and min(used) > 0  # 片方の話ばかり使っていない


def test_findings_of_a_removed_material_are_no_longer_used(store, theme):
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    observe.observe(store, fetch=fake_fetch)
    store.drop_materials(theme.id, ["通知", "api"])
    assert store.findings(theme.id) == []
    for _ in range(200):
        idea = service.generate_idea(store, use_llm=False)
        assert not idea.template_id.startswith("news_")


def test_no_sentence_is_broken_by_a_quoted_title():
    """題はよその人の文。どんな題でも、案の文が壊れないこと（3000 件走査）。"""
    lexicon = default_lexicon()
    titles = [
        "通知を一日一回にまとめたら解約が減った話",
        "How a small API change cut support tickets",
        "在庫（棚卸し）の数え方を変えた、小さな店の一年",
        "締切は誰が決めるのか？ 現場の声を聞く",
    ]
    found = [
        ("通知", observe.clean_title(t), f"https://example.com/{i}") for i, t in enumerate(titles)
    ]
    made = 0
    for seed in range(3000):
        idea_seed = combine(materials=["通知", "在庫"], seed=seed, findings=found)
        text = templates.render(idea_seed, lexicon)
        assert "{" not in text and "}" not in text and "通知と通知" not in text, text
        if idea_seed.template_id.startswith("news_"):
            made += 1
            assert text.count("「") == 1 and text.count("」") == 1, text
            assert idea_seed.slots["material"] == "通知"
    assert made > 30


def test_the_worker_looks_around_and_keeps_thinking_when_it_fails(store, theme, monkeypatch):
    seen = []
    monkeypatch.setattr(observe, "observe", lambda s, **kw: seen.append(s) or observe.Report())
    worker = Worker(store, stock=2, use_llm=False)
    worker.tick()
    assert seen == [store]

    def boom(s, **kw):
        raise RuntimeError("読みに行って落ちた")

    monkeypatch.setattr(observe, "observe", boom)
    worker.tick()  # 落ちない
    assert store.stock_count() >= 1


def test_watch_command_says_when_it_is_used_wrongly(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "w.db"))
    assert main(["watch", "--rss", "https://example.com/feed"]) == 1
    assert "どのテーマ" in capsys.readouterr().err
    assert main(["watch", "予約", "--dir", str(tmp_path / "no-such")]) == 1
    assert "ディレクトリではありません" in capsys.readouterr().err
    assert main(["watch", "予約", "--rss", "http://example.com/feed"]) == 1
    assert "https://" in capsys.readouterr().err
    assert main(["watch", "予約", "--drop", "https://example.com/none"]) == 1
    assert "覚えていません" in capsys.readouterr().err


def test_watch_command_remembers_shows_and_forgets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IDEAMAN_DB", str(tmp_path / "w.db"))
    (tmp_path / "code").mkdir()
    code = make_code(tmp_path / "code")
    assert main(["watch", "予約", "--dir", str(code), "--rss", "https://example.com/feed"]) == 0
    assert main(["watch", "予約", "--dir", str(code)]) == 0
    assert "もう覚えています" in capsys.readouterr().out
    assert main(["watch"]) == 0
    out = capsys.readouterr().out
    assert str(code.resolve()) in out and "https://example.com/feed" in out
    assert main(["watch", "予約", "--drop", str(code)]) == 0
    capsys.readouterr()
    assert main(["watch"]) == 0
    assert str(code.resolve()) not in capsys.readouterr().out


def test_the_exported_lexicon_has_no_template_the_others_cannot_fill():
    exported = connect.export_lexicon()
    assert all("finding" not in t["needs"] for t in exported["templates"])
    assert json.dumps(exported, ensure_ascii=False)


def test_new_findings_rebuild_the_stock_and_old_ones_are_not_used(store, theme):
    """新しい話が入ったら在庫を作り直す。古い話は案に使わない（鮮度）。"""
    from ideaman.store import FINDING_HOURS
    from ideaman.worker import STALE_HOURS

    assert STALE_HOURS <= 3 and observe.REREAD_HOURS <= 1
    service.prefill(store, 5, use_llm=False)
    assert store.stock_count() >= 5
    store.add_watch(theme.id, "rss", "https://example.com/feed")
    monkey = observe.observe
    try:
        observe.observe = lambda s, **kw: monkey(s, fetch=fake_fetch, **kw)
        Worker(store, stock=5, use_llm=False).look_around()
    finally:
        observe.observe = monkey
    assert store.stock_count() == 0  # 作り直すために下げた

    start = datetime.now(UTC)
    try:
        store_module.set_clock(lambda: start + timedelta(hours=FINDING_HOURS + 1))
        assert store.findings(theme.id) == []
        assert store.findings(theme.id, fresh_first=False)  # 記録には残る
    finally:
        store_module.set_clock(None)
