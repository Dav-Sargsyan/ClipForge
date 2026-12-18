"""What works by itself: watched channels, the Telegram bot, the search for banners, settings of older versions."""
import json
import subprocess
import time

import pytest

from core import follow, montage, paths, publish, settings, telegram, watch, zones


# ---------- channels ----------
@pytest.mark.parametrize("text,want", [
    ("evelone2004", ("twitch", "https://www.twitch.tv/evelone2004", "evelone2004")),
    ("https://www.twitch.tv/Buster/videos?filter=all", ("twitch", "https://www.twitch.tv/buster", "buster")),
    ("m.youtube.com/@Some.Channel/streams", ("youtube", "https://www.youtube.com/@Some.Channel", "Some.Channel")),
    ("kick.com/Name", ("kick", "https://kick.com/name", "name")),
])
def test_clean_url(text, want):
    assert watch.clean_url(text) == want


@pytest.mark.parametrize("text", ["", "https://www.twitch.tv/videos/123456", "https://example.com/a", "twitch.tv/directory", "два слова"])
def test_clean_url_refuses(text):
    with pytest.raises(ValueError):
        watch.clean_url(text)


def test_in_hours():
    assert all(watch.in_hours(h, 0, 0) for h in range(24))
    assert watch.in_hours(10, 9, 18) and not watch.in_hours(18, 9, 18)
    assert watch.in_hours(23, 22, 6) and watch.in_hours(5, 22, 6) and not watch.in_hours(6, 22, 6)


class World:
    """A channel without the internet: what is on the air and what recordings it has."""
    def __init__(self, monkeypatch, tmp_path, **s):
        monkeypatch.setattr(watch, "FILE", tmp_path / "streamers.json")
        monkeypatch.setattr(watch, "RUNS", tmp_path / "autoruns.json")
        self.stream, self.recs, self.runs, self.lives, self.said, self.air = None, [], [], [], [], False
        from core import live
        monkeypatch.setattr(live, "find_stream", lambda url, st=None: self.stream)
        monkeypatch.setattr(watch, "recordings", lambda *a, **k: list(self.recs))
        self.s = dict(auto_day_limit=2, auto_from=0, auto_to=0, auto_min_free=0, **s)
        self.w = self.make()

    def make(self):
        return watch.Watcher(lambda: self.s, lambda s, url, title: self.runs.append(url), lambda s: self.lives.append(s["name"]),
                             lambda: self.air, lambda *a: self.said.append(a), thread=False)

    def rec(self, i, live=False):
        self.recs.insert(0, {"id": str(i), "url": f"u{i}", "title": f"стрим {i}", "live": live})

    def look(self):
        for s in self.w.list:
            self.w.check(s["id"])
        self.w.step()


