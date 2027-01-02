from ideaman.engine import templates
from ideaman.engine.combinator import SLOT_TO_POOL, _distance, combine, read_aspects
from ideaman.engine.lexicon import Term, default_lexicon


def test_same_seed_is_deterministic():
    a = combine(seed=12345)
    b = combine(seed=12345)
    assert a.slots == b.slots
    assert a.template_id == b.template_id
    assert a.mood == b.mood


def test_different_seeds_diverge():
    seeds = {tuple(sorted(combine(seed=i).slots.items())) for i in range(30)}
    assert len(seeds) > 20, "同じ組ばかり出ている"


def test_every_template_slot_is_filled():
    lexicon = default_lexicon()
    for i in range(100):
        seed = combine(seed=i, lexicon=lexicon)
        template = next(t for t in lexicon.templates if t.id == seed.template_id)
        # 一文を運ぶ語は、型の needs に無い差し込み（`concept_how`）も埋める
        assert set(template.needs) <= set(seed.slots)
        assert all(seed.slots.values())
        # 文章化がプレースホルダ不足で落ちないこと
        assert templates.render(seed, lexicon)


def test_two_concepts_are_never_identical():
    for i in range(100):
        seed = combine(seed=i)
        if "concept_a" in seed.slots and "concept_b" in seed.slots:
            assert seed.slots["concept_a"] != seed.slots["concept_b"]


def test_terms_record_their_pool():
    seed = combine(seed=7)
    for pool, term in seed.terms:
        assert pool in SLOT_TO_POOL.values()
        assert term in {t.term for t in default_lexicon().pool(pool)}


def test_distance_prefers_unrelated_domains():
    near = _distance(Term("A", ("city",)), Term("B", ("city",)))
    far = _distance(Term("A", ("city",)), Term("B", ("nature",)))
    assert far > near


def test_weights_shift_the_draw():
    """重みを極端に振ると、その語が明確に出やすくなる。"""
    lexicon = default_lexicon()
    favored = lexicon.pool("operations")[0].term
    weights = {t.term: 0.01 for t in lexicon.pool("operations")}
    weights[favored] = 100.0

    hits = 0
    total = 0
    for i in range(200):
        seed = combine(seed=i, weights=weights, lexicon=lexicon)
        # operation / operation_v はどちらも operations プールから引く
        for slot in ("operation", "operation_v"):
            if slot in seed.slots:
                total += 1
                hits += seed.slots[slot] == favored

    assert total > 0, "operation を使うテンプレが一度も選ばれていない"
    assert hits / total > 0.8


def test_domain_filter_biases_concepts():
    lexicon = default_lexicon()
    tagged = {t.term for t in lexicon.pool("concepts") if "nature" in t.domains}

    used = set()
    for i in range(60):
        seed = combine(seed=i, domain="nature", lexicon=lexicon)
        used |= {v for k, v in seed.slots.items() if k.startswith("concept")}

    assert used, "concept が一つも使われていない"
    # 排他ではなく偏り。タグ付きが2〜3語しかない分野で絞り切ると、同じ語が
    # 繰り返されて分野特化ではなく故障に見えるため、足りない分は埋める。
    assert used & tagged, f"分野の語が一つも出ていない: {used}"
    share = len(used & tagged) / len(used)
    assert share > len(tagged) / len(lexicon.pool("concepts")), (
        f"分野を指定しても偏りが出ていない: {share:.0%}"
    )


def test_unknown_domain_falls_back_instead_of_erroring():
    # 該当語が2語未満なら絞らない、という設計どおりの挙動
    seed = combine(seed=1, domain="この分野は存在しない")
    assert seed.slots
    assert seed.domain == "この分野は存在しない"


def test_tone_filter():
    for i in range(20):
        assert combine(seed=i, tone="question").tone == "question"


# --- 分野の指定 ----------------------------------------------------------
# `?domain=` は API・CLI・MCP すべてで宣伝しているが、フィルタが concepts に
# しか掛かっていなかった。概念を使わないテンプレートが大半なので、指定しても
# 60件中16件しか触れず、しかも同じ3語の繰り返しだった。


