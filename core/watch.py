"""Channels watched by themselves: a new recording (or the stream itself) is cut without being asked.

streamers.json: [{"id", "url", "name", "kind", "on", "mode": "vod" | "live", "preset", "clips", "publish":
"" | "off" | "ask" | "auto", "seen": [recording ids], "live_id", "checked", "status", "error", "made"}]

A channel added today starts from now: what it already has is noted in `seen` and not cut. A recording that is
still growing (the stream is on) waits for the end of the stream."""
import json
import re
import shutil
import threading
import time
import uuid
from datetime import datetime

from . import paths
from .log import log, log_exc

FILE = paths.DATA / "streamers.json"
RUNS = paths.DATA / "autoruns.json"      # when runs were started by themselves: the limit of a day
EVERY = {"vod": 900, "live": 150}        # seconds between looks at a channel
EDITABLE = ("on", "mode", "preset", "clips", "publish")


def clean_url(text):
    """(kind, address of the channel, its name) of what the user pasted; ValueError for anything else."""
    t = (text or "").strip().strip('"')
    if re.fullmatch(r"[A-Za-z0-9_]{3,25}", t):
        t = "twitch.tv/" + t
    t = re.sub(r"^(https?://)?(www\.|m\.)?", "", t).split("?")[0].split("#")[0].rstrip("/")
    m = re.match(r"twitch\.tv/([A-Za-z0-9_]{3,25})(/videos)?$", t, re.I)
    if m and m.group(1).lower() not in ("videos", "directory", "settings"):
        return "twitch", f"https://www.twitch.tv/{m.group(1).lower()}", m.group(1).lower()
    m = re.match(r"youtube\.com/(@[^/]+|channel/[^/]+|c/[^/]+)(/(streams|live|videos|featured))?$", t, re.I)
    if m:
        return "youtube", "https://www.youtube.com/" + m.group(1), m.group(1).split("/")[-1].lstrip("@")
    m = re.match(r"kick\.com/([\w-]+)(/videos)?$", t, re.I)
    if m:
        return "kick", f"https://kick.com/{m.group(1).lower()}", m.group(1).lower()
    raise ValueError("Нужна ссылка на канал: twitch.tv/имя, youtube.com/@канал или kick.com/имя")


def recordings(kind, url, settings=None, limit=6):
    """The latest recordings of a channel, new ones first: [{"id", "url", "title", "live"}]."""
    from . import sources
    if kind == "kick":
        raise ValueError("Записи Kick списком не отдаёт: выбери «Во время эфира»")
    page = url + ("/videos?filter=archives&sort=time" if kind == "twitch" else "/streams")
    with sources._ydl({"extract_flat": "in_playlist", "playlistend": limit, "noplaylist": False}, settings) as ydl:
        info = ydl.extract_info(page, download=False)
    out = []
    for e in info.get("entries") or []:
        if e and e.get("id") and e.get("live_status") != "is_upcoming":
            out.append({"id": str(e["id"]), "url": e.get("url") or e.get("webpage_url"), "title": e.get("title") or "",
                        "live": e.get("live_status") == "is_live"})
    return out


def in_hours(hour, a, b):
    """Whether an hour is inside [a, b), also over midnight; equal ends mean any time."""
    a, b = int(a) % 24, int(b) % 24
    return True if a == b else (a <= hour < b if a < b else hour >= a or hour < b)


