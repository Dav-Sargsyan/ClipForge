"""Clipping a live stream (core/live.py): the recorded pieces glue into a clip's piece, links, requests."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import live, paths, projects  # noqa: E402


def probe(f):
    out = subprocess.run([paths.ffprobe(), "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                          "-of", "json", str(f)], capture_output=True, text=True)
    d = json.loads(out.stdout)
    return float(d["format"]["duration"]), sorted(s["codec_type"] for s in d["streams"])


class Pieces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="cf_live_"))
        # 9 seconds of a "stream" in 3-second .ts pieces, a keyframe every second
        subprocess.run([paths.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=9",
                        "-f", "lavfi", "-i", "sine=f=440:d=9", "-c:v", "libx264", "-g", "30", "-c:a", "aac",
                        "-f", "segment", "-segment_time", "3", "-segment_format", "mpegts", "-reset_timestamps", "1",
                        "-segment_list", str(cls.tmp / "list.csv"), "-segment_list_type", "csv",
                        str(cls.tmp / "r001_%05d.ts")], check=True, capture_output=True)
        cls.pieces = []
        for row in (cls.tmp / "list.csv").read_text().splitlines():
            name, a, b = row.rsplit(",", 2)
            cls.pieces.append((str(cls.tmp / name), float(a), float(b)))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_list_covers_the_stream(self):
        self.assertEqual(len(self.pieces), 3)
        self.assertAlmostEqual(self.pieces[-1][2], 9.0, delta=0.2)

    def test_cut_across_pieces(self):
        out = self.tmp / "clip.mp4"
        t0 = live.cut(self.pieces, 2.0, 7.0, out, {})
        dur, kinds = probe(out)
        self.assertEqual(kinds, ["audio", "video"])
        self.assertAlmostEqual(t0, 0.0, delta=0.05)      # from the start of the piece with second 2
        self.assertAlmostEqual(dur, 7.0, delta=0.25)
        p1 = self.pieces[1][1]                             # pieces end on keyframes: ~3-4 s each
        t0 = live.cut(self.pieces, p1 + 0.5, 8.5, out, {})
        self.assertAlmostEqual(t0, p1, delta=0.01)
        self.assertAlmostEqual(probe(out)[0], 8.5 - p1, delta=0.25)

    def test_cut_of_a_removed_stretch(self):
        with self.assertRaises(RuntimeError):
            live.cut(self.pieces, 20, 25, self.tmp / "none.mp4", {})


class Links(unittest.TestCase):
    def test_hls_and_names(self):
        st = live.find_stream("http://127.0.0.1:9/live.m3u8", {})
        self.assertEqual(st["url"], "http://127.0.0.1:9/live.m3u8")
        self.assertEqual(live.twitch_channel("https://www.twitch.tv/SomeOne"), "someone")
        self.assertEqual(live.twitch_channel("someone_42"), "someone_42")
        self.assertIsNone(live.twitch_channel("https://www.twitch.tv/videos/123"))
        with self.assertRaises(ValueError):
            live.find_stream("просто текст", {})


class Chat(unittest.TestCase):
    def test_irc_lines(self):
        self.assertEqual(live.chat_text(":nick!nick@nick.tmi.twitch.tv PRIVMSG #chan :KEKW ахахах"), "KEKW ахахах")
        self.assertEqual(live.chat_text("@badge-info=;color=#FF0000 :n!n@n.tmi.twitch.tv PRIVMSG #chan :a: b"), "a: b")
        self.assertEqual(live.chat_text(":n!n@n.tmi.twitch.tv PRIVMSG #chan :\x01ACTION машет\x01"), "машет")
        self.assertIsNone(live.chat_text("PING :tmi.twitch.tv"))
        self.assertIsNone(live.chat_text(":tmi.twitch.tv 001 justinfan123 :Welcome, GLHF!"))


class Requests(unittest.TestCase):
    def test_ask_clip_queues(self):
        d = Path(tempfile.mkdtemp(prefix="cf_live_proj_"))
        try:
            projects.side_dir(d)
            live.ask_clip(d, 10, 40)
            live.ask_clip(d, 100, 130.5)
            self.assertEqual(json.loads(live.requests_file(d).read_text()), [[10, 40], [100, 130.5]])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
