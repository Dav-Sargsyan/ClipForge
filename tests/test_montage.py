"""The edit (core/montage.py): the plan of the time, words on it, and real clips through ffmpeg."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import audio, compose, montage, paths, render, semantic  # noqa: E402


def clip(**kw):
    c = {"id": "c01", "n": 3, "seg_start": 100.0, "seg_end": 140.0, "start": 102.0, "end": 132.0, "title": "Вот это момент",
         "words": [{"w": "раз", "s": 103.0, "e": 103.4}, {"w": "два.", "s": 114.0, "e": 114.5},
                   {"w": "три", "s": 121.6, "e": 122.1}],
         "heard": {"seg": 100.0, "hits": [[105.0, "laugh", 1.0], [120.0, "scream", 0.8], [125.0, "gun", 1.0]],
                   "quiet": [[106.0, 109.0], [113.8, 116.0], [130.0, 130.5]], "peak": 120.2}}
    c.update(kw)
    return c


class Plan(unittest.TestCase):
    def test_nothing_on_is_one_piece(self):
        pl = montage.plan(clip(), {})
        self.assertTrue(montage.single(pl))
        self.assertEqual(pl["dur"], 30.0)
        self.assertEqual(montage.titles(clip(), {}, pl), [])

    def test_silences_go_but_words_stay(self):
        pl = montage.plan(clip(), {"pauses": "soft"})
        self.assertEqual([(p["a"], p["b"]) for p in pl["pieces"]],
                         [(102.0, 106.1667), (108.8333, 114.6667), (115.8333, 132.0)])
        self.assertAlmostEqual(pl["dur"], 30 - 2.6667 - 1.1667, places=2)
        ws = montage.words(clip()["words"], pl)
        self.assertEqual([w["w"] for w in ws], ["раз", "два.", "три"])
        self.assertAlmostEqual(ws[1]["s"], 12 - 2.6667, places=2)

    def test_teaser_and_frozen_ad(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            ad = f.name
        o = {"teaser": True, "ad": {"on": True, "file": ad, "len": 4, "mark": "Реклама. erid: x"}}
        pl = montage.plan(clip(), o)
        self.assertTrue(pl["pieces"][0]["teaser"])
        self.assertAlmostEqual(pl["teaser"], 2.0, delta=0.05)
        hold = next(p for p in pl["pieces"] if "len" in p)
        self.assertAlmostEqual(hold["a"], 114.6, delta=0.05)      # after «два.», in the long pause
        self.assertAlmostEqual(pl["dur"], 36.0, delta=0.05)
        self.assertEqual(pl["ad"], [hold["t"], round(hold["t"] + 4, 3)])
        self.assertAlmostEqual(montage.to_out(pl, 121.0), 121 - 102 + 6, delta=0.05)
        ids = [t["id"] for t in montage.titles(clip(), dict(o, hook="start", part=True), pl)]
        self.assertEqual(ids, ["hook", "part", "ad", "mark"])
        # not frozen: the time stays, the ad only lies on top
        o["ad"]["freeze"] = False
        pl = montage.plan(clip(), dict(o, teaser=False))
        self.assertEqual(pl["dur"], 30.0)
        self.assertAlmostEqual(pl["ad"][0], 12.6, delta=0.05)

    def test_zoom_follows_the_hits(self):
        pl = montage.plan(clip(), {})
        mv = montage.moves(clip(), {"zoom": "strong", "shake": True}, pl)
        self.assertEqual(len(mv), 3)
        self.assertEqual(mv[0][2:], [0.2, 0.0])     # laughter: a zoom
        self.assertEqual(mv[2][2], 0.05)            # a shot: a shake
        self.assertEqual(montage.moves(clip(), {}, pl), [])

    def test_wrap(self):
        self.assertEqual(montage.wrap("Он реально это сделал на стриме при всех", 62).count("\n"), 1)
        self.assertLessEqual(montage.wrap("слово " * 40, 62).count("\n"), 2)

    def test_listen(self):
        sr = audio.SR
        rng = np.random.default_rng(1)
        x = rng.normal(0, 0.05, sr * 20)
        x[5 * sr:7 * sr] *= 0.005          # a silence
        x[12 * sr:13 * sr] *= 8            # a scream
        h = montage.listen(x.astype(np.float32), 50.0, None, 63)
        self.assertEqual(len(h["quiet"]), 1)
        self.assertAlmostEqual(h["quiet"][0][0], 55, delta=0.1)
        self.assertAlmostEqual(h["hits"][0][0], 62, delta=0.4)
        self.assertTrue(61.9 <= h["peak"] <= 63.1)

    def test_casino_talk(self):
        ws = [{"w": w, "s": i, "e": i + 0.5} for i, w in enumerate("сделал ставку и поймал занос на бонуске".split())]
        self.assertTrue(semantic.casino(ws, 0, 10))
        ws = [{"w": w, "s": i, "e": i + 0.5} for i, w in enumerate("сделал ставку на этого героя и погнали".split())]
        self.assertFalse(semantic.casino(ws, 0, 10))


class Twin(unittest.TestCase):
    """ui/montage.js gives the same edit as core/montage.py."""

    def test_same_as_the_page(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            ad = f.name
        looks = [{}, {"pauses": "soft"}, {"pauses": "hard", "teaser": True, "zoom": "soft"},
                 {"teaser": True, "zoom": "strong", "shake": True, "hook": "all", "part": True, "hook_style": "plain",
                  "ad": {"on": True, "file": ad, "len": 3.3, "mark": "Реклама. ООО «Ромашка», erid: 2VtzqwXYZ"}},
                 {"pauses": "hard", "shake": True, "hook": "start", "ad": {"on": True, "file": ad, "freeze": False, "at": 9.2}},
                 {"pauses": "soft", "part": True, "hook": "all", "hook_text": "Он реально это сделал, и чат просто взорвался от смеха",
                  "ad": {"on": True, "file": ad, "at": 5.5}}]
        clips = [clip(), clip(start=103.37, end=121.9), clip(publish={"hook": "Смотри до конца"})]
        want, jobs = [], []
        for c in clips:
            for o in looks:
                pl = montage.plan(c, o)
                want.append([pl, montage.words(c["words"], pl), montage.moves(c, o, pl),
                             [{k: t[k] for k in ("id", "y", "start", "end")} | {"text": t.get("text")}
                              for t in montage.titles(c, o, pl)]])
                jobs.append([c, o])
        js = """const M=require(process.argv[1]);const J=JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(J.map(([c,o])=>{const p=M.plan(c,o);return [p,M.words(c.words,p),M.moves(c,o,p),
M.titles(c,o,p).map(t=>({id:t.id,y:t.y,start:t.start,end:t.end,text:t.text??null}))]})))"""
        r = subprocess.run([node, "-e", js, str(ROOT / "ui" / "montage.js")], input=json.dumps(jobs), capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

        def near(a, b, at=""):
            if isinstance(a, dict):
                self.assertEqual(set(a), set(b), at)
                for k in a:
                    near(a[k], b[k], f"{at}.{k}")
            elif isinstance(a, (list, tuple)):
                self.assertEqual(len(a), len(b), at)
                for i, (x, y) in enumerate(zip(a, b)):
                    near(x, y, f"{at}[{i}]")
            elif isinstance(a, (int, float)) and not isinstance(a, bool):
                self.assertAlmostEqual(a, b, delta=0.0011, msg=at)
            else:
                self.assertEqual(a, b, at)
        near(want, json.loads(r.stdout))


class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths.add_tools_to_path({})
        cls.tmp = Path(tempfile.mkdtemp(prefix="cf_mont_"))
        cls.seg = cls.tmp / "seg.mp4"
        cls.ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=16", "-f", "lavfi", "-i", "sine=f=440:d=16", "-c:v",
                "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", cls.seg)
        cls.ad = cls.tmp / "ad.mp4"
        cls.ff("-f", "lavfi", "-i", "color=red:s=640x360:r=30:d=2", "-f", "lavfi", "-i", "sine=f=2000:d=2", "-c:v",
                "libx264", "-c:a", "aac", "-shortest", cls.ad)
        cls.mus = cls.tmp / "m.wav"
        cls.ff("-f", "lavfi", "-i", "sine=f=200:d=3", cls.mus)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def ff(*a):
        r = subprocess.run([paths.ffmpeg(), "-v", "error", "-y", *map(str, a)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-1500:]

    def make(self, name, o, **kw):
        c = {"id": "c01", "n": 1, "seg_file": str(self.seg), "seg_start": 100.0, "seg_end": 116.0, "start": 101.0, "end": 113.0,
             "title": "Вот это момент", "words": [{"w": "привет", "s": 102.0, "e": 102.6}, {"w": "мир.", "s": 106.0, "e": 106.5}],
             "facecam": {"x": 0.7, "y": 0.05, "w": 0.25, "h": 0.25}, "layout": "facecam",
             "heard": {"seg": 100.0, "hits": [[108.0, "scream", 1.0], [110.5, "gun", 1.0]],
                       "quiet": [[103.0, 105.0]], "peak": 108.5}}
        c.update(kw)
        out = self.tmp / (name + ".mp4")
        render.render(c, dict({"encoder": "x264", "quality": 30, "subtitles": True, "sub_style": "pop"}, **o), out)
        r = subprocess.run([paths.ffprobe(), "-v", "error", "-show_entries", "stream=codec_type,duration,width,height", "-of",
                            "json", str(out)], capture_output=True, text=True)
        st = {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}
        return c, out, st

    def test_everything_at_once(self):
        o = {"teaser": True, "pauses": "soft", "zoom": "strong", "shake": True, "hook": "all", "part": True, "bar": True,
             "tone": "bright", "vignette": True, "particles": "snow", "music": str(self.mus), "music_vol": 0.3,
             "ad": {"on": True, "file": str(self.ad), "len": 2, "mark": "Реклама"}, "sub_bleep": "off",
             "zones": [{"x": 0.0, "y": 0.6, "w": 0.3, "h": 0.2, "mode": "blur"}, {"x": 0.4, "y": 0, "w": 0.2, "h": 0.1, "mode": "black"}]}
        c, out, st = self.make("all", o)
        pl = montage.plan(c, o)
        self.assertEqual((st["video"]["width"], st["video"]["height"]), (1080, 1920))
        self.assertAlmostEqual(float(st["video"]["duration"]), pl["dur"], delta=0.1)
        self.assertAlmostEqual(float(st["audio"]["duration"]), pl["dur"], delta=0.15)
        from PIL import Image
        fr = self.tmp / "f.png"
        self.ff("-ss", f"{pl['ad'][0] + 1:.2f}", "-i", out, "-frames:v", "1", fr)
        r, g, b = Image.open(fr).convert("RGB").getpixel((540, int(1920 * 0.45)))
        self.assertTrue(r > 170 and g < 90, (r, g, b))        # the ad is on the screen
        x = audio.extract(out)[int((pl["ad"][0] + 0.5) * audio.SR):int((pl["ad"][0] + 1.5) * audio.SR)]
        f = np.abs(np.fft.rfft(x))
        self.assertAlmostEqual(np.argmax(f) * audio.SR / len(x), 2000, delta=60)   # its own sound, the stream is silent
        ass = (out.parent / "_src" / "all.ass").read_text(encoding="utf-8")
        self.assertIn("ПРИВЕТ", ass)

    def test_every_layout_moves(self):
        for lay in ("blur", "crop", "full"):
            c, out, st = self.make(lay, {"zoom": "soft", "teaser": True}, layout=lay)
            self.assertAlmostEqual(float(st["video"]["duration"]), 14.0, delta=0.15)


class HookPlace(unittest.TestCase):
    def test_not_over_the_face(self):
        o = {"hook": "all", "layout": "facecam", "cam_pos": "top"}
        self.assertGreater(montage.hook_y(o), 0.5)
        self.assertLess(montage.hook_y(dict(o, cam_pos="bottom")), 0.2)
        self.assertLess(montage.hook_y(dict(o, layout="blur")), 0.2)
        self.assertEqual(montage.hook_y(dict(o, hook_y=0.3)), 0.3)


if __name__ == "__main__":
    unittest.main()
