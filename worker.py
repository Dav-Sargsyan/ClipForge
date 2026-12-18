"""Heavy work in a process of its own, so the window never waits for PyTorch, Whisper or ffmpeg.

    pythonw worker.py run <task.json>        a whole run (pipeline.Job)
    pythonw worker.py rerender <task.json>   re-render one edited clip
    pythonw worker.py test <task.json>       a few seconds with the chosen look, to see the real picture
    pythonw worker.py live <task.json>       record a live stream and clip it while it is on (core/live.py)

<task.json> holds the arguments plus "state" (a JSON file this process keeps rewriting with its progress)
and "cancel" (a file: when it appears, the work stops)."""
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import paths  # noqa: E402
from core.log import log, log_exc  # noqa: E402


def write_state(path, state):
    tmp = Path(str(path) + ".tmp")
    try:
        tmp.write_text(json.dumps(state, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # the window may be reading it this very moment: next time


def run(task):
    from core.pipeline import Job
    rng = tuple(task["range"]) if task.get("range") else None
    job = Job(task["text"], task["settings"], task.get("chat") or None, task.get("clips"), rng,
              task.get("preset") or None, task.get("checkpoint") or None, task.get("over") or None)
    drive(job, task)


def live(task):
    from core.live import LiveJob
    job = LiveJob(task["text"], task["settings"], task.get("preset") or None, task.get("over") or None,
                  task.get("finish"))
    drive(job, task)


def drive(job, task):
    t = threading.Thread(target=job.run, daemon=True)
    t.start()
    cancel = Path(task["cancel"])
    while t.is_alive():
        if cancel.exists():
            job.cancel.set()
        write_state(task["state"], job.state)
        t.join(0.4)
    write_state(task["state"], job.state)


def rerender(task):
    from core import pipeline
    st = {"running": True, "progress": 0.0, "error": "", "done": False}
    write_state(task["state"], st)
    last = [0.0]

    def progress(p):
        st["progress"] = round(p, 3)
        if time.time() - last[0] > 0.3:
            last[0] = time.time()
            write_state(task["state"], st)
    try:
        proj = pipeline.load_project(task["folder"])
        if "_add" in task["changes"]:   # a new clip from a moment of the source
            a, b = task["changes"]["_add"]
            pipeline.add_moment(proj, a, b, task["settings"], progress)
        else:
            pipeline.rerender(proj, task["clip_id"], task["changes"], task["settings"], progress)
    except Exception as e:
        log_exc("rerender failed")
        st["error"] = str(e) or type(e).__name__
    st.update(running=False, done=True, progress=1.0)
    write_state(task["state"], st)


def test(task):
    from core import render
    st = {"running": True, "progress": 0.0, "error": "", "done": False}
    write_state(task["state"], st)

    def progress(p):
        st["progress"] = round(p, 3)
        write_state(task["state"], st)
    try:
        render.render(task["clip"], task["settings"], task["out"], progress)
    except Exception as e:
        log_exc("test failed")
        st["error"] = str(e) or type(e).__name__
    st.update(running=False, done=True, progress=1.0)
    write_state(task["state"], st)


def main():
    mode, task_file = sys.argv[1], sys.argv[2]
    task = json.loads(Path(task_file).read_text(encoding="utf-8"))
    s = task.get("settings") or {}
    paths.add_tools_to_path(s)
    log(f"worker {mode} started (pid {os.getpid()})")
    try:
        {"run": run, "rerender": rerender, "live": live, "test": test}[mode](task)
    except Exception as e:
        log_exc(f"worker {mode} crashed")
        write_state(task["state"], {"running": False, "done": True, "error": str(e) or type(e).__name__,
                                    "label": "Ошибка", "progress": 0})
    log(f"worker {mode} finished")
    sys.stdout.flush()
    os._exit(0)  # don't wait for download threads left by yt-dlp


if __name__ == "__main__":
    main()
