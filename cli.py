"""Command line: python cli.py <link or file> [--clips N] [--chat chat.json] [--from 0:30:00 --to 1:10:00]"""
import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import paths, settings  # noqa: E402
from core.pipeline import Job  # noqa: E402


def hms(v):
    t = 0.0
    for p in str(v).split(":"):
        t = t * 60 + float(p)
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--clips", type=int)
    ap.add_argument("--chat")
    ap.add_argument("--from", dest="frm")
    ap.add_argument("--to")
    a = ap.parse_args()
    s = settings.load()
    os.environ["PATH"] = str(paths.ffmpeg_dir(s)) + os.pathsep + os.environ.get("PATH", "")
    rng = (hms(a.frm or 0), hms(a.to)) if a.to else None
    job = Job(a.source, s, a.chat, a.clips, rng)
    t = threading.Thread(target=job.run, daemon=True)
    t.start()
    last = None
    while t.is_alive():
        st = job.state
        line = f"{st['progress'] * 100:5.1f}%  {st['label']}  {st['detail']}"
        if line != last:
            print(line, flush=True)
            last = line
        time.sleep(1)
    print("ERROR:", job.state["error"]) if job.state["error"] else print("OK:", job.state["project"])


if __name__ == "__main__":
    main()
