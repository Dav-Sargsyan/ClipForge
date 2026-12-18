"""The crisp scenes: pure black, thin lines, one accent. Glass chipped off by a ball, a ring of bricks, a spiral of
honeycomb cells, a tunnel of lines and a blade that grinds its way out of a spiral.

They run by the clock (part(): 0 at the start, 1 at the climax), so the finale always comes on time.
Twins in ui/retention/retention.js: keep the random calls and the arithmetic in the same order. q() rounds what came
out of sin and cos, whose last bits differ between Python and JS."""
import math

import numpy as np

from . import icons
from .base import TAU, WHITE, Debris, Scene, clamp, dim, mix
from .duel import q
from .params import CLEAN, bool_, rng_


class Timed(Scene):
    def part(self):
        return self.t / self.D

    def progress(self):
        return min(1.0, self.part())

    def clock(self):
        self.D = self.deadline if self.deadline else 40.0


# ---------------------------------------------------------------- the glass

class Erode(Timed):
    META = {
        "id": "erode", "name": "Откол", "accent": "#2FD9C0",
        "description": "Красный шар откалывает осколки стекла. Внутри спрятаны множители: открыл x5, и шаров стало пять.",
        "style": dict(CLEAN, glow=0.12), "look": {"palette": "glass"},
        "params": [
            rng_("mass", "Сколько стекла", 0.3, 0.8, 0.05, 0.5, rand=[0.45, 0.6]),
            rng_("arcs", "Полуколец", 0, 7, 1, 5, rand=[4, 6]),
            rng_("tokens", "Множителей", 0, 6, 1, 4, rand=[3, 5]),
            rng_("maxmul", "Самый большой множитель", 2, 9, 1, 5, rand=[4, 7]),
            rng_("speed", "Скорость шара", 300, 2000, 10, 1150, rand=[1000, 1350]),
            rng_("ball", "Размер шара", 10, 30, 1, 17, rand=[15, 20]),
            rng_("bite", "Откол за удар", 10, 80, 1, 34, rand=[26, 46]),
        ],
    }
    MAX_BALLS = 24
    ROWS = 96
    DISCS = [(111, 232, 154), (240, 214, 150), (120, 196, 240), (214, 120, 232), (240, 130, 130)]

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.clock()
        self.fx = Debris(620 * s)
        self.Ra = min(self.W, self.H) / 2 - 26 * s
        self.th = 3 * s
        self.br = p["ball"] * s
        n = self.ROWS
        self.rh = 2 * self.Ra / n
        cut = self.Ra * (1 - 2 * p["mass"])
        self.ry = [-self.Ra + (j + 0.5) * self.rh for j in range(n)]
        self.half = [math.sqrt(max(0.0, self.Ra * self.Ra - y * y)) for y in self.ry]
        self.edge = [min(h, max(cut, -h)) for h in self.half]
        self.left = self.total = sum(self.half[j] - self.edge[j] for j in range(n))
        k = int(p["arcs"])
        self.arcs = [self.Ra * (0.16 + 0.72 * (j + 1) / (k + 0.5)) for j in range(k)]
        self.arcs = [a for a in self.arcs if a < self.Ra - 3 * self.br]
        self.tr = 22 * s
        self.tokens = []
        for i in range(int(p["tokens"])):
            m = r.randint(2, int(p["maxmul"]))
            if i < 3:      # on the edge of the glass: one above, two at the foot between the arcs
                x, y = cut - 8 * s, self.Ra * (-0.42, 0.76, 0.2)[i]
            else:
                x, y = self.Ra * (0.12 + 0.5 * r.random()), self.Ra * (0.55 * r.random() - 0.3)
            if any((x - o[0]) ** 2 + (y - o[1]) ** 2 < (2.3 * self.tr) ** 2 for o in self.tokens):
                y = y - self.Ra * 0.3
            self.tokens.append([x, y, m, -9.0])
        self.v0 = p["speed"] * s
        self.balls = []
        self.add(-self.Ra * 0.55, -self.Ra * 0.45)

    def add(self, x, y):
        a = self.rng.random() * TAU
        self.balls.append([x, y, q(math.cos(a)) * self.v0, q(math.sin(a)) * self.v0])

    def step(self, dt):
        u = self.part()
        if self.done:
            for b in self.balls:
                self.move(b, dt)
            return
        for b in list(self.balls):
            self.move(b, dt)
            self.glass(b, u)
            self.token(b)
        if u >= 1.0 or self.left <= self.total * 0.004:
            self.climax()

    def move(self, b, dt):
        b[0] += b[2] * dt
        b[1] += b[3] * dt
        lim = self.Ra - self.br - self.th / 2
        d = math.sqrt(b[0] * b[0] + b[1] * b[1])
        if d > lim:
            nx, ny = b[0] / d, b[1] / d
            b[0], b[1] = nx * lim, ny * lim
            vn = b[2] * nx + b[3] * ny
            if vn > 0:
                self.turn(b, nx, ny, vn)
                self.emit("bounce", 0.4)
        half = self.br + self.th / 2
        for R in self.arcs:
            if b[1] < 0:        # the arcs are lower halves: their ends are round caps
                for ex in (-R, R):
                    ox, oy = b[0] - ex, b[1]
                    dd = math.sqrt(ox * ox + oy * oy)
                    if 1e-9 < dd < half:
                        nx, ny = ox / dd, oy / dd
                        b[0], b[1] = ex + nx * half, ny * half
                        vn = b[2] * nx + b[3] * ny
                        if vn < 0:
                            self.turn(b, nx, ny, vn)
                continue
            d = math.sqrt(b[0] * b[0] + b[1] * b[1])
            if d < 1e-9 or abs(d - R) >= half:
                continue
            nx, ny = b[0] / d, b[1] / d
            inside = d < R
            to = R - half if inside else R + half
            b[0], b[1] = nx * to, ny * to
            vn = b[2] * nx + b[3] * ny
            if (inside and vn > 0) or (not inside and vn < 0):
                self.turn(b, nx, ny, vn)

    def turn(self, b, nx, ny, vn):
        """Off a surface, with a slight random turn and always at the same speed."""
        vx, vy = b[2] - 2 * vn * nx, b[3] - 2 * vn * ny
        t = (self.rng.random() - 0.5) * 0.24
        vx, vy = vx - vy * t, vy + vx * t
        k = self.v0 / (math.sqrt(vx * vx + vy * vy) or 1e-9)
        b[2], b[3] = vx * k, vy * k

    def glass(self, b, u):
        n, br = self.ROWS, self.br
        j0 = max(0, int(math.floor((b[1] - br + self.Ra) / self.rh)))
        j1 = min(n - 1, int(math.floor((b[1] + br + self.Ra) / self.rh)))
        pen, at = 0.0, -1
        for j in range(j0, j1 + 1):
            dy = self.ry[j] - b[1]
            if self.half[j] - self.edge[j] < 0.5 or dy * dy >= br * br:
                continue
            o = b[0] + math.sqrt(br * br - dy * dy) - self.edge[j]
            if o > pen:
                pen, at = o, j
        if at < 0:
            return
        slope = clamp((self.edge[min(n - 1, at + 2)] - self.edge[max(0, at - 2)]) / (4 * self.rh), -1.2, 1.2)
        k = math.sqrt(1 + slope * slope)
        nx, ny = -1 / k, slope / k
        b[0] -= min(pen, 2 * br)
        vn = b[2] * nx + b[3] * ny
        if vn < 0:
            self.turn(b, nx, ny, vn)
        self.bite(at, u)
        self.emit("tick", 0.5)

    def bite(self, at, u):
        """A jagged piece comes off; how deep depends on how far the glass is from where it should be by now."""
        r, n, s = self.rng, self.ROWS, self.s
        gone = 1 - self.left / self.total
        deep = self.p["bite"] * s * clamp(1 + 9 * (u - gone), 0.12, 4.0)
        w = 5
        for d in range(-w, w + 1):
            f = r.random()
            j = at + d
            if not 0 <= j < n:
                continue
            e = min(self.half[j], self.edge[j] + deep * (1 - abs(d) / (w + 1)) * (0.25 + 1.5 * f))
            self.left -= e - self.edge[j]
            self.edge[j] = e
        x, y = self.cx + self.edge[at], self.cy + self.ry[at]
        c = mix(self.col(0), (190, 222, 235), 0.7)
        for _ in range(4):
            self.fx.add(self.t, x - 14 * s * r.random(), y + (r.random() - 0.5) * 60 * s, -(60 + 300 * r.random()) * s,
                        (r.random() - 0.65) * 360 * s, 1.1 + 0.9 * r.random(), (9 + 12 * r.random()) * s, dim(c, 0.75), 2,
                        r.random() * TAU, (r.random() - 0.5) * 12)

    def token(self, b):
        for tk in self.tokens:
            if self.t < tk[3]:
                continue
            dx, dy = b[0] - tk[0], b[1] - tk[1]
            if dx * dx + dy * dy >= (self.br + self.tr) ** 2:
                continue
            tk[3] = 1e9
            self.burst(self.cx + tk[0], self.cy + tk[1], 14, 320 * self.s, self.DISCS[tk[2] % 5], 0.7, 3 * self.s)
            self.emit("pop", 0.9)
            for _ in range(min(tk[2] - 1, self.MAX_BALLS - len(self.balls))):
                self.add(tk[0], tk[1])

    def on_climax(self):
        r, s = self.rng, self.s
        c = mix(self.col(0), (190, 222, 235), 0.7)
        for j in range(0, self.ROWS, 2):
            w = self.half[j] - self.edge[j]
            if w < 1:
                continue
            for _ in range(1 + int(w / (70 * s))):
                self.fx.add(self.t, self.cx + self.edge[j] + w * r.random(), self.cy + self.ry[j], (r.random() - 0.4) * 500 * s,
                            (r.random() - 0.7) * 600 * s, 1.2 + r.random(), (14 + 20 * r.random()) * s, dim(c, 0.7), 2,
                            r.random() * TAU, (r.random() - 0.5) * 10)
        self.edge = list(self.half)
        self.left = 0.0
        self.emit("break", 1.0)

    def draw(self, cv):
        s, cx, cy, line = self.s, self.cx, self.cy, self.col(0)
        n, run = self.ROWS, []
        fill, lit = dim(self.col(2), 0.8), mix(line, WHITE, 0.45)
        for j in range(n + 1):
            if j < n and self.half[j] - self.edge[j] > 1.0:
                run.append(j)
                continue
            if len(run) > 1:
                left = [(cx + self.edge[i], cy + self.ry[i]) for i in run]
                cv.poly(left + [(cx + self.half[i], cy + self.ry[i]) for i in reversed(run)], fill)
                if run[0] > 0:
                    left.insert(0, (cx + self.half[run[0]], cy + self.ry[run[0]]))
                if run[-1] < n - 1:
                    left.append((cx + self.half[run[-1]], cy + self.ry[run[-1]]))
                cv.poly(left, lit, fill=False, th=2.2 * s, closed=False)
            run = []
        for R in self.arcs:
            cv.arc(cx, cy, R, 0.0, math.pi, dim(line, 0.85), self.th)
        cv.circle(cx, cy, self.Ra, line, self.th)
        cv.poly([(cx - 13 * s, cy - self.Ra - 4 * s), (cx + 13 * s, cy - self.Ra - 4 * s), (cx, cy - self.Ra + 17 * s)], WHITE)
        for tk in self.tokens:
            if self.t >= tk[3]:
                c = self.DISCS[tk[2] % 5]
                cv.circle(cx + tk[0], cy + tk[1], self.tr, c)
                cv.circle(cx + tk[0], cy + tk[1], self.tr, dim(c, 0.6), 2.5 * s)
                cv.text("x%d" % tk[2], cx + tk[0], cy + tk[1], self.tr * 0.62, (24, 28, 34))
        self.fx.draw(cv, self.t)
        for b in self.balls:
            cv.ball(cx + b[0], cy + b[1], self.br, self.col(1))


