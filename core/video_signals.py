"""What is seen around a candidate moment: cheap signals from a tiny (160p, few fps) decode.

ffmpeg decodes only the candidate's window, scaled to 288x160 at a few frames per second, and reports
scene cuts with its `scdet` filter. From the frames:
  - motion energy: mean absolute difference between neighbouring frames (cuts excluded), per second,
  - faces: YuNet (as in facecam.py) on one frame per second; a face appearing or disappearing is an event
    (the streamer jumps into the camera, leaves it, a guest shows up).
`score()` turns that into one number around the peak, 0..2, with a breakdown for the UI.

The window can be read from the source file, a downloaded piece, a stream URL ffmpeg can open, or a
proxy made once with make_proxy() (the whole video at 160p, so later windows decode fast)."""
import re
import subprocess
import threading

import numpy as np

from . import paths
from .log import log

W, H = 288, 160
_SCD = re.compile(r"lavfi\.scd\.score:\s*([\d.]+),\s*lavfi\.scd\.time:\s*([\d.]+)")
_NOWINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def make_proxy(video, out, settings=None, height=160, fps=5, cancel=None):
    """The whole video at `height` px and `fps`, no sound, fast to decode later. Returns `out`."""
    cmd = [paths.ffmpeg(settings), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-an", "-sn",
           "-vf", f"fps={fps},scale=-2:{int(height)}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
           "-g", str(int(fps) * 2), str(out)]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=_NOWINDOW)
    while p.poll() is None:
        if cancel is not None and cancel.wait(0.5):
            p.kill()
            from .sources import Cancelled
            raise Cancelled()
        elif cancel is None:
            p.wait()
    if p.returncode:
        raise RuntimeError(f"proxy failed: {p.stderr.read().decode('utf-8', 'replace')[-300:]}")
    return out


