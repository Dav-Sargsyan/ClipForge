"""The picture layers through real ffmpeg: every layout in every format renders and has the right size.

    python -m unittest discover -s tests
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import compose, paths, projects, render, subtitles  # noqa: E402

NO_WINDOW = 0x08000000


def ff(*args):
    r = subprocess.run([paths.ffmpeg(), "-v", "error", "-y", *map(str, args)], capture_output=True, text=True,
                       creationflags=NO_WINDOW)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])


def probe(path):
    r = subprocess.run([paths.ffprobe(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    d = json.loads(r.stdout)
    return d["streams"][0]["width"], d["streams"][0]["height"], float(d["format"]["duration"])


class Compose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths.add_tools_to_path({})
        cls.tmp = Path(tempfile.mkdtemp(prefix="cf_test_"))
        cls.seg = cls.tmp / "seg.mp4"        # a 1920x1080 "stream" with sound
        ff("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=6", "-f", "lavfi", "-i", "sine=f=440:d=6",
           "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", cls.seg)
        cls.bg = cls.tmp / "bg.mp4"          # a short background video for the split layout (gets looped)
        ff("-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30", "-t", "2", "-c:v", "libx264", "-preset", "ultrafast",
           cls.bg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def clip(self, **kw):
        c = {"id": "c01", "seg_file": str(self.seg), "seg_start": 100.0, "seg_end": 106.0, "start": 101.0,
             "end": 104.0, "words": [{"w": "привет", "s": 101.2, "e": 101.6}, {"w": "мир", "s": 101.7, "e": 102.2}],
             "facecam": {"x": 0.7, "y": 0.05, "w": 0.25, "h": 0.25}}
        c.update(kw)
        return c

    def settings(self, **kw):
        s = {"encoder": "x264", "quality": 30, "subtitles": True, "sub_style": "pop", "cam_share": 0.36}
        s.update(kw)
        return s

    def test_retention_layout(self):
        """«Стрим + залипалка»: the animation is made for the clip (its length, the lower part's size), its
        clicks are mixed in, the choice is fixed in the clip; a still doesn't wait for the animation."""
        from core import retention
        out = self.tmp / "ret.mp4"
        c = self.clip(layout="retention")
        s = self.settings(ret_scene="plinko", format="4:5", split_share=0.6, ret_volume=0.3)
        render.render(c, s, out)
        self.assertEqual(probe(out)[:2], (1080, 1350))
        self.assertAlmostEqual(probe(out)[2], 3.0, delta=0.25)
        self.assertEqual(c["ret_scene"], "plinko")
        self.assertEqual(probe(c["ret_file"])[:2], (1080, 1350 - compose.even(1350 * 0.6)))
        self.assertEqual(c["ret_params"], retention.resolve_params("plinko", c["ret_params"]))
        again = compose.ret_choice(c, compose.options(c, s))
        self.assertEqual(again, (c["ret_scene"], c["ret_seed"], c["ret_params"]))   # stays the same clip
        # random scene: different clips may differ, the same clip always gets the same
        a = compose.ret_choice({"id": "a", "seg_file": "x"}, {"ret_scene": "random"})
        self.assertEqual(a, compose.ret_choice({"id": "a", "seg_file": "x"}, {"ret_scene": "random"}))
        still = self.tmp / "ret.jpg"
        c2 = self.clip(id="c09", layout="retention")
        render.still(c2, s, 1.0, still, width=540)
        self.assertTrue(still.exists())
        self.assertNotIn("ret_file", c2)

    def test_overlays_chroma_key_and_text(self):
        """A picture on green: the green is cut out (the frame shows through), a red square stays; text renders."""
        from PIL import Image
        from core import overlays
        pic = self.tmp / "logo.png"
        im = Image.new("RGB", (200, 200), (0, 255, 0))
        im.paste((255, 0, 0), (60, 60, 140, 140))
        im.save(pic)
        self.assertEqual(overlays.auto_key(pic), ("#00FF00", "chroma"))
        # a photo (corners all different): «auto» cuts nothing; a grey background is keyed by RGB
        import numpy as np
        photo = self.tmp / "photo.jpg"
        Image.fromarray(np.random.default_rng(1).integers(0, 255, (120, 160, 3), dtype=np.uint8)).save(photo)
        self.assertIsNone(overlays.auto_key(photo))
        grey = self.tmp / "grey.png"
        g = Image.new("RGB", (100, 100), (40, 40, 40))
        g.paste((200, 30, 30), (30, 30, 70, 70))
        g.save(grey)
        self.assertEqual(overlays.auto_key(grey), ("#282828", "rgb"))
        # over the black band above the picture («full» layout), so the frame behind it is known
        ovs = [{"type": "image", "file": str(pic), "x": 0.5, "y": 0.2, "w": 0.5, "key": "auto"},
               {"type": "text", "text": "Подпишись\nна канал", "x": 0.5, "y": 0.85, "size": 80, "box": True,
                "anim": "fade", "start": 0.5},
               {"type": "image", "file": str(self.tmp / "missing.png")}]   # skipped
        out = self.tmp / "ov.mp4"
        c = self.clip(layout="full", overlays=ovs, words=[])
        render.render(c, self.settings(subtitles=False), out)
        self.assertEqual(probe(out)[:2], (1080, 1920))
        frame = self.tmp / "ov.png"
        ff("-ss", "1.5", "-i", out, "-frames:v", "1", frame)
        px = Image.open(frame).convert("RGB")
        r, g, b = px.getpixel((540, 384))           # the red square in the middle
        self.assertTrue(r > 180 and g < 90, (r, g, b))
        r, g, b = px.getpixel((540 - 230, 384))     # where the green was: the black band shows through
        self.assertTrue(max(r, g, b) < 40, (r, g, b))
        self.assertTrue(overlays.text_png(overlays.clean(ovs[1])).exists())

    def test_swears_hidden_and_bleeped(self):
        """«Мат»: the word is «Б*****» in the subtitles; the sound is silent (mute) or a 1 kHz beep there."""
        import numpy as np
        from core import audio, censor, render
        words = [{"w": "привет", "s": 101.2, "e": 101.6}, {"w": "блядь,", "s": 102.5, "e": 103.0}]
        self.assertEqual(censor.spans(words, 101.0, 104.0), [(1.46, 2.04)])
        for mode in ("mute", "beep"):
            out = self.tmp / f"bleep_{mode}.mp4"
            render.render(self.clip(words=words, id="b" + mode), self.settings(sub_censor="first", sub_bleep=mode), out)
            ass = (out.parent / "_src" / (out.stem + ".ass")).read_text(encoding="utf-8")
            self.assertIn("Б****", ass)
            self.assertNotIn("БЛЯДЬ", ass)
            x = audio.extract(out)
            sr = audio.SR
            inside, outside = x[int(1.6 * sr):int(1.9 * sr)], x[int(0.4 * sr):int(1.2 * sr)]
            rms = lambda a: float(np.sqrt(np.mean(a * a)))  # noqa: E731
            self.assertGreater(rms(outside), 0.02)
            if mode == "mute":
                self.assertLess(rms(inside), rms(outside) * 0.1)
            else:
                f = np.abs(np.fft.rfft(inside))
                self.assertAlmostEqual(np.argmax(f) * sr / len(inside), 1000, delta=40)   # the beep, not the 440

    def test_parallel_render_and_resume(self):
        """pipeline.Job renders 2 clips at a time and, run again, renders only what is missing."""
        from core import pipeline
        pdir = self.tmp / "proj"
        pdir.mkdir(exist_ok=True)
        proj = {"dir": str(pdir), "clips": [self.clip(id=f"c{n:02d}", n=n, title=f"клип {n}", layout="blur",
                                                      words_range=[100, 106]) for n in (1, 2, 3)]}
        job = pipeline.Job("x", {"clips": 3}, checkpoint=None)
        job.stage("render")
        s = self.settings(render_workers=2, sub_style="pop")
        job._render_all(proj, pdir, s)
        files = [Path(c["file"]) for c in proj["clips"]]
        self.assertTrue(all(f.exists() for f in files))
        self.assertTrue(json.loads(projects.project_file(pdir).read_text(encoding="utf-8"))["clips"][2]["rendered"])
        kept = files[0].stat().st_mtime_ns
        files[1].unlink()
        job._render_all(proj, pdir, s)
        self.assertTrue(files[1].exists())
        self.assertEqual(files[0].stat().st_mtime_ns, kept)   # not rendered again

    def test_every_layout_and_format(self):
        cases = []
        for fmt, (_, oh) in compose.FORMATS.items():
            for layout in ("facecam", "blur", "crop", "full", "split"):
                cases.append((fmt, oh, layout, {}))
        cases += [("9:16", 1920, "facecam", {"cam_pos": "bottom", "cam_width": 0.6, "sep": 6, "sep_color": "#FFD400"}),
                  ("9:16", 1920, "split", {"sep": 4, "split_share": 0.5, "split_zoom": 1.4})]
        for fmt, oh, layout, extra in cases:
            with self.subTest(fmt=fmt, layout=layout, **extra):
                s = self.settings(format=fmt, layout=layout, split_video=str(self.bg), **extra)
                c = self.clip(layout=layout)
                out = self.tmp / f"out_{fmt.replace(':', 'x')}_{layout}_{len(extra)}.mp4"
                render.render(c, s, out)
                w, h, d = probe(out)
                self.assertEqual((w, h), (1080, oh))
                self.assertAlmostEqual(d, 3.0, delta=0.25)
                if layout == "split":
                    self.assertEqual(c["split_file"], str(self.bg))   # remembered for re-renders

    def test_split_folder_picks_per_clip(self):
        folder = self.tmp / "bgs"
        folder.mkdir(exist_ok=True)
        for i in range(4):
            shutil.copy(self.bg, folder / f"v{i}.mp4")
        o = {"split_video": str(folder)}
        picks = {compose.split_source({"id": f"c{i:02d}", "seg_file": "x"}, o) for i in range(12)}
        self.assertGreater(len(picks), 1)
        self.assertEqual(compose.split_source({"id": "c01", "seg_file": "x"}, o),
                         compose.split_source({"id": "c01", "seg_file": "x"}, o))

    def test_missing_pieces_fall_back_to_blur(self):
        self.assertEqual(compose.layout_of({}, {"layout": "facecam"}), "blur")
        self.assertEqual(compose.layout_of({}, {"layout": "split", "split_video": str(self.tmp / "nope.mp4")}), "blur")
        self.assertEqual(compose.layout_of({}, {"layout": "weird"}), "blur")

    def test_subtitle_position_follows_layout(self):
        self.assertAlmostEqual(compose.subtitle_y("facecam", {"cam_share": 0.4}), 0.49)
        self.assertAlmostEqual(compose.subtitle_y("facecam", {"cam_share": 0.4, "cam_pos": "bottom"}), 0.53)
        self.assertAlmostEqual(compose.subtitle_y("split", {"split_share": 0.55}), 0.55)
        ass = subtitles.build([{"w": "да", "s": 0.1, "e": 0.5}], 0, 2, {"sub_style": "pop"}, "blur", frame_h=1350,
                              auto_y=0.5)
        self.assertIn("PlayResY: 1350", ass)
        self.assertIn("\\pos(540,675)", ass)

    def test_still_has_the_look(self):
        out = self.tmp / "still.jpg"
        render.still(self.clip(layout="facecam"), self.settings(layout="facecam", format="4:5"), 1.0, out, width=540)
        self.assertTrue(out.exists() and out.stat().st_size > 1000)
        w, h, _ = probe(out)
        self.assertEqual((w, h), (540, 676))


if __name__ == "__main__":
    unittest.main()


def test_titles_hide_swears_with_the_subtitles():
    from core import censor
    c = {"title": "Блядь, ебаные долбоёбы", "publish": {"title": "Блядь, ебаные долбоёбы", "hook": "сука!", "description": "небо"}}
    censor.clean_clip(c, "first")
    assert "Блядь" not in c["title"] and c["title"].startswith("Б") and "долбоёбы" not in c["title"]
    from core.projects import safe_name
    assert safe_name("Б****, на") == "Б\uff0a\uff0a\uff0a\uff0a, на"
    for ok in ("небо", "хлеб", "себе", "требовать", "уехал", "убийца"):
        assert not censor.is_swear(ok), ok
    assert c["publish"]["hook"] == "с***!" and c["publish"]["description"] == "небо"
    d = {"title": "Блядь"}
    censor.clean_clip(d, "off")
    assert d["title"] == "Блядь"
