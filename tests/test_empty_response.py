"""空応答の決まり（朝配信の締め切り対策）の試験。

ローカル LLM は空応答を返すことがある。思考型の模型が上限の文字数を
全部思考に使い、本文が空で返るのが主因。空への扱いが経路ごとに
バラバラだと、頼み直しが重なって配信枠が吹き飛ぶ（2026-12-02 朝は
仕上げが時間切れで型文が届き、採取と圧縮にも時間がかかった）。

ここで見るのは共通の決まり:

- 空の判定は `llm.is_empty` に一本化されている
- `llm.complete_bounded` は空なら思考を切って短く頼み直し、上限で止まる
- 1 回の要求には時間の上限が付き、バックエンドまで届く
- 仕上げは空・時間切れでも頼み直し、それでも磨けないときは
  同じ連鎖の別のアイデアと入れ替える（型文のまま出さない）
- 圧縮は空を理由付きで 1 回だけ直させ、採取全体では時間の予算で止まる

ネットワークにも実モデルにも出ない。文章を頼む関数は差し替える。
"""

from __future__ import annotations

import json
import random
import time

from ideaman import llm, runner, service, sources
from ideaman.engine import refiner
from ideaman.engine.combinator import combine

# ---------------------------------------------------------------------------
# 空の判定
# ---------------------------------------------------------------------------


def test_is_empty_covers_none_blank_and_tiny():
    assert llm.is_empty(None)
    assert llm.is_empty("")
    assert llm.is_empty("   \n ")
    assert llm.is_empty("あ")  # 1 字は文章として使えない
    assert not llm.is_empty("あい")
    assert not llm.is_empty("整えた文です")


# ---------------------------------------------------------------------------
# 制限付きの頼み方（complete_bounded）
# ---------------------------------------------------------------------------


def _scripted_complete(monkeypatch, replies):
    """呼ばれるたびに次の返事を返す偽の complete と、頼み方の控え。"""
    calls = []

    def complete(system, prompt, *, max_tokens, thinking, timeout=None):
        calls.append(
            {"max_tokens": max_tokens, "thinking": thinking, "timeout": timeout}
        )
        return replies[min(len(calls) - 1, len(replies) - 1)]

    monkeypatch.setattr(llm, "complete", complete)
    return calls


def test_bounded_retries_shorter_without_thinking(monkeypatch):
    calls = _scripted_complete(monkeypatch, [None, "整えた文"])
    text = llm.complete_bounded("s", "p", max_tokens=512, timeout=30.0)
    assert text == "整えた文"
    assert len(calls) == 2
    # 頼み直しは思考を切り、量を半分にし、時間の上限を引き継ぐ
    assert calls[1]["thinking"] == "disabled"
    assert calls[1]["max_tokens"] == 256
    assert calls[1]["timeout"] == 30.0


def test_bounded_treats_a_blank_reply_as_empty(monkeypatch):
    calls = _scripted_complete(monkeypatch, ["  ", "本文"])
    assert llm.complete_bounded("s", "p") == "本文"
    assert len(calls) == 2


def test_bounded_gives_up_at_the_cap(monkeypatch):
    calls = _scripted_complete(monkeypatch, [None])
    assert llm.complete_bounded("s", "p", tries=3) is None
    assert len(calls) == 3  # 上限で止まる。無制限に重ねない


def test_bounded_does_not_retry_a_good_reply(monkeypatch):
    calls = _scripted_complete(monkeypatch, ["一発で返った文"])
    assert llm.complete_bounded("s", "p") == "一発で返った文"
    assert len(calls) == 1


def test_timeout_is_not_passed_to_a_backend_that_does_not_take_it(monkeypatch):
    """`timeout` を知らない形のバックエンドには渡さない（TypeError にしない）。"""
    saved = dict(llm.BACKENDS)

    def old_shape_complete(system, prompt, *, max_tokens, thinking):
        return "古い形でも返せる"

    llm.BACKENDS.clear()
    llm.BACKENDS["old"] = {"available": lambda: True, "complete": old_shape_complete}
    monkeypatch.setattr(llm, "_order", lambda: ["old"])
    try:
        assert llm.complete("s", "p", timeout=5.0) == "古い形でも返せる"
    finally:
        llm.BACKENDS.clear()
        llm.BACKENDS.update(saved)


