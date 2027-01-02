"""その場で考える手順（`think.py`）。拡張機能（`extension/src/think.ts`）と同じ決まり。"""

import json
import re

from ideaman import think
from ideaman.embed import Ideaman

#: 「直す」段の答え。案に合わせて、根拠と最初の一手も書き直してくる。
REVISED = (
    "弱いところ: 続かない\n"
    "直した案: 通知を一日一回にまとめ、件数を件名に出す。\n"
    "根拠: 件数が分かれば開かずに済む\n"
    "良くなる点: 開く回数が減る\n"
    "最初の一手: 昨日の通知の件数を 1 日ぶん数える"
)


class FakeLocal:
    """小さいローカル LLM のふり。頼まれた形を見て答える。"""

    def __init__(self, broken=0, pick="2"):
        self.prompts, self.n, self.broken, self.pick = [], 0, broken, pick

    def __call__(self, system, prompt):
        self.prompts.append(prompt)
        if "番号だけ" in prompt:
            return self.pick
        if "直した案" in prompt:
            return REVISED
        self.n += 1
        if self.n <= self.broken:
            return "えーと、いい案ですね。"
        m = re.search(r"「(.+?)」についての", prompt)
        material = m.group(1) if m else "通知"
        return (
            f"主語: {material}の送り方\n"
            f"対象: {material}についての案\n"
            f"案: {material}を一日一回の便にまとめ、届く時刻を選べるようにする（{self.n}）\n"
            "根拠: 外の話でまとめて送ると解約が減った\n"
            "良くなる点: 通知の煩わしさが減り、解約が減る\n"
            f"最初の一手: まず{material}の送信記録を1週間ぶん数える"
        )


class NoSubjectLocal:
    """必須の欄（主語／対象／良くなる点）を返さない LLM のふり。"""

    def __call__(self, system, prompt):
        if "番号だけ" in prompt:
            return "1"
        if "直した案" in prompt:
            return REVISED
        return (
            "案: 通知を一日一回の便にまとめ、届く時刻を選べるようにする\n"
            "根拠: 外の話でまとめて送ると解約が減った\n"
            "最初の一手: まず通知の送信記録を1週間ぶん数える"
        )


FINDINGS = [
    ("通知", "通知をまとめたら解約が減った話", "https://example.com/a", "まとめて送る形にした。")
]


def test_it_thinks_within_the_call_budget():
    llm = FakeLocal()
    t = think.think(llm, theme="予約", materials=["通知"], findings=FINDINGS, drafts=4, seed=1)
    assert t.source == "thought" and "通知" in t.text
    assert t.why and t.first_step
    assert t.calls <= 4 + 2
    assert any(d.rejected == "ほかの案と同じ" for d in t.drafts)


def test_the_app_hands_over_what_the_llm_cannot_fetch():
    llm = FakeLocal()
    think.think(llm, theme="予約", materials=["通知"], findings=FINDINGS, drafts=2, seed=3)
    assert any("まとめて送る形にした" in p for p in llm.prompts)
    assert all("https://" not in p for p in llm.prompts)
    assert all(len(p) < 1600 for p in llm.prompts)


def test_broken_or_missing_ai_falls_back_to_the_plain_sentence():
    t = think.think(FakeLocal(broken=99), materials=["通知"], drafts=3, seed=5)
    assert t.source == "engine" and "{" not in t.text
    assert all(d.rejected == "形が崩れた" for d in t.drafts)

    def down(system, prompt):
        raise RuntimeError("落ちた")

    assert think.think(down, materials=["通知"], drafts=2, seed=5).source == "engine"


def test_inspection_rules_match_the_extension():
    assert think.inspect("通知を一日一回の便にまとめる", "x", "まず数える", "通知", []) is None
    assert (
        think.inspect("在庫を一日一回の便にまとめる", "x", "y", "通知", []) == "材料が入っていない"
    )
    assert think.inspect("通知の仕組みを改善する", "x", "y", "通知", []) == "ありきたり"
    assert think.inspect("通知" * 50, "x", "y", "通知", []) == "長すぎる"
    assert think.parse_expansion("案：A を変える案\n根拠: B\n最初の一手: C") == (
        "A を変える案",
        "B",
        "C",
    )


def test_ideas_missing_required_fields_stop_at_generation():
    """主語のない断片は、生成の関門で止まり、考えた案として先へ進まない。"""
    t = think.think(
        NoSubjectLocal(), theme="予約", materials=["通知"], findings=FINDINGS, drafts=3, seed=1
    )
    assert t.source == "engine"
    assert all(d.rejected == "主語・対象・良くなる点が欠けた" for d in t.drafts)
    assert t.subject == "" and t.about == "" and t.improvement == ""


