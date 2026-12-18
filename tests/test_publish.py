"""Posting (core/publish.py) against a local fake of Google OAuth, the YouTube upload API and Upload-Post:
the protocols (OAuth with PKCE, resumable upload with 308 resumes, async upload + status) without the
real services."""
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import publish  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    log = []
    received = bytearray()

    def log_message(self, *a):
        pass

    def _json(self, code, d, headers=None):
        body = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_POST(self):
        u = urlparse(self.path)
        body = self._body()
        Fake.log.append(("POST", u.path, dict(self.headers), body))
        if u.path == "/token":
            q = parse_qs(body.decode())
            if q["grant_type"][0] == "authorization_code":
                assert q["code"][0] == "CODE" and q["code_verifier"][0]
                return self._json(200, {"access_token": "AT1", "refresh_token": "RT", "expires_in": 3600})
            return self._json(200, {"access_token": "AT2", "expires_in": 3600})
        if u.path == "/upload":
            meta = json.loads(body)
            assert meta["snippet"]["title"] and meta["status"]["privacyStatus"]
            Fake.received = bytearray()
            return self._json(200, {}, {"Location": f"http://127.0.0.1:{self.server.server_address[1]}/session"})
        if u.path == "/api/upload":
            assert self.headers["Authorization"] == "Apikey KEY"
            assert b"platform[]" in body and b"tiktok" in body
            if b"scheduled_date" in body:
                return self._json(202, {"success": True, "job_id": "J1", "scheduled_date": "x"})
            return self._json(200, {"success": True, "request_id": "R1", "total_platforms": 2})
        self._json(404, {"error": "no"})

    def do_PUT(self):
        body = self._body()
        rng = self.headers["Content-Range"]
        total = int(rng.split("/")[1])
        if rng.startswith("bytes */"):
            return self._json(308, {}, {"Range": f"bytes=0-{len(Fake.received) - 1}"} if Fake.received else {})
        a = int(rng.split(" ")[1].split("-")[0])
        if a != len(Fake.received):
            return self._json(400, {"error": {"message": "bad offset"}})
        Fake.received += body
        if len(Fake.received) >= total:
            return self._json(201, {"id": "VID123"})
        return self._json(308, {}, {"Range": f"bytes=0-{len(Fake.received) - 1}"})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/channels":
            return self._json(200, {"items": [{"snippet": {"title": "Мой канал"}}]})
        if u.path == "/api/uploadposts/me":
            if self.headers["Authorization"] != "Apikey KEY":
                return self._json(401, {"success": False, "message": "Invalid token"})
            return self._json(200, {"success": True, "plan": "Basic"})
        if u.path == "/api/uploadposts/users":
            return self._json(200, {"success": True, "profiles": [
                {"username": "main", "social_accounts": {"tiktok": {"handle": "x"}, "instagram": {"handle": "y"},
                                                         "x": None}}]})
        if u.path == "/api/uploadposts/status":
            return self._json(200, {"status": "completed", "results": [
                {"platform": "tiktok", "success": True, "url": "https://www.tiktok.com/@x/video/1"},
                {"platform": "instagram", "success": False, "message": "media too long"}]})
        self._json(404, {})


