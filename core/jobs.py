"""The queue of runs, kept in %LOCALAPPDATA%/ClipForge/queue.json so it survives closing the program.

An item: {"id", "text", "opts", "state", "added", "finished", "project", "error", "title", "clips"}
    state: waiting | running | done | error | stopped | interrupted
"interrupted" = the program was closed during the run: the run continues from its checkpoint
(checkpoints/<id>.json, written by pipeline.Job) when the queue is started again."""
import json
import threading
import time
import uuid

from . import paths

FILE = paths.DATA / "queue.json"
CHECKPOINTS = paths.DATA / "checkpoints"
KEEP_FINISHED = 20


class Queue:
    def __init__(self):
        self.lock = threading.RLock()
        self.items = []
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
            self.items = [i for i in data.get("items", []) if isinstance(i, dict) and i.get("id")]
        except (OSError, ValueError):
            pass
        for i in self.items:
            if i.get("state") == "running":
                i["state"] = "interrupted"
        # the program was closed with work left: wait for the user before starting heavy work again
        self.paused = any(i["state"] in ("waiting", "interrupted") for i in self.items)
        self._save()

    def _save(self):
        try:
            paths.ensure_dirs()
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"items": self.items}, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(FILE)
        except OSError:
            pass

    def checkpoint(self, qid):
        CHECKPOINTS.mkdir(parents=True, exist_ok=True)
        return CHECKPOINTS / f"{qid}.json"

    def get(self, qid):
        return next((i for i in self.items if i["id"] == qid), None)

    def add(self, text, opts):
        with self.lock:
            item = {"id": uuid.uuid4().hex[:10], "text": text, "opts": opts or {}, "state": "waiting",
                    "added": time.time(), "title": "", "project": None, "error": "", "clips": 0}
            self.items.append(item)
            self._save()
            return item

    def update(self, qid, **kw):
        with self.lock:
            i = self.get(qid)
            if i:
                i.update(kw)
                if kw.get("state") in ("done", "error", "stopped"):
                    i["finished"] = time.time()
                    if kw["state"] == "done":
                        self.checkpoint(qid).unlink(missing_ok=True)
                self._trim()
                self._save()
            return i

    def _trim(self):
        fin = [i for i in self.items if i["state"] in ("done", "error", "stopped")]
        for old in sorted(fin, key=lambda i: i.get("finished", 0))[:-KEEP_FINISHED]:
            self._drop(old)

    def _drop(self, item):
        self.items.remove(item)
        self.checkpoint(item["id"]).unlink(missing_ok=True)

    def next(self):
        """The item to run next: the oldest waiting or interrupted one."""
        with self.lock:
            return next((i for i in self.items if i["state"] in ("waiting", "interrupted")), None)

    def remove(self, qid):
        with self.lock:
            i = self.get(qid)
            if i and i["state"] != "running":
                self._drop(i)
                self._save()
            return bool(i)

    def retry(self, qid):
        """An item that failed or was stopped goes back to the queue (it continues from its checkpoint)."""
        with self.lock:
            i = self.get(qid)
            if i and i["state"] in ("error", "stopped"):
                i.update(state="waiting", error="")
                self.items.remove(i)
                self.items.append(i)
                self._save()
            return i

    def move(self, qid, delta):
        """Move a waiting item up (-1) or down (+1) among the waiting ones."""
        with self.lock:
            w = [i for i in self.items if i["state"] in ("waiting", "interrupted")]
            i = self.get(qid)
            if i not in w:
                return
            j = w.index(i) + delta
            if 0 <= j < len(w):
                a, b = self.items.index(i), self.items.index(w[j])
                self.items[a], self.items[b] = self.items[b], self.items[a]
                self._save()

    def clear_finished(self):
        with self.lock:
            for i in [i for i in self.items if i["state"] in ("done", "error", "stopped")]:
                self._drop(i)
            self._save()

    def view(self):
        with self.lock:
            return {"paused": self.paused,
                    "items": [{k: i.get(k) for k in ("id", "text", "state", "title", "project", "error", "clips",
                                                     "added", "finished")} | {"preset": i["opts"].get("preset", "")}
                              for i in self.items]}
