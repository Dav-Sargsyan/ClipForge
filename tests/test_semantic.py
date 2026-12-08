from conftest import make_words

from core import semantic

S = {"min_len": 10, "max_len": 30}


def test_sentences_split_on_marks_and_pauses():
    ws = make_words("Привет всем. Как дела? Сегодня играем")
    ws += make_words("долго и упорно", t0=ws[-1]["e"] + 1.5)
    sents = semantic.sentences(ws)
    assert [s["text"] for s in sents] == ["Привет всем.", "Как дела?", "Сегодня играем", "долго и упорно"]
    assert sents[0]["i0"] == 0 and sents[0]["i1"] == 2
    assert sents[-1]["s"] == ws[-3]["s"]


def test_hook_at_start_counts_more_than_later():
    early = make_words("Смотри, что сейчас будет. Я захожу в дом и там никого нет.")
    a = semantic.analyze(early, 0, early[-1]["e"] + 0.5)
    assert a["hook"] >= 0.8
    assert a["hook_text"].lower().startswith("смотри")
    late = make_words("Я захожу в дом и там никого нет. Долго иду по коридору и тихо. Смотри.")
    b = semantic.analyze(late, 0, late[-1]["e"] + 0.5)
    assert b["hook"] < a["hook"]
    assert any("цепляет" in r for r in a["reasons"])


def test_emotion_question_numbers_swearing():
    ws = make_words("Ого! Это просто жесть, блин! Почему он упал? Я поднял сто тысяч рублей за 5 минут, сука!")
    a = semantic.analyze(ws, 0, ws[-1]["e"] + 0.5)
    assert a["emotion"] > 0.5
    assert a["question"] > 0
    assert a["numbers"] > 0.5
    assert a["profanity"] > 0
    assert a["exclaim"] > 0
    assert 0 < a["total"] <= 3
    assert set(a) >= {"hook", "emotion", "question", "numbers", "profanity", "exclaim", "complete", "ad", "total"}


def test_english_lexicon():
    ws = make_words("Guess what happened. This is insane, oh my god! Why did he do that?")
    a = semantic.analyze(ws, 0, ws[-1]["e"] + 0.5)
    assert a["hook"] >= 0.8 and a["emotion"] > 0 and a["question"] > 0


def test_flat_speech_scores_low():
    ws = make_words("Сейчас я пойду туда. Потом возьму предмет. Дальше отнесу его обратно.")
    a = semantic.analyze(ws, 0, ws[-1]["e"] + 0.5)
    assert a["total"] < 0.8


def test_ad_read_detected_and_single_word_ignored():
    ad = make_words("Друзья, сегодняшний стрим при поддержке спонсора. Переходите по ссылке в описании, "
                    "вводите промокод СТРИМ и получайте бонус на первый депозит. Регистрация занимает минуту.")
    assert semantic.ad_score(ad, 0, ad[-1]["e"] + 1) >= 0.8
    normal = make_words("Он сделал ставку на то что я не прыгну, а я прыгнул и всех удивил.")
    assert semantic.ad_score(normal, 0, normal[-1]["e"] + 1) == 0.0
    a = semantic.analyze(ad, 0, ad[-1]["e"] + 1)
    assert any("реклам" in r for r in a["reasons"])


def test_ad_blocks_inside_a_long_transcript():
    talk = make_words("Мы идём по карте и ищем лут. " * 8)
    ad = make_words("Промокод СТРИМ по ссылке в описании, бонус на депозит, регистрация за минуту, "
                    "скидка от спонсора.", t0=talk[-1]["e"] + 1)
    after = make_words("Так, вернулись к игре, тут враги. " * 6, t0=ad[-1]["e"] + 1)
    blocks = semantic.ad_blocks(talk + ad + after, window=15, step=3)
    assert blocks
    a, b = blocks[0]
    assert a <= ad[0]["s"] + 15 and b >= ad[0]["s"]
    assert b < after[-1]["e"]


def test_refine_does_not_start_on_continuation():
    ws = make_words("Я нашёл сундук в подвале. И потом там оказалась ловушка, представляешь? "
                    "Всё взорвалось прямо у меня перед лицом. Вот это было неожиданно!")
    sents = semantic.sentences(ws)
    peak = sents[2]["s"] + 0.5
    start = sents[1]["s"] - 0.15          # a start on «И потом...» continues the first sentence
    lim = dict(S, min_len=5)
    a, b = semantic.refine(ws, start, sents[3]["e"] + 0.2, peak, lim)
    assert a <= sents[0]["s"]
    assert lim["min_len"] <= b - a <= lim["max_len"]
    # when going back would break max_len, the continuation start is accepted rather than nothing
    a2, b2 = semantic.refine(ws, start, sents[3]["e"] + 0.2, peak, dict(lim, max_len=7.5))
    assert b2 - a2 <= 7.5 and a2 < peak < b2


def test_refine_extends_end_to_finish_the_thought():
    ws = make_words("Слушай, сейчас покажу. Я прыгаю с крыши и прямо в воду падаю потому что "
                    "иначе никак. Вот так.")
    mid = next(w for w in ws if w["w"] == "потому")
    a, b = semantic.refine(ws, 0.0, mid["e"] + 0.05, mid["s"] - 2, dict(S, min_len=3))
    end_word = next(w for w in ws if w["w"] == "никак.")
    assert b >= end_word["e"]
    assert a < mid["s"] - 2 < b


def test_refine_respects_limits_and_peak():
    ws = make_words("Раз два три. " * 40)
    peak = 20.0
    a, b = semantic.refine(ws, 8.0, 30.0, peak, S)
    assert S["min_len"] <= b - a <= S["max_len"] + 0.5
    assert a < peak < b
    for w in ws:                             # no word is cut in half
        assert not (w["s"] < a < w["e"]) and not (w["s"] < b < w["e"])


def test_refine_without_words_keeps_edges():
    assert semantic.refine([], 3.0, 25.0, 10.0, S) == (3.0, 25.0)


def test_dedupe_drops_same_topic():
    a = make_words("Этот босс с огромным молотом убил меня пять раз подряд, босс просто бешеный, молот огромный")
    b = make_words("Опять этот босс с молотом, пятый раз подряд убил меня, бешеный босс и огромный молот", t0=100)
    c = make_words("Пойдём лучше на рыбалку, поймаем щуку и карася на озере возле деревни", t0=200)
    cands = [{"start": ws[0]["s"], "end": ws[-1]["e"] + 1, "words": ws, "score": 3 - i}
             for i, ws in enumerate((a, b, c))]
    kept = semantic.dedupe(cands, 0.5)
    assert kept == [cands[0], cands[2]]
    assert cands[1]["dup_of"] == 0
    assert semantic.similarity(semantic.bag(a), semantic.bag(c)) < 0.2


def test_keywords_skip_stop_words_and_swearing():
    ws = make_words("Этот босс просто бешеный, босс бешеный, блядь, босс опять")
    kw = semantic.keywords(ws, n=3)
    assert kw[0].startswith("босс")
    assert not any(k.startswith("бляд") for k in kw)


def test_snap_to_words():
    ws = [{"w": "раз", "s": 1.0, "e": 1.5}, {"w": "два", "s": 2.0, "e": 2.6}]
    a, b = semantic.snap_to_words(ws, 1.2, 2.3)
    assert a < 1.0 and b > 2.6
