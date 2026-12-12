"""Scenes from the 2026 TikTok "залипалки": a laser duel, chipping a mass away, a ring of bricks and a spiral full
of honeycomb cells. Each has its twin in ui/retention/retention.js: keep the random calls in the same order."""
import math

import numpy as np

from .base import TAU, WHITE, Scene, clamp, dim, mix, wrap
from .machines import Spiral
from .params import bool_, rng_


def _len(x, y):
    """sqrt(x² + y²) with plain arithmetic: math.hypot and JS Math.hypot can differ in the last bit,
    and these scenes are chaotic enough for that to show."""
    return math.sqrt(x * x + y * y)


class Duel(Scene):
    META = {
        "id": "duel", "fill": "hp", "name": "Лазерная дуэль", "accent": "#00E5FF",
        "description": "Шары носятся по кругу и жгут друг друга веерами лазеров. Кто остался последним — победил.",
        "params": [
            rng_("teams", "Бойцов", 2, 4, 1, 2, rand=[2, 3]),
            rng_("hp", "Здоровье", 20, 400, 5, 100, rand=[60, 180]),
            rng_("dps", "Урон в секунду", 5, 120, 1, 30, rand=[20, 50]),
            rng_("fan", "Ширина веера, °", 10, 120, 1, 55, rand=[30, 80]),
            rng_("sweep", "Скорость луча, °/с", 20, 360, 5, 120, rand=[70, 200]),
            rng_("rays", "Лучей в веере", 8, 80, 1, 36, rand=[20, 60]),
            rng_("speed", "Скорость шаров", 100, 900, 10, 380, rand=[250, 550]),
            rng_("ball", "Размер шара", 16, 60, 1, 34, rand=[26, 44]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.Ra = min(self.W, self.H) / 2 - 26 * s
        self.br = min(p["ball"] * s, self.Ra * 0.2)
        self.v0 = p["speed"] * s
        self.fan = math.radians(p["fan"])
        self.sweep = math.radians(p["sweep"])
        self.hp0 = float(p["hp"])
        n = int(p["teams"])
        base = r.random() * TAU
        self.f = []
        for i in range(n):
            a = base + i * TAU / n
            d = self.Ra * 0.5
            va = r.random() * TAU
            self.f.append({"x": self.cx + math.cos(a) * d, "y": self.cy + math.sin(a) * d,
                           "vx": math.cos(va) * self.v0, "vy": math.sin(va) * self.v0,
                           "la": r.random() * TAU, "dir": 1 if i % 2 == 0 else -1, "wm": 0.8 + 0.4 * r.random(),
                           "flip": 1.5 + 3 * r.random(), "hp": self.hp0, "alive": True, "ci": i, "hit": -9.0})
        self.lost = 0.0
        self.need = (n - 1) * self.hp0

    def progress(self):
        return min(1.0, self.lost / self.need)

    def ray_end(self, x, y, ang):
        ux, uy = math.cos(ang), math.sin(ang)
        ox, oy = x - self.cx, y - self.cy
        b = ox * ux + oy * uy
        c = ox * ox + oy * oy - self.Ra * self.Ra
        t = -b + math.sqrt(max(0.0, b * b - c))
        return x + ux * t, y + uy * t

    def step(self, dt):
        r = self.rng
        e = clamp(self.ease, 0.35, 3.0)
        fs = [f for f in self.f if f["alive"]]
        lim = self.Ra - self.br
        for f in fs:
            f["x"] += f["vx"] * dt
            f["y"] += f["vy"] * dt
            dx, dy = f["x"] - self.cx, f["y"] - self.cy
            d = _len(dx, dy) or 1e-9
            if d > lim:
                nx, ny = dx / d, dy / d
                f["x"], f["y"] = self.cx + nx * lim, self.cy + ny * lim
                vn = f["vx"] * nx + f["vy"] * ny
                if vn > 0:
                    f["vx"] -= 2 * vn * nx
                    f["vy"] -= 2 * vn * ny
                    self.emit("bounce", 0.35)
        for i in range(len(fs)):
            for j in range(i + 1, len(fs)):
                a, b = fs[i], fs[j]
                dx, dy = a["x"] - b["x"], a["y"] - b["y"]
                d2 = dx * dx + dy * dy
                if d2 >= (2 * self.br) ** 2:
                    continue
                d = math.sqrt(d2) + 1e-9
                nx, ny = dx / d, dy / d
                ov = (2 * self.br - d) * 0.5
                a["x"] += nx * ov
                a["y"] += ny * ov
                b["x"] -= nx * ov
                b["y"] -= ny * ov
                vn = (a["vx"] - b["vx"]) * nx + (a["vy"] - b["vy"]) * ny
                if vn < 0:
                    a["vx"] -= vn * nx
                    a["vy"] -= vn * ny
                    b["vx"] += vn * nx
                    b["vy"] += vn * ny
                    self.emit("bounce", 0.6)
        for f in fs:
            sp = _len(f["vx"], f["vy"]) or 1e-9
            f["vx"] *= self.v0 / sp
            f["vy"] *= self.v0 / sp
            f["la"] += f["dir"] * f["wm"] * self.sweep * dt
            if self.t >= f["flip"]:
                f["dir"] = -f["dir"]
                f["flip"] = self.t + 1.5 + 3 * r.random()
        zap = False
        for A in fs:
            for B in fs:
                if A is B or not A["alive"] or not B["alive"]:
                    continue
                dx, dy = B["x"] - A["x"], B["y"] - A["y"]
                dist = _len(dx, dy) or 1e-9
                hw = math.asin(min(1.0, self.br / dist))
                ab = math.atan2(dy, dx)
                c = A["la"] - A["dir"] * self.fan / 2
                if abs(wrap(ab - c)) >= self.fan / 2 + hw:
                    continue
                dmg = min(B["hp"], self.p["dps"] * e * dt)
                B["hp"] -= dmg
                self.lost += dmg
                B["hit"] = self.t
                zap = True
                if self.steps % 5 == 0:
                    self.burst(B["x"] - math.cos(ab) * self.br, B["y"] - math.sin(ab) * self.br, 2, 380 * self.s,
                               self.col(A["ci"]), 0.55, 3.5 * self.s, 0, ab + math.pi - 1.0, ab + math.pi + 1.0)
                if B["hp"] <= 1e-9:
                    self.kill(B)
        if zap and self.steps % 10 == 0:
            self.emit("zap", 0.6)
        if not self.done and sum(1 for f in self.f if f["alive"]) <= 1:
            self.climax()

    def kill(self, f):
        f["alive"] = False
        f["hp"] = 0.0
        self.burst(f["x"], f["y"], 45, 650 * self.s, self.col(f["ci"]), 1.2, 5 * self.s)
        self.burst(f["x"], f["y"], 16, 420 * self.s, WHITE, 0.9, 14 * self.s, 1)
        self.emit("break", 1.0)

    def force_finish(self):
        alive = [f for f in self.f if f["alive"]]
        if len(alive) > 1:
            best = alive[0]
            for f in alive[1:]:
                if f["hp"] > best["hp"]:
                    best = f
            for f in alive:
                if f is not best:
                    self.lost += f["hp"]
                    self.kill(f)
        self.climax()

    def on_climax(self):
        for f in self.f:
            if f["alive"]:
                self.burst(f["x"], f["y"], 60, 800 * self.s, mix(self.col(f["ci"]), WHITE, 0.4), 1.5, 5 * self.s)

    def draw(self, cv):
        s = self.s
        cv.circle(self.cx, self.cy, self.Ra, (225, 225, 235), max(2.0, 3 * s))
        fs = [f for f in self.f if f["alive"]]
        m = int(self.p["rays"])
        for A in fs:
            c = self.col(A["ci"])
            for j in range(m - 1, -1, -1):
                k = j / (m - 1) if m > 1 else 0.0
                ex, ey = self.ray_end(A["x"], A["y"], A["la"] - A["dir"] * self.fan * k)
                cv.line(A["x"], A["y"], ex, ey, dim(c, 0.85 - 0.6 * k), max(1.0, 1.3 * s))
            ex, ey = self.ray_end(A["x"], A["y"], A["la"])
            cv.line(A["x"], A["y"], ex, ey, mix(c, WHITE, 0.55), max(1.5, 3 * s))
        for A in fs:
            c = self.col(A["ci"])
            hit = self.t - A["hit"] < 0.07
            cv.circle(A["x"], A["y"], self.br, dim(c, 0.3))
            cv.circle(A["x"], A["y"], self.br, mix(c, WHITE, 0.6) if hit else c, max(2.0, 3.5 * s))
            frac = A["hp"] / self.hp0
            if frac > 0:
                cv.arc(A["x"], A["y"], self.br + 7 * s, -math.pi / 2, -math.pi / 2 + TAU * frac, c, max(2.0, 3 * s))
            cv.text(int(math.ceil(A["hp"])), A["x"], A["y"], self.br * 0.62, WHITE)
        self.fx.draw(cv, self.t)


class Erode(Scene):
    META = {
        "id": "erode", "fill": "mass", "name": "Откол", "accent": "#4CC9F0",
        "description": "Шар со шлейфом из точек откалывает кусочки массы. Внутри спрятаны множители: "
                       "открыл x5 — шаров стало пять.",
        "params": [
            rng_("mass", "Сколько массы", 0.2, 0.85, 0.05, 0.5, rand=[0.35, 0.65]),
            rng_("cell", "Размер крошки", 4, 14, 1, 7, rand=[5, 9]),
            rng_("arcs", "Полуколец", 0, 7, 1, 4, rand=[2, 5]),
            rng_("tokens", "Множителей", 0, 8, 1, 5, rand=[3, 7]),
            rng_("maxmul", "Самый большой множитель", 2, 9, 1, 7, rand=[4, 8]),
            rng_("speed", "Скорость шара", 300, 1600, 10, 900, rand=[650, 1200]),
            rng_("ball", "Размер шара", 5, 24, 1, 10, rand=[7, 14]),
            rng_("chip", "Откол за удар", 1, 5, 0.1, 2.4, rand=[1.8, 3.2]),
            rng_("dots", "Точек в шлейфе", 0, 14, 1, 8, rand=[4, 12]),
            rng_("gravity", "Гравитация", 0, 1200, 10, 0, rand=[0, 400]),
        ],
    }
    MAX_BALLS = 30

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.Ra = min(self.W, self.H) / 2 - 24 * s
        self.th = max(2.0, 4 * s)
        c = self.c = max(3, int(math.floor(p["cell"] * s + 0.5)))     # rounded like Math.round in the JS twin
        n = self.n = int(2 * self.Ra / c) + 1
        self.x0 = int(math.floor(self.cx - n * c / 2 + 0.5))
        self.y0 = int(math.floor(self.cy - n * c / 2 + 0.5))
        ang = r.random() * TAU
        self.ux, self.uy = math.cos(ang), math.sin(ang)
        cut = self.Ra * (1 - 2 * p["mass"])
        jj, ii = np.mgrid[0:n, 0:n].astype(np.float64)
        dx = self.x0 + (ii + 0.5) * c - self.cx
        dy = self.y0 + (jj + 0.5) * c - self.cy
        proj = dx * self.ux + dy * self.uy
        self.alive = (np.sqrt(dx * dx + dy * dy) < self.Ra - c * 0.7) & (proj > cut)
        self.shade = 0.34 - 0.16 * np.clip((proj - cut) / max(1e-9, self.Ra - cut), 0, 1)
        self.total = int(self.alive.sum())
        self.removed = 0
        k = int(p["arcs"])
        self.arcs = [self.Ra * (0.22 + 0.7 * (j + 1) / (k + 1)) for j in range(k)]
        self.br = min(p["ball"] * s, self.Ra * 0.08)
        self.tr = 15 * s
        self.tokens = []
        m = int(p["tokens"])
        for _ in range(m * 40):
            if len(self.tokens) >= m:
                break
            i, j = int(r.random() * n), int(r.random() * n)
            if not self.alive[j, i]:
                continue
            px, py = self.x0 + (i + 0.5) * c, self.y0 + (j + 0.5) * c
            ddx, ddy = px - self.cx, py - self.cy
            if ddx * self.ux + ddy * self.uy - cut < self.tr * 1.5 or _len(ddx, ddy) > self.Ra - self.tr * 2:
                continue
            if any(_len(px - q[0], py - q[1]) < self.tr * 3.2 for q in self.tokens):
                continue
            self.tokens.append([px, py, r.randint(2, int(p["maxmul"])), True])
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        a = r.random() * TAU
        self.balls = [[self.cx - self.ux * self.Ra * 0.55, self.cy - self.uy * self.Ra * 0.55,
                       math.cos(a) * self.v0, math.sin(a) * self.v0, []]]

    def progress(self):
        return self.removed / self.total if self.total else 1.0

    def step(self, dt):
        e = clamp(self.ease, 0.4, 3.0)
        chip = self.br * self.p["chip"] * e
        dots = int(self.p["dots"])
        new = []
        h = dt * clamp(self.ease, 0.6, 2.0)     # "climax at the end" also speeds the balls up
        for b in self.balls:
            b[3] += self.g * h
            b[0] += b[2] * h
            b[1] += b[3] * h
            self.walls(b)
            self.arc_hit(b)
            self.mass_hit(b, chip)
            self.token_hit(b, new)
            sp = _len(b[2], b[3]) or 1e-9
            k = (self.v0 if self.g == 0 else clamp(sp, 0.7 * self.v0, 1.6 * self.v0)) / sp
            b[2] *= k
            b[3] *= k
            if self.steps % 3 == 0 and dots:
                b[4].append((b[0], b[1]))
                if len(b[4]) > dots:
                    b[4].pop(0)
        self.balls.extend(new)
        if not self.done and self.removed >= self.total - max(2, self.total * 0.03):
            self.clear_rest()

    def walls(self, b):
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = _len(dx, dy) or 1e-9
        lim = self.Ra - self.br - self.th / 2
        if d > lim:
            nx, ny = dx / d, dy / d
            b[0], b[1] = self.cx + nx * lim, self.cy + ny * lim
            vn = b[2] * nx + b[3] * ny
            if vn > 0:
                b[2] -= 2 * vn * nx
                b[3] -= 2 * vn * ny
                self.emit("bounce", 0.4)

    def arc_hit(self, b):
        half = self.br + self.th / 2
        for R in self.arcs:
            dx, dy = b[0] - self.cx, b[1] - self.cy
            if dy < 0:   # the arcs are the lower halves: their two ends are round caps
                for ex in (self.cx - R, self.cx + R):
                    ox, oy = b[0] - ex, b[1] - self.cy
                    dd = _len(ox, oy)
                    if 1e-9 < dd < half:
                        nx, ny = ox / dd, oy / dd
                        b[0], b[1] = ex + nx * half, self.cy + ny * half
                        vn = b[2] * nx + b[3] * ny
                        if vn < 0:
                            b[2] -= 2 * vn * nx
                            b[3] -= 2 * vn * ny
                            self.emit("bounce", 0.3)
                continue
            d = _len(dx, dy) or 1e-9
            if abs(d - R) >= half:
                continue
            nx, ny = dx / d, dy / d
            inside = d < R
            to = R - half if inside else R + half
            b[0], b[1] = self.cx + nx * to, self.cy + ny * to
            vn = b[2] * nx + b[3] * ny
            if (inside and vn > 0) or (not inside and vn < 0):
                b[2] -= 2 * vn * nx
                b[3] -= 2 * vn * ny
                self.emit("bounce", 0.3)

    def _span(self, x, y, rad):
        c, n = self.c, self.n
        i0 = max(0, int(math.floor((x - rad - self.x0) / c)))
        i1 = min(n - 1, int(math.floor((x + rad - self.x0) / c)))
        j0 = max(0, int(math.floor((y - rad - self.y0) / c)))
        j1 = min(n - 1, int(math.floor((y + rad - self.y0) / c)))
        return i0, i1, j0, j1

    def mass_hit(self, b, chip):
        c, al = self.c, self.alive
        reach = (self.br + c * 0.5) ** 2
        i0, i1, j0, j1 = self._span(b[0], b[1], self.br + c)
        hit, sx, sy = 0, 0.0, 0.0
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                if al[j, i]:
                    px, py = self.x0 + (i + 0.5) * c, self.y0 + (j + 0.5) * c
                    if (px - b[0]) ** 2 + (py - b[1]) ** 2 < reach:
                        hit += 1
                        sx += px
                        sy += py
        if not hit:
            return
        nx, ny = b[0] - sx / hit, b[1] - sy / hit
        nn = _len(nx, ny) or 1e-9
        nx, ny = nx / nn, ny / nn
        vn = b[2] * nx + b[3] * ny
        if vn < 0:
            b[2] -= 2 * vn * nx
            b[3] -= 2 * vn * ny
        qx, qy = b[0] - nx * self.br, b[1] - ny * self.br
        i0, i1, j0, j1 = self._span(qx, qy, chip)
        cnt = 0
        col = self.col(1)
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                if al[j, i]:
                    px, py = self.x0 + (i + 0.5) * c, self.y0 + (j + 0.5) * c
                    if (px - qx) ** 2 + (py - qy) ** 2 < chip * chip:
                        al[j, i] = False
                        self.removed += 1
                        cnt += 1
                        if cnt <= 8:
                            self.burst(px, py, 1, 260 * self.s, dim(col, 0.8), 0.8, c * 0.55)
        if cnt:
            self.emit("tick", min(1.0, 0.25 + cnt / 30))

    def token_hit(self, b, new):
        for tk in self.tokens:
            if not tk[3] or _len(b[0] - tk[0], b[1] - tk[1]) >= self.br + self.tr:
                continue
            tk[3] = False
            self.burst(tk[0], tk[1], 30, 500 * self.s, self.tok_color(tk), 1.0, 4 * self.s)
            self.emit("pop", 0.9)
            add = min(tk[2] - 1, self.MAX_BALLS - len(self.balls) - len(new))
            for _ in range(max(0, add)):
                a = self.rng.random() * TAU
                new.append([tk[0], tk[1], math.cos(a) * self.v0, math.sin(a) * self.v0, []])

    def tok_color(self, tk):
        return self.col(2 + tk[2] % 4)

    def clear_rest(self):
        js, is_ = np.nonzero(self.alive)
        col = self.col(1)
        for q in range(0, len(js), 3):
            px, py = self.x0 + (is_[q] + 0.5) * self.c, self.y0 + (js[q] + 0.5) * self.c
            self.burst(px, py, 1, 420 * self.s, dim(col, 0.85), 1.1, self.c * 0.6)
        self.alive[:] = False
        self.removed = self.total
        self.emit("break", 1.0)
        self.climax()

    def on_climax(self):
        for b in self.balls:
            self.burst(b[0], b[1], 20, 600 * self.s, self.col(0), 1.2, 4 * self.s)

    def force_finish(self):
        self.clear_rest()

    def draw(self, cv):
        s, mc = self.s, self.col(1)
        cv.circle(self.cx, self.cy, self.Ra, mc, self.th)
        for R in self.arcs:
            cv.arc(self.cx, self.cy, R, 0.0, math.pi, mc, self.th)
        a = self.alive
        if a.any():
            nb = a.copy()
            nb[1:, :] &= a[:-1, :]
            nb[:-1, :] &= a[1:, :]
            nb[:, 1:] &= a[:, :-1]
            nb[:, :-1] &= a[:, 1:]
            edge = a & ~nb
            img = np.zeros((self.n, self.n, 3), np.float64)
            img[a] = self.shade[a][:, None] * np.array(mc, np.float64)
            img[edge] = np.array(dim(mix(mc, WHITE, 0.25), 0.55), np.float64)
            cv.image(np.clip(img, 0, 255).astype(np.uint8), self.x0, self.y0, self.c)
        for tk in self.tokens:
            if tk[3]:
                tc = self.tok_color(tk)
                cv.circle(tk[0], tk[1], self.tr, dim(tc, 0.45))
                cv.circle(tk[0], tk[1], self.tr, tc, max(1.5, 2.5 * s))
                cv.text("x%d" % tk[2], tk[0], tk[1], self.tr * 0.75, WHITE)
        bc = self.col(0)
        for b in self.balls:
            h = b[4]
            for q, (hx, hy) in enumerate(h):
                k = (q + 1) / (len(h) + 1)
                cv.circle(hx, hy, self.br * (0.5 + 0.4 * k), dim(bc, 0.35 + 0.5 * k))
        for b in self.balls:
            cv.circle(b[0], b[1], self.br, bc)
            cv.circle(b[0], b[1], self.br * 0.45, mix(bc, WHITE, 0.6))
        self.fx.draw(cv, self.t)


class Bricks(Scene):
    META = {
        "id": "bricks", "fill": "per", "name": "Кирпичное кольцо", "accent": "#E0FBFC",
        "description": "Шар выбивает кирпичи из кольца — они кувыркаются и падают вниз. "
                       "С каждым ударом шар меняет цвет и разгоняется, в конце кольцо рушится.",
        "params": [
            rng_("per", "Кирпичей в ряду", 24, 120, 1, 72, rand=[56, 96]),
            rng_("layers", "Рядов", 1, 4, 1, 2, rand=[1, 3]),
            rng_("radius", "Радиус кольца", 200, 440, 5, 360, rand=[300, 420]),
            rng_("depth", "Длина кирпича", 20, 90, 1, 56, rand=[40, 72]),
            rng_("bar", "Ширина кирпича", 6, 40, 1, 15, rand=[10, 22]),
            rng_("balls", "Шаров", 1, 4, 1, 1, rand=[1, 2]),
            rng_("speed", "Скорость шара", 300, 1600, 10, 800, rand=[600, 1100]),
            rng_("ball", "Размер шара", 6, 28, 1, 13, rand=[9, 18]),
            rng_("speedup", "Разгон за удар, %", 0, 5, 0.1, 0.6, rand=[0, 1.5]),
            rng_("spin", "Вращение кольца, °/с", 0, 90, 1, 8, rand=[0, 25]),
            bool_("white", "Белые кирпичи", True),
            bool_("moon", "Луна в центре", True),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.L = int(p["layers"])
        self.per = int(p["per"])
        Rout = min(p["radius"] * s, min(self.W, self.H) / 2 - 12 * s)
        dep = p["depth"] * s
        gl = max(2.0, 6 * s)
        if Rout - self.L * (dep + gl) < Rout * 0.38:
            dep = Rout * 0.62 / self.L - gl
        self.dep = dep
        self.e0 = [Rout - (self.L - l) * (dep + gl) for l in range(self.L)]
        self.e1 = [e + dep for e in self.e0]
        self.slot = TAU / self.per
        self.bw = [min(p["bar"] * s, self.slot * e * 0.8) for e in self.e0]    # a brick's width, per row
        self.alive = [[True] * self.per for _ in range(self.L)]
        self.total = self.L * self.per
        self.goal = int(math.ceil(self.total * 0.9))
        self.knocked = 0
        self.rot0 = r.random() * TAU
        self.spin = math.radians(p["spin"]) * r.sign()
        self.Rw = min(self.W, self.H) / 2 - 4 * s
        self.br = min(p["ball"] * s, self.e0[0] * 0.25)
        self.v0 = self.v = p["speed"] * s
        self.gf = 1100 * s
        self.fall = []
        self.balls = []
        for i in range(int(p["balls"])):
            a = r.random() * TAU
            off = r.random() * self.e0[0] * 0.3
            va = r.random() * TAU
            self.balls.append([self.cx + math.cos(a) * off, self.cy + math.sin(a) * off,
                               math.cos(va) * self.v0, math.sin(va) * self.v0, i])

    def rot(self):
        return self.rot0 + self.spin * self.t

    def brick_color(self, l, i):
        return (132, 132, 140) if self.p["white"] else dim(self.col(l + 2 * (i % 2)), 0.6)

    def progress(self):
        return min(1.0, self.knocked / self.goal)

    def step(self, dt):
        h = dt * clamp(self.ease, 0.45, 2.4)
        for b in self.balls:
            b[0] += b[2] * h
            b[1] += b[3] * h
            self.collide(b)
            dx, dy = b[0] - self.cx, b[1] - self.cy
            d = _len(dx, dy) or 1e-9
            lim = self.Rw - self.br
            if d > lim:
                nx, ny = dx / d, dy / d
                b[0], b[1] = self.cx + nx * lim, self.cy + ny * lim
                vn = b[2] * nx + b[3] * ny
                if vn > 0:
                    b[2] -= 2 * vn * nx
                    b[3] -= 2 * vn * ny
                    self.emit("bounce", 0.3)
            sp = _len(b[2], b[3]) or 1e-9
            b[2] *= self.v / sp
            b[3] *= self.v / sp
        if self.steps % 60 == 0:
            self.fall = [f for f in self.fall if self.t - f[0] < 3.5]
        if not self.done and self.knocked >= self.goal:
            self.collapse()

    def collide(self, b):
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = _len(dx, dy) or 1e-9
        phi = math.atan2(dy, dx)
        rot = self.rot()
        for l in range(self.L):
            e0, e1 = self.e0[l], self.e1[l]
            if d + self.br <= e0 or d - self.br >= e1:
                continue
            dl = self.br / d
            hit = -1
            for off in (0.0, -dl, dl):   # the slot under the ball first, then the ones its edges touch
                i = int(math.floor(((phi + off - rot - l * self.slot / 2) % TAU) / self.slot)) % self.per
                if self.alive[l][i]:
                    hit = i
                    break
            if hit < 0:
                continue
            self.knock(l, hit, True)
            nx, ny = dx / d, dy / d
            vn = b[2] * nx + b[3] * ny
            if d < (e0 + e1) / 2:
                to = e0 - self.br
                if vn > 0:
                    b[2] -= 2 * vn * nx
                    b[3] -= 2 * vn * ny
            else:
                to = e1 + self.br
                if vn < 0:
                    b[2] -= 2 * vn * nx
                    b[3] -= 2 * vn * ny
            b[0], b[1] = self.cx + nx * to, self.cy + ny * to
            b[4] += 1
            self.v = min(self.v * (1 + self.p["speedup"] / 100), 2.2 * self.v0)
            return

    def knock(self, l, i, sparks):
        r, s = self.rng, self.s
        self.alive[l][i] = False
        self.knocked += 1
        a = self.rot() + (i + 0.5 + l * 0.5) * self.slot     # every other row sits half a brick over
        rm = (self.e0[l] + self.e1[l]) / 2
        x, y = self.cx + math.cos(a) * rm, self.cy + math.sin(a) * rm
        vout = (120 + 200 * r.random()) * s
        wv = self.spin * rm
        vx = math.cos(a) * vout - math.sin(a) * wv
        vy = math.sin(a) * vout + math.cos(a) * wv - 160 * s * r.random()
        self.fall.append((self.t, x, y, vx, vy, a, (r.random() - 0.5) * 9, self.brick_color(l, i),
                          self.bw[l]))
        if sparks:
            self.burst(x, y, 5, 250 * s, WHITE, 0.4, 2.5 * s)
            self.emit("break", 0.5)

    def collapse(self):
        for l in range(self.L):
            for i in range(self.per):
                if self.alive[l][i]:
                    self.knock(l, i, False)
        self.emit("break", 1.0)
        self.climax()

    def on_climax(self):
        for b in self.balls:
            self.burst(b[0], b[1], 40, 700 * self.s, self.col(b[4]), 1.3, 5 * self.s)

    def force_finish(self):
        self.collapse()

    def draw(self, cv):
        s = self.s
        rot = self.rot()
        if self.p["moon"]:
            cv.circle(self.cx, self.cy - self.e0[0] * 0.55, min(self.e0[0] * 0.12, 26 * s), (110, 110, 118))
        for l in range(self.L):
            e0, e1 = self.e0[l], self.e1[l]
            w = self.bw[l]
            h0, h1 = w / (2 * e0), w / (2 * e1)
            for i in range(self.per):
                if not self.alive[l][i]:
                    continue
                ac = rot + (i + 0.5 + l * 0.5) * self.slot
                cv.poly([(self.cx + math.cos(ac - h0) * e0, self.cy + math.sin(ac - h0) * e0),
                         (self.cx + math.cos(ac + h0) * e0, self.cy + math.sin(ac + h0) * e0),
                         (self.cx + math.cos(ac + h1) * e1, self.cy + math.sin(ac + h1) * e1),
                         (self.cx + math.cos(ac - h1) * e1, self.cy + math.sin(ac - h1) * e1)],
                        self.brick_color(l, i))
        hl = self.dep / 2
        for (t0, x, y, vx, vy, ang, spin, c, w) in self.fall:
            tau = self.t - t0
            px, py = x + vx * tau, y + vy * tau + 0.5 * self.gf * tau * tau
            if py > self.H + 2 * hl:
                continue
            an = ang + spin * tau
            ux, uy = math.cos(an), math.sin(an)
            wx, wy = -uy * w / 2, ux * w / 2
            cv.poly([(px - ux * hl - wx, py - uy * hl - wy), (px + ux * hl - wx, py + uy * hl - wy),
                     (px + ux * hl + wx, py + uy * hl + wy), (px - ux * hl + wx, py - uy * hl + wy)], dim(c, 0.55))
        for b in self.balls:
            c = self.col(b[4])
            cv.circle(b[0], b[1], self.br, c)
            cv.circle(b[0], b[1], self.br * 0.5, mix(c, WHITE, 0.6))
        self.fx.draw(cv, self.t)


class HexSpiral(Spiral):
    META = {
        "id": "hexspiral", "fill": "turns", "name": "Спираль с сотами", "accent": "#2EE6C9",
        "description": "Вращающаяся спираль вкручивает шары внутрь. Они ломают соты в жёлобе и добираются "
                       "до кристалла в центре — он разлетается.",
        "params": [
            rng_("turns", "Витков", 2, 6, 1, 4, rand=[3, 5]),
            rng_("inner", "Радиус центра", 30, 140, 1, 55, rand=[45, 80]),
            rng_("groove", "Ширина жёлоба", 40, 120, 1, 80, rand=[60, 100]),
            rng_("spin", "Вращение, °/с", 10, 240, 5, 90, rand=[60, 140]),
            rng_("balls", "Шаров", 1, 10, 1, 2, rand=[1, 4]),
            rng_("ball", "Размер шара", 6, 26, 1, 15, rand=[11, 19]),
            rng_("hex", "Размер соты", 4, 14, 1, 8, rand=[6, 10]),
            rng_("gravity", "Гравитация", 300, 3000, 10, 1400, rand=[900, 1900]),
            rng_("thick", "Толщина стенки", 2, 12, 1, 5, rand=[3, 7]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.turns = int(p["turns"])
        self.br = p["ball"] * s
        self.th = p["thick"] * s
        r0, b = p["inner"] * s, max(p["groove"] * s, 2.6 * self.br + self.th)
        lim = min(self.W, self.H) / 2 - 14 * s
        if r0 + b * self.turns > lim:
            k = lim / (r0 + b * self.turns)
            r0, b = r0 * k, b * k
        self.r0, self.b = r0, b
        self.br = min(self.br, (b - self.th) / 2.6)
        self.Ro = r0 + b * self.turns
        self.rot = r.random() * TAU
        self.g = p["gravity"] * s
        self.w = math.radians(p["spin"])
        hc = self.hc = max(1.5, min(p["hex"] * s, (b - self.th) / 4))
        room = self.th / 2 + hc * 0.85
        sx, sy = math.sqrt(3) * hc, 1.5 * hc
        J, I = int(math.ceil(self.Ro / sy)), int(math.ceil(self.Ro / sx)) + 1
        cells = []
        for j in range(-J, J + 1):
            for i in range(-I, I + 1):
                x, y = i * sx + (j % 2) * sx / 2, j * sy
                lt = (math.atan2(y, x) % TAU) / TAU
                u = (_len(x, y) - r0) / b - lt
                k = math.floor(u)
                fr = u - k
                if 0 <= k and k + lt < self.turns - 1.5 and fr * b > room and (1 - fr) * b > room:
                    cells.append((x, y))
        self.cl = np.array(cells, np.float64).reshape(-1, 2)
        self.calive = np.ones(len(cells), bool)
        self.hs = 2 * hc
        self.buckets = {}
        for q, (x, y) in enumerate(cells):
            self.buckets.setdefault((int(math.floor(x / self.hs)), int(math.floor(y / self.hs))), []).append(q)
        self.broken = 0
        pts = []
        nb = int(p["balls"])
        for _ in range(nb * 80):
            if len(pts) >= nb:
                break
            a = r.random() * TAU
            lt = ((a - self.rot) % TAU) / TAU
            if not 0.55 <= lt <= 0.95:   # the free half turn before the cells: groove turns-2, its outer half
                continue
            rin = r0 + b * (self.turns - 2 + lt)
            rm = self.th / 2 + self.br * 1.05
            d = rin + rm + (b - 2 * rm) * r.random()
            x, y = self.cx + math.cos(a) * d, self.cy + math.sin(a) * d
            if any((x - q[0]) ** 2 + (y - q[1]) ** 2 < (2.1 * self.br) ** 2 for q in pts):
                continue
            pts.append((x, y))
        self.total = len(pts)
        self.pos = np.array(pts, np.float64).reshape(-1, 2)
        self.vel = np.zeros_like(self.pos)
        self.ci = np.zeros(len(pts), int)
        self.collected = 0
        self.deep = 0.0
        self.L0 = self.turns - 1.05    # how far along the groove the balls start at most (0 is the centre)
        self.gem_hit = -9.0

    def progress(self):
        return 1.0 if self.done else self.deep

    def step(self, dt):
        if len(self.pos) == 0:
            return
        w = self.w * clamp(self.ease, 0.4, 3.0)
        self.rot += w * dt
        self.vel[:, 1] += self.g * dt
        self.pos += self.vel * dt
        self.pairs()
        self.cells_hit(w)
        dx, dy = self.pos[:, 0] - self.cx, self.pos[:, 1] - self.cy
        d = np.hypot(dx, dy) + 1e-9
        phi = np.arctan2(dy, dx)
        th_b = (phi - self.rot) % TAU
        u = (d - self.r0) / self.b - th_b / TAU
        k = np.floor(u)
        along = k + th_b / TAU    # how far along the groove, from the centre (0) to the mouth (turns)
        self.deep = max(self.deep, clamp(1.0 - float(along.min()) / self.L0, 0.0, 0.999))
        gone = k < 0
        if gone.any():
            for i in np.nonzero(gone)[0]:
                self.burst(self.pos[i, 0], self.pos[i, 1], 10, 300 * self.s, WHITE, 0.6, 3 * self.s)
                self.collected += 1
                self.gem_hit = self.t
                self.emit("pop", 0.8)
            keep = ~gone
            self.pos, self.vel, self.ci = self.pos[keep], self.vel[keep], self.ci[keep]
            dx, dy, d, phi, th_b, k = dx[keep], dy[keep], d[keep], phi[keep], th_b[keep], k[keep]
            if not self.done:
                self.climax()
            if len(self.pos) == 0:
                return
        self.walls(w, dx, dy, d, phi, th_b, k)

    def cells_hit(self, w):
        cr, sr = math.cos(self.rot), math.sin(self.rot)
        reach = self.br * 1.5 + self.hc * 0.85    # the ball gnaws a passage a little wider than itself
        hs = self.hs
        tick = False
        for bi in range(len(self.pos)):
            x, y = float(self.pos[bi, 0]), float(self.pos[bi, 1])
            dx, dy = x - self.cx, y - self.cy
            lx, ly = dx * cr + dy * sr, -dx * sr + dy * cr
            best, bd = -1, reach * reach
            for gy in range(int(math.floor((ly - reach) / hs)), int(math.floor((ly + reach) / hs)) + 1):
                for gx in range(int(math.floor((lx - reach) / hs)), int(math.floor((lx + reach) / hs)) + 1):
                    for q in self.buckets.get((gx, gy), ()):
                        if not self.calive[q]:
                            continue
                        d2 = (lx - self.cl[q, 0]) ** 2 + (ly - self.cl[q, 1]) ** 2
                        if d2 >= reach * reach:
                            continue
                        self.calive[q] = False
                        self.broken += 1
                        wx = self.cx + self.cl[q, 0] * cr - self.cl[q, 1] * sr
                        wy = self.cy + self.cl[q, 0] * sr + self.cl[q, 1] * cr
                        self.burst(wx, wy, 1, 160 * self.s, dim(self.cell_color(), 0.9), 0.7, self.hc * 0.5, 0, 0.0, TAU,
                                   -w * (wy - self.cy), w * (wx - self.cx))
                        if d2 < bd:
                            best, bd = q, d2
            if best < 0:
                continue
            tick = True
            self.vel[bi] *= 0.97    # the cells crumble under the ball: they only slow it a little
        if tick and self.steps % 3 == 0:
            self.emit("tick", 0.35)

    def force_finish(self):
        self.climax()

    def on_climax(self):
        s = self.s
        self.burst(self.cx, self.cy, 70, 900 * s, self.col(2), 1.6, 12 * s, 2)
        self.burst(self.cx, self.cy, 40, 700 * s, WHITE, 1.2, 4 * s)
        cr, sr = math.cos(self.rot), math.sin(self.rot)
        idx = np.nonzero(self.calive)[0]
        for q in idx[::2]:
            wx = self.cx + self.cl[q, 0] * cr - self.cl[q, 1] * sr
            wy = self.cy + self.cl[q, 0] * sr + self.cl[q, 1] * cr
            self.burst(wx, wy, 1, 380 * s, dim(self.cell_color(), 0.9), 1.1, self.hc * 0.6)
        self.calive[:] = False
        self.broken = len(self.calive)
        self.emit("break", 1.0)

    def draw(self, cv):
        s = self.s
        n = 48 * self.turns
        pts = []
        for i in range(n + 1):
            th = TAU * self.turns * i / n
            rr = self.r0 + self.b * th / TAU
            a = th + self.rot
            pts.append((self.cx + math.cos(a) * rr, self.cy + math.sin(a) * rr))
        cv.poly(pts, self.col(1), fill=False, th=self.th, closed=False)
        cv.circle(self.cx, self.cy, self.Ro, dim(self.col(1), 0.3), max(1.0, self.th * 0.6))
        if self.calive.any():
            cr, sr = math.cos(self.rot), math.sin(self.rot)
            L = self.cl[self.calive]
            wx = self.cx + L[:, 0] * cr - L[:, 1] * sr
            wy = self.cy + L[:, 0] * sr + L[:, 1] * cr
            ang = self.rot - math.pi / 2 + np.arange(6) * math.pi / 3
            ox, oy = np.cos(ang) * self.hc * 0.9, np.sin(ang) * self.hc * 0.9
            hexes = np.stack([wx[:, None] + ox[None, :], wy[:, None] + oy[None, :]], -1)
            hc = self.cell_color()
            cv.polys(hexes, dim(hc, 0.13))
            cv.polys(hexes, dim(hc, 0.42), fill=False, th=max(1.0, 1.2 * s))
        if not self.done:
            self.draw_gem(cv)
        for x, y in self.pos:
            cv.circle(x, y, self.br, WHITE)
        self.fx.draw(cv, self.t)

    def cell_color(self):
        return mix(self.col(1), (40, 90, 200), 0.45)

    def draw_gem(self, cv):
        gr = min(self.r0 * 0.7, 34 * self.s)
        ga = self.t * 1.3
        top, bot = (self.cx, self.cy - gr), (self.cx, self.cy + gr)
        eq = [(self.cx + math.cos(ga + q * math.pi / 2) * gr * 0.75, self.cy + math.sin(ga + q * math.pi / 2) * gr * 0.3)
              for q in range(4)]
        flash = self.t - self.gem_hit < 0.15
        faces = []
        for q in range(4):
            mid = ga + (q + 0.5) * math.pi / 2
            faces.append((math.sin(mid), q))
        faces.sort()
        for depth, q in faces:
            c = self.col(2 + q)
            k = 0.45 + 0.4 * (depth + 1) / 2
            if flash:
                c = mix(c, WHITE, 0.7)
            a, b = eq[q], eq[(q + 1) % 4]
            cv.poly([top, a, b], dim(c, k + 0.15))
            cv.poly([bot, a, b], dim(c, k))
