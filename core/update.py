"""Updates from the GitHub releases of the program.

A release carries app.zip: only the code (a few megabytes). Python, the neural networks, ffmpeg and the
models stay where they are. The program downloads app.zip into ClipForge/update/, unpacks it there and
writes update/ready; ClipForge.exe swaps the app folder on the next start (the running program holds its
folder) and installs new Python packages only when requirements.txt changed."""
import os
import shutil
import subprocess
import threading
import time
import zipfile

from . import paths
from .log import log, log_exc

REPO = "Dav-Sargsyan/ClipForge"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UPDATE = paths.INSTALL / "update"
LAUNCHER = paths.INSTALL / "ClipForge.exe"
ASSET = "app.zip"


def _ver(v):
    out = []
    for part in str(v).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits or 0))
    return tuple(out + [0] * (4 - len(out)))


def newer(a, b):
    return _ver(a) > _ver(b)


class Updater:
    def __init__(self, current):
        self.current = current
        self.lock = threading.Lock()
        self.st = {"state": "idle", "current": current, "can_install": paths.INSTALLED}
        if paths.INSTALLED and (UPDATE / "ready").exists():
            self.st.update(state="ready", latest=(UPDATE / "ready").read_text(encoding="utf-8").strip())

    def state(self):
        with self.lock:
            return dict(self.st)

    def _set(self, **kw):
        with self.lock:
            self.st.update(kw)

    def check(self):
        """Ask GitHub for the latest release. state: checking → latest | available | error."""
        if self.st["state"] in ("checking", "downloading", "ready"):
            return self.state()
        self._set(state="checking", error="")
        try:
            import requests
            r = requests.get(API, timeout=12, headers={"Accept": "application/vnd.github+json",
                                                        "User-Agent": "ClipForge/" + self.current})
            if r.status_code == 404:
                raise RuntimeError("Релизы недоступны (репозиторий закрыт или релизов ещё нет)")
            r.raise_for_status()
            rel = r.json()
            tag = (rel.get("tag_name") or "").lstrip("vV")
            asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
            info = dict(latest=tag, notes=(rel.get("body") or "").strip()[:3000], url=rel.get("html_url", ""),
                        checked=time.time())
            if tag and newer(tag, self.current) and asset:
                self._set(state="available", asset=asset["browser_download_url"], size=asset.get("size", 0), **info)
            else:
                self._set(state="latest", **info)
            log(f"update check: current {self.current}, latest {tag or '?'}")
        except Exception as e:
            log(f"update check failed: {e}")
            self._set(state="error", error=str(e) or type(e).__name__)
        return self.state()

    def download(self):
        """Fetch app.zip and unpack it into update/app; ClipForge.exe puts it in place on restart."""
        st = self.state()
        if st["state"] != "available" or not paths.INSTALLED:
            return st
        self._set(state="downloading", progress=0.0, error="")
        threading.Thread(target=self._download, args=(st["asset"], st["latest"]), daemon=True).start()
        return self.state()

    def _download(self, url, version):
        part = UPDATE / (ASSET + ".part")
        tmp = UPDATE / "app.tmp"
        try:
            import requests
            shutil.rmtree(UPDATE, ignore_errors=True)
            UPDATE.mkdir(parents=True, exist_ok=True)
            with requests.get(url, stream=True, timeout=30, headers={"User-Agent": "ClipForge/" + self.current}) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0) or self.st.get("size") or 0
                done = 0
                with open(part, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            self._set(progress=min(0.95, done / total * 0.95))
            with zipfile.ZipFile(part) as z:
                z.extractall(tmp)
            root = tmp if (tmp / "main.py").exists() else next((d for d in tmp.iterdir() if (d / "main.py").exists()), None)
            if root is None:
                raise RuntimeError("В архиве обновления нет программы")
            got = (root / "version.txt").read_text(encoding="utf-8").strip() if (root / "version.txt").exists() else ""
            if got != version:
                raise RuntimeError(f"В архиве версия {got or '?'}, а ждали {version}")
            os.replace(root, UPDATE / "app")
            shutil.rmtree(tmp, ignore_errors=True)
            part.unlink(missing_ok=True)
            (UPDATE / "ready").write_text(version, encoding="utf-8")
            self._set(state="ready", progress=1.0)
            log(f"update {version} downloaded")
        except Exception as e:
            log_exc("update download")
            shutil.rmtree(UPDATE, ignore_errors=True)
            self._set(state="available", error=str(e) or type(e).__name__, progress=0.0)

    def restart(self):
        """Start ClipForge.exe, which waits for this process to end, swaps the folder and opens the new one."""
        if self.st["state"] != "ready" or not LAUNCHER.exists():
            return False
        subprocess.Popen([str(LAUNCHER), "--after", str(os.getpid())], cwd=str(paths.INSTALL),
                         creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | NEW_PROCESS_GROUP
        return True
