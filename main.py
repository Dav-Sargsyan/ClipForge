"""ClipForge: the window (pywebview) and the API the page calls (window.pywebview.api.*).

The window process stays light: no PyTorch, no Whisper, no yt-dlp here. A run and every re-render go to
worker.py in a process of its own; the window only reads the small state file it writes.

pywebview exposes every public attribute of the API object to the page, walking into them: everything that
is not an API method must start with "_" (an exposed window object made pywebview touch WebView2 from
the wrong thread, and the window hung)."""
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from core import (censor, compose, jobs, learn, llm, montage, notify, paths, presets, projects, publish, render,  # noqa: E402
                  settings as cfg, subtitles, telegram, update, watch)
from core.log import log, log_exc  # noqa: E402

APP_VERSION = paths.version()

TOKEN = secrets.token_urlsafe(16)
NO_WINDOW = 0x08000000
TASKS = paths.DATA / "tasks"


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


PORT = _free_port()


def media_url(path):
    if not path:
        return ""
    p = Path(path)
    try:
        v = int(p.stat().st_mtime)
    except OSError:
        return ""
    return f"http://127.0.0.1:{PORT}/f/{TOKEN}?p={urllib.parse.quote(str(p))}&v={v}"


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# --- the heavy work: worker.py in its own process ---------------------------------------------------

def python_exe():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