# ---------------------------------------------------------------- the bricks

class Bricks(Timed):
    META = {
        "id": "bricks", "name": "Кирпичное кольцо", "accent": "#E8ECF2",
        "description": "Каждый удар выдвигает кирпич наружу, он сереет и еле держится. Выпадет один, и шар вырвется.",
        "style": dict(CLEAN, background="city", bg_color="#151517", glow=0.12), "look": {"palette": "rainbow"},
        "params": [
            rng_("per", "Кирпичей", 40, 120, 1, 84, rand=[72, 96]),
            rng_("radius", "Радиус кольца", 200, 360, 5, 335, rand=[320, 345]),
            rng_("depth", "Длина кирпича", 30, 90, 1, 66, rand=[56, 72]),
            rng_("speed", "Скорость шара", 300, 1600, 10, 900, rand=[780, 1050]),
            rng_("ball", "Размер шара", 8, 28, 1, 14, rand=[12, 16]),
            rng_("gravity", "Гравитация", 0, 1600, 10, 800, rand=[500, 1000]),
            bool_("moon", "Луна внутри", True, rand=False),
        ],
    }
    LEVELS = 5

    def setup(self):
        p, s = self.p, self.s
        self.clock()
        self.fx = Debris(700 * s)
        self.n = int(p["per"])
        self.depth = p["depth"] * s
        self.stp = 19 * s
        self.Ri = min(p["radius"] * s, min(self.W, self.H) / 2 - self.depth - self.LEVELS * self.stp + 40 * s)
        self.lv = [0] * self.n
        self.show = [0.0] * self.n
        self.br = p["ball"] * s
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        self.moon = (0.0, -self.Ri * 0.46, 25 * s) if p["moon"] else None
        a = (0.5 + (self.rng.random() - 0.5) * 0.5) * math.pi
        self.b = [0.0, 0.0, q(math.cos(a)) * self.v0, q(math.sin(a)) * self.v0]
        self.ci = 0
        self.tail = []
        self.out = None

    def step(self, dt):
        b = self.b
        for i in range(self.n):
            self.show[i] += (self.lv[i] - self.show[i]) * min(1.0, dt * 16)
        b[3] += self.g * dt
        b[0] += b[2] * dt
        b[1] += b[3] * dt
        if self.steps % 2 == 0:
            self.tail.append((b[0], b[1]))
            if len(self.tail) > 11:
                self.tail.pop(0)
        if self.done:
            return
        if self.part() >= 1.0:
            self.climax()
            return
        if self.moon:
            mx, my, mr = self.moon
            dx, dy = b[0] - mx, b[1] - my
            d = math.sqrt(dx * dx + dy * dy)
            if 1e-9 < d < mr + self.br:
                nx, ny = dx / d, dy / d
                b[0], b[1] = mx + nx * (mr + self.br), my + ny * (mr + self.br)
                if b[2] * nx + b[3] * ny < 0:
                    self.kick(-nx, -ny)
                    self.emit("bounce", 0.4)
        d = math.sqrt(b[0] * b[0] + b[1] * b[1])
        if d + self.br < self.Ri:
            return
        i = int(math.floor(math.atan2(b[1], b[0]) / TAU * self.n + 0.5)) % self.n
        lim = self.Ri + self.lv[i] * self.stp - self.br
        if d > lim:
            nx, ny = b[0] / d, b[1] / d
            if self.part() > 0.965:      # this one falls out
                self.out = i
                self.climax()
                return
            b[0], b[1] = nx * lim, ny * lim
            if b[2] * nx + b[3] * ny > 0:
                self.kick(nx, ny)
                self.push(i)

    def kick(self, nx, ny):
        """Back from a wall whose normal is (nx, ny), with a random turn."""
        b = self.b
        vn = b[2] * nx + b[3] * ny
        vx, vy = b[2] - 2 * vn * nx, b[3] - 2 * vn * ny
        t = (self.rng.random() - 0.5) * 0.7
        vx, vy = vx - vy * t, vy + vx * t
        if vx * nx + vy * ny > -0.35 * self.v0:
            k = -0.35 * self.v0 - (vx * nx + vy * ny)
            vx, vy = vx + nx * k, vy + ny * k
        k = self.v0 * (0.95 + 0.25 * self.rng.random()) / math.sqrt(vx * vx + vy * vy)
        b[2], b[3] = vx * k, vy * k

    def push(self, i):
        cap = min(self.LEVELS, 1 + int(self.part() * self.LEVELS))
        for d in (0, -1, 1, -2, 2):
            f = self.rng.random()
            j = (i + d) % self.n
            if d == 0 or f < (0.45 if abs(d) == 1 else 0.2):
                self.lv[j] = min(cap, self.lv[j] + 1)
        self.ci += 1
        self.emit("bounce", 0.6)

    def on_climax(self):
        self.boom = self.t
        self.fly = [(0.5 + self.rng.random(), (self.rng.random() - 0.5) * 7) for _ in range(self.n)]
        k = 1.5 * self.v0 / (math.sqrt(self.b[2] ** 2 + self.b[3] ** 2) or 1e-9)
        self.b[2], self.b[3] = self.b[2] * k, self.b[3] * k
        self.emit("break", 1.0)

    def draw(self, cv):
        s, cx, cy = self.s, self.cx, self.cy
        if self.moon:
            mx, my, mr = self.moon
            cv.circle(cx + mx, cy + my, mr * 1.5, (16, 16, 17))
            cv.circle(cx + mx, cy + my, mr, (196, 196, 198))
        hw = math.pi * self.Ri / self.n * 0.78
        for i in range(self.n):
            a = i * TAU / self.n
            ux, uy = math.cos(a), math.sin(a)
            r0 = self.Ri + self.show[i] * self.stp
            ox, oy, sp = 0.0, 0.0, 0.0
            if self.done:
                tau = self.t - self.boom
                k, w = self.fly[i]
                ox, oy, sp = ux * k * 520 * s * tau, uy * k * 520 * s * tau + 420 * s * tau * tau, w * tau
            mx, my = cx + ux * (r0 + self.depth / 2) + ox, cy + uy * (r0 + self.depth / 2) + oy
            c, e = math.cos(a + sp), math.sin(a + sp)
            hx, hy = c * self.depth / 2, e * self.depth / 2
            wx, wy = -e * hw, c * hw
            pts = [(mx - hx - wx, my - hy - wy), (mx + hx - wx, my + hy - wy), (mx + hx + wx, my + hy + wy), (mx - hx + wx, my - hy + wy)]
            k = clamp(self.show[i] / self.LEVELS, 0.0, 1.0)
            cv.poly(pts, mix((240, 240, 242), (24, 24, 25), math.sqrt(k)))
            if k > 0.1:
                cv.poly(pts, (150, 150, 152), fill=False, th=1.6 * s)
        c, n = self.col(self.ci), len(self.tail)
        for i in range(1, n):
            (x0, y0), (x1, y1) = self.tail[i - 1], self.tail[i]
            cv.line(cx + x0, cy + y0, cx + x1, cy + y1, dim(c, 0.6 * (i / n) ** 1.6), self.br * 2 * (0.35 + 0.6 * i / n))
        cv.ball(cx + self.b[0], cy + self.b[1], self.br, c)