def _tagged(domain: str) -> set[str]:
    from ideaman.engine.lexicon import POOL_NAMES, default_lexicon

    lexicon = default_lexicon()
    return {
        t.term
        for pool in POOL_NAMES
        for t in lexicon.pool(pool)
        if domain in t.domains
    }


def test_domain_reaches_every_pool_not_just_concepts():
    tagged = _tagged("time")
    assert tagged

    def share(domain):
        hits = 0
        for i in range(120):
            seed = combine(seed=i, domain=domain, materials=["通知", "語彙"])
            if any(term in tagged for _, term in seed.terms):
                hits += 1
        return hits / 120

    assert share("time") > share(None) + 0.15, "分野を指定しても偏りが変わらない"


def test_a_thin_domain_does_not_collapse_to_the_same_word():
    """候補が少ない分野では、絞らずに幅を優先する。

    2語しか残らない分野で同じ語を繰り返すと、分野特化ではなく故障に見える
    （実際「まず1日だけその運用にしてみる」が3件続いた）。
    """
    from ideaman.engine import templates
    from ideaman.engine.lexicon import default_lexicon

    lexicon = default_lexicon()
    probes = set()
    for i in range(120):
        seed = combine(seed=i, domain="analog", materials=["通知"])
        if "probe" in seed.slots:
            probes.add(seed.slots["probe"])
        templates.render(seed, lexicon)
    assert len(probes) >= 4, f"試し方が {probes} に固まっている"


def test_no_doubled_tokoro():
    """「特に一番遅いところのところ」を出さないこと。

    側面に「〜ところ」「〜部分」があるので、テンプレート側で「のところ」を
    付けると重なる。分野を絞ったときに集中して初めて目についた。
    """
    from ideaman.engine import templates
    from ideaman.engine.lexicon import default_lexicon

    lexicon = default_lexicon()
    for i in range(600):
        for materials in (["通知"], []):
            text = templates.render(combine(seed=i, materials=materials), lexicon)
            assert "ところのところ" not in text, text
            assert "部分のところ" not in text, text


# --- 機械的に見つかる文の傷 ----------------------------------------------
# 語彙を足すたびに再発しうるので、目で見るのではなく検出器で守る。
# 「直った」を差分で確認すると、条件が変わったとき静かに戻る。


#: 材料は**ユーザーの語彙**なので、語彙プールと衝突しうる。
#: 「行列」は材料にもなり、concepts にも入っている。「待ち時間」は側面にもある。
COLLIDING_MATERIALS = ["行列", "語彙", "予約席", "在庫", "地図", "名前", "待ち時間", "通知"]


def _samples(materials, count=1500):
    from ideaman.engine import templates
    from ideaman.engine.lexicon import default_lexicon

    lexicon = default_lexicon()
    for seed in range(count):
        idea_seed = combine(materials=materials, seed=seed)
        yield idea_seed, templates.render(idea_seed, lexicon)


def test_a_word_is_never_compared_with_itself():
    """「通知と通知は、例外の扱いだけ見れば同じではないか」を出さないこと。"""
    for seed, text in _samples(COLLIDING_MATERIALS):
        slots = seed.slots
        material = slots.get("material")
        if material:
            assert slots.get("concept_a") != material, text
            assert slots.get("concept_b") != material, text
            assert slots.get("aspect") != material, text
            assert slots.get("aspect_q") != material, text
        if slots.get("concept_a"):
            assert slots["concept_a"] != slots.get("concept_b"), text


def test_no_mechanical_smells_in_the_text():
    """助詞の重なりや句点の重複が無いこと。"""
    for _, text in _samples(COLLIDING_MATERIALS):
        for smell in ("のの", "をを", "はは", "。。", "、、", "ところのところ"):
            assert smell not in text, f"{smell}: {text}"
        assert not text.startswith("。")
        assert text.endswith("。")


def test_the_same_check_holds_without_a_theme():
    """テーマ未登録のフォールバックでも同じこと。"""
    for seed, text in _samples([], count=800):
        assert seed.slots.get("concept_a") != seed.slots.get("concept_b"), text
        for smell in ("のの", "をを", "。。"):
            assert smell not in text, text


