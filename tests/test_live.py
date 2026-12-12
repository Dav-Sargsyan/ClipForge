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


class Ads(unittest.TestCase):
    PL = """#EXTM3U
#EXT-X-TARGETDURATION:2
#EXT-X-MEDIA-SEQUENCE:100
#EXT-X-DATERANGE:ID="stitched-ad-1",CLASS="twitch-stitched-ad",START-DATE="2026-12-08T10:00:00.000Z",DURATION=4
#EXT-X-PROGRAM-DATE-TIME:2026-12-08T10:00:00.000Z
#EXTINF:2.000,Amazon|123
a1.ts
#EXTINF:2.000,
a2.ts
#EXTINF:2.000,live
s1.ts
#EXTINF:2.000,live
s2.ts
"""

    def test_twitch_ads_are_marked(self):
        pl = live.parse_playlist(self.PL, "http://h/x/index.m3u8")
        self.assertEqual([s["ad"] for s in pl["segments"]], [True, True, False, False])
        self.assertEqual(pl["segments"][2]["url"], "http://h/x/s1.ts")
        self.assertEqual(pl["segments"][0]["seq"], 100)

    def test_master_and_plain(self):
        m = live.parse_playlist("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nbest.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=0\nlow.m3u8\n", "http://h/a.m3u8")
        self.assertEqual(m["variants"], ["http://h/best.m3u8", "http://h/low.m3u8"])
        plain = live.parse_playlist("#EXTM3U\n#EXTINF:2.0,\ns.ts\n#EXT-X-ENDLIST\n", "http://h/a.m3u8")
        self.assertFalse(plain["segments"][0]["ad"])
        self.assertTrue(plain["end"])
        self.assertTrue(live.is_hls("https://video-weaver.x.hls.ttvnw.net/v1/playlist/abc.m3u8"))


class Feed(unittest.TestCase):
    """HlsFeed: ads are left out, an ad in the middle ends the run, the next run goes on after it."""

    PL = ("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:10\n"
          "#EXTINF:2.0,live\ns10.ts\n#EXTINF:2.0,live\ns11.ts\n#EXTINF:2.0,Amazon|1\ns12.ts\n"
          "#EXTINF:2.0,Amazon|1\ns13.ts\n#EXTINF:2.0,live\ns14.ts\n#EXTINF:2.0,live\ns15.ts\n#EXT-X-ENDLIST\n")

    def run_feed(self, after=None):
        import io

        class Out(io.BytesIO):
            def close(self):
                self.done = self.getvalue()

        out = Out()
        feed = live.HlsFeed("http://h/index.m3u8", {}, out, after=after)
        feed._get = lambda url: self.PL.encode() if url.endswith(".m3u8") else url.rsplit("/", 1)[1].encode()
        feed.run()
        return feed, out.done

    def test_ad_ends_the_run_and_the_next_goes_on(self):
        feed, data = self.run_feed()
        self.assertEqual(data, b"s10.tss11.ts")
        self.assertTrue(feed.ended_by_ad)
        feed2, data2 = self.run_feed(after=feed.last)
        self.assertEqual(data2, b"s14.tss15.ts")
        self.assertFalse(feed2.ended_by_ad)