def test_ideas_with_all_required_fields_pass_the_gate():
    """三点のそろった案は関門を通り、主語・対象・良くなる点が案に残る。"""
    t = think.think(
        FakeLocal(), theme="予約", materials=["通知"], findings=FINDINGS, drafts=2, seed=3
    )
    assert t.source == "thought"
    assert t.subject == "通知の送り方"
    assert t.about == "通知についての案"
    assert t.improvement == "開く回数が減る"  # 直した案に合わせて書き直した欄


def test_required_gate_names_the_missing_field():
    assert think.required_rejection("", "通知についての案", "解約が減る") == "主語が欠けた"
    assert think.required_rejection("通知の送り方", "", "解約が減る") == "対象が欠けた"
    assert (
        think.required_rejection("通知の送り方", "通知についての案", "") == "良くなる点が欠けた"
    )
    assert think.required_rejection("通知の送り方", "通知についての案", "解約が減る") is None
    assert think.read_required("主語: A\n対象: B\n良くなる点: C") == ("A", "B", "C")
    assert think.read_required("案: X だけの答え") == ("", "", "")


def test_tools_in_python_get_it_through_embed_and_mcp(tmp_path):
    llm = FakeLocal()
    with Ideaman(tmp_path / "t.db", complete=llm) as ideaman:
        ideaman.theme("予約", ["通知", "在庫"])
        idea = ideaman.think(drafts=3)
        assert idea["first_step"] and idea["thought"]
        assert idea["about"]["theme"] == "予約"
        ideaman.rate(idea["id"], 1)
        # その場で渡したものは、在庫には入らない
        assert ideaman.status()["stock"] == 0
    with Ideaman(tmp_path / "u.db") as plain:
        out = plain.think()
        assert out["text"] and out["first_step"] == ""
        assert json.dumps(out, ensure_ascii=False)


def test_a_revised_idea_brings_its_own_reason_and_first_step():
    """案だけ差し替えて、根拠と最初の一手が直す前のまま残らないこと。"""
    t = think.think(FakeLocal(), materials=["通知"], drafts=2, seed=1)
    assert t.text == "通知を一日一回にまとめ、件数を件名に出す。"
    assert t.why == "件数が分かれば開かずに済む"
    assert t.improvement == "開く回数が減る"
    assert t.first_step == "昨日の通知の件数を 1 日ぶん数える"


def test_a_half_written_revision_is_not_taken():
    """欄が欠けた直しは取らない。直す前の一式がそろって残る。"""
    llm = FakeLocal()

    def half(system, prompt):
        reply = llm(system, prompt)
        return "\n".join(reply.splitlines()[:2]) if reply == REVISED else reply

    t = think.think(half, materials=["通知"], drafts=2, seed=1)
    assert "件名" not in t.text and "解約が減った" in t.why and "送信記録" in t.first_step


def test_a_reply_that_copies_the_old_idea_first_is_read_right():
    """元の案を写してから直した案を書く AI でも、直した案のほうを取る。"""
    llm = FakeLocal()

    def copies(system, prompt):
        reply = llm(system, prompt)
        return "案: 通知を一日一回の便にまとめる\n" + reply if reply == REVISED else reply

    t = think.think(copies, materials=["通知"], drafts=2, seed=1)
    assert t.text == "通知を一日一回にまとめ、件数を件名に出す。"


def test_an_empty_field_is_not_filled_with_the_next_line():
    """空の欄に、次の欄の行を入れない（正しかった根拠が上書きされる）。"""
    llm = FakeLocal()

    def empty(system, prompt):
        reply = llm(system, prompt)
        return reply.replace("件数が分かれば開かずに済む", "") if reply == REVISED else reply

    t = think.think(empty, materials=["通知"], drafts=2, seed=1)
    assert "件名" not in t.text and "解約が減った" in t.why
    bold = "**案:** 通知を束ねる\n**根拠:** a\n**最初の一手:** b"
    assert think.parse_expansion(bold) == ("通知を束ねる", "a", "b")
    assert think.parse_expansion(bold.replace("通知を束ねる", "")) is None
    for head in ("", "  ", "- ", "5. ", "**"):
        assert think.parse_expansion(f"案:\n{head}根拠: a\n最初の一手: b") is None, head
    assert think.parse_expansion("案:\n通知を束ねる\n根拠: a\n最初の一手: b")[0] == "通知を束ねる"