def test_every_part_of_an_idea_speaks_to_the_same_aspect():
    """試し方・変え方・借りてくるやり方が、名指しした側面に効くものであること。

    乱数で後ろに付けていた頃は、「通知で誰が決めるか。まず一番困っている場面を
    1つ書き出す」のように、文法は正しいのに前と後ろがつながらない案が、読んだ
    60件の半分近くを占めていた。**引き継ぎ・分野・重みのどれを掛けても崩れない**
    ことを見る（どれも抽選の途中で候補を入れ替えるので）。
    """
    lexicon = default_lexicon()
    by_pool = {
        name: {t.term: t for t in lexicon.pool(name)}
        for name in ("concepts", "constraints", "probes", "moves")
    }
    slot_pool = {
        "concept_a": "concepts", "constraint": "constraints",
        "probe": "probes", "move": "moves",
    }
    checked = 0
    for materials in (COLLIDING_MATERIALS, []):
        previous: tuple = ()
        for seed in range(1500):
            idea = combine(
                materials=materials, seed=seed, lexicon=lexicon,
                inherit=previous, inherit_count=seed % 3,
                domain=(None, "time", "analog", "social")[seed % 4],
            )
            previous = idea.terms
            aspect = idea.slots.get("aspect") or idea.slots.get("aspect_q")
            if aspect is None:
                continue
            for slot, pool in slot_pool.items():
                if slot in idea.slots:
                    checked += 1
                    term = by_pool[pool][idea.slots[slot]]
                    assert aspect in term.aspects, (idea.template_id, idea.slots)
    assert checked > 2000


def test_every_aspect_has_something_to_say():
    """どの側面にも、試し方・変え方・借りてくるやり方が2つ以上あること。

    1つしか無いと、その側面が出るたびに同じ一文が付いて回る。
    """
    lexicon = default_lexicon()
    for aspect in lexicon.pool("aspects"):
        pools = ("probes",) if aspect.kind == "clause" else ("probes", "moves", "concepts")
        for name in pools:
            fits = [t for t in lexicon.pool(name) if aspect.term in t.aspects]
            assert len(fits) >= 2, (aspect.term, name)
    known = {t.term for t in lexicon.pool("aspects")}
    for name in ("concepts", "constraints", "probes", "moves"):
        for term in lexicon.pool(name):
            assert term.aspects and set(term.aspects) <= known, term
    for template in lexicon.templates:
        assert set(template.aspects) <= known, template.id


def test_the_news_decides_the_aspect():
    """外の話の案は、題から読んだ側面の話になる。乱数の側面を当てない。"""
    found = [("通知", "通信障害で通知が届かない", "https://example.com/a")]
    seen = set()
    for seed in range(3000):
        s = combine(materials=["通知"], seed=seed, findings=found)
        if "finding" in s.slots:
            seen.add(s.template_id)
            assert s.slots["aspect"] == "失敗したときの挙動", s
    assert seen == {"news_link", "news_move", "news_borrow"}


def test_news_we_cannot_read_only_becomes_a_question():
    """側面を読めない話で「変える」と言い切らない。話を捨てもしない。"""
    found = [("通知", "通知のある暮らし", "https://example.com/a")]
    made = [combine(materials=["通知"], seed=seed, findings=found) for seed in range(2000)]
    assert {s.template_id for s in made if "finding" in s.slots} == {"news_link"}


def test_the_material_itself_is_not_a_clue():
    lexicon = default_lexicon()
    assert read_aspects(lexicon, ("値上げ", "値上げの話", "")) == set()
    assert read_aspects(lexicon, ("通知", "通知の値上げ", "")) == {"一番お金がかかっている部分"}


def test_people_are_not_treated_as_parts():
    """「参加者の単位」「常連客の記録の残り方」を出さない。"""
    lexicon = default_lexicon()
    fits = {t.term for t in lexicon.pool("aspects") if t.people}
    assert lexicon.is_people("参加者") and not lexicon.is_people("集客")
    for material in ("参加者", "常連客"):
        for seed in range(1500):
            slots = combine(materials=[material], seed=seed).slots
            used = {slots.get(k) for k in ("aspect", "aspect_q", "mechanism_aspect")} - {None}
            assert used <= fits, slots


def test_every_aspect_can_be_read_from_the_news():
    for t in default_lexicon().pool("aspects"):
        assert t.kind != "noun" or t.cues or t.term == "誰も見ていない部分", t.term


