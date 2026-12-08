import importlib.util
import subprocess
import sys
import types

import numpy as np
import pytest
from conftest import ROOT, make_words

from core import scoring


def _head_scoring():
    """core/scoring.py as it was before 2.0 (from git), to prove the old functions did not change."""
    try:
        src = subprocess.run(["git", "show", "c3ec208:core/scoring.py"], cwd=ROOT, capture_output=True,
                             timeout=20).stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError):
        src = ""
    if "def combine" not in src:
        pytest.skip("old scoring.py not available from git")
    mod = types.ModuleType("old_scoring")
    exec(compile(src, "old_scoring.py", "exec"), mod.__dict__)
    return mod


def test_old_functions_unchanged(settings):
    old = _head_scoring()
    rnd = np.random.default_rng(3)
    n = 900
    loud = rnd.normal(-30, 4, n).astype(np.float32)
    ev = {g: rnd.random(n).astype(np.float32) for g in ("laugh", "scream", "gun", "hype", "music")}
    chat_t, chat_f = rnd.poisson(2, n).astype(np.float32), rnd.poisson(0.3, n).astype(np.float32)
    f_new, f_old = scoring.features(loud, ev, chat_t, chat_f), old.features(loud, ev, chat_t, chat_f)
    for k in f_old:
        assert np.allclose(f_new[k], f_old[k])
    sc_new, sc_old = scoring.combine(f_new, settings), old.combine(f_old, settings)
    assert np.allclose(sc_new, sc_old)
    assert scoring.candidates(sc_new, n, settings, 6) == old.candidates(sc_old, n, settings, 6)
    ws = make_words("Ну вот смотри. Я пошёл туда и там ничего нет. Ахаха, ору! Короче всё. " * 6, t0=300)
    assert scoring.boundaries(ws, 330, settings, n) == old.boundaries(ws, 330, settings, n)
    assert scoring.word_score(ws, 310, 340) == old.word_score(ws, 310, 340)
    assert scoring.title(ws, 310, 340, 330) == old.title(ws, 310, 340, 330)


def _cands():
    good = make_words("Смотри, сейчас будет. Почему он прыгнул? Ого, это жесть! Сто тысяч рублей!", t0=100)
    flat = make_words("Сейчас я пойду туда. Потом возьму предмет. Дальше отнесу его обратно.", t0=300)
    ad = make_words("Промокод СТРИМ по ссылке в описании, бонус на первый депозит, регистрация за минуту, "
                    "скидка от спонсора, переходите по ссылке.", t0=500)
    out = []
    for ws, score in ((good, 2.0), (flat, 2.5), (ad, 3.0)):
        out.append({"peak": ws[0]["s"] + 4, "start": ws[0]["s"] - 0.2, "end": ws[-1]["e"] + 0.3, "words": ws,
                    "words_range": [ws[0]["s"] - 5, ws[-1]["e"] + 5], "score": score, "title": "",
                    "signals": {"laugh": 1.2, "loud": 0.5, "music": 0.0}})
    return out


def test_smart_off_is_the_old_ranking(settings):
    s = dict(settings, smart_scoring=False)
    cands = _cands()
    ranked = scoring.smart_rank(cands, s)
    assert [c["score"] for c in ranked] == [3.0, 2.5, 2.0]
    assert "semantic" not in ranked[0]
    chosen = scoring.pick(ranked, 2, s)
    assert [c["score"] for c in chosen] == [3.0, 2.5]     # the ad is not filtered in the old mode


def test_smart_rank_semantic_and_ads(settings):
    ranked = scoring.smart_rank(_cands(), settings)
    good =next(c for c in ranked if c["base_score"] == 2.0)
    flat = next(c for c in ranked if c["base_score"] == 2.5)
    ad = next(c for c in ranked if c["base_score"] == 3.0)
    assert ranked[0] is good
    assert good["why"]["semantic"]["points"] > flat["why"]["semantic"]["points"]
    assert ad["why"]["ad"]["points"] < 0 and ad["skip"] == "реклама"
    assert any("реклам" in r for r in ad["reasons"])
    assert good["publish"]["title"] and good["publish"]["hashtags"]["youtube"][0].startswith("#")
    assert any("слышно" in r for r in good["reasons"])
    chosen = scoring.pick(ranked, 3, settings)
    assert ad not in chosen and len(chosen) == 2


