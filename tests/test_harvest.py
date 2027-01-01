"""許可された場所を読んで材料を集める。

手で材料を登録する限りテーマは空のまま放置され、出てくるのは汎用の警句に
戻る。ここが「有益さ」の実際の障壁なので、抽出の質をテストで守る。
"""

import pytest

from ideaman.harvest import Candidate, harvest


@pytest.fixture
def project(tmp_path):
    """小さなプロジェクトを作る。散文とコードの両方を含む。"""
    (tmp_path / "README.md").write_text(
        "# 予約システム\n\n"
        "予約の待ち時間を短くする。キャンセルの扱いが一番難しい。\n"
        "予約とキャンセルは同じ台帳で管理する。\n",
        encoding="utf-8",
    )
    (tmp_path / "booking.py").write_text(
        "def create_booking(store, slot):\n"
        "    # 予約を作る。台帳に書くだけ。\n"
        "    return store.insert(slot)\n"
        "\n"
        "def cancel_booking(store, booking_id):\n"
        "    # キャンセル。台帳から消す。\n"
        "    return store.delete(booking_id)\n",
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text(
        "台帳の設計を見直す。予約の粒度とキャンセルの締切。\n", encoding="utf-8"
    )
    return tmp_path


def test_finds_the_authors_own_vocabulary(project):
    terms = [c.term for c in harvest(project)]
    assert "予約" in terms
    assert "キャンセル" in terms
    assert "台帳" in terms


def test_prose_beats_identifiers(project):
    """散文の語を識別子より上に置くこと。

    識別子は文法と慣習で決まる名前だが、コメントや README の語はその人が
    自由に選んだ語で、何を考えているかをそのまま表す。
    """
    terms = [c.term for c in harvest(project, min_files=1)]
    assert "booking" in terms, "識別子が候補にすら入っていないと比較にならない"
    assert terms.index("予約") < terms.index("booking")
    # 上位は散文の語で占められるはず
    assert set(terms[:3]) <= {"予約", "キャンセル", "台帳", "待ち時間"}


def test_generic_words_are_dropped(project):
    terms = [c.term for c in harvest(project)]
    for boring in ("store", "return", "def", "self", "テスト", "データ"):
        assert boring not in terms


def test_plurals_are_not_listed_next_to_their_singular(tmp_path):
    for i in range(3):
        (tmp_path / f"f{i}.py").write_text(
            "widget = 1\nwidgets = [widget]\nwidget_id = 2\n", encoding="utf-8"
        )
    terms = [c.term for c in harvest(tmp_path, min_files=1)]
    assert "widget" in terms
    assert "widgets" not in terms


def test_skips_generated_directories(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("# 会計の締め\n", encoding="utf-8")
    junk = tmp_path / "node_modules" / "pkg"
    junk.mkdir(parents=True)
    (junk / "b.js").write_text("// 他人のコードの語彙\nconst 忍者 = 1;\n", encoding="utf-8")
    terms = [c.term for c in harvest(tmp_path, min_files=1)]
    assert "会計" in terms
    assert "忍者" not in terms


def test_empty_directory_returns_nothing(tmp_path):
    assert harvest(tmp_path) == []


def test_a_file_is_not_a_directory(tmp_path):
    path = tmp_path / "x.py"
    path.write_text("a = 1", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        harvest(path)


def test_small_project_relaxes_the_spread_requirement(tmp_path):
    """1ファイルしか無いプロジェクトでも空にならないこと。"""
    (tmp_path / "only.md").write_text("在庫の回転を上げる。棚卸しが重い。\n", encoding="utf-8")
    found = harvest(tmp_path)
    assert found
    assert all(isinstance(c, Candidate) for c in found)


def test_harvested_materials_reach_the_ideas(store, project):
    """集めた語が、実際にアイデアの本文に出てくること。"""
    from ideaman import service

    theme = store.add_theme("予約を直す")
    store.add_materials(theme.id, [c.term for c in harvest(project)])
    texts = [service.generate_idea(store, use_llm=False).text for _ in range(20)]
    assert any("予約" in t or "キャンセル" in t or "台帳" in t for t in texts)


# --- 抽出の点数を初期の重みに使う ---------------------------------------


def test_initial_weights_favour_central_words(project):
    from ideaman.harvest import initial_weights

    found = harvest(project)
    weights = initial_weights(found)
    assert set(weights) == {c.term for c in found}
    # 一番中心的な語が、一番端の語より重い
    assert weights[found[0].term] > weights[found[-1].term]
    # ただし差は控えめ。人が付ける評価に上書きされるべきなので
    assert all(0.5 <= w <= 2.0 for w in weights.values())


def test_initial_weights_are_neutral_for_a_single_candidate():
    from ideaman.harvest import Candidate, initial_weights

    one = [Candidate(term="通知", count=3, files=1, score=1.0)]
    assert initial_weights(one) == {"通知": 1.0}
    assert initial_weights([]) == {}


def test_seeding_never_overwrites_a_learned_weight(store, project):
    """評価で育った重みを、自動収集が踏み潰さないこと。

    人が付けた評価のほうが常に強い。ここを間違えると、--scan を
    もう一度走らせるたびに学習が消える。
    """
    from ideaman.harvest import initial_weights

    theme = store.add_theme("t")
    store.add_materials(theme.id, ["予約"])
    store.reinforce([("materials", "予約")], 1.15)
    grown = store.weights()["予約"]
    assert grown > 1.0

    found = harvest(project)
    store.add_materials(
        theme.id, [c.term for c in found], weights=initial_weights(found)
    )
    assert store.weights()["予約"] == grown


# --- コミットメッセージも読む -------------------------------------------
# コードは「いま何があるか」しか語らないが、コミットメッセージは
# 「いま何に取り組んでいるか」を本人の言葉で語る。


def _git_project(tmp_path, subjects):
    import subprocess

    def git(*args):
        subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    git("add", ".")
    for i, subject in enumerate(subjects):
        (tmp_path / "a.py").write_text(f"x = {i}\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", subject)
    return tmp_path


def test_commit_messages_become_materials(tmp_path):
    project = _git_project(
        tmp_path,
        [
            "配送の締切を見直す",
            "配送の遅延を通知する",
            "梱包の手順を減らす\n\n梱包が一番時間を食っている。",
        ],
    )
    terms = [c.term for c in harvest(project, min_files=1)]
    assert "配送" in terms
    assert "梱包" in terms
    # git を読まなければ出てこない語であること
    without = [c.term for c in harvest(project, min_files=1, include_git=False)]
    assert "配送" not in without


def test_trailers_and_urls_are_not_materials(tmp_path):
    """ツールが機械的に付ける行は、その人が考えて書いた語ではない。"""
    project = _git_project(
        tmp_path,
        [
            "在庫の棚卸しを直す\n\nCo-Authored-By: Somebody <x@example.com>\n"
            "See: https://example.com/tickets/nagoya",
        ]
        * 3,
    )
    terms = [c.term for c in harvest(project, min_files=1)]
    assert "在庫" in terms
    for noise in ("somebody", "example", "nagoya", "authored"):
        assert noise not in terms


def test_a_trailer_whose_value_is_only_a_url_is_still_a_trailer(tmp_path):
    """`Claude-Session: https://...` を落とすこと。

    URL を先に消すと `Claude-Session:` だけが残り、コロンの後の空白が
    無くなってトレーラー判定をすり抜ける。実際すり抜けていて、claude と
    session が材料に混ざっていた。**判定は元の行で行う。**
    """
    project = _git_project(
        tmp_path,
        [
            "配膳の順番を直す\n\nClaude-Session: https://example.com/code/session_0123\n"
            "Ref-Ticket: https://example.com/t/hanabi",
        ]
        * 3,
    )
    terms = [c.term for c in harvest(project, min_files=1)]
    assert "配膳" in terms
    for noise in ("claude", "session", "ref", "ticket", "hanabi"):
        assert noise not in terms


def test_the_projects_own_name_is_not_a_material(tmp_path):
    """材料は部分であって全体ではない。"""
    project = tmp_path / "sushiya"
    project.mkdir()
    (project / "a.md").write_text(
        "sushiya の予約を直す。sushiya の在庫も。\n" * 3, encoding="utf-8"
    )
    terms = [c.term for c in harvest(project, min_files=1, include_git=False)]
    assert "sushiya" not in terms


def test_harvest_survives_a_directory_without_git(tmp_path):
    (tmp_path / "a.md").write_text("会計の締めを早める。\n", encoding="utf-8")
    assert [c.term for c in harvest(tmp_path)]


def test_qualifier_words_are_not_materials(tmp_path):
    """「実際」「直近」のような副詞的な語は部品ではない。

    自分のコメントから拾って材料に混ざっていた。「実際の待ち時間を
    反転させる」のような、部品を指していない文になる。
    """
    (tmp_path / "a.md").write_text(
        "実際の配送は直近の汎用な既定より遅い。配送の締切を見直す。\n" * 3,
        encoding="utf-8",
    )
    terms = [c.term for c in harvest(tmp_path, min_files=1, include_git=False)]
    assert "配送" in terms
    for qualifier in ("実際", "直近", "汎用", "既定"):
        assert qualifier not in terms


def test_a_counter_fragment_is_not_a_word(tmp_path):
    """「246件通過」から「件通過」を拾わないこと。

    数字の直後から始まる日本語の連なりは助数詞の断片。自分のコミット
    メッセージ（「テスト 246件通過」）から実際に材料に入っていた。
    """
    from ideaman.harvest import _words

    assert "件通過" not in _words("テスト 246件通過、ruff クリーン")
    assert "本できた" not in _words("連鎖が3本できた")
    # 数字と関係ない語はそのまま採る
    assert "連鎖" in _words("連鎖の長さ")


def test_counting_adverbs_are_not_materials(tmp_path):
    """「一度」「毎回」は回数を表す副詞で、部品ではない。"""
    (tmp_path / "a.md").write_text(
        "配送は一度だけ試す。毎回の確認を全部やめる。程度の問題。\n" * 3,
        encoding="utf-8",
    )
    terms = [c.term for c in harvest(tmp_path, min_files=1, include_git=False)]
    assert "配送" in terms
    for adverb in ("一度", "毎回", "全部", "程度"):
        assert adverb not in terms


def test_conventional_commit_prefix_does_not_hide_the_subject(tmp_path):
    """`fix: 予約の締切を直す` は、接頭辞だけを外して残りを読む。

    接頭辞はトレーラー（`Reviewed-by: ...`）と同じ形なので、件名ごと
    落ちていた。英語だけの件名と本物のトレーラーは、これまでどおり落とす。
    """
    subjects = [
        "fix: 予約の締切を直す",
        "feat(calendar): 当番の交代を足す",
        "chore!: 棚卸しの帳票を消す",
        "refactor(ui)!: 索引の階段を組み替える",
        "Fix: 改札の混雑を減らす",
        "add: 座席の配置を足す",
        "docs: README: 給水塔の手順を書く",
        "fix: tidy gadget\n\nReviewed-by: 山田太郎\nCo-Authored-By: 佐藤花子 <a@example.com>",
    ]
    root = _git_project(tmp_path, subjects)
    terms = {c.term for c in harvest(root, limit=200, min_files=1)}

    expected = {"予約", "締切", "当番", "交代", "帳票", "索引", "階段", "改札", "座席", "給水塔"}
    assert expected <= terms
    # 接頭辞とスコープは、その人が考えて書いた語ではない。
    assert not {"fix", "feat", "chore", "refactor", "calendar"} & terms
    assert not {"gadget", "tidy", "山田太郎", "佐藤花子"} & terms