class Watcher:
    """start_run(streamer, url, title) and start_live(streamer) do the work, on_air() says whether a stream is
    being cut already, notify(title, text) shows a notification."""

    def __init__(self, settings, start_run, start_live, on_air, notify, thread=True):
        self.settings, self.start_run, self.start_live, self.on_air, self.notify = settings, start_run, start_live, on_air, notify
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.now = set()             # ids to look at right away
        self.busy = None
        self.list = self._read(FILE, [])
        self.runs = self._read(RUNS, [])
        if thread:
            threading.Thread(target=self._loop, daemon=True).start()

    @staticmethod
    def _read(f, default):
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def _save(self):
        paths.ensure_dirs()
        for f, d in ((FILE, self.list), (RUNS, self.runs)):
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(f)

    # what the page does
    def add(self, text):
        kind, url, name = clean_url(text)
        with self.lock:
            if any(s["url"].lower() == url.lower() for s in self.list):
                raise ValueError("Этот канал уже в списке")
            s = {"id": uuid.uuid4().hex[:8], "url": url, "name": name, "kind": kind, "on": True,
                 "mode": "live" if kind == "kick" else "vod", "preset": "", "clips": 0, "publish": "", "seen": None, "live_id": "",
                 "checked": 0, "status": "Проверяю канал…", "error": "", "made": 0}
            self.list.append(s)
            self._save()
        self.check(s["id"])
        return s

    def get(self, sid):
        return next((s for s in self.list if s["id"] == sid), None)

    def set(self, sid, changes):
        with self.lock:
            s = self.get(sid)
            if s:
                was = (s["on"], s["mode"])
                s.update({k: v for k, v in changes.items() if k in EDITABLE})
                if (s["on"], s["mode"]) != was:
                    s["seen"] = None     # starts from now again
                    s["status"], s["error"] = ("Проверяю канал…" if s["on"] else "Выключен"), ""
                    if s["on"]:
                        self.check(sid)
                self._save()

    def remove(self, sid):
        with self.lock:
            self.list = [s for s in self.list if s["id"] != sid]
            self._save()

    def check(self, sid):
        self.now.add(sid)
        self.wake.set()

    def today(self):
        day = datetime.now().date().isoformat()
        return sum(1 for r in self.runs if r["day"] == day)

    def blocked(self):
        """Why nothing may start now, or ""."""
        s = self.settings()
        if self.today() >= int(s.get("auto_day_limit") or 4):
            return "Лимит нарезок на сегодня выбран"
        if not in_hours(datetime.now().hour, s.get("auto_from", 0), s.get("auto_to", 0)):
            return f"Ждёт разрешённых часов: с {int(s['auto_from'])} до {int(s['auto_to'])}"
        try:
            if shutil.disk_usage(paths.DATA).free < float(s.get("auto_min_free") or 0) * 2 ** 30:
                return "На диске мало места"
        except OSError:
            pass
        return ""

    # the look at one channel
    def look(self, s):
        from . import live
        stream = live.find_stream(s["url"] + ("/live" if s["kind"] == "youtube" else ""), self.settings())
        if s["mode"] == "live":
            if not stream:
                s["status"], s["live_id"] = "Эфира нет, жду", ""
                return
            sid = stream["id"] + "|" + stream["title"]
            if s["live_id"] == sid:
                s["status"] = "Эфир идёт, режу" if self.on_air() else "Эфир идёт, нарезка остановлена"
                return
            why = self.blocked() or ("Идёт нарезка другого эфира" if self.on_air() else "")
            if why:
                s["status"] = "Эфир идёт. " + why
                return
            self.start_live(s)
            s["live_id"], s["status"] = sid, "Эфир идёт, режу"
            self._count(s)
            self.notify(f"{s['name']} в эфире", "Нарезаю стрим по ходу")
            return
        recs = [r for r in recordings(s["kind"], s["url"], self.settings()) if r["url"]]
        if s["seen"] is None:       # the first look: only what appears from now on
            s["seen"] = [r["id"] for r in recs if not (stream and r is recs[0])]
        fresh = [r for r in recs if r["id"] not in s["seen"]]
        if stream:                  # the newest recording is still being written
            fresh = [r for r in fresh if r is not recs[0] and not r["live"]]
            s["status"] = "Стрим идёт, нарежу после него"
        else:
            s["status"] = "Новых стримов нет"
        for r in reversed(fresh):   # older first
            why = self.blocked()
            if why:
                s["status"] = "Есть новый стрим. " + why
                break
            self.start_run(s, r["url"], r["title"])
            s["seen"] = ([r["id"]] + s["seen"])[:60]
            s["status"] = "Режу: " + (r["title"] or "новый стрим")
            self._count(s)
            self.notify(f"Новый стрим: {s['name']}", "Начинаю нарезку. " + r["title"])

    def _count(self, s):
        s["made"] = s.get("made", 0) + 1
        self.runs = (self.runs + [{"day": datetime.now().date().isoformat(), "who": s["id"]}])[-200:]

    def due(self, s, now):
        return s["on"] and (s["id"] in self.now or now - s.get("checked", 0) >= EVERY[s["mode"]])

    def step(self, now=None):
        """One pass over the channels."""
        for s in list(self.list):
            if not self.due(s, now or time.time()):
                continue
            self.now.discard(s["id"])
            self.busy = s["id"]
            try:
                self.look(s)
                s["error"] = ""
            except ValueError as e:
                s["error"] = str(e)
            except Exception as e:
                log_exc(f"watch {s['url']}")
                s["error"] = "Канал не открылся, попробую ещё раз: " + re.sub(r"\x1b\[[0-9;]*m|^ERROR: ", "", str(e))[:160]
            self.busy = None
            s["checked"] = time.time()
            with self.lock:
                self._save()

    def _loop(self):
        time.sleep(6)
        log(f"watching {sum(1 for s in self.list if s['on'])} channels")
        while True:
            try:
                self.step()
            except Exception:
                log_exc("watch")
            self.wake.wait(20)
            self.wake.clear()
