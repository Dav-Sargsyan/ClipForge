"""Drawing a frame with OpenCV: shapes go onto a black "light" layer that keeps a fading trail,
then frame = background + layer + blurred layer (the neon glow).

Colours are (r, g, b); angles are radians, measured like atan2(dy, dx) with y pointing down."""
import math

from pathlib import Path

import colorsys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .params import hex_rgb
from .rng import Rng

FONT = Path(__file__).resolve().parent.parent.parent / "fonts" / "RussoOne-Regular.ttf"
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
        img = img + (np.clip((y - 0.45) / 0.55, 0, 1) * 34.0 + tint * 0.01)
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
        img = cv2.GaussianBlur(img, (0, 0), max(0.5, 3.5 * s))     # out of focus
    return np.clip(img, 0, 255).astype(np.uint8)


_fonts = {}
_texts = {}


def _text_mask(s, size):
    """The text as a small grey image, in the same font as the preview; size is the cap height in pixels."""
    key = (s, size)
    if key not in _texts:
        if size not in _fonts:
            _fonts[size] = ImageFont.truetype(str(FONT), size / 0.72)
        f = _fonts[size]
        x0, y0, x1, y1 = f.getbbox(s, anchor="ls")
        im = Image.new("L", (int(x1 - x0) + 4, int(y1 - y0) + 4), 0)
        ImageDraw.Draw(im).text((2 - x0, 2 - y0), s, font=f, fill=255, anchor="ls")
        if len(_texts) > 400:
            _texts.clear()
        _texts[key] = (np.asarray(im), 2 - y0)      # the picture and where its baseline is
    return _texts[key]


_discs = {}


def _disc(icon, d):
    """The user's picture as a disc d pixels wide: (BGR, mask 0..1)."""
    key = (icon, d)
    if key not in _discs:
        with Image.open(icon) as im:
            im = im.convert("RGBA")
            k = min(im.size)
            x, y = (im.width - k) // 2, (im.height - k) // 2
            im = im.crop((x, y, x + k, y + k)).resize((d, d), Image.LANCZOS)
        a = np.asarray(im).astype(np.float32)
        m = np.zeros((d, d), np.uint8)
        cv2.circle(m, (_p((d - 1) / 2), _p((d - 1) / 2)), _p((d - 1) / 2), 255, -1, cv2.LINE_AA, SHIFT)
        if len(_discs) > 60:
            _discs.clear()
        _discs[key] = (a[:, :, 2::-1], (m.astype(np.float32) / 255.0 * a[:, :, 3] / 255.0)[:, :, None])
    return _discs[key]


