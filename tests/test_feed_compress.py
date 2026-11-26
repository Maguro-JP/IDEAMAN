"""フィードの LLM 圧縮（`ideaman/sources.py` の `compress_mechanism`）の試験。

ネットワークにも LLM にも出ない。文章を頼む関数は差し替えて、
圧縮した文が必ず `mechanism` の検品を通ることだけを見る。
"""

from __future__ import annotations

import random

from ideaman import mechanism, sources

#: 検品を通る一文（`mechanism.reject_reason` が None を返すことを確認済み）。
GOOD = "画像の分類では、特徴を混ぜる代わりに、領域ごとに分けてから重みを割り当てる"

#: 長すぎて落ちる文。
TOO_LONG = "あ" * 70 + "を分ける"


def _complete_returning(replies):
    """呼ばれるたびに次の返事を返す偽の complete と、頼まれた内容の控え。"""
    calls = []

    def complete(system, prompt, *, max_tokens, thinking):
        calls.append(prompt)
        return replies[min(len(calls) - 1, len(replies) - 1)]

    return complete, calls


def test_compress_returns_a_checked_mechanism():
    complete, _ = _complete_returning([GOOD])
    made = sources.compress_mechanism(
        "題", "Some English abstract.", "https://example.com/1", complete=complete
    )
    assert made is not None
    assert made.how == GOOD
    assert made.subject == "題"
    assert made.source == "https://example.com/1"


def test_compress_discards_a_sentence_that_fails_the_check():
    complete, calls = _complete_returning([TOO_LONG])
    made = sources.compress_mechanism(
        "題", "Some English abstract.", "https://example.com/1", complete=complete
    )
    assert made is None
    assert len(calls) == 2  # 1 回だけ、理由を伝えて直させる


def test_compress_retries_with_the_reject_reason():
    complete, calls = _complete_returning([TOO_LONG, GOOD])
    made = sources.compress_mechanism(
        "題", "Some English abstract.", "https://example.com/1", complete=complete
    )
    assert made is not None
    assert "長すぎる" in calls[1]


def test_compress_returns_none_when_no_reply():
    complete, _ = _complete_returning([None])
    assert (
        sources.compress_mechanism("題", "text", "src", complete=complete) is None
    )


class FakeFeed:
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


def _collect(tmp_path, compress):
    feed = FakeFeed(
        [sources.FeedItem(title="Paper", text=ABSTRACT, link="https://example.com/1")]
    )
    return sources.collect_feed(
        1,
        feeds=[feed],
        saved=[],
        visited_path=tmp_path / "visited.txt",
        rng=random.Random(0),
        compress=compress,
    )


def test_collect_feed_uses_compression_only_when_rules_find_nothing(tmp_path):
    def compress(title, text, source):
        return mechanism.Mechanism(subject=title, how=GOOD, source=source)

    result = _collect(tmp_path, compress)
    assert [c.how for c in result.candidates] == [GOOD]
    assert result.compressed == 1
    assert any("圧縮" in line for line in result.report())


def test_collect_feed_without_compression_stays_empty(tmp_path):
    result = _collect(tmp_path, lambda title, text, source: None)
    assert result.candidates == []
    assert result.compressed == 0