# ---------------------------------------------------------------- the spirals

class Groove(Timed):
    """A still open spiral. A place in its groove is an angle from the centre: psi = 2π · turns at the mouth."""

    def spiral(self, r0, groove, turns):
        lim = min(self.W, self.H) / 2 - 14 * self.s
        self.turns = turns
        k = min(1.25, lim / (r0 + groove * turns))
        self.r0, self.gb = r0 * k, groove * k

    def mid(self, psi):
        """The middle of the groove at psi."""
        r = self.r0 + self.gb * (psi / TAU + 0.5 - 1.0) if psi > 0 else self.r0 * 0.4
        return max(0.0, r)

    def place(self, psi, off=0.0):
        r = self.mid(psi) + off
        return self.cx + math.cos(psi) * r, self.cy + math.sin(psi) * r

    def line_pts(self):
        n = 56 * int(math.ceil(self.turns))
        return [(self.cx + math.cos(TAU * self.turns * i / n) * (self.r0 + self.gb * self.turns * i / n),
                 self.cy + math.sin(TAU * self.turns * i / n) * (self.r0 + self.gb * self.turns * i / n)) for i in range(n + 1)]


class HexSpiral(Groove):
    META = {
        "id": "hexspiral", "name": "Спираль с сотами", "accent": "#2FD9C0",
        "description": "Большой шар раз за разом бьёт в соты и пробивается по спирали к кристаллу в центре.",
        "style": dict(CLEAN, glow=0.12), "look": {"palette": "glass"},
        "params": [
            rng_("turns", "Витков", 3, 7, 1, 5, rand=[4, 5]),
            rng_("hex", "Размер соты", 7, 18, 1, 11, rand=[10, 13]),
            rng_("ball", "Размер шара", 14, 34, 1, 28, rand=[25, 31]),
            rng_("speed", "Скорость шара", 300, 2000, 10, 950, rand=[800, 1150]),
            rng_("thick", "Толщина линии", 2, 8, 1, 4, rand=[3, 5]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.clock()
        self.fx = Debris(420 * s)
        self.spiral(26 * s, 88 * s, int(p["turns"]))
        self.br = min(p["ball"] * s, self.gb * 0.4)
        self.v = p["speed"] * s
        hc = self.hc = p["hex"] * s
        sx, sy = math.sqrt(3) * hc, 1.5 * hc
        lim = self.r0 + self.gb * self.turns
        J, I = int(math.ceil(lim / sy)), int(math.ceil(lim / sx)) + 1
        self.cells = []      # x, y, how far along the groove
        self.F0 = TAU * (self.turns - 0.9)
        for j in range(-J, J + 1):
            for i in range(-I, I + 1):
                x, y = i * sx + (j % 2) * sx / 2, j * sy
                a = math.atan2(y, x) % TAU
                d = math.sqrt(x * x + y * y)
                u = (d - self.r0) / self.gb - a / TAU + 1
                k = math.floor(u)
                if k < 0 or d < self.r0 * 1.5 or (u - k) * self.gb < hc * 0.8 or (1 - u + k) * self.gb < hc * 0.8:
                    continue
                at = a + k * TAU
                if at < self.F0:
                    self.cells.append((x, y, at + (r.random() - 0.5) * 0.3))
        self.F = self.F0
        self.psi = TAU * self.turns - 0.5
        self.vs = -1.0      # share of the full speed, negative: towards the centre
        self.hits = 0
        self.flash = -9.0

    def front(self):
        return self.F0 * (1 - min(1.0, self.part() * 1.02))

    def step(self, dt):
        if self.done:
            return
        self.vs = max(-1.0, self.vs - 2.4 * dt)      # something pulls the ball to the centre
        rr = max(self.mid(self.psi), 30 * self.s)
        self.psi += self.vs * self.v / rr * dt
        if self.part() >= 1.0:
            self.climax()
            return
        stop = self.F + self.br / rr
        if self.psi < stop and self.vs < 0:
            self.psi = stop
            self.vs = 0.42 + 0.3 * self.rng.random()
            self.eat(min(self.F - 0.06, self.front() - 0.1 * self.rng.random()))
        self.psi = min(self.psi, TAU * self.turns - 0.2)

    def eat(self, to):
        keep = []
        s, r = self.s, self.rng
        for c in self.cells:
            if c[2] < to:
                keep.append(c)
                continue
            a, v = r.random() * TAU, (60 + 260 * r.random()) * s
            self.fx.add(self.t, self.cx + c[0], self.cy + c[1], math.cos(a) * v, math.sin(a) * v, 0.6 + 0.8 * r.random(),
                        self.hc * 0.3, (96, 132, 148), 0)
        self.cells = keep
        self.F = to
        self.hits += 1
        self.emit("bounce", 0.6)

    def on_climax(self):
        self.eat(-9.0)
        self.burst(self.cx, self.cy, 46, 620 * self.s, self.col(0), 1.6, 15 * self.s, 2)
        self.burst(self.cx, self.cy, 26, 520 * self.s, WHITE, 1.2, 3 * self.s)
        self.emit("break", 1.0)

    def draw(self, cv):
        s = self.s
        if self.cells:
            ang = -math.pi / 2 + np.arange(6) * math.pi / 3
            L = np.array([(c[0], c[1]) for c in self.cells])
            hexes = np.stack([self.cx + L[:, 0:1] + np.cos(ang)[None, :] * self.hc * 0.88,
                              self.cy + L[:, 1:2] + np.sin(ang)[None, :] * self.hc * 0.88], -1)
            cv.polys(hexes, (21, 41, 52))
            cv.polys(hexes, (54, 88, 102), fill=False, th=1.4 * s)
        cv.poly(self.line_pts(), self.col(0), fill=False, th=self.p["thick"] * s, closed=False)
        if not self.done:
            self.gem(cv)
            x, y = self.place(self.psi)
            cv.ball(x, y, self.br, (246, 246, 248))
        self.fx.draw(cv, self.t)

    def gem(self, cv):
        g, a, cx, cy = 21 * self.s, self.t * 1.5, self.cx, self.cy
        eq = [(cx + math.cos(a + i * TAU / 4) * g * 0.8, cy + math.sin(a + i * TAU / 4) * g * 0.3) for i in range(4)]
        faces = sorted((math.sin(a + (i + 0.5) * TAU / 4), i) for i in range(4))
        for depth, i in faces:
            c, k = self.col(3 + (i + self.hits) % 4), 0.5 + 0.22 * (depth + 1)
            cv.poly([(cx, cy - g), eq[i], eq[(i + 1) % 4]], dim(c, k))
            cv.poly([(cx, cy + g), eq[i], eq[(i + 1) % 4]], dim(c, k * 0.75))


class Blade(Groove):
    META = {
        "id": "blade", "name": "Клинок в спирали", "accent": "#E2141A",
        "description": "Красный шар с белым клинком стачивает стекло виток за витком и выбирается наружу.",
        "style": dict(CLEAN, glow=0.12), "look": {"palette": "glass"},
        "params": [
            rng_("turns", "Витков", 3, 6, 1, 4, rand=[4, 5]),
            rng_("ball", "Размер шара", 12, 32, 1, 24, rand=[20, 27]),
            rng_("spin", "Вращение клинка", 1, 10, 0.5, 4, rand=[3, 6]),
            rng_("shards", "Осколков", 1, 10, 1, 4, rand=[3, 6]),
            rng_("thick", "Толщина линии", 2, 8, 1, 4, rand=[3, 5]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.clock()
        self.fx = Debris(300 * s)
        self.spiral(30 * s, 100 * s, int(p["turns"]))
        self.br = min(p["ball"] * s, self.gb * 0.3)
        self.S = 1.1
        self.E = TAU * self.turns - 0.05
        self.F = self.S
        self.facets = []          # cracks in the glass: an angle and how they lean
        a = self.S
        while a < self.E:
            self.facets.append((a, (r.random() - 0.5) * 0.5, 0.6 + 0.4 * r.random()))
            a += 60 * s / max(self.mid(a), 30 * s) * (0.5 + r.random())

    def front(self):
        u = min(1.0, self.part())
        return self.S + (self.E - self.S) * clamp(u ** 0.72 + 0.012 * math.sin(u * 60), 0.0, 1.0)   # now it bites, now it drags

    def step(self, dt):
        if self.done:
            return
        to = self.front()
        bite = 13 * self.s / max(self.mid(self.F), 30 * self.s)
        while to - self.F > bite:
            self.F += bite
            self.grind()
        if self.part() >= 1.0:
            self.climax()

    def grind(self):
        s, r = self.s, self.rng
        if r.random() > 0.55:
            return
        for _ in range(int(self.p["shards"])):
            x, y = self.place(self.F, (r.random() - 0.5) * self.gb * 0.8)
            a, v = r.random() * TAU, (30 + 230 * r.random()) * s
            c = mix(self.col(2), (190, 222, 235), 0.25 + 0.4 * r.random())
            self.fx.add(self.t, x, y, math.cos(a) * v, math.sin(a) * v, 1.4 + 1.6 * r.random(), (10 + 14 * r.random()) * s, c, 2,
                        r.random() * TAU, (r.random() - 0.5) * 8)
        self.emit("tick", 0.4)

    def on_climax(self):
        x, y = self.place(self.E)
        self.burst(x, y, 50, 620 * self.s, mix(self.col(2), WHITE, 0.5), 1.8, 16 * self.s, 2)
        self.burst(x, y, 24, 520 * self.s, WHITE, 1.2, 3 * self.s)
        self.emit("break", 1.0)

    def band(self, a0, a1):
        n = max(2, int(math.ceil((a1 - a0) / 0.09)))
        g = self.gb * 0.46
        outer = [self.place(a0 + (a1 - a0) * i / n, g) for i in range(n + 1)]
        return outer + [self.place(a1 - (a1 - a0) * i / n, -min(g, self.mid(a1 - (a1 - a0) * i / n))) for i in range(n + 1)]

    def draw(self, cv):
        s = self.s
        a, glass = self.F, dim(self.col(2), 0.8)
        while a < self.E - 1e-6:
            b = min(self.E, a + TAU / 2)
            cv.poly(self.band(a, b), glass)
            a = b
        g = self.gb * 0.46
        for at, lean, k in self.facets:
            if at > self.F + 0.1 and at + lean < self.E:
                x0, y0 = self.place(at, g)
                x1, y1 = self.place(at + lean * 60 * s / max(self.mid(at), 30 * s) * 2, -min(g, self.mid(at)))
                cv.line(x0, y0, x1, y1, mix(glass, (120, 168, 190), 0.4 * k), 1.6 * s)
        cv.poly(self.line_pts(), self.col(0), fill=False, th=self.p["thick"] * s, closed=False)
        self.fx.draw(cv, self.t)
        rr = max(self.mid(self.F), 30 * s)
        psi = self.F - self.br * 0.9 / rr
        x, y = self.place(psi, math.sin(self.t * 9) * self.gb * 0.07)
        if self.done:
            return
        w = self.t * self.p["spin"] * 1.6
        R = self.br * 1.75
        pts = []
        for i in range(13):       # a crescent: an outer edge and a shallower inner one
            c = w - 1.15 + 2.3 * i / 12
            pts.append((x + math.cos(c) * R, y + math.sin(c) * R))
        for i in range(13):
            c = w + 1.15 - 2.3 * i / 12
            k = R * (1.0 - 0.42 * math.sin(math.pi * i / 12))
            pts.append((x + math.cos(c) * k, y + math.sin(c) * k))
        cv.poly(pts, (238, 236, 228))
        cv.ball(x, y, self.br, self.col(1))


# ---------------------------------------------------------------- the tunnel

class Tunnel(Timed):
    META = {
        "id": "tunnel", "name": "Тоннель", "accent": "#9B5CFF",
        "description": "Камера летит за значком. Он бьётся о стены из радужных линий и ищет просвет наружу.",
        "style": dict(CLEAN, palette="rainbow", bg_color="#03050C", glow=0.1),
        "params": [
            rng_("size", "Размер зала", 240, 460, 5, 330, rand=[300, 380]),
            rng_("sides", "Углов в начале", 3, 10, 1, 5, rand=[4, 7]),
            rng_("gap", "Просвет, °", 15, 70, 1, 36, rand=[28, 48]),
            rng_("lines", "Линий", 20, 90, 1, 66, rand=[56, 76]),
            rng_("step", "Между линиями", 8, 24, 1, 13, rand=[11, 15]),
            rng_("speed", "Скорость", 300, 1600, 10, 620, rand=[520, 760]),
            rng_("ball", "Размер значка", 18, 60, 1, 34, rand=[30, 38]),
        ],
    }
    N = 120

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.clock()
        self.R = p["size"] * s
        self.br = p["ball"] * s
        self.v = p["speed"] * s
        self.n0 = self.n1 = int(p["sides"])
        self.morph = -9.0
        self.phi = r.random() * TAU
        self.gap = math.radians(p["gap"])
        self.ga = q(r.random() * TAU)
        self.gw = 0.22
        self.hue = r.random()
        self.order = r.shuffle(list(range(len(icons.ICONS))))
        a = self.ga + math.pi + (r.random() - 0.5)
        self.x, self.y = 0.0, 0.0
        self.ux, self.uy = q(math.cos(a)), q(math.sin(a))
        self.hits = 0
        self.free = False
        self.hit_t = -9.0
        self.tail = []

    def gap_at(self, t):
        return self.ga + self.gw * t

    @staticmethod
    def rho(a, n, phi):
        """The wall of a regular polygon as a share of its corner radius."""
        w = TAU / n
        return math.cos(w / 2) / math.cos((a - phi) % w - w / 2)

    def step(self, dt):
        self.x += self.ux * self.v * dt
        self.y += self.uy * self.v * dt
        if self.steps % 2 == 0:
            self.tail.append((self.x, self.y))
            if len(self.tail) > 34:
                self.tail.pop(0)
        d = math.sqrt(self.x * self.x + self.y * self.y)
        if self.free:
            if not self.done and d > self.R:
                self.climax()
            return
        if self.part() >= 1.02 and not self.done:
            self.climax()
        a = math.atan2(self.y, self.x)
        lim = self.R * self.rho(a, self.n1, self.phi) - self.br
        if d <= lim:
            return
        w = TAU / self.n1
        side = self.phi + (math.floor(((a - self.phi) % TAU) / w) + 0.5) * w
        nx, ny = math.cos(side), math.sin(side)
        if self.ux * nx + self.uy * ny <= 0:
            return
        self.x, self.y = q(self.x * lim / d), q(self.y * lim / d)
        self.bounce(nx, ny)

    def bounce(self, nx, ny):
        r = self.rng
        self.hits += 1
        self.hit_t = self.t
        self.emit("bounce", 0.6)
        if self.part() > 0.87:          # the way out
            t = self.t
            for _ in range(3):
                a = self.gap_at(t)
                dx, dy = math.cos(a) * self.R - self.x, math.sin(a) * self.R - self.y
                d = math.sqrt(dx * dx + dy * dy) or 1e-9
                t = self.t + d / self.v
            if dx * nx + dy * ny < -0.08 * d:
                self.ux, self.uy = q(dx / d), q(dy / d)
                self.free = True
                return
        vn = self.ux * nx + self.uy * ny
        base = math.atan2(self.uy - 2 * vn * ny, self.ux - 2 * vn * nx)
        inner = math.atan2(-ny, -nx)
        for i in range(14):
            a = base + (r.random() - 0.5) * (0.3 + 0.25 * i)
            off = (a - inner + math.pi) % TAU - math.pi
            a = inner + clamp(off, -1.15, 1.15)
            ux, uy = math.cos(a), math.sin(a)
            b = self.x * ux + self.y * uy      # where this way meets the wall, about
            L = -b + math.sqrt(max(0.0, b * b - (self.x * self.x + self.y * self.y) + (self.R * 0.95) ** 2))
            ha = math.atan2(self.y + uy * L, self.x + ux * L)
            away = (ha - self.gap_at(self.t + L / self.v) + math.pi) % TAU - math.pi
            if abs(away) > self.gap / 2 + 0.24:
                break
        self.ux, self.uy = q(ux), q(uy)
        if self.hits % 2 == 0 and self.n1 < 22:
            self.n0, self.n1, self.morph = self.n1, self.n1 + 1, self.t
            self.phi = self.phi + 0.1
        self.R += 2.2 * self.s

    def on_climax(self):
        self.emit("break", 1.0)

    def force_finish(self):
        self.climax()

    def draw(self, cv):
        s, p = self.s, self.p
        k = clamp((self.t - self.morph) / 0.22, 0.0, 1.0)
        a0 = self.gap_at(self.t) + self.gap / 2
        span = TAU - self.gap
        ang = [a0 + span * i / self.N for i in range(self.N + 1)]
        w = TAU / self.n1
        c = a0 + (-(a0 - self.phi)) % w      # the corners stay sharp
        while c < a0 + span:
            ang.append(c)
            c += w
        ang.sort()
        rho = [(1 - k) * self.rho(a, self.n0, self.phi) + k * self.rho(a, self.n1, self.phi) if k < 1
               else self.rho(a, self.n1, self.phi) for a in ang]
        ox, oy = self.cx - self.x, self.cy - self.y
        dirs = [(math.cos(a) * g, math.sin(a) * g) for a, g in zip(ang, rho)]
        cv.contours(dirs, ox, oy, self.R, p["step"] * s, int(p["lines"]), self.hue + self.t * 0.03, 2.2 * s)
        n = len(self.tail)
        for i in range(1, n):
            (x0, y0), (x1, y1) = self.tail[i - 1], self.tail[i]
            u = i / n
            cv.line(ox + x0, oy + y0, ox + x1, oy + y1, dim(self.col((1 - u) * 9), 0.75 * u * u), self.br * 1.25)
        pulse = 1.0 + 0.22 * max(0.0, 1 - (self.t - self.hit_t) / 0.2)
        ic = self.order[(self.hits // 3) % len(self.order)]
        cv.emblem(ic, self.cx, self.cy, self.br * pulse)
        low = self.H - 150 * s
        if not cv.icon:
            cv.text(icons.ICONS[ic]["name"].upper(), self.cx, low - 48 * s, 21 * s, WHITE)
        cv.text(str(self.hits), self.cx, low, 44 * s, WHITE)
        cv.text("ОТСКОКОВ", self.cx, low + 44 * s, 13 * s, (150, 154, 166))