class Canvas:
    def __init__(self, W, H, p, palette, seed, icon=None):
        self.W, self.H = W, H
        self.icon = str(icon) if icon else None      # the user's picture instead of the main ball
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
        if th > 0 and r > 90:                    # OpenCV draws big circles with visible corners
            a = np.linspace(0, 2 * math.pi, 360, endpoint=False)
            self.poly(np.stack([x + r * np.cos(a), y + r * np.sin(a)], 1), c, False, th)
            return
        cv2.circle(self.layer, (_p(x), _p(y)), max(1, _p(r)), _bgr(c), int(th) if th < 0 else max(1, int(round(th))),
                   cv2.LINE_AA, SHIFT)

    def ball(self, x, y, r, c, core=0.0):
        """The ball of a scene; core: the size of its bright middle. With the user's picture it is drawn instead."""
        if not self.icon:
            self.circle(x, y, r, c)
            if core:
                self.circle(x, y, r * core, [v + (255 - v) * 0.65 for v in c])
            return
        d = max(4, int(round(2 * max(r, 24 * self.s))))
        img, m = _disc(self.icon, d)
        x, y = int(round(x - d / 2)), int(round(y - d / 2))
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.W, x + d), min(self.H, y + d)
        if x1 > x0 and y1 > y0:
            a = m[y0 - y:y1 - y, x0 - x:x1 - x]
            part = self.layer[y0:y1, x0:x1]
            part[:] = (part * (1 - a) + img[y0 - y:y1 - y, x0 - x:x1 - x] * a + 0.5).astype(np.uint8)

    def emblem(self, i, x, y, r):
        """A player: emblem number i, or the user's picture."""
        from . import icons
        if self.icon:
            self.ball(x, y, r, (255, 255, 255))
        else:
            icons.draw(self, i, x, y, r)

    def contours(self, dirs, ox, oy, R, step, n, hue, th):
        """n lines of one shape, each a step further out; their colour runs through the rainbow from top to bottom."""
        if not hasattr(self, "_mask"):
            self._mask = np.zeros((self.H, self.W), np.uint8)
        m = self._mask
        m[:] = 0
        rr = R + step * np.arange(n)
        pts = np.asarray(dirs, np.float64)[None] * rr[:, None, None] + np.array([ox, oy])
        cv2.polylines(m, list(np.round(pts * ONE).astype(np.int32)), False, 255, max(1, int(round(th))), cv2.LINE_AA, SHIFT)
        turn = int(self.H / 0.45)       # rows in the whole rainbow
        if not hasattr(self, "_rainbow"):
            rows = np.array([[v * 255 for v in colorsys.hsv_to_rgb(i / turn % 1.0, 0.58, 0.8)[::-1]] for i in range(turn + self.H + 1)], np.uint8)
            self._rainbow = np.ascontiguousarray(np.broadcast_to(rows[:, None, :], (len(rows), self.W, 3)))
        y = int(hue % 1.0 * turn)
        col = self._rainbow[y:y + self.H]
        cv2.max(self.layer, cv2.multiply(cv2.merge([m, m, m]), col, scale=1 / 255.0), self.layer)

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
        s = str(s)
        if not s or size < 2:
            return
        size = round(size * 2) / 2
        m, base = _text_mask(s, size)
        h, w = m.shape
        x = int(round(x - (w / 2 if align == "center" else w if align == "right" else 0)))
        y = int(round(y + size / 2 - base))
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.W, x + w), min(self.H, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        a = m[y0 - y:y1 - y, x0 - x:x1 - x, None].astype(np.float32) / 255.0
        part = self.layer[y0:y1, x0:x1]
        part[:] = (part * (1 - a) + np.array(_bgr(c), np.float32) * a + 0.5).astype(np.uint8)

    def fan(self, x, y, ends, runs, c, R, th=2):
        """Thin lines that meet at (x, y): ends is (N, 2, 2), from the wall inwards. runs are sectors to tint.
        Bright at the meeting point, dim at the wall (R away)."""
        if not hasattr(self, "_fan"):
            yy, xx = np.mgrid[-self.H:self.H, -self.W:self.W].astype(np.float32)
            d = np.sqrt(xx * xx + yy * yy) / R
            fall = (255 * (0.34 + 0.5 * np.exp(-(d / 0.5) ** 2))).astype(np.uint8)
            self._fan = (fall, np.zeros((self.H, self.W), np.uint8))
        fall, m = self._fan
        m[:] = 0
        if runs:
            cv2.fillPoly(m, [np.round(r * ONE).astype(np.int32) for r in runs], 69, cv2.LINE_AA, SHIFT)
        cv2.polylines(m, list(np.round(ends * ONE).astype(np.int32)), False, 255, max(1, int(round(th))), cv2.LINE_AA, SHIFT)
        xi, yi = int(round(x)), int(round(y))
        m2 = cv2.multiply(m, fall[self.H - yi:2 * self.H - yi, self.W - xi:2 * self.W - xi], scale=1 / 255.0)
        col = cv2.merge([cv2.convertScaleAbs(m2, alpha=v / 255.0) for v in _bgr(c)])
        cv2.max(self.layer, col, self.layer)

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