def test_a_clue_inside_another_word_is_not_read():
    """別の語の一部に当たって、関係の無い側面を読めたことにしない。"""
    lexicon = default_lexicon()
    for material, title in (
        ("通知", "スマホの通知でできることは何か"),
        ("バス", "バス事故で31人がけが"),
        ("予約", "予約サイトのパスワードをリセットする方法"),
        ("会議", "会議室で発達障害に向き合う"),
        ("売り場", "コストコの売り場を歩く"),
    ):
        assert read_aspects(lexicon, (material, title, "")) == set(), title


def test_more_clues_inside_other_words():
    lexicon = default_lexicon()
    for material, title in (
        ("給食", "給食の牛乳、産地を変更 - 毎日新聞"),
        ("電車", "電車の定期券売り場が移転"),
        ("家具", "家具の輸入会社が倒産"),
        ("チケット", "チケットの購入場所に長い階段"),
        ("食堂", "食堂でプロゴルファーが講演"),
        ("会議", "会議で反対の意思表示"),
        ("景気", "景気の先行き不透明感強まる"),
        ("マラソン", "マラソンで日本記録を更新"),
        ("弁当", "弁当に保存食を採用"),
        ("カメラ", "カメラはセルフィー人気で再注目"),
        ("カフェ", "カフェで一手間かけたラテ"),
        ("野球", "野球部の打者、守備でエラー"),
        ("介護", "介護付き有料老人ホームが開業"),
    ):
        assert read_aspects(lexicon, (material, title, "")) == set(), title


def test_who_counts_as_people():
    lexicon = default_lexicon()
    for m in ("ユーザー", "メンバー", "スタッフ", "患者さん", "作業員", "看護師", "生徒", "来客"):
        assert lexicon.is_people(m), m
    for m in ("集客", "誘客", "送客", "定員", "人員", "前者", "通知", "カードリーダー"):
        assert not lexicon.is_people(m), m


def test_an_aspect_already_in_the_material_is_not_repeated():
    """「病院の待ち時間の待ち時間」を出さない。読めた側面が外れて乱数になることも無い。"""
    lexicon = default_lexicon()
    for material in ("待ち時間", "病院の待ち時間", "見た目", "記録", "説明"):
        found = [(material, f"{material}、混雑とリニューアルの話", "u")]
        for seed in range(1500):
            s = combine(materials=[material], seed=seed, findings=found)
            used = {s.slots.get(k) for k in ("aspect", "mechanism_aspect")} - {None}
            assert not any(a in material or material in a for a in used), s
            if s.template_id in ("news_move", "news_borrow"):
                assert used <= read_aspects(lexicon, found[0]), s


def test_another_story_is_another_idea():
    a, b = "レジのシステム障害で現金のみ", "レジの不具合で二重決済"
    sign = {
        title: {
            combine(materials=["レジ"], seed=n, findings=[("レジ", title, "u")]).signature
            for n in range(600)
        }
        for title in (a, b)
    }
    news = {s for s in sign[a] if s.startswith("news_")}
    assert news and not news & sign[b]


def test_one_readable_story_is_not_told_again_and_again():
    """読める話が 1 件だけでも、ほかの話のほうが多く出る。読めた話は捨てない。"""
    found = [("レジ", f"レジの話題その{n}", f"u{n}") for n in range(9)]
    found.append(("レジ", "レジのシステム障害で現金のみ", "old"))
    told = [
        s.slots["finding_url"]
        for s in (combine(materials=["レジ"], seed=n, findings=found) for n in range(3000))
        if "finding" in s.slots
    ]
    assert 0 < told.count("old") < len(told) * 0.35


def test_association_stays_on_the_subject_when_news_is_used():
    materials = ["通知", "会議", "レジ"]
    found = [("レジ", "システム障害で停止", "a"), ("会議", "料金を値上げ", "b")]
    for seed in range(1500):
        parent = combine(materials=materials, seed=seed, findings=found)
        child = combine(
            materials=materials, seed=seed + 9000, findings=found,
            inherit=parent.terms, inherit_count=2,
        )
        if "finding" in child.slots:
            assert set(child.terms) & set(parent.terms), (parent, child)
