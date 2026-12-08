"""Presets (core/presets.py) and the run queue (core/jobs.py), on temporary folders."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import jobs, presets, settings as cfg  # noqa: E402


class Presets(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cf_presets_"))
        self._dir = presets.DIR
        presets.DIR = self.tmp / "presets"

    def tearDown(self):
        presets.DIR = self._dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_builtins_are_complete_and_valid(self):
        for pid, p in presets.BUILTIN.items():
            self.assertEqual(presets.clean(p["values"]), p["values"], pid)
            for k in p["values"]:
                self.assertIn(k, cfg.DEFAULTS, f"{pid}: {k}")

    def test_save_copy_rename_delete(self):
        s = dict(cfg.DEFAULTS, sub_hl="#FF0000", layout="split", sep=4)
        pid = presets.save("Мой", presets.capture(s))
        p = presets.get(pid)
        self.assertEqual((p["name"], p["values"]["sub_hl"], p["values"]["layout"]), ("Мой", "#FF0000", "split"))
        cp = presets.duplicate(pid)
        self.assertEqual(presets.get(cp)["name"], "Мой — копия")
        presets.rename(cp, "Другой")
        self.assertEqual(presets.get(cp)["name"], "Другой")
        presets.delete(pid)
        self.assertIsNone(presets.get(pid))
        with self.assertRaises(ValueError):
            presets.delete("clean")
        with self.assertRaises(ValueError):
            presets.save("x", {}, "clean")
        with self.assertRaises(ValueError):
            presets.get("../settings")

    def test_export_import_roundtrip(self):
        pid = presets.save("Экспорт", dict(presets.BUILTIN["gaming"]["values"], split_video=r"C:\secret\bg.mp4"))
        f = self.tmp / "p.cfpreset"
        presets.export(pid, f)
        data = json.loads(f.read_text(encoding="utf-8"))
        self.assertNotIn("split_video", data["values"])   # a local path doesn't travel
        new = presets.import_file(f)
        self.assertNotEqual(new, pid)
        self.assertEqual(presets.get(new)["values"]["sep_color"], "#FFE500")
        bad = self.tmp / "bad.cfpreset"
        bad.write_text("[1, 2]", encoding="utf-8")
        with self.assertRaises(ValueError):
            presets.import_file(bad)

    def test_clean_types_and_unknown_keys(self):
        v = presets.clean({"clips": "7", "sub_upper": 0, "sep": 3.6, "hack": 1, "cam_share": "0.4", "sub_size": "x"})
        self.assertEqual(v, {"clips": 7, "sub_upper": False, "sep": 4, "cam_share": 0.4})

    def test_apply_and_channel(self):
        s = dict(cfg.DEFAULTS)
        s2 = presets.apply(s, "podcast")
        self.assertEqual((s2["layout"], s2["preset"]), ("crop", "podcast"))
        self.assertEqual(s["layout"], "auto")   # a new dict
        presets.bind(s, "twitch:x", "film")
        self.assertEqual(presets.for_channel(s, "twitch:x"), "film")
        presets.bind(s, "twitch:x", "")
        self.assertNotIn("twitch:x", s["channels"])
        s["channels"]["twitch:y"] = {"layout": "facecam", "preset": "film"}
        presets.bind(s, "twitch:y", "")
        self.assertEqual(s["channels"]["twitch:y"], {"layout": "facecam"})   # the remembered frame stays

    def test_random_is_sane_and_seeded(self):
        a, b = presets.random_values({}, 5), presets.random_values({}, 5)
        self.assertEqual(a, b)
        for seed in range(40):
            v = presets.random_values({}, seed)
            self.assertEqual(presets.clean(v), v)
            self.assertTrue(70 <= v["sub_size"] <= 108)
            self.assertIn(v["cam_pos"], ("top", "bottom"))
            self.assertNotIn("clips", v)   # the number and length of clips stay

    def test_migrate_once(self):
        s = dict(cfg.DEFAULTS)
        self.assertIsNone(presets.migrate(s))          # nothing changed: no «Мой стиль»
        shutil.rmtree(presets.DIR)
        s["sub_hl"] = "#00FF00"
        pid = presets.migrate(s)
        self.assertEqual(presets.get(pid)["name"], "Мой стиль")
        self.assertIsNone(presets.migrate(s))          # only once


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cf_queue_"))
        self._f, self._c = jobs.FILE, jobs.CHECKPOINTS
        jobs.FILE, jobs.CHECKPOINTS = self.tmp / "queue.json", self.tmp / "ck"

    def tearDown(self):
        jobs.FILE, jobs.CHECKPOINTS = self._f, self._c
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_order_states_and_restart(self):
        q = jobs.Queue()
        self.assertFalse(q.paused)
        a, b, c = (q.add(t, {"clips": 3}) for t in ("a", "b", "c"))
        self.assertEqual(q.next()["id"], a["id"])
        q.move(c["id"], -1)
        self.assertEqual([i["text"] for i in q.items], ["a", "c", "b"])
        q.update(a["id"], state="running")
        q.checkpoint(a["id"]).write_text("{}", encoding="utf-8")
        # the program closes during «a»
        q2 = jobs.Queue()
        self.assertTrue(q2.paused)
        self.assertEqual(q2.get(a["id"])["state"], "interrupted")
        self.assertEqual(q2.next()["id"], a["id"])
        q2.update(a["id"], state="done", clips=3)
        self.assertFalse(q2.checkpoint(a["id"]).exists())   # done: the checkpoint goes
        q2.update(c["id"], state="error", error="boom")
        q2.retry(c["id"])
        self.assertEqual(q2.get(c["id"])["state"], "waiting")
        self.assertEqual(q2.items[-1]["id"], c["id"])
        self.assertTrue(q2.remove(b["id"]))
        q2.clear_finished()
        self.assertEqual([i["text"] for i in q2.view()["items"]], ["c"])

    def test_finished_are_trimmed(self):
        q = jobs.Queue()
        for n in range(jobs.KEEP_FINISHED + 5):
            q.update(q.add(str(n), {})["id"], state="done")
        self.assertEqual(len(q.items), jobs.KEEP_FINISHED)


if __name__ == "__main__":
    unittest.main()
