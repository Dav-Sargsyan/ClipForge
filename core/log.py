import threading
import time
import traceback

from . import paths

_lock = threading.Lock()


def log(text):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        paths.ensure_dirs()
        with _lock, open(paths.LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def log_exc(prefix):
    log(f"{prefix}\n{traceback.format_exc()}")
