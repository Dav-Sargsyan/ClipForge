"""Scenes after popular satisfying videos: glass rings, strings to the rim, a multiplier rim, a growing ball,
glass multiplier gates. Things crack, break like glass and multiply.

The same scenes live in ui/retention/retention.js (keep the two in step)."""
import math

from .base import TAU, WHITE, Scene, clamp, dim, mix, wrap
from .params import bool_, rng_

RED = (255, 48, 64)


def _widening_rings(n, inner, spacing, widen, limit):
    """Ring radii whose gaps grow outward (room for a growing ball), scaled down to fit `limit`."""
    R, r = [], inner
    for i in range(n):
        R.append(r)
        r += spacing * (1 + widen * i)
    if R[-1] > limit:
        k = limit / R[-1]
        R = [x * k for x in R]
    return R


def _crack(rng, s, th):
    """A crack along a glass ring: a jagged line both ways from the hit, as (angle offset, radius offset) points."""
    pts = []
    for side in (-1, 1):
        a, rr, branch = 0.0, 0.0, [(0.0, 0.0)]
        for _ in range(2 + int(rng.random() * 3)):
            a += side * (0.03 + 0.07 * rng.random())
            rr = clamp(rr + (rng.random() - 0.5) * th * 0.9, -th * 0.6, th * 0.6)
            branch.append((a, rr))
        pts.append(branch)
    return pts


