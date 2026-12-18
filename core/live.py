"""Clips while the stream is on: record the live stream in short pieces, look at every new stretch of it,
cut and render the bright moments as they come.

    recorder   ffmpeg reads the live HLS (yt-dlp finds it): the picture and sound go into 30-second .ts pieces
               (rec/), the sound also into work/audio.pcm (16 kHz mono, the whole stream's timeline)
    chat       Twitch: the public chat, read anonymously over IRC (read only), into work/chat.txt
    analysis   every `live_every` minutes: the sounds (AST), loudness and chat of the new stretch (plus some
               context before it) → candidates → speech → smart ranking → the best ones become clips
    cutting    a clip's piece is glued from the recorded .ts pieces once they cover it (+ margin)

All clips go into one project, «Эфир: <channel>», which grows while the stream is on. The recording is kept
for `live_keep` hours back (for «свой момент» from the project page) and removed when the stream ends."""
import json
import random
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from . import (audio, censor, chat, compose, events, facecam, learn, montage, paths, presets, projects, render,
               scoring, settings as cfg, sources, transcribe)
from .log import log, log_exc
from .pipeline import MARGIN, _spare, apply_style, run_style
from .projects import safe_name, save_project
from .sources import Cancelled

STEP = 5              # seconds per bar of the map on the project page
PIECE = 30            # seconds per recorded piece
CONTEXT = 240         # seconds of what came before a new stretch, for the "rise" of the signals
NO_WINDOW = 0x08000000
BPS = audio.SR * 2    # bytes of audio.pcm per second


def _opt(s, k, d):
    v = s.get(k)
    return d if v in (None, "") else v


# --- finding the live stream ------------------------------------------------------------------------------

def find_stream(text, s):
    """{"url": HLS url, "headers": {...}, "title", "channel", "kind", "id", "page"} or None when not live now.
    Raises ValueError for something that is not a channel / stream link."""
    text = text.strip().strip('"')
    if not re.match(r"https?://", text):
        if re.match(r"^(www\.)?(twitch\.tv|kick\.com|youtube\.com|youtu\.be|vk\.com|vkvideo\.ru)/", text):
            text = "https://" + text
        elif re.match(r"^[A-Za-z0-9_]{3,25}$", text):
            text = "https://www.twitch.tv/" + text   # a bare Twitch name
        else:
            raise ValueError("Вставь ссылку на канал: twitch.tv/имя, youtube.com/@канал/live, kick.com/имя")
    if re.search(r"\.m3u8(\?|$)", text):   # a plain HLS address (also how the tests feed a local stream)
        return {"url": text, "headers": {}, "title": "эфир", "channel": "", "kind": "web", "id": "hls",
                "page": text}
    kind = sources.kind_of(text)
    if kind == "youtube" and re.search(r"youtube\.com/(@[^/]+|c/[^/]+|channel/[^/]+)/?$", text):
        text = text.rstrip("/") + "/live"
    h = int(s.get("max_height", 1080))
    try:
        with sources._ydl({"format": f"b[height<={h}]/best[height<={h}]/b/best"}, s) as ydl:
            info = ydl.extract_info(text, download=False)
    except Exception as e:
        msg = str(e)
        if re.search(r"(not currently live|is offline|offline|not live|will begin|Premieres|upcoming)", msg, re.I):
            return None
        raise
    if info.get("_type") == "playlist":
        raise ValueError("Это ссылка на плейлист: вставь ссылку на канал")
    if not info.get("is_live"):
        if info.get("live_status") in ("is_upcoming", "was_live", "not_live", None) and kind in ("twitch", "kick", "youtube"):
            return None
        raise ValueError("Это запись, а не эфир: её можно нарезать обычной нарезкой")
    url = info.get("url")
    if not url and info.get("requested_formats"):
        url = info["requested_formats"][0].get("url")
    if not url:
        raise RuntimeError("Не нашёл адрес трансляции")
    channel = info.get("uploader_id") or info.get("channel_id") or info.get("uploader") or ""
    return {"url": url, "headers": info.get("http_headers") or {}, "kind": kind, "id": str(info.get("id") or "live"),
            "title": re.sub(r"\s+\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", "", info.get("title") or "эфир"),
            "channel": str(channel).lower(), "page": info.get("webpage_url") or text}


def twitch_channel(text):
    m = re.search(r"twitch\.tv/([A-Za-z0-9_]+)", text or "")
    if m and m.group(1).lower() not in ("videos", "directory", "settings"):
        return m.group(1).lower()
    if re.match(r"^[A-Za-z0-9_]{3,25}$", (text or "").strip()):
        return text.strip().lower()
    return None


# --- Twitch chat over IRC (anonymous, read only) ----------------------------------------------------------

