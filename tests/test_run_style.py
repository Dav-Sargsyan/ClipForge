"""A run's own look (a preset, the start-page choices) is written into its clips, so a re-render keeps it."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import pipeline, settings as cfg  # noqa: E402


class RunStyle(unittest.TestCase):
    def test_style_kept_in_clips(self):
        base = dict(cfg.DEFAULTS)
        over = {"format": "4:5", "sub_style": "neon", "sub_hl": "#F05CFF", "subtitles": True, "ret_scene": "glass",
                "focus": "funny", "min_len": 12}
        s = cfg.with_focus(dict(base, **over), "funny")
        st = pipeline.run_style(base, s)
        self.assertEqual(st["format"], "4:5")
        self.assertEqual(st["ret_scene"], "glass")
        self.assertEqual(st["sub_style"], "neon")
        self.assertNotIn("min_len", st)       # not a look: only this run's picking
        self.assertNotIn("w_laugh", st)
        self.assertNotIn("subtitles", st)     # same as the settings
        c = {"layout": "retention", "format": "9:16", "subs": {"sub_pos": 0.7}}
        pipeline.apply_style(c, st)
        self.assertEqual(c["format"], "4:5")
        self.assertEqual(c["subs"], {"sub_pos": 0.7, "sub_style": "neon", "sub_hl": "#F05CFF"})

    def test_random_scene_not_pinned(self):
        base = dict(cfg.DEFAULTS, ret_scene="glass")
        st = pipeline.run_style(base, dict(base, ret_scene="random"))
        self.assertNotIn("ret_scene", st)
        self.assertEqual(pipeline.run_style(base, dict(base)), {})


if __name__ == "__main__":
    unittest.main()
