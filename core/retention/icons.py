"""Round emblems for the players of a scene: our own drawings, as flat shapes on a disc.

The same data goes to the JS preview through scenes.json ("icons"). A shape is ["poly", "x,y x,y …", ink] or
["dot", x, y, r, ink] in a box of -1..1; ink 1 is the emblem's colour, 0 the disc's."""
import math


def _pts(points):
    return " ".join(f"{x:.3f},{y:.3f}" for x, y in points)


def _arc(cx, cy, r, a0, a1, n):
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def _smooth(points):
    """Corners rounded off (two rounds of corner cutting)."""
    for _ in range(2):
        out = []
        for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
            out += [(ax * 0.75 + bx * 0.25, ay * 0.75 + by * 0.25), (ax * 0.25 + bx * 0.75, ay * 0.25 + by * 0.75)]
        points = out
    return points


def _star():
    return [(math.cos(-math.pi / 2 + i * math.pi / 5) * (1.0 if i % 2 == 0 else 0.44),
             math.sin(-math.pi / 2 + i * math.pi / 5) * (1.0 if i % 2 == 0 else 0.44) + 0.06) for i in range(10)]


def _heart():
    out = []
    for i in range(36):
        t = i * math.tau / 36
        out.append((0.94 * math.sin(t) ** 3,
                    -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17.5))
    return out


def _moon():
    return _arc(0, 0, 0.92, math.radians(-52), math.radians(-308), 26) + \
        _arc(0.36, -0.02, 0.72, math.radians(-283), math.radians(-76), 22)


def _ghost():
    return _arc(0, -0.2, 0.7, math.pi, math.tau, 18) + \
        [(0.7, 0.85), (0.47, 0.6), (0.24, 0.85), (0.0, 0.6), (-0.24, 0.85), (-0.47, 0.6), (-0.7, 0.85)]


ICONS = [
    {"id": "bolt", "name": "Молния", "disc": [255, 196, 0], "ink": [28, 26, 34], "shapes": [
        ["poly", _pts([(0.2, -1), (-0.62, 0.16), (-0.06, 0.16), (-0.22, 1), (0.62, -0.26), (0.06, -0.26)]), 1]]},
    {"id": "crown", "name": "Корона", "disc": [104, 36, 168], "ink": [255, 208, 56], "shapes": [
        ["poly", _pts([(-0.78, 0.62), (-0.92, -0.42), (-0.42, 0.04), (0, -0.74), (0.42, 0.04), (0.92, -0.42), (0.78, 0.62)]), 1],
        ["dot", 0, -0.78, 0.13, 1], ["dot", -0.92, -0.46, 0.11, 1], ["dot", 0.92, -0.46, 0.11, 1]]},
    {"id": "star", "name": "Звезда", "disc": [22, 74, 196], "ink": [255, 255, 255], "shapes": [["poly", _pts(_star()), 1]]},
    {"id": "heart", "name": "Сердце", "disc": [246, 246, 250], "ink": [228, 26, 58], "shapes": [["poly", _pts(_heart()), 1]]},
    {"id": "moon", "name": "Луна", "disc": [26, 30, 66], "ink": [252, 226, 140], "shapes": [["poly", _pts(_moon()), 1]]},
    {"id": "skull", "name": "Череп", "disc": [18, 18, 22], "ink": [238, 238, 242], "shapes": [
        ["dot", 0, -0.2, 0.74, 1], ["poly", _pts([(-0.42, 0.3), (0.42, 0.3), (0.38, 0.9), (-0.38, 0.9)]), 1],
        ["dot", -0.3, -0.14, 0.2, 0], ["dot", 0.3, -0.14, 0.2, 0], ["poly", _pts([(0, 0.1), (0.12, 0.32), (-0.12, 0.32)]), 0],
        ["poly", _pts([(-0.16, 0.58), (-0.1, 0.58), (-0.1, 0.92), (-0.16, 0.92)]), 0],
        ["poly", _pts([(0.1, 0.58), (0.16, 0.58), (0.16, 0.92), (0.1, 0.92)]), 0]]},
    {"id": "flame", "name": "Огонь", "disc": [196, 20, 30], "ink": [255, 202, 44], "shapes": [
        ["poly", _pts(_smooth([(0.06, -1.06), (0.16, -0.62), (0.44, -0.28), (0.64, 0.1), (0.66, 0.44), (0.5, 0.76), (0.24, 0.94),
                       (-0.06, 0.98), (-0.38, 0.86), (-0.6, 0.6), (-0.66, 0.28), (-0.56, -0.04), (-0.36, -0.3),
                       (-0.3, 0.02), (-0.12, -0.2), (-0.06, -0.6)])), 1],
        ["poly", _pts(_smooth([(0.04, 0.1), (0.24, 0.46), (0.2, 0.74), (0, 0.86), (-0.2, 0.72), (-0.2, 0.46)])), 0]]},
    {"id": "ghost", "name": "Призрак", "disc": [70, 44, 150], "ink": [250, 250, 255], "shapes": [
        ["poly", _pts(_ghost()), 1], ["dot", -0.25, -0.2, 0.14, 0], ["dot", 0.25, -0.2, 0.14, 0]]},
    {"id": "cat", "name": "Кот", "disc": [244, 132, 28], "ink": [38, 26, 24], "shapes": [
        ["poly", _pts([(-0.8, -0.86), (-0.22, -0.5), (-0.72, 0.06)]), 1], ["poly", _pts([(0.8, -0.86), (0.22, -0.5), (0.72, 0.06)]), 1],
        ["dot", 0, 0.12, 0.74, 1], ["dot", -0.28, 0.06, 0.15, 0], ["dot", 0.28, 0.06, 0.15, 0],
        ["poly", _pts([(-0.1, 0.34), (0.1, 0.34), (0, 0.46)]), 0]]},
    {"id": "gem", "name": "Алмаз", "disc": [8, 84, 112], "ink": [150, 242, 252], "shapes": [
        ["poly", _pts([(-0.52, -0.68), (0.52, -0.68), (0.92, -0.16), (0, 0.88), (-0.92, -0.16)]), 1],
        ["poly", _pts([(-0.92, -0.2), (0.92, -0.2), (0.92, -0.12), (-0.92, -0.12)]), 0],
        ["poly", _pts([(-0.36, -0.14), (-0.28, -0.14), (0.02, 0.84), (-0.02, 0.84)]), 0],
        ["poly", _pts([(0.28, -0.14), (0.36, -0.14), (0.02, 0.84), (-0.02, 0.84)]), 0]]},
]


def points(text):
    return [tuple(float(v) for v in p.split(",")) for p in text.split(" ")]


SHAPES = [[(s[0], points(s[1]), s[2]) if s[0] == "poly" else tuple(s) for s in ic["shapes"]] for ic in ICONS]


def draw(cv, i, x, y, r):
    """Emblem i as a disc of radius r."""
    ic = ICONS[i]
    cv.circle(x, y, r, ic["disc"])
    k = r * 0.72
    for s in SHAPES[i]:
        c = ic["ink"] if s[-1] else ic["disc"]
        if s[0] == "poly":
            cv.poly([(x + px * k, y + py * k) for px, py in s[1]], c)
        else:
            cv.circle(x + s[1] * k, y + s[2] * k, s[3] * k, c)