def chat_text(line):
    """The message of an IRC chat line, or None for anything else (pings, joins, notices)."""
    m = re.match(r"^(?:@\S+ )?:[^ ]+ PRIVMSG #\S+ :(.*)$", line)
    return m.group(1).replace("\x01ACTION ", "").rstrip("\x01") if m else None


class TwitchChat(threading.Thread):
    """Reads #channel as an anonymous «justinfan» user. Every message gets the stream second it came at
    (`clock()`), goes to `messages` and to chat.txt."""

    def __init__(self, channel, clock, out_file, stop):
        super().__init__(daemon=True)
        self.channel, self.clock, self.out_file, self.stop_ev = channel, clock, Path(out_file), stop
        self.messages = []
        self.connected = False

    def run(self):
        while not self.stop_ev.is_set():
            try:
                self._session()
            except Exception as e:
                log(f"chat: {e}")
            self.connected = False
            self.stop_ev.wait(10)

    def _session(self):
        sock = socket.create_connection(("irc.chat.twitch.tv", 6667), timeout=30)
        sock.settimeout(1.0)
        nick = f"justinfan{random.randint(10000, 99999)}"
        sock.sendall(f"NICK {nick}\r\nJOIN #{self.channel}\r\n".encode())
        buf = b""
        last = time.time()
        with sock, open(self.out_file, "a", encoding="utf-8") as out:
            while not self.stop_ev.is_set():
                try:
                    data = sock.recv(65536)
                    if not data:
                        return
                    buf += data
                    last = time.time()
                except socket.timeout:
                    if time.time() - last > 360:
                        return   # Twitch pings every ~5 minutes; silence longer than that = a dead link
                    continue
                *lines, buf = buf.split(b"\r\n")
                for raw in lines:
                    line = raw.decode("utf-8", "replace")
                    if line.startswith("PING"):
                        sock.sendall(("PONG" + line[4:] + "\r\n").encode())
                    elif " 001 " in line or " JOIN " in line:
                        if not self.connected:
                            log(f"chat: reading #{self.channel}")
                        self.connected = True
                    text = chat_text(line)
                    if text is not None:
                        t = round(self.clock(), 1)
                        self.messages.append((t, text))
                        out.write(f"{t} {text}\n")
                        out.flush()


# --- reading the live HLS ourselves: Twitch puts its ads into the stream ------------------------------------

AD_CLASS = re.compile(r'CLASS="twitch-stitched-ad"|ID="stitched-ad', re.I)


