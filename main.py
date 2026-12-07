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

from core import paths, projects, render, settings as cfg, subtitles, update  # noqa: E402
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
        self.task_file = TASKS / f"{tid}.task.json"
        self.task_file.write_text(json.dumps(dict(args, state=str(self.state_file), cancel=str(self.cancel_file)),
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
        for f in (self.state_file, self.cancel_file, self.task_file):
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

        @app.get("/<name:re:[\\w./-]+\\.(js|css|png|svg|ico|woff2?)>")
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
        "rendered")
FULL = LITE + ("facecam", "face_x", "game_x", "cam_share", "game_zoom", "subs", "words")


class Api:
    def __init__(self):
        self._s = cfg.load()
        self._run = None              # Worker of the current run
        self._run_clips = (None, 0, [])  # (project dir, project.json mtime, clip views): cache for state()
        self._edits = {}              # "folder|clip id" → {"running", "queued", "progress", "error", "clip"}
        self._edit_queue = queue.Queue()
        self._edit_worker = None
        self._window = None
        self._maximized = False
        self._hw ={"gpu": "", "nvenc": None}
        threading.Thread(target=self._detect_hw, daemon=True).start()
        threading.Thread(target=self._edit_loop, daemon=True).start()
        self._upd = update.Updater(APP_VERSION)
        if self._s.get("auto_update", True):
            threading.Thread(target=lambda: (time.sleep(4), self._upd.check()), daemon=True).start()

    # helpers
    def _roots(self):
        return [cfg.output_dir(self._s), str(paths.DATA), str(paths.FONTS)]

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
        if full:
            v["seg_url"] = media_url(c.get("seg_file"))
        return v

    def _project_view(self, proj):
        return {"dir": proj["dir"], "source": proj["source"], "created": proj.get("created"),
                "look": proj.get("look"), "clips": [self._clip_view(c) for c in proj.get("clips", [])]}

    # setup
    def init(self):
        log("page loaded, api works")
        fonts = [dict(f, url=media_url(f["file"]) if f["file"] else "") for f in subtitles.fonts_info()]
        return {"settings": self._s, "defaults": cfg.DEFAULTS, "output": cfg.output_dir(self._s),
                "presets": subtitles.PRESETS, "effects": subtitles.EFFECTS, "anims": subtitles.ANIMS,
                "boxes": subtitles.BOXES, "fonts": fonts, "version": APP_VERSION}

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
                return {"url": media_url(out), "layout": c.get("layout") or "blur",
                        "cam_share": c.get("cam_share") or self._s.get("cam_share", 0.36)}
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
        self._s.update(changes or {})
        cfg.save(self._s)
        return {"ok": True, "output": cfg.output_dir(self._s)}

    def reset_settings(self):
        keep = {"channels": self._s.get("channels", {}), "output_dir": self._s.get("output_dir", "")}
        self._s = {**cfg.DEFAULTS, **keep}
        cfg.save(self._s)
        return self._s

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

    # the run
    def start(self, text, opts=None):
        if self._run and self._run.alive():
            return {"error": "Уже идёт нарезка"}
        if self._run:
            self._run.cleanup()
        opts = opts or {}
        rng = [float(opts.get("from") or 0), float(opts["to"])] if opts.get("to") else None
        self._run = Worker("run", {"text": text, "settings": self._s, "chat": opts.get("chat") or "",
                                   "clips": opts.get("clips"), "range": rng})
        self._run_clips = (None, 0, [])
        log(f"run started: {text}")
        return {"ok": True}

    def stop(self):
        if self._run and self._run.alive():
            self._run.cancel()
        return True

    def state(self):
        if not self._run:
            return None
        st = self._run.state() or {"running": True, "stage": "", "label": "Запускаю…", "progress": 0,
                                   "detail": "загружаю нейросети", "error": "", "project": None}
        st["stages"] = [[k, label, share] for k, label, share in projects.STAGES]
        st["elapsed"] = time.time() - self._run.started
        pdir = st.get("project")
        if pdir:
            pj = Path(pdir) / "project.json"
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
        if root in p.parents and (p / "project.json").exists():
            shutil.rmtree(p, ignore_errors=True)
        return self.projects()

    def delete_clip(self, folder, clip_id):
        proj = projects.load_project(folder)
        projects.delete_clip(proj, clip_id)
        return self._project_view(proj)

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
                if not st["error"]:
                    st["clip"] = self.get_clip(folder, clip_id)
            except Exception as e:
                log_exc("rerender")
                st["error"] = str(e) or type(e).__name__
            st["running"] = False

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
        look = {k: c.get(k) for k in ("layout", "facecam", "face_x", "cam_share", "game_zoom", "game_x")}
        src = proj["source"]
        if src.get("channel"):
            self._s.setdefault("channels", {})[f"{src['kind']}:{src['channel']}"] = look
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
                                   background_color="#14161B")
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
    webview.start(http_server=True, debug="--debug" in sys.argv)
    api._shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_exc("crash")
        raise
