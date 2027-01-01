"""Discord Bot の中身。

実際の Discord には繋げないので、偽のチャンネルを差し込んで経路を確かめる。
トークンを設定して初めて壊れているのが分かる、が一番痛い箇所なので、
組み立てだけでなく**投稿・スレッド・評価の書き戻し**まで通す。
"""

import asyncio
import sqlite3

import pytest

discord = pytest.importorskip("discord")

from ideaman import service  # noqa: E402
from ideaman.bots import discord_bot  # noqa: E402
from ideaman.store import MAX_DELIVERY_ATTEMPTS  # noqa: E402


class FakeMessage:
    def __init__(self, message_id: int) -> None:
        self.id = message_id
        self.reactions: list[str] = []
        self.thread: FakeThread | None = None

    async def add_reaction(self, emoji: str) -> None:
        self.reactions.append(emoji)

    async def create_thread(self, name: str):
        self.thread = FakeThread(name)
        return self.thread


class FakeThread:
    def __init__(self, name: str) -> None:
        self.name = name
        self.messages: list[str] = []

    async def send(self, body: str) -> None:
        self.messages.append(body)


class FakeChannel:
    def __init__(self) -> None:
        self.posted: list[FakeMessage] = []
        self._next_id = 1000

    async def send(self, text: str, nonce: str | None = None) -> FakeMessage:
        self._next_id += 1
        message = FakeMessage(self._next_id)
        message.text = text
        self.posted.append(message)
        return message


@pytest.fixture
def ready(store):
    """テーマと在庫を持ち、配信待ちが1件ある状態。"""
    theme = store.add_theme("t")
    store.add_materials(theme.id, ["通知", "語彙", "連鎖", "在庫"])
    for _ in range(60):
        service.generate_idea(store, use_llm=False)
    idea = store.take_ready()
    assert idea is not None, "在庫が作れていない"
    store.queue_delivery(idea.id, discord_bot.CHANNEL)
    return idea


def test_delivery_posts_and_records_the_message_id(store, ready, monkeypatch):
    """投稿したら、その Discord メッセージ ID で引けるようになること。

    ここが切れると 👍 を押しても評価が届かない。
    """
    channel = FakeChannel()
    bot = discord_bot.build_bot(store, 42)
    monkeypatch.setattr(bot, "get_channel", lambda _id: channel)

    asyncio.run(bot.drain_queue.coro())

    assert len(channel.posted) == 1
    message = channel.posted[0]
    assert ready.text in message.text
    assert discord_bot.UP in message.reactions
    assert discord_bot.DOWN in message.reactions

    found = store.idea_by_external_id(discord_bot.CHANNEL, str(message.id))
    assert found is not None and found.id == ready.id


def test_the_rest_of_the_chain_goes_into_a_thread(store, ready, monkeypatch):
    """表に出すのは1〜2件でも、そこに至る思考は捨てていない。"""
    channel = FakeChannel()
    bot = discord_bot.build_bot(store, 42)
    monkeypatch.setattr(bot, "get_channel", lambda _id: channel)

    asyncio.run(bot.drain_queue.coro())
    message = channel.posted[0]

    siblings = [i for i in store.chain(ready.id) if i.id != ready.id]
    if not siblings:
        pytest.skip("この連鎖には他の一手が無い")
    assert message.thread is not None
    body = message.thread.messages[0]
    assert any(i.text in body for i in siblings)
    assert ready.text not in body, "表に出した1件をスレッドにも入れている"


def test_a_failed_post_does_not_stop_the_rest(store, ready, monkeypatch):
    """1件の失敗で残りを止めないこと。失敗した1件は次の回に送り直す。"""
    second = store.take_ready()
    if second is None:
        pytest.skip("2件目の在庫が無い")
    store.queue_delivery(second.id, discord_bot.CHANNEL)

    class HalfBrokenChannel(FakeChannel):
        async def send(self, text: str, nonce: str | None = None):
            if not self.posted:
                self.posted.append(FakeMessage(-1))
                raise RuntimeError("Discord が落ちている")
            return await super().send(text)

    channel = HalfBrokenChannel()
    bot = discord_bot.build_bot(store, 42)
    monkeypatch.setattr(bot, "get_channel", lambda _id: channel)

    asyncio.run(bot.drain_queue.coro())

    # 失敗しても例外は外に出ず、2件目は投稿されている
    assert len(channel.posted) == 2
    assert [i.id for _, i in store.pending_deliveries(discord_bot.CHANNEL)] == [ready.id]


