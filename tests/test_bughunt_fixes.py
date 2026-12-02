"""全リポジトリバグ捜し（2026-12-02）で見つけた IDEAMAN の6件の回帰試験。

各テストは報告書の該当項目に対応する。修正前は落ち、修正後は通るはず。
配置先: tests/test_bughunt_fixes.py
"""

from __future__ import annotations

from datetime import UTC, datetime
from datetime import time as dtime

import pytest
import yaml


# --- 1. mechanisms.yaml の規約違反がプールに入らない -------------------------


def _write_mechanisms(tmp_path, items):
    (tmp_path / "lexicon.yaml").write_text(
        yaml.safe_dump(
            {"aspects": [{"term": "例外の扱い", "domains": ["rule"]}]},
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    path = tmp_path / "mechanisms.yaml"
    path.write_text(
        yaml.safe_dump({"mechanisms": items}, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def test_load_mechanisms_drops_items_breaking_the_rules(tmp_path):
    """出典・側面・文の形の規約に合わない一文は、ファイルに残っていても引かない。"""
    from ideaman.engine.lexicon import load_mechanisms

    good = {
        "subject": "改札",
        "how": "改札では、通れなかった人を後ろに溜めるのではなく、脇へ出して個別に捌く",
        "source": "https://ja.wikipedia.org/wiki/改札",
        "aspect": "例外の扱い",
        "domains": ["city"],
    }
    path = _write_mechanisms(
        tmp_path,
        [
            good,
            # 出典が Wikipedia ではない（arXiv 由来の3件と同じ形）
            {**good, "subject": "論文A", "source": "https://arxiv.org/abs/2611.34942v1"},
            # 側面が語彙に無い
            {**good, "subject": "論文B", "aspect": "見分け"},
            # 文の形が抽出器を通らない
            {**good, "subject": "断片", "how": "短い"},
        ],
    )
    pool = load_mechanisms(path)
    assert [t.term for t in pool] == ["改札"]


def test_the_saved_arxiv_items_are_not_drawn():
    """既定データでも、arXiv 由来の3件がプールに入らないこと。"""
    from ideaman.engine.lexicon import load_mechanisms

    pool = load_mechanisms()
    assert pool, "仕組みのプールが空になっている"
    assert all(
        t.source.startswith("https://ja.wikipedia.org/wiki/") for t in pool
    )
    assert not any("arxiv" in t.source for t in pool)


# --- 2. combinator: 引き継ぎ語のみのプールで StopIteration -------------------


def test_combine_survives_a_pool_narrowed_to_the_carried_term():
    """プールが引き継ぎ語だけになっても例外なく作れる。

    概念プールが引き継ぎ語1語だけだと、相方を探す抽選は必ず引き継ぎ語
    自身に行き着き、旧実装の `next(...)` が StopIteration になっていた
    （分野絞りと材料の除外が重なると、実プールでも候補がここまで痩せる）。
    """
    from dataclasses import replace

    from ideaman.engine.combinator import combine
    from ideaman.engine.lexicon import Term, default_lexicon

    base = default_lexicon()
    lexicon = replace(
        base,
        pools={
            **base.pools,
            "concepts": (Term(term="通知", domains=("city",)),),
        },
    )
    pairs = 0
    for seed in range(300):
        idea = combine(
            lexicon=lexicon,
            seed=seed,
            inherit=[("concepts", "通知")],
            inherit_count=1,
        )
        if "concept_a" in idea.slots and "concept_b" in idea.slots:
            pairs += 1
    assert pairs > 0, "概念を2つ引くテンプレートが一度も選ばれていない"


# --- 3. app.stock_size: 数値でない環境変数で起動が落ちない -------------------


def test_stock_size_survives_a_non_numeric_env(monkeypatch):
    from ideaman import app, service

    monkeypatch.setenv("IDEAMAN_STOCK", "abc")
    assert app.stock_size() == service.DEFAULT_STOCK
    monkeypatch.setenv("IDEAMAN_STOCK", "3")
    assert app.stock_size() == 3
    monkeypatch.delenv("IDEAMAN_STOCK")
    assert app.stock_size() == service.DEFAULT_STOCK


# --- 4. store._forget_stock_with: LIKE パターンのエスケープ ------------------


def _save_text(store, theme_id, text):
    from ideaman.engine.combinator import combine

    seed = combine(seed=1)
    idea = store.save(seed, text, "engine", theme_id=theme_id)
    # `_forget_stock_with` の対象は「未見かつ chosen」の在庫。save の時点では
    # verdict は NULL（選別前）なので、選別済みの状態を明示して作る。
    store.conn.execute(
        "UPDATE ideas SET verdict = 'chosen' WHERE id = ?", (idea.id,)
    )
    store.conn.commit()
    return idea


def test_forget_stock_with_escapes_like_wildcards(tmp_path):
    """`%` や `_` を含む語で、意図より広い在庫が落ちないこと。"""
    from ideaman.store import Store

    store = Store(tmp_path / "like.db")
    try:
        theme = store.add_theme("t")
        hit_pct = _save_text(store, theme.id, "100%確実な方法")
        miss_pct = _save_text(store, theme.id, "100X確実な方法")
        hit_us = _save_text(store, theme.id, "a_b の話")
        miss_us = _save_text(store, theme.id, "axb の話")

        store._forget_stock_with(theme.id, "100%")
        store._forget_stock_with(theme.id, "a_b")
        store.conn.commit()

        verdicts = {
            row["id"]: row["verdict"]
            for row in store.conn.execute("SELECT id, verdict FROM ideas")
        }
        assert verdicts[hit_pct.id] == "kept"
        assert verdicts[miss_pct.id] == "chosen"
        assert verdicts[hit_us.id] == "kept"
        assert verdicts[miss_us.id] == "chosen"
    finally:
        store.close()


# --- 4b. store._record_rating: 評価が土台（初期値・補強）を消さない ----------


def _one_rated_term(store, theme_id=None):
    """評価で動く語を1つ決め、その語を含むアイデアを保存して返す。"""
    from ideaman.engine.combinator import combine

    seed = combine(seed=1)
    counts = {}
    for pool, term in seed.terms:
        counts[term] = counts.get(term, 0) + 1
    pool, term = next(
        (pool, term)
        for pool, term in seed.terms
        if pool not in seed.SIGNATURE_IGNORED_POOLS and counts[term] == 1
    )
    idea = store.save(seed, "本文", "engine", theme_id=theme_id)
    return idea, pool, term


def test_rating_does_not_erase_the_reinforced_base(tmp_path):
    """補強で育った重みが、最初の評価で初期値同然に戻らないこと。"""
    from ideaman.store import Store

    store = Store(tmp_path / "rate1.db")
    try:
        idea, pool, term = _one_rated_term(store)
        store.reinforce([(pool, term)], 2.0)
        assert store.weights()[term] == pytest.approx(2.0)

        store.rate(idea.id, 1)
        # 土台 2.0 × 評価の係数（平均 1/(1+3) → 1 + 4×0.25 = 2.0）= 4.0。
        # 旧実装は係数だけを書き直すので 2.0 になっていた。
        assert store.weights()[term] == pytest.approx(4.0)
    finally:
        store.close()


def test_ratings_accumulate_on_the_seeded_base(tmp_path):
    """初期値の土台の上で、評価が回を重ねるごとに積み上がること。"""
    from ideaman.store import Store

    store = Store(tmp_path / "rate2.db")
    try:
        idea, pool, term = _one_rated_term(store)
        store._seed_weight(pool, term, 1.5)

        store.rate(idea.id, 1)
        assert store.weights()[term] == pytest.approx(1.5 * 2.0)
        store.rate(idea.id, 1)
        # 平均 2/(2+3) = 0.4 → 係数 1 + 4×0.4 = 2.6
        assert store.weights()[term] == pytest.approx(1.5 * 2.6)
        store.rate(idea.id, -1)
        # 平均 (2-1)/(3+3) = 1/6 → 係数 1 + 4/6
        assert store.weights()[term] == pytest.approx(1.5 * (1 + 4 / 6))
    finally:
        store.close()


# --- 4c. llm: thinking が Ollama 経路にも渡る --------------------------------


class _FakeOllama:
    """偽の Ollama サーバー。/api/chat の要求を残す。"""

    def __init__(self):
        self.chat_payloads: list[dict] = []

    def __call__(self, method, url, body, timeout):
        import json as _json

        if url.endswith("/api/tags"):
            return _json.dumps({"models": [{"name": "qwen3"}]}).encode()
        if url.endswith("/api/chat"):
            self.chat_payloads.append(_json.loads(body))
            return _json.dumps({"message": {"content": "本文"}}).encode()
        raise AssertionError(url)


@pytest.fixture
def fake_ollama(monkeypatch):
    from ideaman import local_llm

    fake = _FakeOllama()
    monkeypatch.setattr(local_llm, "_default_request", fake)
    return fake


def test_ollama_receives_think_off_when_thinking_is_disabled(fake_ollama):
    """思考を切る指定が、Ollama 互換サーバーへの要求にも載ること。"""
    from ideaman import local_llm

    text = local_llm.LocalLLM().complete(
        "系", "頼み", max_tokens=64, thinking="disabled"
    )
    assert text == "本文"
    assert fake_ollama.chat_payloads[0]["think"] is False


def test_ollama_payload_is_unchanged_by_default(fake_ollama):
    """既定（思考を残す）では、従来の要求に何も足さないこと。"""
    from ideaman import local_llm

    local_llm.LocalLLM().complete("系", "頼み", max_tokens=64)
    assert "think" not in fake_ollama.chat_payloads[0]


def test_the_local_window_passes_thinking_to_the_ollama_path(
    fake_ollama, monkeypatch
):
    """窓口の local が自前ランナーで取れなかったときも、thinking が届くこと。"""
    from ideaman import llm, runner

    monkeypatch.setattr(
        runner.LocalRunner, "complete", lambda self, *a, **k: None
    )
    text = llm._local_complete("系", "頼み", max_tokens=64, thinking="disabled")
    assert text == "本文"
    assert fake_ollama.chat_payloads[0]["think"] is False


# --- 5. harvest._readable_files: 祖先ディレクトリ名で全滅しない --------------


def test_readable_files_judges_only_the_relative_parts(tmp_path):
    """走査対象が build/ の下にあっても、その中身は読めること。

    逆に、対象の中にある build/ や隠しディレクトリは今までどおり避ける。
    """
    from ideaman.harvest import _readable_files

    root = tmp_path / "build" / "proj"
    root.mkdir(parents=True)
    (root / "notes.md").write_text("材料", encoding="utf-8")
    (root / "build").mkdir()
    (root / "build" / "generated.md").write_text("生成物", encoding="utf-8")
    (root / ".hidden").mkdir()
    (root / ".hidden" / "secret.md").write_text("隠し", encoding="utf-8")

    found = _readable_files(root)
    names = [p.name for p in found]
    assert "notes.md" in names
    assert "generated.md" not in names
    assert "secret.md" not in names


# --- 6. worker.due_now: タイムゾーンを揃えて比べる ---------------------------


@pytest.mark.skipif(
    not hasattr(__import__("time"), "tzset"), reason="tzset が無い環境では固定できない"
)
def test_due_now_compares_both_sides_in_utc(monkeypatch):
    """last_sent（UTC・tz付き）と now（手元・tzなし）を同じ物差しで比べる。

    JST の例: 08:00 の枠を 07:00 に配ったことにしてはいけないし、
    08:00 の枠を配ったあとに同じ枠をもう一度配ってもいけない。
    """
    import time as time_module

    from ideaman.worker import due_now

    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time_module.tzset()
    try:
        schedule = [dtime(8, 0)]
        # 07:00 JST（= 前日 22:00 UTC）に配った。08:00 の枠はまだなので配る。
        last = datetime(2026, 8, 4, 22, 0, tzinfo=UTC)
        now = datetime(2026, 8, 5, 9, 0)  # 手元の時刻 09:00
        assert due_now(schedule, last, now)
        # 09:30 JST（= 00:30 UTC）に配った。08:00 の枠は済みなので配らない。
        last = datetime(2026, 8, 5, 0, 30, tzinfo=UTC)
        now = datetime(2026, 8, 5, 10, 0)
        assert not due_now(schedule, last, now)
    finally:
        monkeypatch.undo()
        time_module.tzset()