class Publish(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.saved = {k: getattr(publish, k) for k in ("GOOGLE_TOKEN", "YT_API", "YT_UPLOAD", "UP_API", "CHUNK",
                                                       "KEYS", "POSTS")}
        tmp = Path(tempfile.mkdtemp(prefix="cf_pub_"))
        publish.GOOGLE_TOKEN, publish.YT_API, publish.YT_UPLOAD = base + "/token", base, base + "/upload"
        publish.UP_API, publish.CHUNK = base, 1000
        publish.KEYS, publish.POSTS = tmp / "keys.json", tmp / "posts.json"
        cls.clip = tmp / "clip.mp4"
        cls.clip.write_bytes(bytes(range(256)) * 10)   # 2560 bytes: three chunks
        orig_sleep = time.sleep
        publish.time.sleep = lambda s: orig_sleep(min(s, 0.01))
        cls.orig_sleep = orig_sleep

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        for k, v in cls.saved.items():
            setattr(publish, k, v)
        publish.time.sleep = cls.orig_sleep

    def test_1_youtube_oauth(self):
        def browser(url):   # the user allows access: Google sends the browser to the local address
            q = parse_qs(urlparse(url).query)
            assert q["code_challenge_method"] == ["S256"] and "youtube.upload" in q["scope"][0]
            threading.Thread(target=lambda: requests.get(q["redirect_uri"][0], params={
                "code": "CODE", "state": q["state"][0]}, timeout=10), daemon=True).start()
        name = publish.yt_connect("1-abc.apps.googleusercontent.com", "SECRET", timeout=10, open_browser=browser)
        self.assertEqual(name, "Мой канал")
        st = publish.status()
        self.assertTrue(st["youtube"]["connected"])
        self.assertNotIn("RT", json.dumps(st))   # nothing secret for the page

    def test_2_youtube_resumable_upload(self):
        publish.save_keys(yt_client_id="1-abc.apps.googleusercontent.com", yt_client_secret="S", yt_refresh="RT",
                          yt_access=None)
        seen = []
        r = publish.yt_upload(self.clip, "Заголовок", "Описание #shorts", ["#shorts"], progress=seen.append)
        self.assertEqual(r["url"], "https://youtube.com/shorts/VID123")
        self.assertEqual(bytes(Fake.received), self.clip.read_bytes())
        self.assertEqual(seen[-1], 1.0)
        meta = json.loads(next(b for m, p, h, b in reversed(Fake.log) if p == "/upload"))
        self.assertEqual(meta["status"]["privacyStatus"], "public")
        publish.yt_upload(self.clip, "T", "D", publish_at="2030-01-01T10:00:00Z")
        meta = json.loads(next(b for m, p, h, b in reversed(Fake.log) if p == "/upload"))
        self.assertEqual((meta["status"]["privacyStatus"], meta["status"]["publishAt"]), ("private", "2030-01-01T10:00:00Z"))

    def test_3_uploadpost(self):
        with self.assertRaises(publish.PublishError):
            publish.up_connect("WRONG")
        st = publish.up_connect("KEY")
        self.assertEqual((st["user"], st["accounts"]["main"]), ("main", ["instagram", "tiktok"]))
        res = publish.up_upload(self.clip, ["tiktok", "instagram"], "T", {"tiktok": "t #a", "instagram": "i"})
        self.assertEqual(res["tiktok"], {"url": "https://www.tiktok.com/@x/video/1"})
        self.assertEqual(res["instagram"], {"error": "media too long"})
        res = publish.up_upload(self.clip, ["tiktok"], "T", {}, when="2030-01-01T10:00:00Z")
        self.assertEqual(res["tiktok"]["state"], "scheduled")

    def test_4_publisher(self):
        publish.save_keys(yt_refresh="RT", yt_client_id="1-abc.apps.googleusercontent.com", yt_client_secret="S",
                          up_key="KEY", up_user="main")
        pub = publish.Publisher()
        t = publish.texts({"title": "Клип", "publish": {"title": "Смешной момент", "hook": "Смотри до конца",
                                                        "hashtags": {"tiktok": ["fyp"], "youtube": ["игры"]}}})
        self.assertIn("#shorts", t["youtube"]["description"])
        self.assertEqual(t["tiktok"], "Смотри до конца #fyp")
        post = pub.add(self.clip, "F", "c01", ["youtube", "tiktok", "instagram"], t)
        pub.wake.set()
        for _ in range(200):
            if all(v["state"] not in ("pending", "uploading") for v in post["targets"].values()):
                break
            self.orig_sleep(0.05)
        tg = post["targets"]
        self.assertEqual(tg["youtube"]["state"], "done")
        self.assertEqual(tg["tiktok"]["state"], "done")
        self.assertEqual(tg["instagram"]["state"], "error")
        self.assertEqual(len(pub.for_clip(self.clip)), 1)

    def test_slots(self):
        import random
        now = publish.datetime(2026, 5, 10, 9, 0)
        s = publish.slots(5, 2, 12, 20, now=now, rnd=random.Random(1))
        ts = [publish.parse(x).astimezone() for x in s]
        self.assertEqual([t.day for t in ts], [10, 10, 11, 11, 12])
        self.assertTrue(all(12 <= t.hour < 20 for t in ts))
        self.assertTrue(all(x.endswith("Z") for x in s))
        # a place that is taken is passed over, one too close to now as well
        more = [publish.parse(x).astimezone() for x in publish.slots(2, 2, 12, 20, taken=s, now=now)]
        self.assertEqual([t.day for t in more], [12, 13])
        late = publish.parse(publish.slots(1, 2, 12, 20, now=now.replace(hour=23))[0]).astimezone()
        self.assertEqual(late.day, 11)

    def test_taken_by_platform(self):
        """Platforms with their own number of posts a day do not take each other's places."""
        pub = publish.Publisher()
        t = publish.texts({"title": "т"})
        a, b = "2030-01-01T10:00:00Z", "2030-01-01T12:00:00Z"
        pub.add(self.clip, "F", "c01", ["youtube"], t, a, hold=True)
        pub.add(self.clip, "F", "c01", ["tiktok", "instagram"], t, b, hold=True)
        self.assertEqual(pub.taken()[-2:], [a, b])
        self.assertTrue(b in pub.taken(["tiktok"]) and a not in pub.taken(["tiktok"]))
        self.assertTrue(a in pub.taken(["youtube"]) and b not in pub.taken(["youtube"]))

    def test_hold(self):
        pub = publish.Publisher()
        t = publish.texts({"title": "т"})
        when = publish.iso(publish.datetime.now().astimezone() + publish.timedelta(days=2))
        post = pub.add(self.clip, "F", "c01", ["youtube"], t, when, hold=True)
        self.orig_sleep(0.2)
        self.assertEqual(post["targets"]["youtube"]["state"], "pending")      # waits for the yes
        later = publish.iso(publish.datetime.now().astimezone() + publish.timedelta(days=3))
        pub.move(post["id"], later)
        self.assertEqual(post["when"], later)
        pub.approve([post["id"]])
        for _ in range(100):
            if post["targets"]["youtube"]["state"] == "scheduled":
                break
            self.orig_sleep(0.05)
        self.assertEqual(post["targets"]["youtube"]["state"], "scheduled")
        with self.assertRaises(publish.PublishError):
            pub.move(post["id"], later)


if __name__ == "__main__":
    unittest.main()