# --- 送り直し -----------------------------------------------------------
# 1回の失敗で案を捨てないこと。ただし Bot をうるさくしないため、同じ案を
# 二度届けず、溜まった分を一度に流さない。


class FlakyChannel(FakeChannel):
    """最初の `failures` 回だけ投稿に失敗する。"""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures
        self.nonces: list[str | None] = []

    async def send(self, text: str, nonce: str | None = None):
        self.nonces.append(nonce)
        if len(self.nonces) <= self.failures:
            raise RuntimeError("Discord が落ちている")
        return await super().send(text)


def _bot_on(store, channel, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    monkeypatch.setattr(bot, "get_channel", lambda _id: channel)
    return bot


def _delivery(store):
    return store.conn.execute("SELECT * FROM deliveries ORDER BY id").fetchone()


@pytest.mark.parametrize("failures", [1, MAX_DELIVERY_ATTEMPTS - 1])
def test_a_temporary_failure_is_sent_again_once(store, ready, monkeypatch, failures):
    channel = FlakyChannel(failures)
    bot = _bot_on(store, channel, monkeypatch)
    for _ in range(MAX_DELIVERY_ATTEMPTS + 3):
        asyncio.run(bot.drain_queue.coro())

    assert len(channel.posted) == 1, "届いていないか、二度届いている"
    found = store.idea_by_external_id(discord_bot.CHANNEL, str(channel.posted[0].id))
    assert found is not None and found.id == ready.id
    # 届いたのに応答だけ失われた場合、Discord 側が同じ番号で重複を弾く
    assert len(set(channel.nonces)) == 1 and channel.nonces[0]


def test_it_gives_up_after_the_limit(store, ready, monkeypatch):
    channel = FlakyChannel(10_000)
    bot = _bot_on(store, channel, monkeypatch)
    for _ in range(MAX_DELIVERY_ATTEMPTS + 3):
        asyncio.run(bot.drain_queue.coro())

    assert len(channel.nonces) == MAX_DELIVERY_ATTEMPTS
    assert _delivery(store)["state"] == "failed"


def test_a_failure_after_posting_does_not_post_again(store, ready, monkeypatch):
    """投稿は届いていて、リアクションだけ付けられなかった場合。"""

    async def broken(self, emoji):
        raise RuntimeError("リアクションの権限が無い")

    monkeypatch.setattr(FakeMessage, "add_reaction", broken)
    channel = FakeChannel()
    bot = _bot_on(store, channel, monkeypatch)
    for _ in range(3):
        asyncio.run(bot.drain_queue.coro())

    assert len(channel.posted) == 1
    assert _delivery(store)["state"] == "sent"
    # 人が自分で付けたリアクションは評価として届く
    assert store.idea_by_external_id(discord_bot.CHANNEL, str(channel.posted[0].id))


def test_a_failure_to_record_does_not_post_again(store, ready, monkeypatch):
    """投稿は届いていて、DB への記録だけ失敗した場合。記録だけやり直す。"""
    real, calls = store.mark_delivered, []

    def locked_once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "mark_delivered", locked_once)
    channel = FakeChannel()
    bot = _bot_on(store, channel, monkeypatch)
    for _ in range(3):
        asyncio.run(bot.drain_queue.coro())

    assert len(channel.posted) == 1
    assert _delivery(store)["external_id"] == str(channel.posted[0].id)
    assert channel.posted[0].reactions == [discord_bot.UP, discord_bot.DOWN]


def test_the_loop_survives_when_even_the_failure_cannot_be_recorded(
    store, ready, monkeypatch
):
    """投稿に失敗し、その記録も失敗した場合。例外が外に出るとループが止まる。"""

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    channel = FlakyChannel(1)
    bot = _bot_on(store, channel, monkeypatch)
    with monkeypatch.context() as broken:
        broken.setattr(store, "record_delivery_failure", locked)
        asyncio.run(bot.drain_queue.coro())
    asyncio.run(bot.drain_queue.coro())
    assert len(channel.posted) == 1