class Glass(Scene):
    META = {
        "id": "glass", "fill": "rings", "name": "Стеклянные кольца", "accent": "#7DF9FF",
        "description": "Шар бьёт стеклянные кольца до трещин и вырывается — кольцо разлетается осколками, "
                       "а шар с каждым кольцом растёт.",
        "params": [
            rng_("rings", "Колец", 3, 16, 1, 7, rand=[5, 10]),
            rng_("inner", "Внутренний радиус", 40, 250, 5, 70, rand=[55, 110]),
            rng_("spacing", "Шаг колец", 16, 80, 1, 34, rand=[26, 46]),
            rng_("widen", "Расширение шага", 0, 0.6, 0.02, 0.18, rand=[0.08, 0.3]),
            rng_("gap", "Щель, °", 0, 90, 1, 30, rand=[18, 46]),
            rng_("spin", "Вращение щели, °/с", 0, 240, 5, 70, rand=[30, 140]),
            rng_("hits", "Ударов до раскола (0 = только щель)", 0, 30, 1, 7, rand=[4, 12]),
            rng_("speed", "Скорость шара", 200, 1600, 10, 640, rand=[450, 900]),
            rng_("accel", "Разгон за кольцо, %", 0, 30, 1, 6, rand=[0, 12]),
            rng_("ball", "Размер шара", 4, 30, 1, 8, rand=[6, 11]),
            rng_("grow", "Рост за кольцо", 0, 16, 0.5, 5, rand=[3, 9]),
            rng_("gravity", "Гравитация", 0, 2000, 10, 300, rand=[0, 900]),
            rng_("thick", "Толщина стекла", 3, 20, 1, 9, rand=[6, 13]),
            bool_("gradient", "Цвет переходит по кольцам", True),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.n = int(p["rings"])
        self.R = _widening_rings(self.n, p["inner"] * s, p["spacing"] * s, p["widen"],
                                 min(self.W, self.H) / 2 - 24 * s)
        self.th = max(2.0, p["thick"] * s)
        self.k = 0
        self.phase = r.random() * TAU
        self.spin = math.radians(p["spin"]) * r.sign()
        self.g = p["gravity"] * s
        self.v0 = p["speed"] * s
        self.v = self.v0
        self.dmg = [0] * self.n
        self.cracks = [[] for _ in range(self.n)]     # per ring: (angle on the ring, crack points)
        a = r.random() * TAU
        r0 = min(p["ball"] * s, self.cap(0))
        self.ball = [self.cx, self.cy, math.cos(a) * self.v0, math.sin(a) * self.v0, r0]
        self.target = r0

    def cap(self, k):
        """The biggest ball that still passes between ring k and the next one."""
        room = (self.R[k + 1] - self.R[k] - self.th) * 0.45 if k + 1 < self.n else self.R[k] * 0.35
        return max(3 * self.s, min(room, self.R[min(k, self.n - 1)] * 0.6))

    def ring_color(self, i):
        if self.p["gradient"] and self.n > 1:
            return mix(self.col(0), self.col(1), i / (self.n - 1))
        return self.col(i)

    def ring_angle(self):
        return self.phase + self.spin * self.t

    def gap(self):
        if self.p["gap"] <= 0:
            return 0.0
        e = self.ease if self.ease >= 0.5 else 0.5 - (0.5 - self.ease) * 3.0
        return clamp(math.radians(self.p["gap"]) * clamp(e, 0.05, 1.6), 0.04, 4.0)

    def need(self):
        h = self.p["hits"]
        return max(1, int(round(h / clamp(self.ease, 0.35, 3.0)))) if h > 0 else 10 ** 9

    def progress(self):
        if self.k >= self.n:
            return 1.0
        part = min(0.9, self.dmg[self.k] / self.need()) if self.p["hits"] > 0 else 0.0
        return (self.k + part) / self.n

    def step(self, dt):
        b = self.ball
        b[4] += (self.target - b[4]) * min(1.0, dt * 6.0)
        before = math.hypot(b[0] - self.cx, b[1] - self.cy)
        b[3] += self.g * dt
        b[0] += b[2] * dt
        b[1] += b[3] * dt
        if self.k < self.n:
            self.collide(before)

    def collide(self, before):
        b = self.ball
        R, th, r = self.R[self.k], self.th, b[4]
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + r < R - th / 2:
            return
        if d - r > R + th / 2:
            self.break_ring()
            return
        gap = self.gap()
        rel = wrap(math.atan2(dy, dx) - self.ring_angle())
        if gap > 0 and abs(rel) < gap / 2 - math.asin(min(1.0, r / R)):
            return
        nx, ny = dx / d, dy / d
        vn = b[2] * nx + b[3] * ny
        if before < R:
            b[0], b[1] = self.cx + nx * (R - th / 2 - r), self.cy + ny * (R - th / 2 - r)
            if vn > 0:
                self.hit(nx, ny, vn, rel)
        else:
            b[0], b[1] = self.cx + nx * (R + th / 2 + r), self.cy + ny * (R + th / 2 + r)
            if vn < 0:
                self.hit(nx, ny, vn, rel)

    def hit(self, nx, ny, vn, rel):
        b = self.ball
        b[2] -= 2 * vn * nx
        b[3] -= 2 * vn * ny
        sp = math.hypot(b[2], b[3])
        if sp < self.v * 0.6:
            k = self.v / max(sp, 1e-6)
            b[2] *= k
            b[3] *= k
        k = self.k
        self.dmg[k] += 1
        if len(self.cracks[k]) < 40:
            self.cracks[k].append((rel, _crack(self.rng, self.s, self.th)))
        self.emit("tick", 0.35 + 0.5 * min(1.0, self.dmg[k] / self.need()))
        self.emit("bounce", abs(vn) / (self.v * 1.5))
        if self.p["hits"] > 0 and self.dmg[k] >= self.need():
            self.break_ring()

    def break_ring(self):
        k, a, gap = self.k, self.ring_angle(), self.gap()
        a0, a1 = (a + gap / 2, a + TAU - gap / 2) if gap > 0 else (a, a + TAU)
        self.shatter_glass(self.cx, self.cy, self.R[k], a0, a1, self.ring_color(k), self.th, 320 * self.s, self.spin)
        self.emit("break", 0.6 + 0.4 * (k + 1) / self.n)
        self.k += 1
        if self.k >= self.n:
            self.climax()
            return
        self.v = self.v0 * (1 + self.p["accel"] / 100.0) ** self.k
        sp = math.hypot(self.ball[2], self.ball[3]) or 1e-6
        self.ball[2] *= self.v / sp
        self.ball[3] *= self.v / sp
        self.target = min(self.target + self.p["grow"] * self.s, self.cap(self.k))

    def on_climax(self):
        b = self.ball
        self.burst(b[0], b[1], 50, 800 * self.s, mix(self.ring_color(self.n - 1), WHITE, 0.4), 1.5, 5 * self.s)

    def force_finish(self):
        while self.k < self.n:
            self.break_ring()

    def draw(self, cv):
        a, gap, th = self.ring_angle(), self.gap(), self.th
        for i in range(self.k, self.n):
            R, c = self.R[i], self.ring_color(i)
            a0, a1 = (a + gap / 2, a + TAU - gap / 2) if gap > 0 else (a, a + TAU)
            cv.arc(self.cx, self.cy, R, a0, a1, dim(c, 0.75), th)
            cv.arc(self.cx, self.cy, R - th * 0.22, a0, a1, mix(c, WHITE, 0.65), max(1.0, th * 0.18))   # the glint
            crk = mix(c, WHITE, 0.85)
            for rel, branches in self.cracks[i]:
                for br in branches:
                    pts = [(self.cx + math.cos(a + rel + da) * (R + dr), self.cy + math.sin(a + rel + da) * (R + dr))
                           for da, dr in br]
                    cv.poly(pts, crk, fill=False, th=max(1.0, th * 0.2), closed=False)
        b = self.ball
        c = mix(self.ring_color(min(self.k, self.n - 1)), WHITE, 0.35)
        cv.circle(b[0], b[1], b[4], c)
        cv.circle(b[0], b[1], b[4] * 0.5, mix(c, WHITE, 0.75))
        self.fx.draw(cv, self.t)


class Strings(Scene):
    META = {
        "id": "strings", "fill": "goal", "name": "Нити", "accent": "#FFFFFF",
        "description": "Шар прыгает в круге и тянет за собой нить от каждого касания. Красные шипы "
                       "обрезают все нити, внизу копятся шарики.",
        "params": [
            rng_("goal", "Касаний до финала", 10, 300, 1, 70, rand=[40, 120]),
            rng_("radius", "Радиус круга", 200, 470, 5, 430, rand=[360, 460]),
            rng_("speed", "Скорость шара", 200, 1600, 10, 700, rand=[500, 1000]),
            rng_("gravity", "Гравитация", 0, 2500, 10, 1300, rand=[700, 1800]),
            rng_("ball", "Размер шара", 6, 40, 1, 20, rand=[14, 26]),
            rng_("spikes", "Шипов", 0, 8, 1, 3, rand=[2, 5]),
            rng_("spike_spin", "Вращение шипов, °/с", 0, 120, 5, 20, rand=[0, 45]),
            bool_("pile", "Шарики копятся внизу", True),
            bool_("white", "Белые нити", True),
        ],
    }
    BINS = 72
    MAX_LINES = 160

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.A = min(p["radius"] * s, min(self.W, self.H) / 2 - 12 * s)
        self.r = p["ball"] * s
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        self.goal = int(p["goal"])
        self.hits = 0
        self.anchors = []                      # angles on the rim
        a = r.random() * TAU
        self.b = [self.cx + math.cos(a) * self.A * 0.3, self.cy + math.sin(a) * self.A * 0.3,
                  math.cos(a + 1.9) * self.v0, math.sin(a + 1.9) * self.v0]
        self.sp_phase = r.random() * TAU
        self.sp_w = math.radians(p["spike_spin"]) * r.sign()
        self.sp_half = 0.085
        self.heap = [0] * self.BINS            # grains per column at the bottom
        self.grain = 5.0 * s
        self.falling = []                      # [x, y, vy]
        self.cut_t = -9.0

    def spike_angles(self):
        n = int(self.p["spikes"])
        return [self.sp_phase + i * TAU / n + self.sp_w * self.t for i in range(n)]

    def progress(self):
        return min(1.0, self.hits / self.goal)

    def floor_y(self, x):
        """Where a falling grain stops: the circle's bottom plus the heap there."""
        i = int(clamp((x - (self.cx - self.A)) / (2 * self.A) * self.BINS, 0, self.BINS - 1))
        u = (i + 0.5) / self.BINS * 2 - 1
        return i, self.cy + self.A * math.sqrt(max(0.0, 1 - u * u)) - self.grain * (self.heap[i] + 0.5)

    def drop(self, i):
        """A grain settles in column i, or rolls to a lower neighbour."""
        for _ in range(self.BINS):
            lo = i
            for j in (i - 1, i + 1):
                if 0 <= j < self.BINS and self.heap[j] + 1 < self.heap[lo]:
                    lo = j
            if lo == i:
                break
            i = lo
        self.heap[i] += 1

    def step(self, dt):
        b = self.b
        b[3] += self.g * dt
        b[0] += b[2] * dt
        b[1] += b[3] * dt
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + self.r > self.A and not self.done:
            nx, ny = dx / d, dy / d
            b[0], b[1] = self.cx + nx * (self.A - self.r), self.cy + ny * (self.A - self.r)
            vn = b[2] * nx + b[3] * ny
            if vn > 0:
                b[2] -= 2 * vn * nx
                b[3] -= 2 * vn * ny
                want = self.v0 * clamp(self.ease, 0.7, 1.8)
                sp = math.hypot(b[2], b[3]) or 1e-6
                if sp < want:
                    b[2] *= want / sp
                    b[3] *= want / sp
                self.touch(math.atan2(ny, nx))
        if self.falling:
            keep = []
            for f in self.falling:
                f[2] += self.g * dt
                f[1] += f[2] * dt
                i, fy = self.floor_y(f[0])
                if f[1] >= fy:
                    self.drop(i)
                else:
                    keep.append(f)
            self.falling = keep

    def touch(self, ang):
        self.hits += 1
        on_spike = any(abs(wrap(ang - sa)) < self.sp_half for sa in self.spike_angles())
        if on_spike:
            self.cut()
        else:
            self.anchors.append(ang)
            if len(self.anchors) > self.MAX_LINES:
                self.anchors.pop(0)
            self.emit("bounce", 0.4 + 0.4 * min(1.0, len(self.anchors) / 40))
        if self.p["pile"]:
            self.falling.append([self.cx + math.cos(ang) * (self.A - self.grain),
                                 self.cy + math.sin(ang) * (self.A - self.grain) - self.grain, 0.0])
        if self.hits >= self.goal:
            self.climax()

    def cut(self):
        """The strings snap: each flies off as a spinning piece."""
        b, r = self.b, self.rng
        for a in self.anchors[-60:]:
            x, y = self.cx + math.cos(a) * self.A, self.cy + math.sin(a) * self.A
            mx, my = (x + b[0]) / 2, (y + b[1]) / 2
            self.fx.add(self.t, mx, my, (r.random() - 0.5) * 300 * self.s, -r.random() * 260 * self.s,
                        0.7 + 0.5 * r.random(), math.hypot(x - b[0], y - b[1]) * 0.5, self.line_color(), 3,
                        math.atan2(y - b[1], x - b[0]), (r.random() - 0.5) * 6)
        self.anchors = []
        self.cut_t = self.t
        self.emit("break", 0.7)

    def line_color(self):
        return (235, 235, 240) if self.p["white"] else self.col(0)

    def on_climax(self):
        self.cut()
        self.shatter_glass(self.cx, self.cy, self.A, 0.0, TAU, (240, 240, 245), 4 * self.s, 380 * self.s)
        self.burst(self.b[0], self.b[1], 40, 700 * self.s, WHITE, 1.3, 5 * self.s)

    def force_finish(self):
        self.hits = max(self.hits, self.goal)
        self.climax()

    def draw(self, cv):
        s, b = self.s, self.b
        if not self.done:
            cv.circle(self.cx, self.cy, self.A, (240, 240, 245), 3 * s)
            for sa in self.spike_angles():
                p0 = (self.cx + math.cos(sa - self.sp_half) * self.A, self.cy + math.sin(sa - self.sp_half) * self.A)
                p1 = (self.cx + math.cos(sa + self.sp_half) * self.A, self.cy + math.sin(sa + self.sp_half) * self.A)
                tip = (self.cx + math.cos(sa) * (self.A - 34 * s), self.cy + math.sin(sa) * (self.A - 34 * s))
                cv.poly([p0, tip, p1], RED)
        lc = dim(self.line_color(), 0.8)
        for a in self.anchors:
            cv.line(self.cx + math.cos(a) * self.A, self.cy + math.sin(a) * self.A, b[0], b[1], lc, max(1.0, 1.4 * s))
        gc = (225, 225, 232)
        for i, h in enumerate(self.heap):
            if not h:
                continue
            u = (i + 0.5) / self.BINS * 2 - 1
            x = self.cx + u * self.A
            y0 = self.cy + self.A * math.sqrt(max(0.0, 1 - u * u))
            for j in range(h):
                cv.circle(x, y0 - self.grain * (j + 0.5), self.grain * 0.5, gc)
        for f in self.falling:
            cv.circle(f[0], f[1], self.grain * 0.5, gc)
        if not self.done:
            cv.circle(b[0], b[1], self.r, WHITE)
        self.fx.draw(cv, self.t)


class MultiRim(Scene):
    META = {
        "id": "multirim", "fill": "goal", "name": "Множители на круге", "accent": "#FFE600",
        "description": "Край круга поделён на сектора +1, x2, x3. Каждый удар о сектор добавляет шары — "
                       "пока стекло не лопнет.",
        "params": [
            rng_("goal", "Цель шаров", 20, 400, 5, 150, rand=[80, 250]),
            rng_("sectors", "Секторов", 4, 12, 1, 8, rand=[6, 10]),
            rng_("spin", "Вращение, °/с", 0, 180, 5, 35, rand=[15, 80]),
            rng_("speed", "Скорость шаров", 200, 1400, 10, 600, rand=[450, 850]),
            rng_("ball", "Размер шара", 4, 24, 1, 10, rand=[7, 13]),
            rng_("gravity", "Гравитация", 0, 2000, 10, 0, rand=[0, 700]),
            rng_("maxmul", "Макс. множитель", 2, 5, 1, 3, rand=[2, 4]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.A = min(self.W, self.H) / 2 - 30 * s
        self.r = p["ball"] * s
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        self.goal = int(p["goal"])
        self.w = math.radians(p["spin"]) * r.sign()
        self.phase = r.random() * TAU
        n = int(p["sectors"])
        self.ops = []
        for i in range(n):                     # ("+", k) or ("x", k)
            if r.random() < 0.45:
                self.ops.append(("+", r.randint(1, 3)))
            else:
                self.ops.append(("x", r.randint(2, int(p["maxmul"]))))
        a = r.random() * TAU
        self.balls = [[self.cx, self.cy, math.cos(a) * self.v0, math.sin(a) * self.v0, 0.0, 0]]
        self.flash = -9.0
        self.lit = [-9.0] * n

    def sector_at(self, ang):
        n = len(self.ops)
        return int(((ang - self.phase - self.w * self.t) % TAU) / TAU * n) % n

    def progress(self):
        return min(1.0, math.log(len(self.balls)) / math.log(self.goal))

    def step(self, dt):
        new = []
        for b in self.balls:
            b[3] += self.g * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            dx, dy = b[0] - self.cx, b[1] - self.cy
            d = math.hypot(dx, dy) or 1e-9
            if d + self.r <= self.A:
                continue
            nx, ny = dx / d, dy / d
            b[0], b[1] = self.cx + nx * (self.A - self.r), self.cy + ny * (self.A - self.r)
            vn = b[2] * nx + b[3] * ny
            if vn <= 0:
                continue
            b[2] -= 2 * vn * nx
            b[3] -= 2 * vn * ny
            sp = math.hypot(b[2], b[3]) or 1e-6
            if sp < self.v0 * 0.7:
                b[2] *= self.v0 / sp
                b[3] *= self.v0 / sp
            if self.done or b[4] > self.t:
                continue
            b[4] = self.t + 0.25
            i = self.sector_at(math.atan2(ny, nx))
            if self.rng.random() >= min(1.0, 0.55 * self.ease):
                self.emit("tick", 0.25)
                continue
            op, k = self.ops[i]
            add = k if op == "+" else k - 1
            room = self.goal - len(self.balls) - len(new)
            for j in range(min(add, room)):
                rot = (0.3 + 0.6 * self.rng.random()) * self.rng.sign()
                c, sn = math.cos(rot), math.sin(rot)
                new.append([b[0], b[1], b[2] * c - b[3] * sn, b[2] * sn + b[3] * c, self.t + 0.25, i])
            self.lit[i] = self.t
            self.emit("pop", 0.3 + 0.6 * min(1.0, len(self.balls) / self.goal))
        if new:
            self.balls.extend(new)
        if not self.done and len(self.balls) >= self.goal:
            self.climax()

    def on_climax(self):
        self.flash = self.t
        n = len(self.ops)
        a = self.phase + self.w * self.t
        for i in range(n):
            self.shatter_glass(self.cx, self.cy, self.A + 8 * self.s, a + i * TAU / n, a + (i + 1) * TAU / n,
                               self.col(i), 14 * self.s, 420 * self.s, self.w)
        for b in self.balls:
            b[2] *= 1.6
            b[3] *= 1.6

    def force_finish(self):
        self.climax()

    def draw(self, cv):
        s, n = self.s, len(self.ops)
        a = self.phase + self.w * self.t
        if not self.done:
            for i, (op, k) in enumerate(self.ops):
                a0, a1 = a + i * TAU / n + 0.03, a + (i + 1) * TAU / n - 0.03
                c = self.col(i)
                lit = self.t - self.lit[i] < 0.15
                cv.arc(self.cx, self.cy, self.A + 8 * s, a0, a1, mix(c, WHITE, 0.6) if lit else c, 14 * s)
                am = (a0 + a1) / 2
                cv.text(("+%d" if op == "+" else "x%d") % k, self.cx + math.cos(am) * (self.A - 34 * s),
                        self.cy + math.sin(am) * (self.A - 34 * s), 22 * s, c)
        for b in self.balls:
            c = self.col(b[5] + 1)
            cv.circle(b[0], b[1], self.r, c)
            cv.circle(b[0], b[1], self.r * 0.45, mix(c, WHITE, 0.7))
        cv.text(len(self.balls), self.cx, self.cy, 54 * s, WHITE if self.t - self.flash > 0.4 else self.col(2))
        self.fx.draw(cv, self.t)


class Grow(Scene):
    META = {
        "id": "grow", "fill": "bounces", "name": "Растущий шар", "accent": "#B4F8C8",
        "description": "Шар растёт с каждым ударом о стенку и меняет цвет, пока не заполнит круг — и стекло лопается.",
        "params": [
            rng_("bounces", "Ударов до заполнения", 10, 300, 1, 80, rand=[40, 140]),
            rng_("radius", "Радиус круга", 200, 470, 5, 420, rand=[340, 460]),
            rng_("speed", "Скорость шара", 200, 1600, 10, 750, rand=[500, 1100]),
            rng_("gravity", "Гравитация", 0, 2500, 10, 900, rand=[0, 1600]),
            rng_("ball", "Начальный размер", 4, 40, 1, 14, rand=[8, 20]),
            bool_("marks", "Следы на стенке", True),
        ],
    }
    MAX_MARKS = 240

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.A = min(p["radius"] * s, min(self.W, self.H) / 2 - 12 * s)
        self.r0 = min(p["ball"] * s, self.A * 0.3)
        self.rmax = self.A * 0.94
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        a = r.random() * TAU
        self.b = [self.cx, self.cy - self.A * 0.2, math.cos(a) * self.v0, math.sin(a) * self.v0, self.r0]
        self.hits = 0
        self.marks = []                        # (angle, colour index)

    def progress(self):
        return min(1.0, (self.b[4] - self.r0) / (self.rmax - self.r0))

    def step(self, dt):
        if self.done:
            return
        b = self.b
        b[3] += self.g * dt
        b[0] += b[2] * dt
        b[1] += b[3] * dt
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + b[4] <= self.A:
            return
        nx, ny = dx / d, dy / d
        b[0], b[1] = self.cx + nx * (self.A - b[4]), self.cy + ny * (self.A - b[4])
        vn = b[2] * nx + b[3] * ny
        if vn <= 0:
            return
        b[2] -= 2 * vn * nx
        b[3] -= 2 * vn * ny
        sp = math.hypot(b[2], b[3]) or 1e-6
        if sp < self.v0 * 0.8:
            b[2] *= self.v0 * 0.8 / sp
            b[3] *= self.v0 * 0.8 / sp
        self.hits += 1
        step = (self.rmax - self.r0) / self.p["bounces"] * clamp(self.ease, 0.35, 3.0)
        b[4] = min(self.rmax, b[4] + step)
        if self.p["marks"]:
            self.marks.append((math.atan2(ny, nx), self.hits))
            if len(self.marks) > self.MAX_MARKS:
                self.marks.pop(0)
        self.emit("bounce", 0.3 + 0.6 * self.progress())
        if b[4] >= self.rmax:
            self.climax()

    def on_climax(self):
        b = self.b
        self.shatter_glass(self.cx, self.cy, self.A, 0.0, TAU, mix(self.col(self.hits), WHITE, 0.4), 5 * self.s,
                           420 * self.s)
        self.burst(b[0], b[1], 70, 900 * self.s, self.col(self.hits), 1.6, 6 * self.s)

    def force_finish(self):
        self.b[4] = self.rmax
        self.climax()

    def draw(self, cv):
        s, b = self.s, self.b
        if not self.done:
            cv.circle(self.cx, self.cy, self.A, (235, 235, 242), 3 * s)
            for ang, ci in self.marks:
                cv.arc(self.cx, self.cy, self.A + 7 * s, ang - 0.03, ang + 0.03, self.col(ci), 8 * s)
            c = self.col(self.hits)
            cv.circle(b[0], b[1], b[4], c)
            cv.circle(b[0], b[1], b[4] * 0.86, dim(c, 0.55))
            cv.text(self.hits, b[0], b[1], max(14 * s, b[4] * 0.42), WHITE)
        self.fx.draw(cv, self.t)


class GlassGates(Scene):
    META = {
        "id": "glassgates", "fill": "goal", "name": "Стеклянные множители", "accent": "#A0C4FF",
        "description": "Шары падают сквозь стеклянные ворота x2, x3, +5: каждое прохождение множит шары и "
                       "трескает стекло, пока ворота не разобьются и не встанут заново.",
        "params": [
            rng_("goal", "Цель", 50, 3000, 10, 600, rand=[250, 1200]),
            rng_("rows", "Рядов ворот", 1, 4, 1, 3, rand=[2, 4]),
            rng_("hp", "Прочность стекла", 3, 80, 1, 18, rand=[8, 30]),
            rng_("rate", "Шаров в секунду", 1, 15, 0.5, 4, rand=[2, 7]),
            rng_("gravity", "Гравитация", 300, 2000, 10, 900, rand=[600, 1300]),
            rng_("ball", "Размер шара", 4, 14, 1, 7, rand=[5, 9]),
            rng_("maxmul", "Макс. множитель", 2, 4, 1, 3, rand=[2, 4]),
        ],
    }
    MAXB = 260

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.g = p["gravity"] * s
        self.br = p["ball"] * s
        self.goal = int(p["goal"])
        self.hp = int(p["hp"])
        n = int(p["rows"])
        top, bot = self.H * 0.3, self.H * 0.82
        self.gates = []
        for j in range(n):
            ng = 2 if r.random() < 0.6 else 3
            for i in range(ng):
                self.gates.append({"row": j, "y": top + (bot - top) * (j + 0.5) / n,
                                   "x": self.W * (0.08 + 0.84 * (i + 0.5) / ng), "w": self.W * 0.84 / ng * 0.78,
                                   "op": self.new_op(), "dmg": 0, "cracks": [], "back": 0.0,
                                   "amp": self.W * 0.04 * r.random(), "ph": r.random() * TAU,
                                   "sp": (0.4 + 0.8 * r.random()) * r.sign()})
        self.balls = []                        # [x, y, vx, vy, rows passed (bits), colour]
        self.count = 0
        self.acc = 0.0
        self.flash = -9.0

    def new_op(self):
        r = self.rng
        if r.random() < 0.3:
            return ("+", r.randint(2, 5))
        return ("x", r.randint(2, int(self.p["maxmul"])))

    def gx(self, gt):
        return gt["x"] + gt["amp"] * math.sin(gt["ph"] + gt["sp"] * self.t)

    def progress(self):
        return min(1.0, self.count / self.goal)

    def step(self, dt):
        r, s = self.rng, self.s
        if not self.done:
            self.acc += dt * self.p["rate"] * clamp(self.ease, 0.35, 3.0)
            while self.acc >= 1.0:
                self.acc -= 1.0
                if len(self.balls) < self.MAXB:
                    self.balls.append([self.cx + (r.random() - 0.5) * 40 * s, self.H * 0.08,
                                       (r.random() - 0.5) * 240 * s, 60 * s, 0, 0])
                    self.emit("tick", 0.2)
        for gt in self.gates:
            if gt["back"] and self.t >= gt["back"]:
                gt.update(back=0.0, dmg=0, cracks=[], op=self.new_op())
        new, keep = [], []
        for b in self.balls:
            py = b[1]
            b[3] += self.g * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            if b[0] < self.br:
                b[0], b[2] = self.br, abs(b[2])
            elif b[0] > self.W - self.br:
                b[0], b[2] = self.W - self.br, -abs(b[2])
            for gt in self.gates:
                bit = 1 << gt["row"]
                if gt["back"] or b[4] & bit or not (py < gt["y"] <= b[1]):
                    continue
                if abs(b[0] - self.gx(gt)) > gt["w"] / 2:
                    continue
                b[4] |= bit
                op, k = gt["op"]
                b[5] = k
                add = k if op == "+" else k - 1
                room = self.MAXB - len(self.balls) - len(new)
                for j in range(add):
                    if j >= room:
                        self.count += 1          # no room on screen: counted straight away
                        continue
                    off = (1 if j % 2 else -1) * ((j + 2) // 2) * 70 * s
                    new.append([b[0], b[1], b[2] + off, b[3] * 0.9, b[4], k])
                self.hit_gate(gt)
            if b[1] > self.H + self.br:
                self.count += 1
            else:
                keep.append(b)
        self.balls = keep + new
        if not self.done and self.count >= self.goal:
            self.climax()

    def hit_gate(self, gt):
        gt["dmg"] += 1
        r = self.rng
        if len(gt["cracks"]) < 14 and r.random() < 0.6:
            x0 = (r.random() - 0.5) * gt["w"] * 0.9
            pts, y = [(x0, -9 * self.s)], -9 * self.s
            for _ in range(3):
                y += 6 * self.s
                pts.append((x0 + (r.random() - 0.5) * 16 * self.s, y))
            gt["cracks"].append(pts)
        self.emit("pop", 0.25 + 0.3 * min(1.0, gt["dmg"] / self.hp))
        if gt["dmg"] >= self.hp:
            self.smash(gt)

    def smash(self, gt):
        x, y, w = self.gx(gt), gt["y"], gt["w"]
        r, n = self.rng, int(clamp(w / (16 * self.s), 6, 30))
        for i in range(n):
            self.fx.add(self.t, x - w / 2 + w * (i + 0.5) / n, y,
                        (r.random() - 0.5) * 300 * self.s, -r.random() * 260 * self.s, 0.9 + 0.7 * r.random(),
                        14 * self.s * (0.6 + 0.8 * r.random()), self.gate_color(gt), 2, r.random() * TAU,
                        (r.random() - 0.5) * 12)
        gt["back"] = self.t + 1.2
        self.emit("break", 0.6)

    def gate_color(self, gt):
        op, k = gt["op"]
        return self.col(k + (3 if op == "+" else 0))

    def force_finish(self):
        self.count = max(self.count, self.goal)
        self.climax()

    def on_climax(self):
        self.flash = self.t
        for gt in self.gates:
            if not gt["back"]:
                self.smash(gt)
        self.burst(self.cx, self.H * 0.1, 60, 900 * self.s, self.col(2), 1.5, 5 * self.s)

    def draw(self, cv):
        s = self.s
        for gt in self.gates:
            if gt["back"]:
                continue
            x, y, w, c = self.gx(gt), gt["y"], gt["w"], self.gate_color(gt)
            cv.rect(x - w / 2, y - 9 * s, x + w / 2, y + 9 * s, dim(c, 0.28))
            cv.rect(x - w / 2, y - 9 * s, x + w / 2, y + 9 * s, mix(c, WHITE, 0.3), fill=False, th=2 * s)
            cv.line(x - w / 2 + 6 * s, y - 5 * s, x - w / 6, y - 5 * s, mix(c, WHITE, 0.7), max(1.0, 1.5 * s))
            for pts in gt["cracks"]:
                cv.poly([(x + px, y + py) for px, py in pts], mix(c, WHITE, 0.85), fill=False, th=max(1.0, 1.3 * s),
                        closed=False)
            op, k = gt["op"]
            cv.text(("+%d" if op == "+" else "x%d") % k, x, y - 28 * s, 26 * s, c)
        cv.circle(self.cx, self.H * 0.08, 20 * s, self.col(1), 3 * s)
        for b in self.balls:
            c = self.col(b[5]) if b[5] else WHITE
            cv.circle(b[0], b[1], self.br, c)
        cv.text(min(self.count, self.goal), self.cx, self.H - 40 * s, 34 * s,
                WHITE if self.t - self.flash > 0.4 else self.col(2))
        self.fx.draw(cv, self.t)
