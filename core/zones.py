"""Finding banners on a stream (casino, bets, donations): rectangles with lettering or a picture that stay exactly
the same while everything around them moves. They are only suggestions: the user removes what is not needed."""
import cv2
import numpy as np

from . import facecam

W, H = 640, 360


def _overlap(a, b):
    """The part of rectangle a that lies inside b."""
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return max(0.0, w) * max(0.0, h) / max(1e-9, a["w"] * a["h"])


def find(video, length, cam=None, limit=4):
    """[{"x","y","w","h"} 0..1] of the still banners in the first `length` seconds of a video file."""
    frames = facecam.grab(video, [length * (i + 0.5) / 12 for i in range(12)])
    if len(frames) < 4:
        return []
    g = np.stack([cv2.cvtColor(cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
                  for f in frames]).astype(np.int16)
    # the middle 80% of the frames: one cut or a flash does not spoil it
    still = (np.percentile(g, 90, axis=0) - np.percentile(g, 10, axis=0)) < 14
    if still.mean() > 0.7:      # the whole picture stands still (a pause, a menu): nothing to tell apart
        return []
    edges = cv2.Canny(np.median(g, axis=0).astype(np.uint8), 60, 160) > 0
    m = (still & edges).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 17), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        part = w * h / (W * H)
        if not 0.004 < part < 0.2 or w < 28 or h < 14 or area < 0.45 * w * h:
            continue
        if still[y:y + h, x:x + w].mean() < 0.7 or edges[y:y + h, x:x + w].mean() < 0.05:
            continue
        p = 4
        x0, y0, x1, y1 = max(0, x - p), max(0, y - p), min(W, x + w + p), min(H, y + h + p)
        r = {"x": round(x0 / W, 4), "y": round(y0 / H, 4), "w": round((x1 - x0) / W, 4), "h": round((y1 - y0) / H, 4)}
        if cam and _overlap(r, cam) > 0.4:      # the webcam's own frame
            continue
        out.append((float(edges[y:y + h, x:x + w].mean()) * part, r))
    return [r for _, r in sorted(out, key=lambda v: -v[0])[:limit]]