def test_only_new_recordings_are_cut(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    x.rec(1), x.rec(2)
    x.w.add("name1")
    x.look()
    assert x.runs == []                         # what was there before stays untouched
    x.rec(3)
    x.look(), x.look()
    assert x.runs == ["u3"] and len(x.said) == 1
    x.w = x.make()                              # the program was restarted
    x.look()
    assert x.runs == ["u3"] and x.w.list[0]["made"] == 1


def test_a_growing_recording_waits(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    x.w.add("name1")
    x.look()
    x.rec(5, live=True)
    x.stream = {"id": "a", "title": "t"}
    x.look()
    assert x.runs == [] and "после него" in x.w.list[0]["status"]
    x.stream, x.recs[0]["live"] = None, False
    x.look()
    assert x.runs == ["u5"]


def test_day_limit_and_hours(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    x.w.add("name1")
    x.look()
    for i in range(1, 5):
        x.rec(i)
    x.look()
    assert x.runs == ["u1", "u2"] and "Лимит" in x.w.list[0]["status"]      # the oldest first, two a day
    x.s["auto_day_limit"] = 9
    h = time.localtime().tm_hour
    x.s.update(auto_from=(h + 2) % 24, auto_to=(h + 3) % 24)
    x.look()
    assert len(x.runs) == 2 and "часов" in x.w.list[0]["status"]
    x.s.update(auto_from=0, auto_to=0)
    x.look()
    assert x.runs == ["u1", "u2", "u3", "u4"]


def test_live_once_per_stream(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    x.w.add("kick.com/name")
    x.look()
    assert x.lives == []
    x.stream = {"id": "a", "title": "t"}
    x.look()
    x.air = True
    x.look()
    assert x.lives == ["name"]
    x.air = False                               # stopped by hand: not started again for the same stream
    x.look()
    assert x.lives == ["name"]
    x.stream = {"id": "b", "title": "t"}
    x.look()
    assert x.lives == ["name", "name"]


def test_channel_off_and_twice(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    s = x.w.add("name1")
    with pytest.raises(ValueError):
        x.w.add("https://twitch.tv/NAME1")
    x.look()
    x.w.set(s["id"], {"on": False, "url": "http://evil"})
    assert s["url"].endswith("/name1")
    x.rec(1)
    x.look()
    assert x.runs == []


def test_an_error_is_shown_and_does_not_stop_others(monkeypatch, tmp_path):
    x = World(monkeypatch, tmp_path)
    x.w.add("name1"), x.w.add("name2")

    def recordings(kind, url, *a, **k):
        if "name1" in url:
            raise RuntimeError("ERROR: no such channel")
        return []
    monkeypatch.setattr(watch, "recordings", recordings)
    x.look()
    assert "no such channel" in x.w.list[0]["error"] and not x.w.list[1]["error"]


# ---------- Telegram ----------
TOKEN = "123456789:" + "A" * 35


@pytest.fixture
def tg(monkeypatch, tmp_path):
    sent, keys, acts = [], {}, []
    monkeypatch.setattr(telegram, "FILE", tmp_path / "telegram.json")
    monkeypatch.setattr(publish, "keys", lambda: dict(keys))
    monkeypatch.setattr(publish, "save_keys", lambda **k: keys.update(k))

    def call(token, method, data=None, files=None, timeout=30):
        sent.append((method, dict(data or {})))
        return {"username": "my_bot"} if method == "getMe" else {}
    monkeypatch.setattr(telegram, "call", call)
    b = telegram.Bot(lambda *a: acts.append(a) or "Готово", lambda url: "В очереди: " + url, lambda: "Тихо", thread=False)
    b.sent, b.k, b.acts = sent, keys, acts
    return b


def msg(chat, text, kind="private"):
    return {"update_id": 1, "message": {"chat": {"id": chat, "type": kind, "username": "u"}, "text": text}}


def press(chat, data):
    return {"update_id": 2, "callback_query": {"id": "q", "data": data, "message": {"message_id": 7, "chat": {"id": chat}}}}


def test_pairing_by_code_only(tg):
    with pytest.raises(telegram.TgError):
        tg.connect("not a token")
    v = tg.connect(TOKEN)
    assert TOKEN not in json.dumps(v) and len(v["code"]) == 6 and not v["connected"]
    tg.handle(msg(5, "000"), TOKEN)
    tg.handle(msg(5, ""), TOKEN)
    tg.handle(msg(5, v["code"], "group"), TOKEN)
    assert not tg.k.get("tg_chat")
    tg.handle(msg(5, v["code"]), TOKEN)
    assert tg.k["tg_chat"] == 5 and tg.view()["connected"] and not tg.code


def test_a_stranger_is_ignored(tg, tmp_path):
    tg.k.update(tg_token=TOKEN, tg_chat=5)
    tg.items = {"s1": ["folder", 3]}
    tg.handle(msg(6, "https://twitch.tv/videos/1"), TOKEN)
    tg.handle(press(6, "delete:s1"), TOKEN)
    assert tg.sent == [] and tg.acts == []


def test_buttons_and_links(tg, tmp_path):
    tg.k.update(tg_token=TOKEN, tg_chat=5)
    f = tmp_path / "c.mp4"
    f.write_bytes(b"0" * 100)
    tg.send_clip(tmp_path, {"id": 3, "file": str(f), "title": "Клип"})
    sid = next(iter(tg.items))
    assert tg.sent[-1][0] == "sendVideo" and sid in tg.sent[-1][1]["reply_markup"]
    tg.handle(press(5, "sure:" + sid), TOKEN)
    assert tg.acts == [] and "Да, удалить" in str(json.loads(tg.sent[-1][1]["reply_markup"]))      # deleting asks once more
    tg.handle(press(5, "plan:" + sid), TOKEN)
    tg.handle(press(5, "format:" + sid), TOKEN)
    assert tg.acts == [("plan", str(tmp_path), 3)]
    tg.handle(msg(5, "глянь https://www.twitch.tv/videos/123 ок"), TOKEN)
    assert tg.sent[-1][1]["text"] == "В очереди: https://www.twitch.tv/videos/123"
    tg.handle(msg(5, "/status"), TOKEN)
    assert tg.sent[-1][1]["text"] == "Тихо"


# ---------- banners ----------
def test_finds_a_still_banner(ffmpeg_dir, tmp_path):
    f = tmp_path / "v.mp4"
    subprocess.run([f"{ffmpeg_dir}/ffmpeg.exe", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=10:d=6,hue=h=t*60,rotate=t/3",
                    "-f", "lavfi", "-i", "color=0x102040:s=300x110:r=10:d=6", "-f", "lavfi", "-i", "rgbtestsrc=s=260x24:r=10:d=6",
                    "-filter_complex", "[1][2]overlay=20:20[b0];[b0]drawgrid=w=20:h=14:t=2:c=white[b];[0][b]overlay=930:40",
                    "-pix_fmt", "yuv420p", str(f)], check=True)
    got = zones.find(str(f), 6)
    assert got, "no banner found"
    b = dict(x=930 / 1280, y=40 / 720, w=300 / 1280, h=110 / 720)
    assert zones._overlap(b, got[0]) > 0.8 and zones._overlap(got[0], b) > 0.7
    assert not zones.find(str(f), 6, cam=dict(x=.6, y=0, w=.4, h=.4))


# ---------- settings ----------
@pytest.mark.parametrize("old,mode,which", [("off", "off", "best"), ("best", "auto", "best"), ("all", "auto", "all")])
def test_posting_by_itself_moves_over(monkeypatch, tmp_path, old, mode, which):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"rev": 2, "sub_effect": "pop", "auto_pub": old, "clips": 7}), encoding="utf-8")
    monkeypatch.setattr(paths, "SETTINGS", f)
    s = settings.load()
    assert (s["pub_mode"], s["auto_pub"], s["clips"], s["rev"]) == (mode, which, 7, settings.REV)


# ---------- the words over the animation, the choice of a scene ----------
def test_question_over_the_animation():
    clip = {"id": 1, "seg_start": 0, "seg_end": 20, "start": 0, "end": 20, "words": []}
    o = {"layout": "retention", "ret_text": "Сможет выбраться?", "split_share": 0.5}
    pl = montage.plan(clip, o)
    assert [t["text"] for t in montage.titles(clip, o, pl) if t.get("id") == "ask"] == ["Сможет выбраться?"]
    assert not [t for t in montage.titles(clip, dict(o, layout="cam"), pl) if t.get("id") == "ask"]


# ---------- the frame after the face ----------
def test_camera_follows_and_jumps():
    face = [[(0.5 + 0.01 * (i % 2), 0.2)] for i in range(12)] + [[(0.8, 0.2)]] * 12
    still = follow.camera(face[:12], [None] * 12)
    assert len({x for _, x in still}) == 1                          # a nodding head does not shake the frame
    walk = follow.camera(face, [None] * 24)
    assert follow.at(walk, 2.5) < 0.6 and follow.at(walk, 5.5) > 0.77     # goes after it smoothly
    assert max(abs(follow.at(walk, t / 30) - follow.at(walk, t / 30 + 1 / 30)) for t in range(170)) < 0.03
    cut = follow.camera(face, [None] * 12 + [2.9] + [None] * 11)
    assert follow.at(cut, 2.89) < 0.52 and follow.at(cut, 2.91) > 0.79    # on a cut it is there at once
    assert follow.camera([[(0.1, 0.05)]] * 20, [None] * 20) == []       # a webcam in the corner
    assert follow.camera([[]] * 20, [None] * 20) == []


def test_camera_over_the_edit():
    path = [[0, 0.2], [10, 0.7]]
    pl = {"pieces": [{"a": 0, "b": 2, "t": 0}, {"a": 2, "len": 3, "t": 2}, {"a": 6, "b": 8, "t": 5}]}
    rows = follow.on_clip(path, pl)
    assert [r[:2] for r in rows] == [[0, 2], [2, 5], [5, 7]]
    assert rows[1][2] == rows[1][3] == pytest.approx(0.3) and rows[2][2] == pytest.approx(0.5)

    def val(t):
        e = follow.expr(rows)
        return eval(e, {"gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "t": t})
    assert val(1) == pytest.approx(0.25, abs=1e-3) and val(4) == pytest.approx(0.3, abs=1e-3) and val(6) == pytest.approx(0.55, abs=1e-3)