def _attrs(line):
    return dict(re.findall(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)', line.split(":", 1)[1] if ":" in line else ""))


def _when(v):
    from datetime import datetime
    try:
        return datetime.fromisoformat(v.strip('"').replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_playlist(text, base):
    """A media playlist → {"seq", "target", "end", "map", "segments": [{"seq", "url", "dur", "ad"}]}.
    A master playlist → {"variants": [url, ...]} (best first, as the server lists them).
    Ad segments: Twitch titles its own «live» and the ads otherwise (and marks them with a stitched-ad
    DATERANGE); a playlist without titles has no ads we know of."""
    from urllib.parse import urljoin
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if any(x.startswith("#EXT-X-STREAM-INF") for x in lines):
        out, take = [], False
        for x in lines:
            if x.startswith("#EXT-X-STREAM-INF"):
                take = True
            elif take and not x.startswith("#"):
                out.append(urljoin(base, x))
                take = False
        return {"variants": out}
    seq, target, end, init, ads = 0, 2.0, False, None, []
    segs, dur, title, pdt = [], 0.0, None, None
    for x in lines:
        if x.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            seq = int(x.split(":", 1)[1])
        elif x.startswith("#EXT-X-TARGETDURATION:"):
            target = float(x.split(":", 1)[1])
        elif x.startswith("#EXT-X-ENDLIST"):
            end = True
        elif x.startswith("#EXT-X-MAP:"):
            uri = _attrs(x).get("URI", "").strip('"')
            init = urljoin(base, uri) if uri else None
        elif x.startswith("#EXT-X-DATERANGE:") and AD_CLASS.search(x):
            a = _attrs(x)
            t0 = _when(a.get("START-DATE", ""))
            if t0 is not None:
                ads.append((t0, t0 + float(a.get("DURATION", "0").strip('"') or 0)))
        elif x.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            pdt = _when(x.split(":", 1)[1])
        elif x.startswith("#EXTINF:"):
            d, _, title = x[8:].partition(",")
            dur = float(d or 0)
        elif not x.startswith("#"):
            ad = bool(title) and "live" not in title.lower()
            if pdt is not None and any(a <= pdt + 0.01 < b for a, b in ads):
                ad = True
            segs.append({"seq": seq + len(segs), "url": urljoin(base, x), "dur": dur, "ad": ad})
            title, pdt = None, (pdt + dur if pdt is not None else None)
    return {"seq": seq, "target": target, "end": end, "map": init, "segments": segs}


class HlsFeed(threading.Thread):
    """Reads a live HLS playlist and writes its segments into `out` (ffmpeg's stdin), leaving out the ads.

    Before the first real segment ads are just skipped (Twitch's ad at the start). An ad after real
    segments ends the feed: the stream's timestamps jump over it, so the recorder starts a new run after
    it, the way it does after a dropped connection. The feed also ends with the stream, after
    `give_up` seconds without a playlist, or when `stop` is set; then `out` is closed (ffmpeg finishes)."""

    def __init__(self, url, headers, out, stop=None, give_up=30.0, after=None):
        super().__init__(daemon=True)
        self.url, self.headers, self.out = url, dict(headers or {}), out
        self.stop_ev = stop or threading.Event()
        self.give_up = give_up
        self.in_ad = False          # skipping an ad right now (for the page)
        self.written = 0            # real segments written
        self.skipped = 0            # ad segments left out
        self.ended_by_ad = False
        self.error = ""
        self.last = after           # the last segment seen; a new run goes on after the one before it ended

    def _get(self, url):
        import urllib.request
        h = {k: v for k, v in self.headers.items() if k.lower() != "accept-encoding"}
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=15) as r:
            return r.read()

    def _write(self, b):
        self.out.write(b)
        self.out.flush()

    def run(self):
        try:
            self._run()
        except (BrokenPipeError, OSError, ValueError) as e:
            if not self.stop_ev.is_set():
                self.error = str(e)
        except Exception as e:
            log_exc("live: hls")
            self.error = str(e)
        finally:
            try:
                self.out.close()
            except OSError:
                pass

    def _run(self):
        url, init_done, failed_since = self.url, None, None
        while not self.stop_ev.is_set():
            try:
                pl = parse_playlist(self._get(url).decode("utf-8", "replace"), url)
                failed_since = None
            except Exception as e:
                failed_since = failed_since or time.time()
                if time.time() - failed_since > self.give_up:
                    self.error = f"плейлист не отвечает: {e}"
                    return
                self.stop_ev.wait(2)
                continue
            if "variants" in pl:
                if not pl["variants"]:
                    self.error = "в плейлисте нет потоков"
                    return
                url = pl["variants"][0]
                continue
            segs = pl["segments"]
            if self.last is not None and segs and segs[-1]["seq"] < self.last - 10:
                self.last = None   # the numbering started again: another broadcast
            if self.last is None:   # join at the live edge, as a player does (a finished playlist: from its start)
                self.last = segs[-4]["seq"] if len(segs) > 3 and not pl["end"] else (segs[0]["seq"] - 1 if segs else pl["seq"] - 1)
            for sg in segs:
                if sg["seq"] <= self.last or self.stop_ev.is_set():
                    continue
                self.last = sg["seq"]
                if sg["ad"]:
                    self.skipped += 1
                    self.in_ad = True
                    if self.written:
                        self.ended_by_ad = True
                        log("live: an ad in the stream: this run ends, the next one starts after it")
                        return
                    continue
                self.in_ad = False
                if pl["map"] and pl["map"] != init_done:
                    self._write(self._get(pl["map"]))
                    init_done = pl["map"]
                self._write(self._get(sg["url"]))
                self.written += 1
            if pl["end"]:
                return
            self.stop_ev.wait(max(0.5, min(pl["target"], 6.0) / 2))


def is_hls(url):
    return bool(re.search(r"\.m3u8(\?|$)", url or "")) or "usher.ttvnw.net" in (url or "")


def hls_sample(stream, out_mp4, s, seconds=14, wait=90):
    """A short piece of a live stream for the setup window's preview, without the ads."""
    cmd = [paths.ffmpeg(s), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", "pipe:0",
           "-t", str(seconds), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", str(out_mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=NO_WINDOW)
    stop = threading.Event()
    feed = HlsFeed(stream["url"], stream.get("headers"), proc.stdin, stop)
    feed.start()
    try:
        proc.wait(wait)
    except subprocess.TimeoutExpired:
        stop.set()
        proc.kill()
        raise RuntimeError("Twitch всё время показывает рекламу" if feed.skipped and not feed.written
                           else "эфир не отдаёт картинку")
    finally:
        stop.set()
    if proc.returncode != 0 or not Path(out_mp4).exists():
        raise RuntimeError(feed.error or (proc.stderr.read().decode("utf-8", "replace")[-200:] if proc.stderr else ""))


# --- the recording ----------------------------------------------------------------------------------------

class Recorder:
    """ffmpeg runs (one per connection: a dropped stream reconnects into a new run). Pieces: [(path, start,
    end)] in stream seconds (the audio.pcm timeline)."""

    def __init__(self, work, s):
        self.work, self.s = Path(work), s
        self.rec = self.work / "rec"
        self.rec.mkdir(parents=True, exist_ok=True)
        self.pcm_file = self.work / "audio.pcm"
        self.pcm_file.touch()
        self.pieces = []
        self.proc = None
        self.feed = None           # HlsFeed: our own reading of the HLS (ads left out), or None: ffmpeg reads it
        self.run_no = 0
        self.lock = threading.Lock()

    def seconds(self):
        try:
            return self.pcm_file.stat().st_size / BPS
        except OSError:
            return 0.0

    def start(self, stream):
        self.run_no += 1
        offset = self.seconds()
        lst = self.rec / f"run{self.run_no:03d}.csv"
        lst.unlink(missing_ok=True)
        own = is_hls(stream["url"])
        cmd = [paths.ffmpeg(self.s), "-hide_banner", "-nostdin", "-loglevel", "error"]
        if own:
            cmd += ["-i", "pipe:0"]
        else:
            cmd += ["-rw_timeout", "20000000"]
            if stream.get("headers"):
                hdr = "".join(f"{k}: {v}\r\n" for k, v in stream["headers"].items() if k.lower() != "accept-encoding")
                if hdr:
                    cmd += ["-headers", hdr]
            cmd += ["-i", stream["url"]]
        cmd += ["-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-f", "segment", "-segment_time", str(PIECE),
                "-segment_format", "mpegts", "-reset_timestamps", "1", "-segment_list", str(lst),
                "-segment_list_type", "csv", "-segment_list_flags", "live",
                str(self.rec / f"r{self.run_no:03d}_%05d.ts"),
                "-map", "0:a:0", "-ac", "1", "-ar", str(audio.SR), "-f", "s16le", "pipe:1"]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=NO_WINDOW)
        self._err = []
        threading.Thread(target=lambda p=self.proc: self._err.append(p.stderr.read().decode("utf-8", "replace")),
                         daemon=True).start()
        self._pump = threading.Thread(target=self._read_audio, args=(self.proc,), daemon=True)
        self._pump.start()
        after = self.feed.last if self.feed else None   # after an ad: go on from where the last run stopped
        self.feed = HlsFeed(stream["url"], stream.get("headers"), self.proc.stdin, after=after) if own else None
        if self.feed:
            self.feed.start()
        self._list, self._offset, self._seen = lst, offset, 0
        log(f"live: recording run {self.run_no} from {offset:.1f}s")

    def _read_audio(self, proc):
        with open(self.pcm_file, "ab") as f:
            while True:
                b = proc.stdout.read(BPS // 5)
                if not b:
                    break
                if len(b) % 2:
                    b = b[:-1]
                f.write(b)
                f.flush()

    def poll(self):
        """Take the finished pieces from ffmpeg's list. Returns False when the run has ended."""
        try:
            rows = self._list.read_text(encoding="utf-8").splitlines() if self._list.exists() else []
        except OSError:
            rows = []
        with self.lock:
            for row in rows[self._seen:]:
                parts = row.rsplit(",", 2)
                if len(parts) != 3:
                    break
                name, a, b = parts
                try:
                    a, b = float(a), float(b)
                except ValueError:
                    break
                self.pieces.append((str(self.rec / name), self._offset + a, self._offset + b))
                self._seen += 1
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        """End the run so the last piece is finished properly ('q' to ffmpeg), then whatever it takes."""
        p = self.proc
        if not p or p.poll() is not None:
            return
        if self.feed:   # the end of the input: ffmpeg finishes the last piece
            self.feed.stop_ev.set()
            self.feed.join(20)
        else:
            try:
                p.stdin.write(b"q")
                p.stdin.flush()
            except OSError:
                pass
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()
        if self._pump:
            self._pump.join(5)
        self.poll()

    def error(self):
        err = (self._err[0] if getattr(self, "_err", None) else "").strip()
        if self.feed and self.feed.ended_by_ad:
            return "реклама Twitch: запись продолжится после неё"
        return err or (self.feed.error if self.feed else "")

    def in_ad(self):
        return bool(self.feed and self.feed.in_ad)

    def covered_until(self):
        with self.lock:
            return self.pieces[-1][2] if self.pieces else 0.0

    def drop_before(self, t, keep=()):
        """Delete pieces that end before stream second t (the «keep the last X hours» window)."""
        with self.lock:
            left = []
            for p in self.pieces:
                if p[2] < t and not any(a < p[2] and b > p[1] for a, b in keep):
                    Path(p[0]).unlink(missing_ok=True)
                else:
                    left.append(p)
            self.pieces = left


def cut(pieces, a, b, out_mp4, s, cancel=None):
    """The video of stream seconds [a, b] glued from the recorded pieces (stream copy, from the keyframe at
    or before a). Returns the stream second the file starts at (approximately: align it by the sound)."""
    use = [p for p in pieces if p[2] > a and p[1] < b and Path(p[0]).exists()]
    if not use:
        raise RuntimeError("Этого куска эфира уже нет в записи")
    out_mp4 = Path(out_mp4)
    lst = out_mp4.with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(p[0]).as_posix()}'\n" for p in use), encoding="utf-8")
    # from the start of the first piece (a keyframe, a known second): seeking inside glued pieces lands on
    # a keyframe of ffmpeg's choosing; a few seconds more before the clip are harmless
    t0 = use[0][1]
    try:
        sources.run_ffmpeg(["-f", "concat", "-safe", "0", "-i", lst, "-t", f"{b - t0:.3f}",
                            "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero",
                            "-movflags", "+faststart", out_mp4], s, b - t0, None, cancel)
    finally:
        lst.unlink(missing_ok=True)
    return t0


def requests_file(project_dir):
    return Path(project_dir) / projects.SIDE / "live_add.json"


def ask_clip(project_dir, a, b):
    """The project page asks the running live job for a clip of [a, b]."""
    f = requests_file(project_dir)
    try:
        asks = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    except (OSError, ValueError):
        asks = []
    asks.append([a, b])
    f.write_text(json.dumps(asks), encoding="utf-8")


def load_pieces(work):
    try:
        return [tuple(p) for p in json.loads(pieces_file(work).read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        return []


def pieces_file(work):
    return Path(work) / "rec" / "pieces.json"


# --- the live run -----------------------------------------------------------------------------------------

class LiveJob:
    def __init__(self, text, s, preset=None, over=None, finish_file=None):
        self.text, self.s, self.preset, self.over = text, s, preset, dict(over or {})
        self.finish_file = Path(finish_file) if finish_file else None
        self.cancel = threading.Event()
        self.state = {"running": True, "live": True, "phase": "start", "label": "Ищу эфир", "detail": "",
                      "error": "", "project": None, "done": False, "started": time.time(), "recorded": 0.0,
                      "clips": 0, "next": None, "chat": False, "title": "", "channel": "", "last": ""}

    def finishing(self):
        return self.cancel.is_set() or (self.finish_file is not None and self.finish_file.exists())

    def check(self):
        if self.cancel.is_set():
            raise Cancelled()

    def run(self):
        try:
            self._run()
            self.state.update(label="Эфир закончен", detail="")
        except Cancelled:
            self.state.update(error="Остановлено", label="Остановлено")
        except Exception as e:
            log_exc("live failed")
            self.state.update(error=str(e) or type(e).__name__, label="Ошибка")
        finally:
            try:
                self._close()
            except Exception:
                log_exc("live close")
            transcribe.unload()
            self.state.update(running=False, done=True, next=None)

    # the stream may not be on yet, or drop for a minute: wait for it
    def _wait_stream(self, first):
        tries = 0
        while not self.finishing():
            try:
                st = find_stream(self.text, self.s)
            except ValueError:
                raise
            except Exception as e:
                log(f"live: looking for the stream: {e}")
                st = None
            if st:
                return st
            tries += 1
            if not first and tries * 20 > int(_opt(self.s, "live_wait", 180)):
                return None   # the stream is over
            self.state.update(phase="wait", label="Жду начала эфира" if first else "Эфир прервался, жду",
                              detail="проверяю раз в 20 секунд")
            for _ in range(20):
                if self.finishing():
                    return None
                time.sleep(1)
        return None

    def _run(self):
        s = base = self.s
        stream = self._wait_stream(True)
        if not stream:
            return
        key = self.key = f"{stream['kind']}:{stream['channel']}" if stream.get("channel") else None
        pid = self.preset or (presets.for_channel(s, key) if key else None)
        if pid:
            s = presets.apply(s, pid)
        if not self.over.get("zones", True):
            self.over.pop("zones")   # none drawn: the channel's own stay
        if self.over:
            s = cfg.with_focus(dict(s, **self.over), self.over.get("focus"))
        self.s = s
        style = run_style(base, s)
        self.state.update(title=stream["title"], channel=stream["channel"], kind=stream["kind"])

        stamp = time.strftime("%Y-%m-%d %H-%M")
        work = paths.WORK / safe_name(f"live_{stream['kind']}_{stream['channel'] or stream['id']}_{stamp}", 80)
        _sweep()
        work.mkdir(parents=True, exist_ok=True)
        self.work = work
        name = stream["channel"] or stream["title"]
        pdir = Path(cfg.output_dir(s)) / safe_name(f"{stamp} Эфир {name}", 80)
        projects.side_dir(pdir)
        src = {"kind": stream["kind"], "url": stream["page"], "title": f"Эфир: {name}", "channel": stream["channel"],
               "duration": 0.0, "id": stream["id"], "live": True}
        self.proj = proj = {"dir": str(pdir), "source": src, "created": time.time(), "work": str(work), "clips": [],
                            "preset": pid, "duration": 0.0, "spare": [], "curve": [], "style": style,
                            "live": "recording", "look": None, "stream_title": stream["title"]}
        save_project(proj)
        self.state["project"] = str(pdir)

        self.rec = Recorder(work, s)
        self.stop_ev = threading.Event()
        self.chat = None
        chan = twitch_channel(stream["page"]) if stream["kind"] == "twitch" else None
        if chan and _opt(s, "live_chat", True):
            self.chat = TwitchChat(chan, self.rec.seconds, work / "chat.txt", self.stop_ev)
            self.chat.start()

        self.learn_key = learn.channel_key(src)
        self.done_to = 0.0          # stream seconds looked at
        self.carry = 0.0            # fractional clips owed by the rate
        self.history = []           # per-second scores seen so far (the bar for «bright enough»)
        self.pending = []           # chosen, waiting for the recording to cover them
        self.raw = []               # the map: the best score of every STEP seconds
        every = max(2.0, float(_opt(s, "live_every", 5))) * 60

        self.rec.start(stream)

        def tick():   # the recorded time moves on the page while a stretch is being looked at
            while not self.stop_ev.wait(1):
                self.state["recorded"] = round(self.rec.seconds(), 1)
        threading.Thread(target=tick, daemon=True).start()
        last_alive = time.time()
        while True:
            alive = self.rec.poll()
            now = self.rec.seconds()
            self.state.update(recorded=round(now, 1), chat=bool(self.chat and self.chat.connected))
            if self.finishing():
                break
            if not alive:
                err = self.rec.error()
                log(f"live: the recording stopped ({err[-300:] if err else 'no error'})")
                stream = self._wait_stream(False)
                if not stream:
                    break
                self.rec.start(stream)
                continue
            if self.rec.pieces or now > 5:
                last_alive = time.time()
            elif time.time() - last_alive > 90:
                raise RuntimeError("Трансляция не записывается: " + (self.rec.error()[-200:] or "нет данных"))
            self.state.update(phase="rec", label="Реклама на Twitch: жду, пока вернётся эфир" if self.rec.in_ad() else "Идёт запись эфира",
                              next=round(max(0.0, self.done_to + every - now)))
            if now - self.done_to >= every:
                self._look(now)
            self._requests()
            self._cut_ready()
            self._trim()
            if len(self.rec.pieces) != getattr(self, "_saved", -1):
                self._saved = len(self.rec.pieces)
                self._save_pieces()   # for «свой момент» from the project page while the stream is on
            time.sleep(2)

        # the end: the last stretch, and whatever is waiting for its piece
        self.state.update(phase="end", label="Эфир закончен, доделываю клипы", next=None)
        self.rec.stop()
        now = self.rec.seconds()
        if now - self.done_to >= 30 and not self.cancel.is_set():
            self._look(now, last=True)
        self._cut_ready(final=True)

    # --- looking at a new stretch ---
    def _look(self, now, last=False):
        s = self.s
        a0 = max(0, int(self.done_to) - CONTEXT)
        b0 = int(now - (0 if last else 15))   # the very edge may be mid-sentence: next time
        b0 = int(self.done_to) + (b0 - int(self.done_to)) // STEP * STEP   # the map goes in whole steps
        if b0 - self.done_to < 30:
            return
        self.state.update(phase="look", label="Ищу моменты в новом куске", detail=f"{_hms(self.done_to)}–{_hms(b0)}")
        pcm = audio.load(self.rec.pcm_file)
        b0 = min(b0, int(len(pcm) / audio.SR))
        part = np.asarray(pcm[a0 * audio.SR:b0 * audio.SR])
        loud = audio.loudness(part)
        ev = events.analyze(part, s, None, self.cancel, loud=loud)
        chat_total = chat_funny = None
        if self.chat and self.chat.messages:
            msgs = [(t - a0, x) for t, x in list(self.chat.messages) if a0 <= t <= b0 + 10]
            chat_total, chat_funny = chat.activity(msgs, len(loud) - 1)
        f = scoring.features(loud, ev, chat_total, chat_funny)
        s_eff, _ = scoring.tuned(s, self.learn_key)
        score = scoring.combine(f, s_eff)
        new_from = int(self.done_to) - a0          # local index where the new stretch starts
        fresh = score[max(0, new_from):]
        self.history.extend(float(x) for x in fresh)
        # the map of the stream: the best of every 5 seconds, scaled over the whole stream so far
        self.raw.extend(float(fresh[i:i + STEP].max()) for i in range(0, len(fresh) - STEP + 1, STEP))
        # the old part is context only; existing clips are not picked again
        masked = score.copy()
        masked[:max(0, new_from - int(s["max_len"]))] = -1e9
        for c in self.proj["clips"] + self.pending:
            i, j = int(c["start"]) - a0, int(c["end"]) - a0 + 1
            masked[max(0, i):max(0, j)] = -1e9

        rate = float(_opt(s, "live_rate", 6))
        self.carry += rate * (b0 - self.done_to) / 3600.0
        want = int(self.carry + 0.5)
        self.done_to = float(b0)
        self._map()
        if want <= 0:
            return
        bar = np.percentile(self.history, 80) if len(self.history) > 900 else -1e9
        st = dict(s, skip_start=0, skip_end=0)
        peaks = [t for t in scoring.candidates(masked, b0 - a0, st, min(12, want * 3 + 2)) if masked[t] >= bar]
        log(f"live: window {a0}-{b0}, want {want}, peaks {[p + a0 for p in peaks]}")
        if not peaks:
            return
        lang = s.get("language") or None
        cands = []
        for i, t in enumerate(peaks):
            self.check()
            self.state["detail"] = f"распознаю речь: момент {i + 1} из {len(peaks)}"
            g = t + a0                      # stream second
            a = max(0.0, g - s["max_len"] - 3)
            b = min(float(b0), g + s["max_len"] * 0.7)
            ws = transcribe.words(audio.piece(pcm, a, b), a, lang, s)
            start, end = scoring.boundaries(ws, g, s, b0)
            start, end = scoring.refine(ws, start, end, g, s, b0)
            loc = slice(max(0, int(start) - a0), max(1, int(end) - a0 + 1))
            base = float(np.mean(score[loc])) * 0.5 + float(score[t])
            wsc = scoring.word_score(ws, max(start, g - 12), min(end, g + 8))
            cands.append({"peak": g, "start": start, "end": end, "words": ws, "words_range": [a, b],
                          "score": round(base + s["w_words"] * wsc, 3), "title": scoring.title(ws, start, end, g),
                          "signals": {k: round(float(v[t]), 2) for k, v in f.items()}})
        cands = scoring.smart_rank(cands, s_eff, channel=self.learn_key, cancel=self.cancel)
        taken = self.proj["clips"] + self.pending
        cands = [c for c in cands if all(c["end"] <= o["start"] + 2 or c["start"] >= o["end"] - 2 for o in taken)]
        chosen = scoring.pick(cands, want, s_eff)
        for c in chosen:
            censor.clean_clip(c, s.get("sub_censor"))
            c["ev"] = montage.tracks(ev, c["start"] - a0, c["end"] - a0)
            c["ev"]["from"] += a0
        self.carry -= len(chosen)
        self.pending.extend(chosen)
        spare = [_spare(c) for c in cands if all(c is not o for o in chosen) and not c.get("skip")]
        self.proj["spare"] = sorted(self.proj.get("spare", []) + spare, key=lambda x: -x["score"])[:40]
        save_project(self.proj)
        self.state["detail"] = ""
        log(f"live: chosen {[(c['start'], c['end'], c['title']) for c in chosen]}")

    def _map(self):
        v = np.array(self.raw or [0.0])
        lo, hi = np.percentile(v, 5), v.max()
        self.proj["curve"] = [int(x) for x in np.clip((v - lo) / max(hi - lo, 1e-6) * 100, 0, 100)]
        self.proj["duration"] = self.proj["source"]["duration"] = float(self.done_to)
        save_project(self.proj)

    # «свой момент» / a spare moment asked for on the project page while the stream is on
    def _requests(self):
        f = requests_file(self.proj["dir"])
        if not f.exists():
            return
        try:
            asks = json.loads(f.read_text(encoding="utf-8"))
            f.unlink()
        except (OSError, ValueError):
            return
        pcm = audio.load(self.rec.pcm_file)
        have = len(pcm) / audio.SR
        for a, b in asks:
            a, b = max(0.0, float(a)), min(float(b), have)
            if b - a < 3:
                continue
            ws = transcribe.words(audio.piece(pcm, a, b), a, self.s.get("language") or None, self.s)
            peak = int((a + b) / 2)
            self.pending.append({"peak": peak, "start": a, "end": b, "words": ws, "words_range": [a, b], "score": 0,
                                 "added": True, "title": scoring.title(ws, a, b, peak) or "клип"})
            self.proj["spare"] = [m for m in self.proj.get("spare", []) if m["end"] <= a or m["start"] >= b]
        save_project(self.proj)

    # --- cutting and rendering the chosen moments when the recording covers them ---
    def _cut_ready(self, final=False):
        upto = self.rec.covered_until()
        for c in list(self.pending):
            if not final and c["end"] + MARGIN > upto:
                continue
            self.pending.remove(c)
            try:
                self._make(c)
            except Cancelled:
                raise
            except Exception:
                log_exc("live clip")

    def _make(self, c):
        s, proj = self.s, self.proj
        n = max([o["n"] for o in proj["clips"]] + [0]) + 1
        pdir = Path(proj["dir"])
        seg = pdir / projects.SIDE / f"clip{n:02d}.mp4"
        a, b = max(0.0, c["start"] - MARGIN), c["end"] + MARGIN
        self.state.update(phase="cut", detail=f"монтирую клип {n}: {c.get('title') or ''}")
        guess = cut(self.rec.pieces, a, b, seg, s, self.cancel)
        seg_audio = audio.extract(seg, settings=s)
        pcm = audio.load(self.rec.pcm_file)
        real, conf = audio.align(pcm, seg_audio, guess)
        if conf < 0.3:
            real = guess
        c.update(n=n, id=f"c{n:02d}", seg_file=str(seg), seg_start=round(real, 3),
                 seg_end=round(real + len(seg_audio) / audio.SR, 3))
        if not proj.get("look"):
            proj["look"] = self._layout(seg)
        look = proj["look"]
        c.update(layout=look["layout"], facecam=look.get("facecam"), face_x=look.get("face_x", 0.5))
        c.update({k: v for k, v in look.items() if k in compose.CHANNEL_KEYS and v is not None})
        apply_style(c, proj.get("style"))
        censor.clean_clip(c, (c.get("subs") or {}).get("sub_censor") or s.get("sub_censor"))
        out = pdir / f"{n:02d} {safe_name(c.get('title') or 'клип', 50)}.mp4"
        render.render(c, s, out, lambda p: None)
        c.update(file=str(out), thumb=str(projects.side_file(out, ".jpg")), rendered=time.time())
        proj["clips"].append(c)
        proj["clips"].sort(key=lambda o: o["n"])
        save_project(proj)
        self.state.update(clips=len(proj["clips"]), last=c.get("title") or "", detail="")
        log(f"live: clip {n} ready: {out.name}")

    def _layout(self, seg):
        s = self.s
        if s.get("layout") not in (None, "", "auto"):
            look = {"layout": s["layout"], "facecam": s.get("facecam"), "face_x": s.get("face_x", 0.5)}
            if look["layout"] != "facecam" or look["facecam"]:
                return look
        else:   # «Сама»: the frame remembered for the channel first, as a recording's run does
            rem = (s.get("channels") or {}).get(getattr(self, "key", None) or "") or {}
            if rem.get("layout"):
                return dict(rem)
        try:
            n = len(audio.extract(seg, settings=s)) / audio.SR
            look = facecam.detect([(str(seg), [n * k for k in (0.25, 0.5, 0.75)])])
        except Exception:
            log_exc("live layout")
            look = {"layout": "blur"}
        if s.get("layout") == "facecam" and look.get("layout") == "facecam":
            return look
        return look if s.get("layout") in (None, "", "auto") else dict(look, layout=s["layout"])

    def _trim(self):
        keep_h = float(_opt(self.s, "live_keep", 2))
        now = self.rec.seconds()
        if now < keep_h * 3600 + 120:
            return
        busy = [(c["start"] - MARGIN, c["end"] + MARGIN) for c in self.pending]
        self.rec.drop_before(now - keep_h * 3600, busy)
        self._save_pieces()

    def _save_pieces(self):
        try:
            pieces_file(self.work).write_text(json.dumps(self.rec.pieces), encoding="utf-8")
        except OSError:
            pass

    def _close(self):
        if getattr(self, "stop_ev", None):
            self.stop_ev.set()
        rec = getattr(self, "rec", None)
        if rec:
            rec.stop()
        proj = getattr(self, "proj", None)
        if not proj:
            return
        proj["duration"] = proj["source"]["duration"] = max(proj.get("duration") or 0, rec.seconds() if rec else 0)
        if _opt(self.s, "live_keep_after", False):
            self._save_pieces()
            Path(self.work, "keep").touch()
            proj["live"] = "ended"
        else:
            shutil.rmtree(self.work, ignore_errors=True)   # the recording goes: the clips have their own pieces
            proj["live"] = "done"
        save_project(proj)


def _sweep():
    """Recordings left by a live run that was killed (the window closed, a hard stop): nobody needs them."""
    for d in paths.WORK.glob("live_*"):
        if d.is_dir() and not (d / "keep").exists():
            shutil.rmtree(d, ignore_errors=True)


def _hms(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"