class Worker:
    """One worker.py process and its files."""

    def __init__(self, mode, args):
        TASKS.mkdir(parents=True, exist_ok=True)
        tid = uuid.uuid4().hex[:10]
        self.state_file = TASKS / f"{tid}.state.json"
        self.cancel_file = TASKS / f"{tid}.cancel"
        self.finish_file = TASKS / f"{tid}.finish"   # «finish what you are doing and end» (a live stream)
        self.task_file = TASKS / f"{tid}.task.json"
        self.task_file.write_text(json.dumps(dict(args, state=str(self.state_file), cancel=str(self.cancel_file),
                                                  finish=str(self.finish_file)),
                                             ensure_ascii=False), encoding="utf-8")
        logf = open(paths.DATA / "worker.log", "a", encoding="utf-8")
        self.proc = subprocess.Popen([python_exe(), "-X", "utf8", os.path.join(ROOT, "worker.py"), mode,
                                      str(self.task_file)], cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        logf.close()
        self.started = time.time()
        self.cancelled = False

    def state(self):
        st = read_json(self.state_file)
        code = self.proc.poll()
        if code is not None and (not st or st.get("running")) and self.cancelled:
            st = dict(st or {}, running=False, done=True, error="Остановлено", label="Остановлено")
        elif code is not None and (not st or st.get("running")):
            # the process is gone without saying it finished: a native crash
            st = dict(st or {}, running=False, done=True,
                      error=(st or {}).get("error") or f"рабочий процесс завершился аварийно (код {code}), "
                                                       f"подробности в {paths.LOG}")
        return st

    def alive(self):
        return self.proc.poll() is None

    def cancel(self):
        """Ask the worker to stop; if it is in the middle of a long step (Whisper, a download), end it."""
        if self.cancelled:
            return
        self.cancelled = True
        self.cancel_file.touch()

        def kill_later():
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.kill()
        threading.Thread(target=kill_later, daemon=True).start()

    def kill(self):
        """End the worker together with its ffmpeg / yt-dlp processes."""
        if self.alive():
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
            if self.alive():
                self.proc.kill()

    def cleanup(self):
        for f in (self.state_file, self.cancel_file, self.task_file, self.finish_file):
            f.unlink(missing_ok=True)


# --- local media server: lets the page play clips and show pictures from the output folder ---------

SHIM = """<script>
window.pywebview = {api: new Proxy({}, {get: (_, name) => async (...args) => {
  const r = await fetch('/api/' + name, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                         body: JSON.stringify(args)});
  const d = await r.json(); if (d.error_) throw new Error(d.error_); return d.result;
}})};
window.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new Event('pywebviewready')));
</script>"""


def start_media_server(get_roots, api=None):
    """Media files for the page; with `api` also the page itself and the API over HTTP (--web mode:
    the same interface in an ordinary browser, for testing)."""
    import bottle

    app = bottle.Bottle()

    @app.get("/f/<token>")
    def serve(token):
        if token != TOKEN:
            bottle.abort(403)
        # abspath, not resolve: packaged apps see AppData through a redirect, and a resolved path would
        # no longer start with the folder it is in. abspath still removes any "..".
        p = Path(os.path.abspath(bottle.request.query.getunicode("p") or ""))
        if not any(os.path.normcase(str(p)).startswith(os.path.normcase(os.path.abspath(r)) + os.sep)
                   for r in get_roots()):
            bottle.abort(403)
        if not p.is_file():
            bottle.abort(404)
        resp = bottle.static_file(p.name, root=str(p.parent))
        resp.set_header("Access-Control-Allow-Origin", "*")
        resp.set_header("Cache-Control", "no-cache")
        return resp

    if api is not None:
        @app.get("/")
        def index():
            html = (paths.UI / "index.html").read_text(encoding="utf-8")
            return html.replace('<script src="app.js">', SHIM + '<script src="app.js">')

        @app.get("/<name:re:[\\w./-]+\\.(js|css|json|png|jpg|mp4|svg|ico|woff2?)>")
        def ui_file(name):
            if ".." in name:
                bottle.abort(403)
            return bottle.static_file(name, root=str(paths.UI))

        @app.post("/api/<name>")
        def call(name):
            origin = bottle.request.headers.get("Origin", "")
            if origin and origin != f"http://127.0.0.1:{PORT}":
                bottle.abort(403)
            fn = getattr(api, name, None)
            if name.startswith("_") or not callable(fn):
                bottle.abort(404)
            try:
                return {"result": fn(*(bottle.request.json or []))}
            except Exception as e:
                log_exc(f"api {name}")
                return {"error_": str(e)}

    class Quiet(bottle.WSGIRefServer):
        def run(self, handler):
            from socketserver import ThreadingMixIn
            from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

            class H(WSGIRequestHandler):
                def log_request(self, *a, **k):
                    pass

            class S(ThreadingMixIn, WSGIServer):
                daemon_threads = True
            make_server(self.host, self.port, handler, server_class=S, handler_class=H).serve_forever()

    threading.Thread(target=lambda: bottle.run(app, server=Quiet(host="127.0.0.1", port=PORT), quiet=True),
                     daemon=True).start()


# --- the API -------------------------------------------------------------------------------------

LITE = ("id", "n", "title", "score", "peak", "start", "end", "seg_start", "seg_end", "layout", "signals", "file",
        "rendered", "rating", "reasons")
FULL = LITE + tuple(k for k in compose.LOOK_KEYS if k != "layout") + ("subs", "words", "publish", "track")


class Api:
    def __init__(self):
        self._s = cfg.load()
        self._run = None              # Worker of the current run
        self._live = None             # Worker of a live stream being clipped (beside the queue)
        self._run_qid = None          # its item in the queue
        self._queue = jobs.Queue()
        self._pub_q = publish.Publisher()   # posting clips (YouTube, Upload-Post), its own thread
        self._tg = telegram.Bot(self._tg_act, self._tg_link, self._tg_status, lambda: self._s)   # the user's Telegram bot
        self._watch = watch.Watcher(lambda: self._s, self._watch_run, self._watch_live,      # channels cut by themselves
                                    lambda: bool(self._live and self._live.alive()), self._notify)
        self._extra_roots = set()     # more folders the media server may serve (split backgrounds of clips)
        self._sample = {"file": str(paths.UI / "example.mp4"), "len": 12.0, "cam": None}   # what the main screen shows
        self._test = None
        self._setup = None            # the setup window before a run: the source and a piece for its preview
        self._heard = {}              # what was heard in a piece, for clips made before 2.0
        self._run_clips = (None, 0, [])  # (project dir, project.json mtime, clip views): cache for state()
        self._edits = {}              # "folder|clip id" → {"running", "queued", "progress", "error", "clip"}
        self._edit_queue = queue.Queue()
        self._edit_worker = None
        self._window = None
        self._maximized = False
        self._hw ={"gpu": "", "nvenc": None}
        threading.Thread(target=self._detect_hw, daemon=True).start()
        threading.Thread(target=self._edit_loop, daemon=True).start()
        threading.Thread(target=self._queue_loop, daemon=True).start()
        self._upd = update.Updater(APP_VERSION)
        if self._s.get("auto_update", True):
            threading.Thread(target=lambda: (time.sleep(4), self._upd.check()), daemon=True).start()

    # helpers
    def _pub(self):
        """The settings for the page: without the language model keys (llm_info shows them masked)."""
        return {k: v for k, v in self._s.items() if k != "llm_keys"}

    def _roots(self):
        roots = [cfg.output_dir(self._s), str(paths.DATA), str(paths.FONTS)]
        sv = Path(self._s.get("split_video") or "")
        if str(sv) not in ("", "."):
            roots.append(str(sv if sv.is_dir() else sv.parent))
        return roots + sorted(self._extra_roots)

    def _look(self, c=None):
        """The look of a clip (or of new clips) the page needs to draw the frame like ffmpeg does."""
        o = compose.options(c or {}, self._s)
        layout = compose.layout_of(c or {}, o) if c else (o.get("layout") or "auto")
        look = {k: o.get(k) for k in compose.LOOK_KEYS if k not in ("facecam", "split_file")}
        look["layout"] = layout
        src = compose.split_source(c or {}, o) if layout == "split" or not c else None
        if src:
            self._extra_roots.add(str(Path(src).parent))   # a clip keeps its background when the setting changes
        look["split_url"] = media_url(src) if src else ""
        return look

    def _detect_hw(self):
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                               text=True, timeout=10, creationflags=NO_WINDOW)
            self._hw["gpu"] = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
        try:
            self._hw["nvenc"] = render.has_nvenc(self._s)
        except Exception:
            self._hw["nvenc"] = False

    def _clip_view(self, c, full=False):
        v = {k: c.get(k) for k in (FULL if full else LITE)}
        v.update(url=media_url(c.get("file")), thumb=media_url(c.get("thumb")))
        if c.get("file"):
            v["posts"] = [{k: p[k] for k in ("id", "when", "targets", "created")}
                          for p in self._pub_q.for_clip(c["file"])]
        if full:
            v["seg_url"] = media_url(c.get("seg_file"))
            v["look"] = self._look(c)   # the clip's look resolved over the settings: what the preview draws
            v["heard"] = self._heard_of(c)
        return v

    def _heard_of(self, c):
        """Where it is quiet, loud, funny in a clip's piece (montage.heard): the preview cuts and zooms by it."""
        if c.get("heard"):
            return c["heard"]
        key = (c.get("seg_file"), c.get("seg_start"))
        if key not in self._heard:
            ok = c.get("seg_file") and Path(c["seg_file"]).exists()
            self._heard[key] = montage.heard(dict(c), self._s) if ok else None
        return self._heard[key]

    def _project_view(self, proj):
        return {"dir": proj["dir"], "source": proj["source"], "created": proj.get("created"),
                "look": proj.get("look"), "clips": [self._clip_view(c) for c in proj.get("clips", [])],
                "duration": proj.get("duration") or proj["source"].get("duration"), "spare": proj.get("spare", []),
                "curve": proj.get("curve", []), "live": proj.get("live")}

    # setup
    def init(self):
        log("page loaded, api works")
        fonts = [dict(f, url=media_url(f["file"]) if f["file"] else "") for f in subtitles.fonts_info()]
        return {"settings": self._pub(), "defaults": cfg.DEFAULTS, "output": cfg.output_dir(self._s),
                "presets": subtitles.PRESETS, "effects": subtitles.EFFECTS, "anims": subtitles.ANIMS,
                "boxes": subtitles.BOXES, "censor": censor.MODES, "bleeps": censor.BLEEPS, "fonts": fonts, "version": APP_VERSION,
                "layouts": compose.LAYOUTS, "formats": {k: v[0] for k, v in compose.FORMATS.items()},
                "focus": cfg.FOCUS, "loudness": {k: v[0] for k, v in compose.LOUDNESS.items()}}

    def home_sample(self):
        """The piece of the latest clip: the main screen shows every setting on it until a link is given."""
        for pr in projects.list_projects(self._s)[:6]:
            try:
                proj = projects.load_project(pr["dir"])
                c = next((c for c in proj["clips"] if c.get("file") and Path(c.get("seg_file", "")).exists()), None)
                if not c:
                    continue
                v = self._clip_view(c, full=True)
                self._sample = {"file": c["seg_file"], "len": c["seg_end"] - c["seg_start"], "cam": c.get("facecam")}
                lay = c.get("layout") if c.get("layout") in ("facecam", "blur", "crop", "full") else \
                    "facecam" if c.get("facecam") else "blur"
                return {**{k: v.get(k) for k in ("seg_url", "seg_start", "seg_end", "start", "end", "words", "heard", "title",
                                                 "publish", "track")},
                        "auto": {"layout": lay, "facecam": c.get("facecam"), "face_x": c.get("face_x", 0.5)}}
            except Exception:
                log_exc("home sample")
        return None

    def sample_still(self):
        """A frame of the latest clip in its layout (no subtitles), for the subtitle preview in the settings."""
        try:
            for pr in projects.list_projects(self._s):
                proj = projects.load_project(pr["dir"])
                c = next((c for c in proj["clips"] if c.get("file") and Path(c.get("seg_file", "")).exists()), None)
                if not c:
                    continue
                out = paths.DATA / "preview_still.jpg"
                key = f"{pr['dir']}|{c['id']}|{c.get('rendered')}"
                mark = paths.DATA / "preview_still.txt"
                if not out.exists() or not mark.exists() or mark.read_text(encoding="utf-8") != key:
                    render.still(c, self._s, (c["start"] + c["end"]) / 2 - c["seg_start"], out)
                    mark.write_text(key, encoding="utf-8")
                return {"url": media_url(out), **self._look(c)}
        except Exception:
            log_exc("sample still")
        return None

    def hw(self):
        return self._hw

    # updates (core/update.py)
    def update_state(self):
        return self._upd.state()

    def update_check(self):
        return self._upd.check()

    def update_download(self):
        return self._upd.download()

    def update_restart(self):
        if self._run and self._run.alive():
            return {"ok": False, "error": "Сейчас идёт нарезка: перезапуск после неё"}
        if any(e.get("running") or e.get("queued") for e in self._edits.values()):
            return {"ok": False, "error": "Клип ещё пересобирается: перезапуск после него"}
        if not self._upd.restart():
            return {"ok": False, "error": "Обновление не готово"}
        threading.Thread(target=lambda: (time.sleep(0.3), self.win_close()), daemon=True).start()
        return {"ok": True}

    def save_settings(self, changes):
        changes = {k: v for k, v in (changes or {}).items() if k != "llm_keys"}   # keys: llm_set_key
        self._s.update(changes)
        cfg.save(self._s)
        return {"ok": True, "output": cfg.output_dir(self._s)}

    def reset_settings(self):
        keep = {"channels": self._s.get("channels", {}), "output_dir": self._s.get("output_dir", ""),
                "llm_keys": self._s.get("llm_keys", {}),
                **{k: self._s.get(k) for k in ("pub_mode", "auto_pub_targets", "tg_send") if k in self._s}}
        self._s = {**cfg.DEFAULTS, **keep}
        cfg.save(self._s)
        return self._pub()

    # presets (core/presets.py)
    def presets(self):
        return {"list": presets.list_all(), "current": self._s.get("preset", ""), "channels": self._channels()}

    def _channels(self):
        """Channels known from the settings and the made clips: {"twitch:name": {"name", "kind", "preset"}}."""
        out = {}
        for key, v in (self._s.get("channels") or {}).items():
            kind, _, name = key.partition(":")
            out[key] = {"name": name, "kind": kind, "preset": (v or {}).get("preset", "")}
        for pr in projects.list_projects(self._s):
            if pr.get("channel"):
                key = f"{pr['kind']}:{pr['channel']}"
                out.setdefault(key, {"name": pr["channel"], "kind": pr["kind"], "preset": ""})
        return out

    def preset_apply(self, pid):
        """Take a preset's values into the settings. Returns the old values (for «undo») and the settings."""
        p = presets.get(pid)
        if not p:
            return {"error": "Пресет не найден"}
        before = dict(presets.capture(self._s), preset=self._s.get("preset", ""))
        self._s = presets.apply(self._s, pid)
        cfg.save(self._s)
        return {"settings": self._pub(), "before": before}

    def random_look(self, base=None):
        """A random look in sensible bounds for the setup window (nothing is saved)."""
        return presets.random_values(dict(self._s, **(base or {})))

    def preset_random(self):
        before = dict(presets.capture(self._s), preset=self._s.get("preset", ""))
        self._s.update(presets.random_values(self._s), preset="")
        cfg.save(self._s)
        return {"settings": self._pub(), "before": before}

    def preset_restore(self, values):
        """Undo of apply / random: put the values back."""
        pid = (values or {}).get("preset", "")
        self._s.update(presets.clean(values), preset=pid)
        cfg.save(self._s)
        return self._pub()

    def preset_save(self, name, pid=None, values=None):
        """The current settings (or the setup window's `values`) as a preset: a new one, or over one of your own."""
        pid = presets.save(name, presets.capture(dict(self._s, **(values or {}))), pid or None)
        if not values:
            self._s["preset"] = pid
            cfg.save(self._s)
        return dict(self.presets(), saved=pid)

    def preset_duplicate(self, pid):
        presets.duplicate(pid)
        return self.presets()

    def preset_rename(self, pid, name):
        presets.rename(pid, name)
        return self.presets()

    def preset_delete(self, pid):
        presets.delete(pid)
        for key, v in list((self._s.get("channels") or {}).items()):
            if (v or {}).get("preset") == pid:
                presets.bind(self._s, key, "")
        if self._s.get("preset") == pid:
            self._s["preset"] = ""
        cfg.save(self._s)
        return self.presets()

    def preset_export(self, pid):
        import webview
        p = presets.get(pid)
        if not p or self._window is None:
            return ""
        name = projects.safe_name(p["name"], 50) + presets.EXT
        res = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                              file_types=("Пресет ClipForge (*.cfpreset)",))
        dest = res[0] if isinstance(res, (list, tuple)) and res else res
        return presets.export(pid, dest) if dest else ""

    def preset_import(self):
        import webview
        src = self._dialog(webview.FileDialog.OPEN, ("Пресет ClipForge (*.cfpreset;*.json)", "Все файлы (*.*)"))
        if not src:
            return None
        try:
            pid = presets.import_file(src)
        except (OSError, ValueError) as e:
            return {"error": str(e) or "Не получилось прочитать файл"}
        return dict(self.presets(), imported=pid)

    def preset_bind(self, channel_key, pid):
        presets.bind(self._s, channel_key, pid or "")
        cfg.save(self._s)
        return self.presets()

    # dialogs
    def _dialog(self, kind, types=()):
        if self._window is None:
            return ""
        res = self._window.create_file_dialog(kind, file_types=types)
        if not res:
            return ""
        return res[0] if isinstance(res, (list, tuple)) else res

    def pick_video(self):
        import webview
        return self._dialog(webview.FileDialog.OPEN, ("Видео (*.mp4;*.mkv;*.mov;*.flv;*.ts;*.webm;*.avi)",
                                                      "Все файлы (*.*)"))

    def pick_chat(self):
        import webview
        return self._dialog(webview.FileDialog.OPEN, ("Чат (*.json;*.txt)", "Все файлы (*.*)"))

    def pick_folder(self):
        import webview
        return self._dialog(webview.FileDialog.FOLDER)

    def pick_split_video(self, folder=False):
        """The background video of the «video + background» layout: one file, or a folder of them."""
        import webview
        if folder:
            return self._dialog(webview.FileDialog.FOLDER)
        return self._dialog(webview.FileDialog.OPEN, ("Видео (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.m4v)",
                                                      "Все файлы (*.*)"))

    # text and pictures over the clip (core/overlays.py)
    def pick_overlay_file(self):
        import webview
        p = self._dialog(webview.FileDialog.OPEN, ("Картинки и видео (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.mp4;*.webm;*.mov)",
                                                   "Все файлы (*.*)"))
        return {"path": p, "url": self.overlay_url(p)} if p else None

    def overlay_url(self, path):
        if not path or not Path(path).is_file():
            return ""
        self._extra_roots.add(str(Path(path).parent))
        return media_url(path)

    def pick_music(self, folder=False):
        import webview
        if folder:
            return self._dialog(webview.FileDialog.FOLDER)
        return self._dialog(webview.FileDialog.OPEN, ("Музыка (*.mp3;*.m4a;*.aac;*.wav;*.ogg;*.opus;*.flac)", "Все файлы (*.*)"))

    def music_url(self, path):
        """A playable link to the music (a folder → one of its files)."""
        src = montage.music_file({}, {"music": path})
        if not src:
            return ""
        self._extra_roots.add(str(Path(src).parent))
        return media_url(src)

    # somebody else's ads on the stream
    def find_zones(self, folder, clip_id):
        from core import zones
        if folder:
            c = self._clip(folder, clip_id)
            file, length, cam = c["seg_file"], c["seg_end"] - c["seg_start"], c.get("facecam")
        elif self._setup and self._setup.get("sample"):
            smp = self._setup["sample"]
            file, length, cam = smp["file"], smp["len"], (self._setup.get("auto") or {}).get("facecam")
        else:
            file, length, cam = self._sample["file"], self._sample["len"], self._sample["cam"]
        return zones.find(file, length, cam)

    def channel_zones(self, key, zones):
        """Places hidden on every stream of a channel."""
        self._s.setdefault("channels", {}).setdefault(key, {})["zones"] = zones or []
        cfg.save(self._s)
        return True

    def restyle(self, folder, clip_id, pid):
        """A clip made again in one of the styles; its frame, texts, ad and hidden places stay."""
        p = presets.get(pid)
        if not p:
            return {"error": "Стиль не найден"}
        c, v = self._clip(folder, clip_id), p["values"]
        look = {k: x for k, x in v.items() if k in compose.LOOK_KEYS and k not in ("ad", "zones", "music", "music_vol", "overlays")}
        if look.get("layout") == "auto" or (look.get("layout") == "facecam" and not c.get("facecam")):
            look.pop("layout")
        if look.get("ret_scene") == "random":
            look["ret_scene"] = None
        look["subs"] = {**(c.get("subs") or {}), **{k: x for k, x in v.items() if k in presets.SUBS}}
        return self.rerender(folder, clip_id, look)

    def style_all(self, folder, clip_id):
        """The other clips of the run get this clip's look, subtitles and edit; what belongs to one clip stays."""
        proj = projects.load_project(folder)
        c = next(c for c in proj["clips"] if c["id"] == clip_id)
        o = compose.options(c, self._s)
        own = ("split_file", "split_offset", "ret_seed", "ret_params", "ret_file", "hook_text", "ret_scene")
        look = {k: o.get(k) for k in compose.LOOK_KEYS if k not in own}
        look.update(layout=compose.layout_of(c, o), subs={k: (c.get("subs") or {}).get(k, self._s.get(k)) for k in presets.SUBS})
        for other in proj["clips"]:
            if other["id"] != clip_id and other.get("file"):
                self.rerender(folder, other["id"], look)
        return True

    def split_url(self, path=None):
        """A playable link to the split background (a folder → its first video), for the preview."""
        o = dict(self._s, split_video=path if path is not None else self._s.get("split_video", ""))
        src = compose.split_source({}, o)
        if not src:
            return ""
        self._extra_roots.add(str(Path(src).parent))
        return media_url(src)

    # the setup window before a run: what the link is, a short piece of it for the live preview, what «Сама»
    # finds in it, and what the channel has remembered
    def setup_open(self, text, mode="vod"):
        tok = uuid.uuid4().hex[:8]
        self._setup = {"tok": tok, "stage": "resolve", "mode": mode, "src": None, "sample": None, "auto": None,
                       "channel": None, "error": "", "note": ""}
        threading.Thread(target=self._setup_work, args=(self._setup, (text or "").strip(), mode), daemon=True).start()
        return {"tok": tok}

    def setup_state(self):
        return self._setup

    def setup_close(self):
        self._setup = None
        self.test_stop()
        return True

    def _setup_work(self, st, text, mode):
        from core import live, sources
        d = paths.DATA / "setup"
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("*"):
            try:
                f.unlink()
            except OSError:
                pass   # still open in the page
        try:
            if mode == "live":
                info = live.find_stream(text, self._s)
                if not info:
                    st.update(stage="ready", note="Эфир сейчас не идёт: нарезка начнётся, когда он пойдёт. Превью без картинки.")
                    return
                src = {"kind": info["kind"], "title": info["title"], "channel": info["channel"], "duration": 0}
            else:
                src = sources.resolve(text, self._s)
            st["src"] = {k: src.get(k) for k in ("kind", "title", "channel", "duration", "width", "height")}
            if src.get("channel"):
                key = f"{src['kind']}:{src['channel']}"
                ch = (self._s.get("channels") or {}).get(key) or {}
                st["channel"] = {"key": key, "name": src["channel"], "preset": presets.for_channel(self._s, key) or "",
                                 "look": {k: v for k, v in ch.items() if k in compose.CHANNEL_KEYS and v is not None}}
            st["stage"] = "sample"
            out = d / f"sample_{st['tok']}.mp4"
            if mode == "live":
                live.hls_sample(info, out, self._s) if live.is_hls(info["url"]) else sources.run_ffmpeg(
                    ["-i", info["url"], "-t", "14", "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", out], self._s)
            elif src["kind"] == "local":
                # a small re-encoded piece: any file plays in the page
                dur = src["duration"]
                a = self._setup_at(dur)
                sources.run_ffmpeg(["-ss", f"{a:.2f}", "-i", src["path"], "-t", "24", "-map", "0:v:0", "-map", "0:a:0?",
                                    "-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                                    "-c:a", "aac", "-b:a", "128k", out], self._s)
            else:
                a = self._setup_at(src["duration"])
                sources.download_section(src, a, a + 24, out, self._s)
            if self._setup is not st:
                return
            real = sources.probe_local(out, self._s)[0] or 14
            heard = montage.heard({"seg_file": str(out), "seg_start": 0, "start": 0, "end": real}, self._s)
            st["sample"] = {"url": media_url(out), "file": str(out), "len": round(real, 2), "heard": heard}
            st["stage"] = "faces"
            from core import facecam
            st["auto"] = facecam.detect([(str(out), [real * k for k in (0.2, 0.45, 0.7, 0.9)])])
            st["stage"] = "ready"
        except Exception as e:
            log_exc("setup")
            if st.get("src"):   # the source is fine, only the preview piece failed
                st.update(stage="ready", note="Не скачался кусок для превью: картинки не будет, остальное работает")
            else:
                st.update(stage="error", error=str(e) or type(e).__name__)

    def test_start(self, clip, look):
        """A few seconds with the chosen look made for real: what the preview promises against what comes out."""
        if self._test and self._test.alive():
            return {"error": "Проверка уже идёт"}
        st = self._setup
        src = st["sample"]["file"] if st and st.get("sample") else self._sample["file"]
        c = {k: clip[k] for k in ("seg_start", "seg_end", "start", "end", "words", "heard", "title", "publish", "track") if clip.get(k) is not None}
        c.update(id="test", n=1, seg_file=src)
        c.update({k: v for k, v in (look or {}).items() if k in compose.LOOK_KEYS})
        c["subs"] = {k: v for k, v in (look or {}).items() if k in presets.SUBS}
        self._test_out = paths.DATA / "setup" / f"test_{uuid.uuid4().hex[:6]}.mp4"
        self._test_out.parent.mkdir(parents=True, exist_ok=True)
        for f in self._test_out.parent.glob("**/test_*"):
            try:
                f.unlink()
            except OSError:
                pass    # still open in the page
        self._test = Worker("test", {"clip": c, "settings": dict(self._s, ret_params=(look or {}).get("ret_params") or self._s.get("ret_params")),
                                     "out": str(self._test_out)})
        return {"ok": True}

    def test_state(self):
        if not self._test:
            return {"done": True, "error": "Проверка не запущена"}
        st = self._test.state() or {"progress": 0}
        out = {k: st.get(k) for k in ("progress", "done", "error")}
        if st.get("done"):
            self._test.cleanup()
            self._test = None
            if not st.get("error"):
                out["url"] = media_url(self._test_out)
        return out

    def test_stop(self):
        if self._test:
            self._test.kill()
            self._test.cleanup()
            self._test = None
        return True

    def _setup_at(self, dur):
        """Where the preview piece is taken: past the intro, about a third into the video."""
        a = max(min(float(self._s.get("skip_start") or 0), dur * 0.5), dur * 0.33)
        return max(0.0, min(a, dur - 24))

    def setup_frame(self, at):
        st = self._setup
        if st and st.get("sample"):
            out, src = paths.DATA / "setup" / f"frame_{st['tok']}.jpg", st["sample"]["file"]
        else:
            out, src = paths.DATA / "setup" / "frame_sample.jpg", self._sample["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        render.frame(src, float(at), self._s, out)
        return media_url(out)

    def setup_remember(self, look):
        """The frame chosen in the setup window, remembered for the source's channel."""
        st = self._setup
        ch = st and st.get("channel")
        if not ch:
            return {"ok": False}
        chans = self._s.setdefault("channels", {})
        keep = {k: v for k, v in (chans.get(ch["key"]) or {}).items() if k == "preset"}
        chans[ch["key"]] = {**{k: v for k, v in (look or {}).items() if k in compose.CHANNEL_KEYS}, **keep}
        cfg.save(self._s)
        return {"ok": True, "channel": ch["name"]}

    # the run and the queue (core/jobs.py): one run at a time, the next starts when it ends
    def start(self, text, opts=None):
        """Add a run to the queue; it starts at once when nothing else is running."""
        opts = dict(opts or {})
        item = self._queue.add(text, opts)
        log(f"queued: {text}")
        busy = self._run is not None and self._run.alive()
        if not busy:
            self._queue.paused = False
            self._pump()
        return {"ok": True, "queued": busy, "id": item["id"]}

    def _pump(self):
        """Start the next item of the queue if nothing runs."""
        with self._queue.lock:
            if (self._run and self._run.alive()) or self._queue.paused:
                return
            item = self._queue.next()
            if not item:
                return
            if self._run:
                self._run.cleanup()
            o = item["opts"]
            rng = [float(o.get("from") or 0), float(o["to"])] if o.get("to") else None
            self._run = Worker("run", {"text": item["text"], "settings": self._s, "chat": o.get("chat") or "",
                                       "clips": o.get("clips"), "range": rng, "preset": o.get("preset") or "",
                                       "over": o.get("over") or {},
                                       "checkpoint": str(self._queue.checkpoint(item["id"]))})
            self._run_qid = item["id"]
            self._run_clips = (None, 0, [])
            self._queue.update(item["id"], state="running", error="")
            log(f"run started: {item['text']}")

    def _queue_loop(self):
        """Note how a run ended in its queue item; after a pause the next one starts."""
        while True:
            time.sleep(1)
            try:
                run, qid = self._run, self._run_qid
                if run and qid and not run.alive():
                    item = self._queue.get(qid)
                    if item and item["state"] == "running":
                        st = run.state() or {}
                        err = st.get("error") or ""
                        state = "done" if not err else ("stopped" if err == "Остановлено" else "error")
                        clips = 0
                        if st.get("project"):
                            proj = read_json(projects.project_file(st["project"])) or {}
                            clips = sum(1 for c in proj.get("clips", []) if c.get("file"))
                        self._queue.update(qid, state=state, error=err if state == "error" else "",
                                           title=st.get("title") or item.get("title", ""),
                                           project=st.get("project"), clips=clips)
                        self._finished_at = time.time()
                        if state == "done" and st.get("project"):
                            self._run_done(st["project"], clips, item)
                        elif state == "error":
                            self._notify("Нарезка не вышла", item.get("title") or item["text"])
                        if state == "stopped":
                            self._queue.paused = True   # «stop» stops the queue too, not only this run
                        log(f"run {state}: {item['text']}")
                    elif time.time() - getattr(self, "_finished_at", 0) > 3:
                        self._pump()   # 3 s later: the page has seen how the last one ended
                elif run and qid and run.alive():
                    st = run.state() or {}
                    item = self._queue.get(qid)
                    if item and st.get("title") and item.get("title") != st["title"]:
                        self._queue.update(qid, title=st["title"])
                elif not run:
                    self._pump()
                self._auto_live()
            except Exception:
                log_exc("queue loop")

    def stop(self):
        if self._run and self._run.alive():
            self._run.cancel()
        return True

    def queue(self):
        return self._queue.view()

    # posting (core/publish.py): YouTube directly, TikTok / Instagram through Upload-Post
    def publish_status(self):
        return publish.status()

    def yt_connect(self, client_id="", client_secret=""):
        k = publish.keys()   # empty fields: the client saved before (connecting again after the week runs out)
        client_id, client_secret = client_id or k.get("yt_client_id", ""), client_secret or k.get("yt_client_secret", "")
        try:
            return {"ok": True, "channel": publish.yt_connect(client_id, client_secret), **publish.status()}
        except Exception as e:
            log_exc("youtube connect")
            return {"error": str(e)}

    def yt_disconnect(self):
        publish.yt_disconnect()
        return publish.status()

    def up_connect(self, key):
        try:
            publish.up_connect(key)
            return publish.status()
        except Exception as e:
            log_exc("upload-post connect")
            return {"error": str(e)}

    def up_disconnect(self):
        publish.up_disconnect()
        return publish.status()

    def up_set_user(self, user):
        publish.save_keys(up_user=user)
        return publish.status()

    # Telegram (core/telegram.py): the user's own bot
    def tg_status(self):
        return self._tg.view()

    def tg_connect(self, token):
        try:
            return self._tg.connect(token)
        except telegram.TgError as e:
            return {"error": str(e)}

    def tg_disconnect(self):
        return self._tg.disconnect()

    def tg_send(self, folder, ids):
        clips = [self._clip(folder, i) for i in ids]
        if not self._tg.view()["connected"]:
            return {"error": "Сначала подключи Телеграм на странице «Публикация»"}
        threading.Thread(target=self._tg_clips, args=(folder, clips), daemon=True).start()
        return {"ok": True}

    def _tg_clips(self, folder, clips):
        for c in clips:
            try:
                self._tg.send_clip(folder, c)
            except Exception:
                log_exc("telegram clip")

    def _tg_act(self, what, folder, clip_id):
        """A button under a clip in the chat."""
        c = self._clip(folder, clip_id)
        if what == "delete":
            self.delete_clip(folder, clip_id)
            return "Удалил"
        targets = self._pub_targets()
        if not targets:
            raise ValueError("Сначала подключи аккаунт: программа, «Публикация», «Аккаунты»")
        if self._pub_q.for_clip(c["file"]):
            raise ValueError("Этот клип уже в плане публикации")
        if what == "publish":
            self._pub_q.add(c["file"], folder, clip_id, targets, publish.texts(c), None, self._s.get("auto_pub_privacy") or "public")
            return "Публикую"
        self._plan(folder, [c], targets, False)
        return "Поставил в план"

    def _tg_link(self, text):
        r = self.start(text, {"preset": "", "over": {}})
        return "Поставил в очередь" if r["queued"] else "Начинаю нарезку. Клипы пришлю сюда"

    def _tg_status(self):
        out = []
        st = self._run.state() if self._run and self._run.alive() else None
        if st:
            out.append(f"Нарезаю: {st.get('title') or 'видео'}. {st.get('label') or ''} {round(100 * (st.get('progress') or 0))}%")
        lv = self._live.state() if self._live and self._live.alive() else None
        if lv:
            out.append(f"Режу эфир: {lv.get('title') or ''}. Клипов: {lv.get('clips') or 0}")
        n = sum(1 for i in self._queue.view()["items"] if i["state"] == "waiting")
        if n:
            out.append(f"В очереди: {n}")
        return "\n".join(out) or "Сейчас ничего не делаю. Пришли ссылку на стрим."

    # channels watched by themselves (core/watch.py)
    def streamers(self):
        return {"list": [dict(s, seen=None, busy=self._watch.busy == s["id"]) for s in self._watch.list], "today": self._watch.today(),
                "autostart": notify.autostart(), "presets": [{"id": p["id"], "name": p["name"]} for p in presets.list_all()]}

    def streamer_add(self, url):
        try:
            self._watch.add(url)
        except ValueError as e:
            return {"error": str(e)}
        return self.streamers()

    def streamer_set(self, sid, changes):
        self._watch.set(sid, changes or {})
        return self.streamers()

    def streamer_remove(self, sid):
        self._watch.remove(sid)
        return self.streamers()

    def streamer_check(self, sid):
        self._watch.check(sid)
        return True

    def autostart(self, on):
        return notify.set_autostart(bool(on))

    def _watch_opts(self, s):
        """A run of a watched channel: its style, with the settings of the main screen under it."""
        return {"preset": s.get("preset") or "", "over": {}, "clips": int(s.get("clips") or 0) or None, "publish": s.get("publish") or ""}

    def _watch_run(self, s, url, title):
        self.start(url, self._watch_opts(s))

    def _watch_live(self, s):
        r = self.live_start(s["url"] + ("/live" if s["kind"] == "youtube" else ""), self._watch_opts(s))
        if r.get("error"):
            raise ValueError(r["error"])

    def _notify(self, title, text=""):
        if self._s.get("notify", True) and self._window is not None:
            notify.toast(title, text)

    def _run_done(self, folder, clips, item):
        """A run has ended well: tell the user, post or offer the clips, send them to the chat."""
        n = self._auto_publish(folder, (item.get("opts") or {}).get("publish") or "")
        offered = n and ((item.get("opts") or {}).get("publish") or self._s.get("pub_mode")) == "ask"
        self._notify("Клипы готовы: " + str(clips), (item.get("title") or "") + (". Выбери, что опубликовать" if offered else ""))
        if self._s.get("tg_send", True) and self._tg.view()["connected"]:
            proj = projects.load_project(folder)
            self._tg_clips_later(folder, [c for c in proj["clips"] if c.get("file")])

    def _tg_clips_later(self, folder, clips):
        threading.Thread(target=self._tg_clips, args=(folder, clips), daemon=True).start()

    def _clip(self, folder, clip_id):
        proj = projects.load_project(folder)
        return next(c for c in proj["clips"] if c["id"] == clip_id)

    def publish_texts(self, folder, clip_id):
        return publish.texts(self._clip(folder, clip_id))

    def publish_clip(self, folder, clip_id, targets, opts=None):
        """Post a clip now or at `when` (UTC ISO); texts as edited on the page."""
        o = dict(opts or {})
        c = self._clip(folder, clip_id)
        if not c.get("file") or not Path(c["file"]).exists():
            return {"error": "Файл клипа не найден"}
        targets = [t for t in targets or [] if t in publish.PLATFORMS]
        if not targets:
            return {"error": "Выбери, куда публиковать"}
        st = publish.status()
        if "youtube" in targets and not st["youtube"]["connected"]:
            return {"error": "YouTube не подключён: страница «Публикация», «Аккаунты»"}
        if any(t in targets for t in ("tiktok", "instagram")) and not st["uploadpost"]["connected"]:
            return {"error": "TikTok и Instagram публикуются через Upload-Post: подключи его на странице «Публикация»"}
        t = publish.texts(c)
        if o.get("title"):
            t["title"] = t["youtube"]["title"] = o["title"][:100]
        if o.get("description") is not None:
            t["youtube"]["description"] = o["description"]
        if o.get("caption"):
            t["tiktok"] = t["instagram"] = o["caption"]
        when = o.get("when") or None
        if when:
            from datetime import datetime, timezone
            try:
                w = datetime.fromisoformat(when.replace("Z", "+00:00"))
                if w.tzinfo is None:
                    w = w.astimezone()   # a local time from the page
                if (w - datetime.now(timezone.utc)).total_seconds() < 15 * 60:
                    return {"error": "Время публикации: хотя бы через 15 минут"}
                when = w.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            except ValueError:
                return {"error": "Не понял время публикации"}
        post = self._pub_q.add(c["file"], folder, clip_id, targets, t, when, o.get("privacy") or "public")
        return {"ok": True, "post": post}

    def publish_list(self):
        return self._pub_q.view()

    def publish_plan(self):
        """Everything for the «Публикация» page."""
        out = []
        for p in self._pub_q.view(300):
            ok = Path(p["file"]).exists()
            if p.get("hold") and not ok:
                continue    # the clip was deleted before it was approved
            thumb = projects.side_file(Path(p["file"]), ".jpg")
            out.append({**{k: p.get(k) for k in ("id", "file", "title", "when", "created", "targets", "folder", "clip_id", "hold")},
                        "url": media_url(p["file"]) if ok else "", "thumb": media_url(thumb) if thumb.exists() else ""})
        return {"posts": out, "mode": self._s.get("pub_mode") or "off", "can": bool(self._pub_targets())}

    def publish_approve(self, ids, now=False):
        self._pub_q.approve(ids or [], now)
        return self.publish_plan()

    def publish_reject(self, ids):
        for i in ids or []:
            self._pub_q.remove(i)
        return self.publish_plan()

    def publish_move(self, pid, when):
        try:
            t = publish.parse(when)
            t = t if t.tzinfo else t.astimezone()
            if t.timestamp() < time.time() + 15 * 60:
                return {"error": "Время публикации: хотя бы через 15 минут"}
            self._pub_q.move(pid, publish.iso(t))
        except (ValueError, publish.PublishError) as e:
            return {"error": str(e)}
        return self.publish_plan()

    def publish_many(self, folder, ids):
        """The marked clips of a run go into the plan: approved right away, each at its own time."""
        targets = self._pub_targets()
        if not targets:
            return {"error": "Сначала подключи аккаунт на странице «Публикация»"}
        return {"ok": True, "n": self._plan(folder, [self._clip(folder, i) for i in ids], targets, False)}

    def publish_retry(self, pid):
        self._pub_q.retry(pid)
        return self._pub_q.view()

    def publish_remove(self, pid):
        self._pub_q.remove(pid)
        return self._pub_q.view()

    def _pub_targets(self):
        """The chosen platforms that are connected."""
        st = publish.status()
        return [t for t in (self._s.get("auto_pub_targets") or ["youtube"])
                if (t == "youtube" and st["youtube"]["connected"]) or (t != "youtube" and st["uploadpost"]["connected"])]

    def _plan(self, folder, clips, targets, hold):
        """Clips into the plan, each at the next free time. Those that are there already are left alone."""
        s = self._s
        new = [c for c in clips if c.get("file") and not self._pub_q.for_clip(c["file"])]
        paces = {}      # platforms with the same number of posts a day go together
        for t in targets:
            paces.setdefault(int((s.get("pub_pace") or {}).get(t) or s.get("pub_per_day", 4)), []).append(t)
        for per_day, group in paces.items():
            times = publish.slots(len(new), per_day, s.get("pub_from", 12), s.get("pub_to", 22), self._pub_q.taken(group))
            for c, when in zip(new, times):
                self._pub_q.add(c["file"], folder, c["id"], group, publish.texts(c), when, s.get("auto_pub_privacy") or "public", hold)
        return len(new)

    def _auto_publish(self, folder, mode=""):
        """After a run (and while a stream is clipped live): put the new clips into the plan, to be approved or at once.
        Calling it again takes only clips that have no post yet. mode: a watched channel's own choice."""
        s = self._s
        mode = mode or s.get("pub_mode") or "off"
        if mode == "off":
            return 0
        targets = self._pub_targets()
        if not targets:
            log("auto publish: nothing connected")
            return 0
        try:
            proj = projects.load_project(folder)
        except Exception:
            return 0
        clips = [c for c in proj.get("clips", []) if c.get("file") and Path(c["file"]).exists()
                 and c.get("rating") != "dislike"]
        if s.get("auto_pub", "best") == "best":
            n = int(s.get("auto_pub_count") or 3)
            done = sum(1 for c in clips if self._pub_q.for_clip(c["file"]))     # while live: not more than that in all
            clips = [c for c in sorted(clips, key=lambda c: -float(c.get("score") or 0)) if not self._pub_q.for_clip(c["file"])]
            clips = clips[:max(0, n - done)]
        n = self._plan(folder, sorted(clips, key=lambda c: c["start"]), targets, mode == "ask")
        if n:
            log(f"publish plan: {n} clips of {folder} ({mode})")
        return n

    def _auto_live(self):
        lv = self._live
        if not lv or getattr(lv, "pub_done", False):
            return
        if time.time() - getattr(lv, "pub_at", 0) < 60 and lv.alive():
            return
        lv.pub_at = time.time()
        st = lv.state() or {}
        if st.get("project"):
            self._auto_publish(st["project"], lv.publish)
        if not lv.alive():
            lv.pub_done = True
            if st.get("clips"):
                self._notify("Эфир нарезан", f"Клипов: {st['clips']}. {st.get('title') or ''}")
                if self._s.get("tg_send", True) and self._tg.view()["connected"] and st.get("project"):
                    self._tg_clips_later(st["project"], [c for c in projects.load_project(st["project"])["clips"] if c.get("file")])

    # a live stream (core/live.py): recorded and clipped while it is on, beside the queue
    def live_start(self, text, opts=None):
        text = (text or "").strip()
        if not text:
            return {"error": "Вставь ссылку на канал"}
        if self._live and self._live.alive():
            return {"error": "Уже идёт нарезка эфира: сначала останови её"}
        o = dict(opts or {})
        if self._live:
            self._live.cleanup()
        self._live = Worker("live", {"text": text, "settings": self._s, "preset": o.get("preset") or "",
                                     "over": o.get("over") or {}})
        self._live.publish = o.get("publish") or ""
        log(f"live started: {text}")
        return {"ok": True}

    def live_state(self):
        if not self._live:
            return None
        st = self._live.state() or {"running": True, "live": True, "label": "Запускаю…", "detail": "загружаю",
                                    "recorded": 0, "clips": 0, "error": ""}
        st["elapsed"] = time.time() - self._live.started
        st["stopping"] = self._live.finish_file.exists() or self._live.cancelled
        return st

    def live_stop(self, now=False):
        """Stop recording; the moments found so far are still made into clips (`now`: drop them too)."""
        if self._live and self._live.alive():
            if now:
                self._live.cancel()
            else:
                self._live.finish_file.touch()
        return True

    def queue_remove(self, qid):
        self._queue.remove(qid)
        return self._queue.view()

    def queue_retry(self, qid):
        self._queue.retry(qid)
        self._queue.paused = False
        return self._queue.view()

    def queue_move(self, qid, delta):
        self._queue.move(qid, int(delta))
        return self._queue.view()

    def queue_resume(self):
        self._queue.paused = False
        self._pump()
        return self._queue.view()

    def queue_pause(self):
        """Don't start the next item when the current one ends."""
        self._queue.paused = True
        return self._queue.view()

    def queue_clear(self):
        self._queue.clear_finished()
        return self._queue.view()

    def state(self):
        if not self._run:
            return None
        st = self._run.state() or {"running": True, "stage": "", "label": "Запускаю…", "progress": 0,
                                   "detail": "загружаю нейросети", "error": "", "project": None}
        st["stages"] = [[k, label, share] for k, label, share in projects.STAGES]
        st["qid"] = self._run_qid
        st["queue"] = self._queue.view()
        st["elapsed"] = time.time() - self._run.started
        pdir = st.get("project")
        if pdir:
            pj = projects.project_file(pdir)
            try:
                mtime = pj.stat().st_mtime
            except OSError:
                mtime = 0
            if mtime and (self._run_clips[0] != pdir or self._run_clips[1] != mtime):
                proj = read_json(pj)
                if proj:
                    self._run_clips = (pdir, mtime, [self._clip_view(c) for c in proj.get("clips", [])
                                                     if c.get("file")])
            st["clips"] = self._run_clips[2]
        return st

    # projects
    def projects(self):
        out = projects.list_projects(self._s)
        for p in out:
            p["thumbs"] = [media_url(t) for t in p.get("thumbs", []) if t]
        return out

    def open_project(self, folder):
        return self._project_view(projects.load_project(folder))

    def get_clip(self, folder, clip_id):
        proj = projects.load_project(folder)
        c = next(c for c in proj["clips"] if c["id"] == clip_id)
        return self._clip_view(c, full=True)

    def delete_project(self, folder):
        root = Path(cfg.output_dir(self._s)).resolve()
        p = Path(folder).resolve()
        if root in p.parents and projects.is_project(p):
            shutil.rmtree(p, ignore_errors=True)
        return self.projects()

    def delete_clip(self, folder, clip_id):
        proj = projects.load_project(folder)
        c = next((c for c in proj["clips"] if c["id"] == clip_id), None)
        if c:
            self._learn(proj, c, "deleted")
        projects.delete_clip(proj, clip_id)
        return self._project_view(proj)

    # smart picking: ratings teach it (core/learn.py), a language model by key (core/llm.py)
    def _learn(self, proj, c, event):
        try:
            ch = learn.channel_key(proj.get("source") or {})
            if ch and c.get("peak") is not None:
                learn.record(ch, c, event, project=proj["dir"])
        except Exception:
            log_exc("learn")

    def rate_clip(self, folder, clip_id, value):
        """value: "like" | "dislike" | "" (take the rating back)."""
        proj = projects.load_project(folder)
        c = next(c for c in proj["clips"] if c["id"] == clip_id)
        c["rating"] = value or ""
        projects.save_project(proj)
        self._learn(proj, c, value or "unrate")
        return {"rating": c["rating"]}

    def learn_info(self):
        """What was learned per channel: {key: {"name", "kind", "samples", "labelled", "trained", "summary"}}."""
        out = {}
        for key, ch in self._channels().items():
            k = learn.channel_key(key)
            st = learn.stats(k)
            if not st.get("samples"):
                continue
            from core import scoring   # numpy: only when the page asks
            _, summary = scoring.tuned(dict(self._s, learn=True), k)
            out[key] = dict(ch, **st, summary=summary)
        return out

    def learn_forget(self, key):
        learn.forget(learn.channel_key(key))
        return self.learn_info()

    def llm_check(self, changes=None):
        """«Проверить ключ»: the settings on the page (not saved yet) or the saved ones."""
        s = dict(self._s, **(changes or {}))
        try:
            return llm.check(s)
        except Exception as e:
            return {"ok": False, "message": llm.mask(str(e))}

    def llm_info(self):
        """The model settings for the page: keys only as «есть / нет» and the last 4 characters."""
        keys = self._s.get("llm_keys") or {}
        return {"providers": llm.PROVIDERS,
                "keys": {p: ("…" + k[-4:] if k else "") for p, k in keys.items()}}

    def llm_set_key(self, provider, key):
        keys = dict(self._s.get("llm_keys") or {})
        if key:
            keys[provider] = key.strip()
        else:
            keys.pop(provider, None)
        self._s["llm_keys"] = keys
        cfg.save(self._s)
        return self.llm_info()

    # editing: one re-render at a time (NVENC on GeForce cards allows only a few sessions at once)
    def rerender(self, folder, clip_id, changes):
        key = f"{folder}|{clip_id}"
        cur = self._edits.get(key)
        if cur and (cur.get("running") or cur.get("queued")):
            return {"error": "Этот клип уже в очереди на монтаж"}
        self._edits[key] = {"running": False, "queued": True, "progress": 0.0, "error": "", "clip": None}
        self._edit_queue.put((key, folder, clip_id, changes))
        return {"ok": True}

    def _edit_loop(self):
        while True:
            key, folder, clip_id, changes = self._edit_queue.get()
            st = self._edits[key]
            st.update(queued=False, running=True)
            try:
                w = Worker("rerender", {"folder": folder, "clip_id": clip_id, "changes": changes,
                                        "settings": self._s})
                while True:
                    ws = w.state() or {}
                    st["progress"] = ws.get("progress", st["progress"])
                    if ws.get("done") or not w.alive():
                        w.proc.wait()
                        ws = w.state() or {}
                        st["error"] = ws.get("error", "") if ws.get("done") else \
                            f"рабочий процесс завершился аварийно (код {w.proc.returncode})"
                        break
                    time.sleep(0.3)
                w.cleanup()
                if not st["error"] and "_add" not in changes:
                    st["clip"] = self.get_clip(folder, clip_id)
            except Exception as e:
                log_exc("rerender")
                st["error"] = str(e) or type(e).__name__
            st["running"] = False

    def add_clip(self, folder, start, end):
        """A new clip from [start, end] seconds of the source (a spare moment, or any piece): made in the
        background like a re-render; the project page refreshes when it is done."""
        start, end = float(start), float(end)
        if end - start < 3:
            return {"error": "Момент слишком короткий"}
        if end - start > 180:
            return {"error": "Слишком длинный момент: не больше 3 минут"}
        st = self._live.state() if self._live and self._live.alive() else None
        if st and st.get("project") and Path(st["project"]) == Path(folder):
            from core import live
            live.ask_clip(folder, start, end)   # the live job owns this project while the stream is on
            return {"ok": True, "live": True}
        return self.rerender(folder, f"add{int(start)}", {"_add": [start, end]})

    def edit_state(self, folder, clip_id):
        return self._edits.get(f"{folder}|{clip_id}")

    def busy_edits(self, folder):
        return sum(1 for k, v in self._edits.items() if k.startswith(folder + "|") and (v["running"] or v["queued"]))

    def source_frame(self, folder, clip_id, at):
        proj = projects.load_project(folder)
        c = next(c for c in proj["clips"] if c["id"] == clip_id)
        out = Path(folder) / "_src" / f"{clip_id}_frame.jpg"
        render.frame(c["seg_file"], float(at), self._s, out)
        return media_url(out)

    def remember_look(self, folder, clip_id, apply_all):
        """Use this clip's layout for the whole channel from now on (and optionally for every clip here)."""
        proj = projects.load_project(folder)
        c = next(c for c in proj["clips"] if c["id"] == clip_id)
        look = {k: c.get(k) for k in compose.CHANNEL_KEYS if c.get(k) is not None}
        src = proj["source"]
        if src.get("channel"):
            chans = self._s.setdefault("channels", {})
            key = f"{src['kind']}:{src['channel']}"
            keep = {k: v for k, v in (chans.get(key) or {}).items() if k == "preset"}
            chans[key] = {**look, **keep}
            cfg.save(self._s)
        if apply_all:
            for o in proj["clips"]:
                if o["id"] != clip_id and o.get("file"):
                    self.rerender(folder, o["id"], look)
        return {"ok": True, "channel": src.get("channel")}

    # files
    def open_path(self, path):
        if path and (Path(path).exists() or str(path).startswith("https://github.com/")):
            os.startfile(path)
        return True

    LINKS = ("https://console.cloud.google.com/", "https://app.upload-post.com/", "https://www.upload-post.com/",
             "https://youtube.com/", "https://www.youtube.com/", "https://studio.youtube.com/", "https://www.tiktok.com/",
             "https://www.instagram.com/", "https://t.me/")

    def open_link(self, url):
        """A web page in the user's browser: only the pages the publishing setup and the posts link to."""
        if isinstance(url, str) and url.startswith(self.LINKS):
            os.startfile(url)
        return True

    def reveal(self, path):
        if path and Path(path).exists():
            subprocess.Popen(["explorer", "/select,", str(Path(path))])
        return True

    def open_output(self):
        d = Path(cfg.output_dir(self._s))
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(str(d))
        return True

    # the title bar buttons (the window has no frame of its own)
    def win_info(self):
        return {"framed": self._window is not None, "maximized": self._zoomed()}

    def win_min(self):
        if self._window is not None:
            self._window.minimize()

    def win_max(self):
        if self._window is not None:
            m = self._zoomed()          # the real state: the window can also be maximized by Windows itself
            if not m:
                self._fit_maximized()
            (self._window.restore if m else self._window.maximize)()
            self._maximized = not m
        return self._maximized

    def win_close(self):
        self._shutdown()
        if self._window is not None:
            self._window.destroy()

    def _fit_maximized(self):
        """A window without a frame covers the taskbar when maximized: keep it to the screen's work area."""
        try:
            from System import Func, Type
            from System.Drawing import Rectangle
            from System.Windows.Forms import Screen
            form = self._window.native

            def fit():
                sc = Screen.FromControl(form)
                wa, b = sc.WorkingArea, sc.Bounds
                form.MaximizedBounds = Rectangle(wa.X - b.X, wa.Y - b.Y, wa.Width, wa.Height)
            form.Invoke(Func[Type](fit))
        except Exception:
            log_exc("fit maximized")

    def _set_icon(self):
        """The window's icon (title in Alt+Tab, taskbar) instead of Python's."""
        try:
            from System import Func, Type
            from System.Drawing import Icon
            form = self._window.native
            ico = str(Path(ROOT) / "assets" / "clipforge.ico")

            def put():
                form.Icon = Icon(ico)
            form.Invoke(Func[Type](put))
        except Exception:
            log_exc("window icon")

    def _zoomed(self):
        if self._window is None:
            return False
        try:
            import ctypes
            return bool(ctypes.windll.user32.IsZoomed(int(self._window.native.Handle.ToInt64())))
        except Exception:
            log_exc("IsZoomed")
            return self._maximized

    def _set_max(self, v):
        # maximized or restored by any means (button, Win+Up, taskbar): keep the page's button icon right
        self._maximized = v
        try:
            self._window.evaluate_js(f"window.onMaxChanged && window.onMaxChanged({json.dumps(v)})")
        except Exception:
            pass

    # closing the window: don't leave invisible workers behind
    def _shutdown(self):
        if self._run:
            self._run.kill()
        if self._live:
            self._live.kill()


def window_size(webview):
    """1360x880, or less on a small screen (the window must fit: it can't be made smaller)."""
    try:
        sc = webview.screens[0]
        w, h = min(1360, int(sc.width * 0.92)), min(880, int(sc.height * 0.9))
        # centred on the screen, above the taskbar
        return w, h, sc.x + (sc.width - w) // 2, sc.y + max(0, (sc.height - 48 - h) // 2)
    except Exception:
        return 1360, 880, None, None


def on_drop(api, e):
    try:
        files = e.get("dataTransfer", {}).get("files", [])
        path = files[0].get("pywebviewFullPath") if files else None
        if path and api._window is not None:
            api._window.evaluate_js(f"window.onFileDropped({json.dumps(path)})")
    except Exception:
        log_exc("drop failed")


def main():
    paths.ensure_dirs()
    shutil.rmtree(TASKS, ignore_errors=True)   # leftovers of an earlier session
    for d in paths.WORK.iterdir():             # sound of old streams (~230 MB per 2 hours): keep 3 days
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > 3 * 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
    api = Api()
    try:
        if presets.migrate(api._s):
            log("presets: the old look saved as «Мой стиль»")
    except Exception:
        log_exc("presets migrate")
    paths.add_tools_to_path(api._s)
    if "--web" in sys.argv:   # the interface in a browser: http://127.0.0.1:<port>/
        start_media_server(api._roots, api)
        log(f"web mode: http://127.0.0.1:{PORT}/")
        print(f"WEB http://127.0.0.1:{PORT}/", flush=True)
        try:
            threading.Event().wait()
        finally:
            api._shutdown()
        return

    import webview
    try:   # the taskbar groups the window as ClipForge, not as Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ClipForge.App")
    except Exception:
        pass
    start_media_server(api._roots)
    log(f"start, media on {PORT}")
    w, h, x, y = window_size(webview)
    # frameless: our own title bar in the page (.pywebview-drag-region), never smaller than the start size
    window = webview.create_window("ClipForge", str(paths.UI / "index.html"), js_api=api, width=w, height=h,
                                   x=x, y=y, min_size=(w, h), frameless=True, easy_drag=False, shadow=True,
                                   background_color="#14161B", minimized="--min" in sys.argv)
    api._window = window
    window.events.maximized += lambda: api._set_max(True)
    window.events.restored += lambda: api._set_max(False)

    def loaded():
        api._fit_maximized()     # also for Win+Up and double-click maximizing
        api._set_icon()
        try:
            from webview.dom import DOMEventHandler
            window.dom.document.events.drop += DOMEventHandler(lambda e: on_drop(api, e), True, True)
        except Exception:
            log_exc("drop handler")
    window.events.loaded += loaded
    window.events.closed += api._shutdown
    # the icon from the start (otherwise the window shows pythonw.exe's until the page loads)
    webview.start(http_server=True, debug="--debug" in sys.argv, icon=str(Path(ROOT) / "assets" / "clipforge.ico"))
    api._shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_exc("crash")
        raise
