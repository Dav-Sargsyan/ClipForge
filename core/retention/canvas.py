"""Drawing a frame with OpenCV: shapes go onto a black "light" layer that keeps a fading trail,
then frame = background + layer + blurred layer (the neon glow).

Colours are (r, g, b); angles are radians, measured like atan2(dy, dx) with y pointing down."""
import math

import cv2
import numpy as np

from .params import hex_rgb
from .rng import Rng

SHIFT = 4
ONE = 1 << SHIFT


def _p(v):
    return int(round(v * ONE))


def _bgr(c):
    return (int(c[2]), int(c[1]), int(c[0]))


def make_background(W, H, p, palette, seed):
    """The still background as a BGR image."""
    base = np.array(hex_rgb(p.get("bg_color", "#07070C"))[::-1], np.float32)
    kind = p.get("background", "gradient")
    s = min(W / 1080.0, H / 960.0)
    img = np.empty((H, W, 3), np.float32)
    img[:] = base
    tint = np.array(palette[0][::-1], np.float32)
    if kind == "gradient":
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        img = img * (1.5 - 0.9 * y) + tint * 0.07 * (1 - y)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        img *= np.clip(1.15 - 0.45 * r, 0.4, 1.15)[:, :, None]
    elif kind == "grid":
        step = max(8, int(60 * s))
        line = base * 1.6 + tint * 0.10 + 6
        img[::step, :] = line
        img[:, ::step] = line
    elif kind == "stars":
        rng = Rng(seed ^ 0x9E3779B9)
        for _ in range(int(160 * W * H / (1080 * 960)) + 20):
            x, y = int(rng.random() * W), int(rng.random() * H)
            b = 60 + 140 * rng.random()
            rad = 1 if rng.random() < 0.85 else 2
            cv2.circle(img, (x, y), rad, (b, b, b * 1.05), -1, cv2.LINE_AA)
    elif kind == "city":   # haze low over the horizon and the dark outline of a city in front of it
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        img = img + (np.clip((y - 0.45) / 0.55, 0, 1) * 34.0 + tint * 0.04)
        rng = Rng(seed ^ 0x51ED270B)
        dark = tuple(float(v) * 0.5 for v in base)
        x = -rng.random() * 40 * s
        while x < W:
            w = (22 + 50 * rng.random()) * s
            h = H * (0.07 + 0.26 * rng.random() ** 1.6)
            cv2.rectangle(img, (int(x), int(H - h)), (int(x + w), H), dark, -1)
            if rng.random() < 0.22:   # a spire
                sx = x + w / 2
                cv2.fillPoly(img, [np.array([[int(sx - w * 0.18), int(H - h)], [int(sx + w * 0.18), int(H - h)],
                                             [int(sx), int(H - h - h * 0.35)]], np.int32)], dark, cv2.LINE_AA)
            x += w + rng.random() * 6 * s
    return np.clip(img, 0, 255).astype(np.uint8)


class Canvas:
    def __init__(self, W, H, p, palette, seed):
        self.W, self.H = W, H
        self.bg = make_background(W, H, p, palette, seed)
        self.layer = np.zeros((H, W, 3), np.uint8)
        self.trail = float(p.get("trail", 0.0))
        self.glow = float(p.get("glow", 1.0))
        self.s = min(W / 1080.0, H / 960.0)

    # ---- frame
    def begin(self):
        if self.trail > 0.01:
            cv2.convertScaleAbs(self.layer, self.layer, alpha=self.trail)
        else:
            self.layer[:] = 0

    def end(self):
        out = cv2.add(self.bg, self.layer)
        if self.glow > 0.01:
            sw, sh = max(1, self.W // 4), max(1, self.H // 4)
            small = cv2.resize(self.layer, (sw, sh), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), max(1.0, 5.0 * self.s))
            big = cv2.resize(small, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
            out = cv2.addWeighted(out, 1.0, big, 1.6 * self.glow, 0)
        return out

    # ---- shapes
    def circle(self, x, y, r, c, th=-1):
        if r <= 0:
            return
        cv2.circle(self.layer, (_p(x), _p(y)), max(1, _p(r)), _bgr(c), int(th) if th < 0 else max(1, int(round(th))),
                   cv2.LINE_AA, SHIFT)

    def arc(self, x, y, r, a0, a1, c, th=2):
        """Arc from angle a0 to a1 (a1 > a0), clockwise on screen."""
        if r <= 0 or a1 <= a0:
            return
        cv2.ellipse(self.layer, (_p(x), _p(y)), (_p(r), _p(r)), 0, math.degrees(a0), math.degrees(a1), _bgr(c),
                    max(1, int(round(th))), cv2.LINE_AA, SHIFT)

    def pie(self, x, y, r, a0, a1, c):
        cv2.ellipse(self.layer, (_p(x), _p(y)), (_p(r), _p(r)), 0, math.degrees(a0), math.degrees(a1), _bgr(c),
                    -1, cv2.LINE_AA, SHIFT)

    def line(self, x0, y0, x1, y1, c, th=2):
        cv2.line(self.layer, (_p(x0), _p(y0)), (_p(x1), _p(y1)), _bgr(c), max(1, int(round(th))), cv2.LINE_AA, SHIFT)

    def poly(self, pts, c, fill=True, th=2, closed=True):
        a = np.round(np.asarray(pts, np.float64) * ONE).astype(np.int32).reshape(-1, 1, 2)
        if fill:
            cv2.fillPoly(self.layer, [a], _bgr(c), cv2.LINE_AA, SHIFT)
        else:
            cv2.polylines(self.layer, [a], closed, _bgr(c), max(1, int(round(th))), cv2.LINE_AA, SHIFT)

    def polys(self, pts, c, fill=True, th=1):
        """Many polygons of one colour at once: pts is an (N, K, 2) array."""
        if len(pts) == 0:
            return
        a = list(np.round(np.asarray(pts, np.float64) * ONE).astype(np.int32))
        if fill:
            cv2.fillPoly(self.layer, a, _bgr(c), cv2.LINE_AA, SHIFT)
        else:
            cv2.polylines(self.layer, a, True, _bgr(c), max(1, int(round(th))), cv2.LINE_AA, SHIFT)

    def rect(self, x0, y0, x1, y1, c, fill=True, th=2):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], c, fill, th)

    def text(self, s, x, y, size, c, align="center"):
        """Text with its middle at y; size is the cap height in pixels."""
        font = cv2.FONT_HERSHEY_DUPLEX
        scale = size / 22.0
        th = max(1, int(round(size / 12.0)))
        (w, h), _ = cv2.getTextSize(str(s), font, scale, th)
        if align == "center":
            x -= w / 2
        elif align == "right":
            x -= w
        cv2.putText(self.layer, str(s), (int(round(x)), int(round(y + h / 2))), font, scale, _bgr(c), th, cv2.LINE_AA)

    def image(self, rgb, x, y, scale):
        """Paste a small RGB image scaled up with crisp pixels (brighter of the two wins, so black stays see-through)."""
        h, w = rgb.shape[:2]
        big = cv2.resize(rgb[:, :, ::-1], (w * scale, h * scale), interpolation=cv2.INTER_NEAREST)
        x, y = int(round(x)), int(round(y))
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.W, x + big.shape[1]), min(self.H, y + big.shape[0])
        if x1 <= x0 or y1 <= y0:
            return
        part = big[y0 - y:y1 - y, x0 - x:x1 - x]
        self.layer[y0:y1, x0:x1] = cv2.max(self.layer[y0:y1, x0:x1], part)
