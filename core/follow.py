"""The frame follows the face of the one who speaks: for a camera that is the whole picture (IRL, talking).

track() looks at the piece four times a second and gives the camera's path: {"a", "b", "p": [[second, x], ...]} on
the source's clock, x: the middle of the frame, 0..1. The camera stands still while the face stays near the middle,
goes after it smoothly and jumps on a cut. A small face (a webcam over a game) is not followed: p is empty.
ui/subs.js trackAt() reads the same path in the preview."""
import subprocess

import cv2
import numpy as np

from . import paths
from .log import log

RATE = 4             # looks for a face a second
SKIP = 8             # frames read per look: a cut is found to the frame
W = 640
BIG = 0.075          # the face's share of the width from which it is the picture and not a webcam
DEAD = 0.035         # how far the face may go before the camera moves
MARGIN = 12          # seconds around the clip looked at too: its ends can be moved without a new look


def track(video, seg_start, start, end, seg_end, settings=None):
    a, b = max(float(seg_start), start - MARGIN), min(float(seg_end), end + MARGIN)
    det = cv2.FaceDetectorYN.create(str(paths.YUNET), "", (320, 320), 0.7, 0.3, 20)
    H = W * 9 // 16
    p = subprocess.Popen([paths.ffmpeg(settings), "-v", "error", "-ss", f"{a - seg_start:.3f}", "-i", str(video), "-t", f"{b - a:.3f}",
                          "-vf", f"fps={RATE * SKIP},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    seen, cuts, was, n, cut = [], [], None, 0, None
    det.setInputSize((W, H))
    try:
        while True:
            raw = p.stdout.read(W * H * 3)
            if len(raw) < W * H * 3:
                break
            img = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
            g = cv2.resize(img, (64, 36), interpolation=cv2.INTER_AREA).astype(np.int16)
            if was is not None and float(np.abs(g - was).mean()) > 26:
                cut = n / RATE / SKIP
            was = g
            n += 1
            if (n - 1) % SKIP:
                continue
            cuts.append(cut)
            cut = None
            _, f = det.detect(img)
            seen.append([(float(v[0] + v[2] / 2) / W, float(v[2]) / W) for v in (f if f is not None else [])
                         if v[14] > 0.75 and v[2] / W >= BIG * 0.6])
    finally:
        p.stdout.close()
        p.kill()
        p.wait()
    path = camera(seen, cuts, a)
    log(f"follow: {len(seen)} looks, {sum(1 for s in seen if s)} with a face, {len(path)} points")
    return {"a": round(a, 3), "b": round(b, 3), "p": path}


def camera(seen, cuts, t0=0.0):
    """Faces [(x, width)] of every look, and the second of a cut since the look before (or None) → the camera's
    path [[second, x]]."""
    n = len(seen)
    if not n or sum(1 for s in seen if s) < 0.35 * n or np.median([max(w for _, w in s) for s in seen if s]) < BIG:
        return []
    # whom to look at: the same face while it is there, another one when it stays much bigger
    xs, cur, other = [], None, 0
    for s, cut in zip(seen, cuts):
        if cut is not None:
            cur = None
        if not s:
            xs.append(cur)
            continue
        big = max(s, key=lambda f: f[1])
        if cur is None:
            cur, other = big[0], 0
        else:
            near = min(s, key=lambda f: abs(f[0] - cur))
            if abs(near[0] - cur) > 0.22:
                near = None
            other = other + 1 if near is None or (big is not near and big[1] > 1.5 * near[1]) else 0
            if other >= 3:
                cur, other = big[0], 0
            elif near:
                cur = near[0]
        xs.append(cur)
    first = next(x for x in xs if x is not None)
    # shots between the cuts: a shot without a face keeps the place of the one before
    out, i, last = [], 0, first
    while i < n:
        j = i + 1
        while j < n and cuts[j] is None:
            j += 1
        shot = [x for x in xs[i:j] if x is not None]
        cam = goal = float(np.median(shot[:RATE])) if shot else last
        pts = []
        for k in range(i, j):
            win = [x for x in xs[max(i, k - 1):min(j, k + 2)] if x is not None]
            if win:
                x = float(np.median(win))
                if abs(x - goal) > DEAD:
                    goal = x
            cam += (goal - cam) * 0.45
            pts.append([t0 + (cuts[i] if k == i and cuts[i] is not None else k / RATE), cam])
        out.append(simple(pts))
        last = cam
        i = j
    path = []
    for pts in out:
        if path and abs(path[-1][1] - pts[0][1]) > 0.001:
            path.append([pts[0][0] - 0.005, path[-1][1]])     # a jump on the cut
        path += pts
    return [[round(t, 3), round(x, 4)] for t, x in path]


def simple(pts, eps=0.004):
    """Fewer points on the same line (Douglas-Peucker along x)."""
    if len(pts) < 3:
        return pts
    (t0, x0), (t1, x1) = pts[0], pts[-1]
    far, at = 0.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(pts[i][1] - (x0 + (x1 - x0) * (pts[i][0] - t0) / (t1 - t0)))
        if d > far:
            far, at = d, i
    return [pts[0], pts[-1]] if far <= eps else simple(pts[:at + 1], eps)[:-1] + simple(pts[at:], eps)


def at(path, t):
    """The middle of the frame at a second of the source."""
    if t <= path[0][0]:
        return path[0][1]
    for (t0, x0), (t1, x1) in zip(path, path[1:]):
        if t < t1:
            return x0 + (x1 - x0) * (t - t0) / (t1 - t0)
    return path[-1][1]


def on_clip(path, pl):
    """The path on the finished clip's clock: [[from, to, x, x], ...] straight pieces."""
    out = []
    for p in pl["pieces"]:
        if "len" in p:
            x = at(path, p["a"])
            out.append([p["t"], p["t"] + p["len"], x, x])
            continue
        ts = [p["a"]] + [t for t, _ in path if p["a"] < t < p["b"]] + [p["b"]]
        for a, b in zip(ts, ts[1:]):
            if b - a > 1e-6:
                out.append([p["t"] + a - p["a"], p["t"] + b - p["a"], at(path, a), at(path, b - 1e-6)])
    glued = []
    for r in out:     # standing still over a cut-out silence is one piece
        if glued and abs(glued[-1][2] - glued[-1][3]) < 5e-4 and abs(r[2] - r[3]) < 5e-4 and abs(r[2] - glued[-1][3]) < 5e-4:
            glued[-1][1] = r[1]
        else:
            glued.append(list(r))
    return glued


def expr(rows):
    """The same as an ffmpeg expression of t."""
    parts = []
    for i, (a, b, x0, x1) in enumerate(rows):
        on = (f"gte(t,{a:.3f})" if i else "1") + (f"*lt(t,{b:.3f})" if i < len(rows) - 1 else "")
        k = (x1 - x0) / (b - a)
        parts.append(f"{on}*({x0:.4f}" + (f"{k:+.5f}*(t-{a:.3f})" if abs(k) > 1e-5 else "") + ")")
    return "+".join(parts)