def test_a_backlog_is_not_poured_out_at_once(store, ready, monkeypatch):
    """落ちているあいだに溜まった分も、1回に1件ずつ出す。"""
    for _ in range(3):
        store.queue_delivery(ready.id, discord_bot.CHANNEL)
    channel = FlakyChannel(4)  # 最初の回は4件とも失敗する
    bot = _bot_on(store, channel, monkeypatch)

    counts = []
    for _ in range(6):
        asyncio.run(bot.drain_queue.coro())
        counts.append(len(channel.posted))
    assert counts == [0, 1, 2, 3, 4, 4]


def test_a_missing_channel_is_survived(store, ready, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    monkeypatch.setattr(bot, "get_channel", lambda _id: None)
    asyncio.run(bot.drain_queue.coro())
    # 配信待ちは残ったまま（消してはいけない）
    assert store.pending_deliveries(discord_bot.CHANNEL)


# --- リアクションが評価になること ---------------------------------------
# ここが切れると 👍 を押しても何も育たない。しかも Discord 側は何も
# エラーを出さないので、押している本人には分からない。


class FakePayload:
    def __init__(self, message_id, emoji, user_id=999):
        self.message_id = message_id
        self.emoji = emoji
        self.user_id = user_id


async def _post_one(store, bot, monkeypatch):
    channel = FakeChannel()
    monkeypatch.setattr(bot, "get_channel", lambda _id: channel)
    await bot.drain_queue.coro()
    return channel.posted[0]


def test_a_thumbs_up_moves_the_weights(store, ready, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    message = asyncio.run(_post_one(store, bot, monkeypatch))

    before = dict(store.weights())
    asyncio.run(
        bot.on_raw_reaction_add(FakePayload(message.id, discord_bot.UP))
    )

    after = store.weights()
    assert store.get(ready.id).score == 1
    moved = [t for t in after if after[t] != before.get(t, 1.0)]
    assert moved, "評価はついたのに重みが動いていない"


def test_a_thumbs_down_moves_them_the_other_way(store, ready, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    message = asyncio.run(_post_one(store, bot, monkeypatch))
    asyncio.run(bot.on_raw_reaction_add(FakePayload(message.id, discord_bot.DOWN)))
    assert store.get(ready.id).score == -1


def test_other_emoji_are_ignored(store, ready, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    message = asyncio.run(_post_one(store, bot, monkeypatch))
    asyncio.run(bot.on_raw_reaction_add(FakePayload(message.id, "\N{SLICE OF PIZZA}")))
    assert store.get(ready.id).score == 0


def test_a_reaction_on_an_unknown_message_is_ignored(store, ready, monkeypatch):
    bot = discord_bot.build_bot(store, 42)
    asyncio.run(_post_one(store, bot, monkeypatch))
    # 存在しないメッセージ ID。落ちずに黙って無視すること
    asyncio.run(bot.on_raw_reaction_add(FakePayload(123456789, discord_bot.UP)))
    assert store.get(ready.id).score == 0


# --- スラッシュコマンド --------------------------------------------------
# /idea は定期投稿とは別の配信経路を通る（その場で受け取って、配信記録を
# 自分で作る）。ここが切れると、リアクションを押しても評価が届かない。


def _command(bot, name):
    for command in bot.tree.get_commands():
        if command.name == name:
            return command
    raise AssertionError(f"{name} コマンドが登録されていない")


class FakeInteraction:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.deferred = False
        outer = self

        class Response:
            async def defer(self) -> None:
                outer.deferred = True

            async def send_message(self, text: str) -> None:
                outer.sent.append(text)

        class Followup:
            async def send(self, text: str, wait: bool = False):
                outer.sent.append(text)
                return FakeMessage(7777)

        self.response = Response()
        self.followup = Followup()


def test_idea_command_returns_something_and_records_it(store, ready):
    bot = discord_bot.build_bot(store, 42)
    interaction = FakeInteraction()

    asyncio.run(_command(bot, "idea").callback(interaction))

    assert interaction.deferred, "考えている間の応答を返していない"
    assert interaction.sent and interaction.sent[0].strip()

    # 押されたリアクションが評価として届く状態になっていること
    found = store.idea_by_external_id(discord_bot.CHANNEL, "7777")
    assert found is not None
    assert found.text in interaction.sent[0]


def test_stock_command_reports_the_state(store, ready):
    bot = discord_bot.build_bot(store, 42)
    interaction = FakeInteraction()
    asyncio.run(_command(bot, "stock").callback(interaction))
    text = interaction.sent[0]
    assert "溜まっている" in text
    assert "連想中" in text or "放浪中" in text