def test_rescore_is_idempotent(settings):
    c = _cands()[0]
    scoring.smart_rank([c], settings)
    first = c["score"]
    scoring.rescore(c, settings)
    scoring.rescore(c, settings)
    assert c["score"] == first and c["base_score"] == 2.0


def test_pick_no_overlap_and_topic_dedupe(settings):
    boss1 = make_words("Этот босс с огромным молотом убил меня пять раз подряд, бешеный босс", t0=100)
    boss2 = make_words("Опять босс с молотом, пятый раз подряд убил меня, бешеный босс и молот", t0=400)
    fish = make_words("Пойдём лучше на рыбалку, поймаем щуку и карася на озере возле деревни", t0=700)
    overlap = make_words("Пойдём на рыбалку снова к озеру", t0=702)
    cands = []
    for ws, sc in ((boss1, 5), (boss2, 4), (fish, 3), (overlap, 2.5)):
        cands.append({"start": ws[0]["s"], "end": ws[-1]["e"] + 1, "words": ws, "score": sc, "peak": ws[0]["s"] + 2})
    chosen = scoring.pick(cands, 2, settings)
    assert chosen == [cands[0], cands[2]]
    chosen = scoring.pick(cands, 3, settings)          # not enough different topics: the repeat fills in
    assert chosen == [cands[0], cands[1], cands[2]]
    assert scoring.pick(cands, 3, dict(settings, topic_dedupe=0)) == [cands[0], cands[1], cands[2]]


def test_refine_wrapper(settings):
    ws = make_words("Я нашёл сундук в подвале. И потом там была ловушка. Всё взорвалось у меня перед лицом. "
                    "Вот это было неожиданно! Больше туда не пойду, честно говорю вам всем.")
    s = dict(settings, min_len=5, max_len=20)
    assert scoring.refine(ws, 2.0, 12.0, 6.0, dict(s, smart_boundaries=False), 100) == (2.0, 12.0)
    a, b = scoring.refine(ws, 2.0, 12.0, 6.0, s, 100)
    assert (a, b) != (2.0, 12.0) and 5 <= b - a <= 20


def test_opt_defaults(settings):
    assert scoring.opt(settings, "w_semantic") == scoring.SMART_DEFAULTS["w_semantic"]
    assert scoring.opt(dict(settings, w_semantic=0), "w_semantic") == 0
    assert scoring.opt(dict(settings, smart_scoring=False), "smart_scoring") is False


def test_visual_signal_through_smart_rank(settings, monkeypatch):
    from core import video_signals
    seen = []

    def fake_analyze(src, a, b, s=None, **kw):
        seen.append((src, a, b))
        return {"start": a, "end": b, "fps": 4, "motion": [1.0] * 6 + [9.0, 9.0] + [1.0] * 8,
                "cuts": [a + 7.5], "faces": [], "face_events": [(a + 8.0, "appear")]}

    monkeypatch.setattr(video_signals, "safe_analyze", fake_analyze)
    cands = _cands()[:2]
    s = dict(settings, visual_signals=True)
    ranked = scoring.smart_rank(cands, s, video=lambda c: "src.mp4")
    assert len(seen) == 2 and seen[0][0] == "src.mp4"
    c = ranked[0]
    assert c["visual"]["total"] > 0.5 and c["why"]["visual"]["points"] > 0
    assert any("смена сцены" in r for r in c["reasons"])
    # without visual_signals the video is not touched
    seen.clear()
    scoring.smart_rank(_cands()[:2], settings, video="src.mp4")
    assert not seen
