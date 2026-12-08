import json
import random

import pytest

from core import learn, scoring


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "DIR", tmp_path / "learn")
    return tmp_path / "learn"


def clip(i, laugh, music, chat=0.5):
    return {"id": f"c{i:02d}", "peak": 100 + i, "signals": {"loud": 1.0, "laugh": laugh, "music": music,
                                                            "chat": chat}}


def teach(channel, n=40, seed=1):
    rnd = random.Random(seed)
    for i in range(n):
        laugh, music = rnd.uniform(0, 3), rnd.uniform(0, 3)
        liked = laugh - music + rnd.gauss(0, 0.4) > 0
        learn.record(channel, clip(i, laugh, music, rnd.uniform(0, 2)), "like" if liked else "dislike", "p1")


def test_channel_key():
    assert learn.channel_key({"kind": "twitch", "channel": "Some Streamer!"}) == "twitch_some_streamer"
    assert learn.channel_key("twitch:abc") == "twitch_abc"
    assert learn.channel_key({"kind": "file"}) is None


def test_labels_from_events(store):
    ch = "twitch:me"
    learn.record(ch, clip(1, 1, 0), "rerendered")
    s = learn.load(ch)["samples"][0]
    assert learn.label(s) == (1.0, 0.3)
    learn.record(ch, clip(1, 1, 0), "deleted")
    assert learn.label(learn.load(ch)["samples"][0]) == (0.0, 0.6)
    learn.record(ch, clip(1, 1, 0), "published")
    assert learn.label(learn.load(ch)["samples"][0]) == (1.0, 0.8)
    learn.record(ch, clip(1, 1, 0), "dislike")
    assert learn.label(learn.load(ch)["samples"][0]) == (0.0, 1.0)
    learn.record(ch, clip(1, 1, 0), "like")
    assert learn.label(learn.load(ch)["samples"][0]) == (1.0, 1.0)
    learn.record(ch, clip(1, 1, 0), "unrate")
    assert learn.label(learn.load(ch)["samples"][0]) == (1.0, 0.8)    # back to "published"
    assert len(learn.load(ch)["samples"]) == 1
    assert (store / "twitch_me.json").exists()
    with pytest.raises(ValueError):
        learn.record(ch, clip(1, 1, 0), "loved")


def test_few_labels_no_tuning():
    ch = "kick:few"
    for i in range(3):
        learn.record(ch, clip(i, 2, 0), "like")
    w = {"w_laugh": 1.6, "w_music": -0.8}
    new, summary = learn.adjust(w, ch)
    assert new == w and "мало оценок" in summary
    assert learn.adjust(w, None) == (w, "")


def test_learns_laughter_good_music_bad():
    ch = "twitch:learner"
    teach(ch)
    m = learn.load(ch)["model"]
    assert m and m["n"] == 40
    mult = learn.multipliers(m)
    assert mult["laugh"] > 1.2 and mult["music"] < 0.8
    assert 0.5 <= min(mult.values()) and max(mult.values()) <= 2.01
    w = {"w_loud": 1.0, "w_laugh": 1.6, "w_music": -0.8, "w_chat": 1.5, "w_gun": 0.0}
    new, summary = learn.adjust(w, ch)
    assert new["w_laugh"] > 1.6
    assert new["w_music"] < -0.8          # music is avoided more
    assert new["w_gun"] == 0.0
    assert "смех ×" in summary and "музыка ×0." in summary
    good = learn.predict(ch, {"laugh": 2.8, "music": 0.1, "loud": 1, "chat": 1})
    bad = learn.predict(ch, {"laugh": 0.1, "music": 2.8, "loud": 1, "chat": 1})
    assert good > 0.7 > 0.3 > bad
    st = learn.stats(ch)
    assert st["labelled"] == 40 and st["trained"]


def test_storage_is_plain_json(store):
    teach("vk:json", n=10)
    d = json.loads((store / "vk_json.json").read_text(encoding="utf-8"))
    assert set(d) == {"samples", "model"}
    assert d["samples"][0]["x"]["laugh"] >= 0
    learn.forget("vk:json")
    assert not (store / "vk_json.json").exists()


def test_scoring_tuned_and_rescore_use_the_model(settings):
    ch = "twitch:tuned"
    teach(ch)
    s2, summary = scoring.tuned(settings, ch)
    assert s2["w_laugh"] > settings["w_laugh"] and s2["w_music"] < settings["w_music"]
    assert summary
    assert scoring.tuned(dict(settings, learn=False), ch) == (dict(settings, learn=False), "")
    model = learn.load(ch)["model"]
    good = {"score": 2.0, "signals": {"laugh": 2.8, "music": 0.0, "loud": 1.0, "chat": 1.0}}
    bad = {"score": 2.0, "signals": {"laugh": 0.0, "music": 2.8, "loud": 1.0, "chat": 1.0}}
    scoring.rescore(good, settings, model)
    scoring.rescore(bad, settings, model)
    assert good["score"] > 2.0 > bad["score"]
    assert "learn" in good["why"]
