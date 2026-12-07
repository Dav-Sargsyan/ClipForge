"""Draws the ClipForge icon (the phone frame with a cut across it, as in the sidebar) into assets/clipforge.ico.

    ..\\Клиппер\\python\\python.exe launcher\\make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BG, EDGE, GOLD = (26, 29, 35, 255), (52, 56, 66, 255), (214, 182, 117, 255)


def draw(size):
    k = 8                                     # drawn big, then scaled down: smooth edges
    S = size * k
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = S * 0.04
    d.rounded_rectangle([pad, pad, S - pad, S - pad], radius=S * 0.22, fill=BG, outline=EDGE, width=max(k, int(S * 0.012)))
    # the mark lives in a 24x24 box (as the SVG), scaled to the middle 70% of the icon
    u = S * 0.70 / 24
    o = (S - 24 * u) / 2
    P = lambda x, y: (o + x * u, o + y * u)   # noqa: E731
    w = max(2 * k, int(2.0 * u)) if size <= 32 else int(1.7 * u)
    d.rounded_rectangle([*P(6.5, 2.5), *P(17.5, 21.5)], radius=2.6 * u, outline=GOLD, width=w)
    # the cut: a line across the phone, the background colour first so the frame looks cut through
    a, b = P(3, 14.2), P(21, 9.8)
    d.line([a, b], fill=BG, width=int(w * 2.6))
    d.line([a, b], fill=GOLD, width=w)
    r = w / 2
    for x, y in (a, b):
        d.ellipse([x - r, y - r, x + r, y + r], fill=GOLD)
    return im.resize((size, size), Image.LANCZOS)


def main():
    out = ROOT / "assets"
    out.mkdir(exist_ok=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    imgs = [draw(s) for s in sizes]
    imgs[-1].save(out / "clipforge.ico", sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
    imgs[-1].save(out / "clipforge.png")
    print(out / "clipforge.ico")


if __name__ == "__main__":
    main()