def frames(video, start, end, settings=None, fps=4, threshold=10.0, timeout=120):
    """Decode [start, end] as BGR frames W x H at `fps`. Returns (frames array [n, H, W, 3], cut times)
    with cut times relative to `start`."""
    dur = max(0.1, float(end) - float(start))
    cmd = [paths.ffmpeg(settings), "-hide_banner", "-nostats", "-loglevel", "info",
           "-ss", f"{max(0.0, float(start)):.3f}", "-t", f"{dur:.3f}", "-i", str(video), "-an", "-sn",
           "-vf", f"fps={fps},scale={W}:{H},scdet=threshold={threshold}",
           "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NOWINDOW)
    err = []
    t = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
    t.start()
    timer = threading.Timer(timeout, p.kill)
    timer.start()
    try:
        data = p.stdout.read()
        p.wait()
    finally:
        timer.cancel()
    t.join(5)
    text = (err[0] if err else b"").decode("utf-8", "replace")
    size = W * H * 3
    n = len(data) // size
    if n == 0:
        raise RuntimeError(f"no frames from {video} at {start:.1f}s: {text.strip()[-300:]}")
    arr = np.frombuffer(data[:n * size], np.uint8).reshape(n, H, W, 3)
    cuts = [float(m.group(2)) for m in _SCD.finditer(text)]
    return arr, cuts


def motion(arr, fps, cuts=()):
    """Motion energy per frame (0..255 scale, mean abs diff of grey frames); frames at a cut get the
    median instead of the jump."""
    if len(arr) < 2:
        return np.zeros(len(arr), np.float32)
    g = arr.astype(np.float32).mean(axis=3)
    d = np.abs(np.diff(g, axis=0)).mean(axis=(1, 2))
    d = np.concatenate([[d[0]], d]).astype(np.float32)
    med = float(np.median(d))
    for c in cuts:
        i = int(round(c * fps))
        d[max(0, i - 1):i + 2] = med
    return d


def face_counts(arr, fps, every=1.0, det=None):
    """[(time, faces)] every `every` seconds, with YuNet from facecam."""
    import cv2
    from . import facecam
    if det is None:
        det = cv2.FaceDetectorYN.create(str(paths.YUNET), "", (320, 320), 0.6, 0.3, 50)
    step = max(1, int(round(every * fps)))
    out = []
    for i in range(0, len(arr), step):
        try:
            n = len(facecam.faces(np.ascontiguousarray(arr[i]), det))
        except Exception:
            n = 0
        out.append((round(i / fps, 2), n))
    return out


def face_events(counts):
    """Times a face appears or disappears, ignoring one-sample flickers: [(time, "appear"|"disappear")]."""
    out = []
    if len(counts) < 3:
        return out
    state = counts[0][1] > 0
    for k in range(1, len(counts) - 1):
        now = counts[k][1] > 0
        if now != state and (counts[k + 1][1] > 0) == now:
            out.append((counts[k][0], "appear" if now else "disappear"))
            state = now
    return out


def analyze(video, start, end, settings=None, fps=4, faces=True, threshold=10.0):
    """Signals for [start, end] of `video`. Times in the result are absolute (seconds of the video).

    {"start", "end", "fps", "motion": [per second], "cuts": [t], "faces": [(t, n)], "face_events": [(t, kind)]}"""
    arr, cuts = frames(video, start, end, settings, fps, threshold)
    m = motion(arr, fps, cuts)
    secs = max(1, int(np.ceil(len(m) / fps)))
    per_sec = [float(m[i * fps:(i + 1) * fps].mean()) for i in range(secs) if len(m[i * fps:(i + 1) * fps])]
    fc = face_counts(arr, fps) if faces else []
    off = float(start)
    return {"start": off, "end": float(end), "fps": fps,
            "motion": [round(v, 3) for v in per_sec],
            "cuts": [round(off + c, 2) for c in cuts],
            "faces": [(round(off + t, 2), n) for t, n in fc],
            "face_events": [(round(off + t, 2), k) for t, k in face_events(fc)]}


def score(sig, peak, near=3.0):
    """How visually eventful the moment around `peak` is, 0..2, with a breakdown.

    {"motion": rise of motion at the peak over the window's usual, 0..1.5, "cuts": scene cuts near the peak
     0..1, "faces": a face appearing/leaving near the peak 0..1, "total", "reasons": [...]}"""
    res = {"motion": 0.0, "cuts": 0.0, "faces": 0.0, "total": 0.0, "reasons": []}
    if not sig:
        return res
    mo = np.asarray(sig.get("motion") or [], np.float32)
    if len(mo):
        i = int(peak - sig["start"])
        around = mo[max(0, i - int(near)):i + int(near) + 1]
        base = float(np.median(mo)) + 1.0
        if len(around):
            rise = float(around.max()) / base
            res["motion"] = round(float(np.clip(np.log2(max(rise, 1e-3)), 0, 1.5)), 3)
    n_cuts = sum(1 for c in sig.get("cuts", []) if abs(c - peak) <= near)
    res["cuts"] = min(1.0, 0.5 * n_cuts)
    n_face = sum(1 for t, _ in sig.get("face_events", []) if abs(t - peak) <= near + 2)
    res["faces"] = min(1.0, 0.6 * n_face)
    res["total"] = round(min(2.0, 0.6 * res["motion"] + 0.4 * res["cuts"] + 0.5 * res["faces"]), 3)
    if res["motion"] >= 0.5:
        res["reasons"].append("резкое движение в кадре")
    if n_cuts:
        res["reasons"].append("смена сцены")
    if n_face:
        res["reasons"].append("лицо появилось/исчезло")
    return res


def safe_analyze(video, start, end, settings=None, **kw):
    """analyze() that never raises (a broken source just gives no visual signal)."""
    try:
        return analyze(video, start, end, settings, **kw)
    except Exception as e:
        log(f"video signals failed at {start:.0f}s: {str(e)[:200]}")
        return None