# ---------------------------------------------------------------------------
# 時間の上限がバックエンドまで届く
# ---------------------------------------------------------------------------


class _FakeServer:
    base_url = "http://127.0.0.1:18123"

    def ensure_started(self) -> bool:
        return True


def test_runner_passes_the_timeout_to_the_request(tmp_path):
    seen = []

    def request(method, url, body, timeout):
        seen.append(timeout)
        return json.dumps(
            {"choices": [{"message": {"content": "答え"}}]}
        ).encode("utf-8")

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf", server=_FakeServer(), request=request
    )
    assert local.complete("s", "p", timeout=42.0) == "答え"
    assert seen == [42.0]


def test_runner_keeps_the_default_timeout_without_one(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAMAN_RUNNER_TIMEOUT", "77")
    seen = []

    def request(method, url, body, timeout):
        seen.append(timeout)
        return json.dumps(
            {"choices": [{"message": {"content": "答え"}}]}
        ).encode("utf-8")

    local = runner.LocalRunner(
        model_file=tmp_path / "model.gguf", server=_FakeServer(), request=request
    )
    assert local.complete("s", "p") == "答え"
    assert seen == [77.0]


# ---------------------------------------------------------------------------
# 仕上げ（A: 空返りと代替）
# ---------------------------------------------------------------------------


class _Seed:
    tone = "proposal"
    mood = "実務"

    def __init__(self) -> None:
        self.slots = {"material": "通知"}


ORIGINAL = "通知の待ち時間を半分に削る。まず15分だけ試して捨てる。"
POLISHED = "通知の待ち時間を半分に削る。まず15分だけ試そう。"


def test_refine_recovers_from_an_empty_first_reply(monkeypatch):
    """1 回目が空（時間切れ含む）でも、頼み直して磨ければ llm になる。"""
    _scripted_complete(monkeypatch, [None, POLISHED])
    text, source = refiner.refine(_Seed(), ORIGINAL)
    assert (text, source) == (POLISHED, "llm")


def test_refine_falls_back_to_engine_when_all_empty(monkeypatch):
    _scripted_complete(monkeypatch, [None])
    text, source = refiner.refine(_Seed(), ORIGINAL)
    assert (text, source) == (ORIGINAL, "engine")


def _chain(store, texts):
    ideas = []
    parent = None
    for i, text in enumerate(texts):
        idea = store.save(
            combine(seed=200 + i),
            text,
            "engine",
            parent_id=parent.id if parent else None,
            chain_id=parent.chain_id if parent else None,
            mode="associate" if parent else "wander",
        )
        ideas.append(idea)
        parent = idea
    return ideas


def test_close_chain_swaps_in_a_polishable_idea(store, monkeypatch):
    """選ばれたものが磨けないとき、同じ連鎖の残りから磨けるものを
    選び直す。型文のまま「選ばれたもの」として出さない。"""
    chain = _chain(store, [f"考え{i}" for i in range(5)])
    seen_texts = []

    def fake_refine(seed, text):
        seen_texts.append(text)
        if len(seen_texts) <= 2:
            return text, "engine"  # 最初の 2 件（＝選ばれたもの）は磨けない
        return f"{text}（磨いた）", "llm"

    monkeypatch.setattr(service, "refine", fake_refine)
    delivered = service._close_chain(store, chain[0].id, use_llm=True)

    assert len(delivered) == 2
    assert all(idea.source == "llm" for idea in delivered)
    # 磨けなかった 2 件は kept に戻り、捨てられていない
    first_two = seen_texts[:2]
    for idea in chain:
        current = store.get(idea.id)
        if current.text in first_two:
            assert current.verdict == "kept"


def test_close_chain_keeps_the_original_when_nothing_polishes(store, monkeypatch):
    """代替まで磨けなければ、素のまま返す（正直な劣化）。"""
    chain = _chain(store, [f"考え{i}" for i in range(5)])
    monkeypatch.setattr(service, "refine", lambda seed, text: (text, "engine"))
    delivered = service._close_chain(store, chain[0].id, use_llm=True)
    assert len(delivered) == 2
    assert all(idea.source == "engine" for idea in delivered)


# ---------------------------------------------------------------------------
# 選別（生成経路の残りの呼び出しにも上限が付く）
# ---------------------------------------------------------------------------


def test_llm_pick_recovers_from_an_empty_first_reply(store, monkeypatch):
    """選別の 1 回目が空でも、頼み直して返れば LLM の選別が使われる。"""
    from ideaman import curator

    chain = _chain(store, [f"考え{i}" for i in range(5)])
    _scripted_complete(monkeypatch, [None, "1,2"])
    chosen = curator.curate(store, chain, use_llm=True)
    assert [idea.id for idea in chosen] == [chain[0].id, chain[1].id]


# ---------------------------------------------------------------------------
# 圧縮（B: 空の扱いと全体の予算）
# ---------------------------------------------------------------------------

GOOD = "画像の分類では、特徴を混ぜる代わりに、領域ごとに分けてから重みを割り当てる"


def _complete_returning(replies):
    calls = []

    def complete(system, prompt, *, max_tokens, thinking):
        calls.append(prompt)
        return replies[min(len(calls) - 1, len(replies) - 1)]

    return complete, calls


def test_compress_retries_once_on_an_empty_reply():
    complete, calls = _complete_returning([None, GOOD])
    made = sources.compress_mechanism(
        "題", "Some English abstract.", "https://example.com/1", complete=complete
    )
    assert made is not None
    assert made.how == GOOD
    assert len(calls) == 2
    assert "返事が空だった" in calls[1]


def test_compress_gives_up_after_the_cap_on_empty_replies():
    complete, calls = _complete_returning([None])
    made = sources.compress_mechanism(
        "題", "Some English abstract.", "https://example.com/1", complete=complete
    )
    assert made is None
    assert len(calls) == 2  # 試行回数の上限は空でも変えない


class _FakeFeed:
    name = "fake"

    def __init__(self, items):
        self._items = items

    def items(self):
        return list(self._items)


ABSTRACT = (
    "We propose a new method for image classification. "
    "The method improves accuracy on several benchmarks by a large margin. "
    "Experiments show that it works well in practice."
)


def _items(n):
    return [
        sources.FeedItem(
            title=f"Paper {i}", text=ABSTRACT, link=f"https://example.com/{i}"
        )
        for i in range(n)
    ]


def test_collect_feed_stops_compressing_when_the_budget_is_spent(tmp_path):
    calls = []

    def slow_compress(title, text, source):
        calls.append(title)
        time.sleep(0.2)
        return None

    result = sources.collect_feed(
        3,
        feeds=[_FakeFeed(_items(3))],
        saved=[],
        visited_path=tmp_path / "visited.txt",
        rng=random.Random(0),
        compress=slow_compress,
        compress_budget=0.1,
    )
    # 1 件目で予算を超えるので、残りは圧縮を試さない。採取自体は進む
    assert len(calls) == 1
    assert result.llm_budget_exhausted
    assert any("上限" in line for line in result.report())


def test_collect_feed_with_zero_budget_never_compresses(tmp_path):
    calls = []

    def compress(title, text, source):
        calls.append(title)
        return None

    result = sources.collect_feed(
        2,
        feeds=[_FakeFeed(_items(2))],
        saved=[],
        visited_path=tmp_path / "visited.txt",
        rng=random.Random(0),
        compress=compress,
        compress_budget=0.0,
    )
    assert calls == []
    assert result.llm_budget_exhausted
