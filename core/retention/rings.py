"""Scenes in a round arena: escape from rings, comet, duplicator traps, laser sectors, ring snake."""
import math

import numpy as np

from .base import TAU, WHITE, Scene, clamp, dim, mix, wrap
from .params import bool_, rng_


def _fit_rings(n, inner, spacing, limit):
    outer = inner + (n - 1) * spacing
    if outer > limit or outer < 0.85 * limit:       # the rings always fill the picture
        k = (limit if outer > limit else 0.85 * limit) / outer
        inner, spacing = inner * k, spacing * k
    return [inner + i * spacing for i in range(n)]


class Escape(Scene):
    META = {
        "id": "escape", "fill": "rings", "name": "Побег из колец", "accent": "#FF2E88",
        "description": "Шар бьётся о вращающиеся кольца и вырывается сквозь щель — кольцо рассыпается.",
        "look": {"palette": ["tide", ["tide", "tide", "ember"]]},
        "params": [
            rng_("rings", "Колец", 3, 24, 1, 18, rand=[14, 20]),
            rng_("inner", "Внутренний радиус", 40, 250, 5, 130, rand=[110, 150]),
            rng_("spacing", "Шаг колец", 12, 60, 1, 18, rand=[16, 20]),
            rng_("gap", "Размер щели, °", 15, 120, 1, 46, rand=[36, 60]),
            rng_("spin", "Вращение, °/с", 0, 360, 5, 60, rand=[40, 90]),
            rng_("shift", "Спиральный сдвиг, °", 0, 90, 1, 16, rand=[10, 26]),
            bool_("alt", "Встречное вращение", False, rand=False),
            rng_("gravity", "Гравитация", 0, 2000, 10, 0, rand=[0, 900]),
            rng_("speed", "Скорость шара", 200, 1600, 10, 950, rand=[850, 1100]),
            rng_("ball", "Размер шара", 6, 40, 1, 14, rand=[13, 16]),
            rng_("balls", "Шаров", 1, 5, 1, 1, rand=[1, 1]),
            rng_("grow", "Рост за удар", 0, 3, 0.1, 0, rand=[0, 0]),
            rng_("thick", "Толщина кольца", 2, 14, 1, 4, rand=[3, 4]),
            bool_("gradient", "Цвет переходит по кольцам", True, rand=False),
        ],
    }

    def ring_color(self, i):
        if self.p["gradient"] and self.n > 1:
            return mix(self.col(0), self.col(1), i / (self.n - 1))
        return self.col(i)

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.n = int(p["rings"])
        lim = min(self.W, self.H) / 2 - 24 * s
        inner = max(p["inner"] * s, min(lim * 0.6, lim - (self.n - 1) * p["spacing"] * s))     # few rings: still a big picture
        self.R = _fit_rings(self.n, inner, p["spacing"] * s, lim)
        self.th = max(2.0, p["thick"] * s)
        self.k = 0
        self.phase = r.random() * TAU
        self.spin = math.radians(p["spin"])
        self.shift = math.radians(p["shift"])
        self.g = p["gravity"] * s
        self.v0 = p["speed"] * s
        sp = self.R[1] - self.R[0] if self.n > 1 else self.R[0]
        self.rmax = min(60 * s, self.R[0] * 0.5, (sp - self.th) * 0.85)     # a ball fits between two rings
        self.balls = []
        for i in range(int(p["balls"])):
            a = r.random() * TAU
            off = r.random() * self.R[0] * 0.3
            self.balls.append([self.cx + math.cos(a) * off, self.cy + math.sin(a) * off,
                               math.cos(a + 1.3) * self.v0, math.sin(a + 1.3) * self.v0,
                               min(p["ball"] * s, self.rmax), i])

    def ring_dir(self, i):
        return -1 if (self.p["alt"] and i % 2) else 1

    def ring_angle(self, i):
        return self.phase + i * self.shift + self.ring_dir(i) * self.spin * self.t

    def gap(self):
        e = self.ease if self.ease >= 0.5 else 0.5 - (0.5 - self.ease) * 3.0     # far ahead: the gaps close
        return clamp(math.radians(self.p["gap"]) * clamp(e, 0.05, 2.4), 0.05, 5.0)

    def progress(self):
        return self.k / self.n

    def step(self, dt):
        gap = self.gap()
        for b in self.balls:
            before = math.hypot(b[0] - self.cx, b[1] - self.cy)
            b[3] += self.g * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            if self.k < self.n:
                self.collide(b, gap, before)

    def collide(self, b, gap, before):
        R, th, r = self.R[self.k], self.th, b[4]
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + r < R - th / 2:
            return
        if d > R + th / 2:
            self.break_ring(self.k)
            return
        rel = wrap(math.atan2(dy, dx) - self.ring_angle(self.k))
        if abs(rel) < gap / 2 - math.asin(min(1.0, r / R)):
            return
        nx, ny = dx / d, dy / d
        vn = b[2] * nx + b[3] * ny
        if before < R:      # the side it came from: a fast ball must not tunnel through a closed wall
            b[0], b[1] = self.cx + nx * (R - th / 2 - r), self.cy + ny * (R - th / 2 - r)
            if vn > 0:
                self.bounce(b, nx, ny, vn)
        else:
            b[0], b[1] = self.cx + nx * (R + th / 2 + r), self.cy + ny * (R + th / 2 + r)
            if vn < 0:
                self.bounce(b, nx, ny, vn)

    def bounce(self, b, nx, ny, vn):
        b[2] -= 2 * vn * nx
        b[3] -= 2 * vn * ny
        sp = math.hypot(b[2], b[3])
        if sp < self.v0 * 0.6:
            k = self.v0 / max(sp, 1e-6)
            b[2] *= k
            b[3] *= k
        b[4] = min(b[4] + self.p["grow"] * self.s, self.rmax)
        self.emit("bounce", abs(vn) / (self.v0 * 1.5))

    def break_ring(self, i):
        a, gap = self.ring_angle(i), self.gap()
        self.shatter_arc(self.cx, self.cy, self.R[i], a + gap / 2, a + TAU - gap / 2, self.ring_color(i), self.th,
                         260 * self.s, self.ring_dir(i) * self.spin)
        self.emit("break", 0.55 + 0.45 * (i + 1) / self.n)
        self.k += 1
        if self.k >= self.n:
            self.climax()

    def on_climax(self):
        for b in self.balls:
            self.burst(b[0], b[1], 40, 700 * self.s, self.col(b[5] + 2), 1.4, 5 * self.s)

    def force_finish(self):
        while self.k < self.n:
            self.break_ring(self.k)

    def draw(self, cv):
        gap = self.gap()
        for i in range(self.k, self.n):
            a = self.ring_angle(i)
            cv.arc(self.cx, self.cy, self.R[i], a + gap / 2, a + TAU - gap / 2, self.ring_color(i), self.th)
        for b in self.balls:
            c = WHITE if self.p["gradient"] else self.col(b[5] + 2)
            cv.ball(b[0], b[1], b[4], c, 0.55)
        self.fx.draw(cv, self.t)


class Comet(Scene):
    META = {
        "id": "comet", "fill": "rings", "name": "Комета в кольцах", "accent": "#00E5FF",
        "description": "Комета с длинным хвостом выгрызает куски колец и вырывается наружу.",
        "params": [
            rng_("rings", "Колец", 2, 10, 1, 5, rand=[3, 7]),
            rng_("segments", "Сегментов в кольце", 12, 72, 1, 36, rand=[20, 48]),
            rng_("hp", "Прочность сегмента", 1, 3, 1, 1, rand=[1, 2]),
            rng_("inner", "Внутренний радиус", 60, 260, 5, 120, rand=[90, 170]),
            rng_("spacing", "Шаг колец", 20, 80, 1, 48, rand=[30, 60]),
            rng_("speed", "Скорость кометы", 300, 1500, 10, 650, rand=[450, 900]),
            rng_("pull", "Притяжение к центру", 0, 1500, 10, 500, rand=[150, 900]),
            rng_("tail", "Длина хвоста", 10, 120, 1, 50, rand=[25, 90]),
            rng_("ball", "Размер кометы", 6, 30, 1, 12, rand=[8, 16]),
            rng_("spin", "Вращение, °/с", 0, 120, 1, 25, rand=[0, 60]),
            rng_("thick", "Толщина кольца", 3, 16, 1, 8, rand=[5, 12]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.n, self.m = int(p["rings"]), int(p["segments"])
        self.R = _fit_rings(self.n, p["inner"] * s, p["spacing"] * s, min(self.W, self.H) / 2 - 24 * s)
        self.th = max(2.0, p["thick"] * s)
        self.hp0 = float(p["hp"])
        self.hp = np.full((self.n, self.m), self.hp0)
        self.k = 0
        self.spin = math.radians(p["spin"])
        self.phase = r.random() * TAU
        self.v0 = p["speed"] * s
        self.pull = p["pull"] * s
        self.r = p["ball"] * s
        a = r.random() * TAU
        off = self.R[0] * 0.45
        self.x, self.y = self.cx + math.cos(a) * off, self.cy + math.sin(a) * off
        d = a + math.pi / 2 * r.sign() + (r.random() - 0.5) * 0.6     # sideways: the pull bends it into loops
        self.vx, self.vy = math.cos(d) * self.v0, math.sin(d) * self.v0
        self.tail = []
        self.tail_n = int(p["tail"])

    def ring_angle(self, i):
        return self.phase + i * 0.7 + (-1 if i % 2 else 1) * self.spin * self.t

    def progress(self):
        if self.k >= self.n:
            return 1.0
        part = 1.0 - np.count_nonzero(self.hp[self.k] > 0) / self.m
        return (self.k + min(1.0, part * 3.0) * 0.6) / self.n

    def step(self, dt):
        dx, dy = self.cx - self.x, self.cy - self.y
        d = math.hypot(dx, dy) or 1e-9
        self.vx += self.pull * dx / d * dt
        self.vy += self.pull * dy / d * dt
        sp = math.hypot(self.vx, self.vy) or 1e-9
        self.vx, self.vy = self.vx / sp * self.v0, self.vy / sp * self.v0
        nsub = max(1, int(math.ceil(self.v0 * dt / (0.5 * self.r))))
        for _ in range(nsub):
            self.x += self.vx * dt / nsub
            self.y += self.vy * dt / nsub
            if self.k < self.n:
                self.collide()
        if self.steps % 2 == 0:
            self.tail.append((self.x, self.y))
            if len(self.tail) > self.tail_n:
                del self.tail[0]

    def collide(self):
        k, R, th, r, m = self.k, self.R[self.k], self.th, self.r, self.m
        dx, dy = self.x - self.cx, self.y - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + r < R - th / 2:
            return
        if d - r > R + th / 2:
            self.crumble(k)
            return
        rot = self.ring_angle(k)
        local = (math.atan2(dy, dx) - rot) % TAU
        seg = TAU / m
        ah = math.asin(min(1.0, r / R))
        i0, i1 = int(math.floor((local - ah) / seg)), int(math.floor((local + ah) / seg))
        hit = [i % m for i in range(i0, i1 + 1) if self.hp[k, i % m] > 0]
        if not hit:
            return
        nx, ny = dx / d, dy / d
        vn = self.vx * nx + self.vy * ny
        side = -1 if d < R else 1
        self.x = self.cx + nx * (R + side * (th / 2 + r))
        self.y = self.cy + ny * (R + side * (th / 2 + r))
        if vn * side < 0:
            self.vx -= 2 * vn * nx
            self.vy -= 2 * vn * ny
            jit = (self.rng.random() - 0.5) * 0.3
            c, sn = math.cos(jit), math.sin(jit)
            self.vx, self.vy = self.vx * c - self.vy * sn, self.vx * sn + self.vy * c
        i = int(local / seg) % m
        if self.hp[k, i] <= 0:
            i = hit[0]
        span = int(max(0.0, self.ease - 1.0) * 1.5)     # in a hurry the comet bites wider chunks
        broke = False
        for j in range(i - span, i + span + 1):
            j %= m
            if self.hp[k, j] <= 0:
                continue
            self.hp[k, j] -= self.ease
            if self.hp[k, j] <= 0:
                a = rot + (j + 0.5) * seg
                self.shatter_arc(self.cx, self.cy, R, a - seg / 2, a + seg / 2, self.col(k), th, 300 * self.s)
                broke = True
        self.emit("break" if broke else "bounce", 0.35 if broke else 0.6)

    def crumble(self, k):
        rot, seg = self.ring_angle(k), TAU / self.m
        for i in range(self.m):
            if self.hp[k, i] > 0:
                a = rot + i * seg
                self.shatter_arc(self.cx, self.cy, self.R[k], a, a + seg, self.col(k), self.th, 220 * self.s,
                                 (-1 if k % 2 else 1) * self.spin)
                self.hp[k, i] = 0
        self.emit("break", 0.6 + 0.4 * (k + 1) / self.n)
        self.k += 1
        if self.k >= self.n:
            self.climax()

    def on_climax(self):
        self.burst(self.x, self.y, 50, 800 * self.s, self.col(self.n), 1.5, 5 * self.s)

    def force_finish(self):
        while self.k < self.n:
            self.crumble(self.k)

    def draw(self, cv):
        seg = TAU / self.m
        for k in range(self.k, self.n):
            rot, c = self.ring_angle(k), self.col(k)
            hp = self.hp[k]
            i = 0
            while i < self.m:     # one arc per run of equally damaged segments
                if hp[i] <= 0:
                    i += 1
                    continue
                full = hp[i] >= self.hp0
                j = i
                while j + 1 < self.m and hp[j + 1] > 0 and (hp[j + 1] >= self.hp0) == full:
                    j += 1
                cv.arc(self.cx, self.cy, self.R[k], rot + i * seg + 0.01, rot + (j + 1) * seg - 0.01,
                       c if full else dim(c, 0.5), self.th)
                i = j + 1
        n = len(self.tail)
        head = self.col(self.n + 1)
        for i in range(1, n):
            f = i / n
            x0, y0 = self.tail[i - 1]
            x1, y1 = self.tail[i]
            cv.line(x0, y0, x1, y1, dim(mix(head, WHITE, f * 0.4), 0.15 + 0.85 * f), max(1.0, self.r * 1.8 * f))
        cv.ball(self.x, self.y, self.r, head, 0.6)
        self.fx.draw(cv, self.t)


class Duplicator(Scene):
    META = {
        "id": "duplicator", "fill": "goal", "name": "Ловушки-дубликаторы", "accent": "#B6FF3B",
        "description": "Две дуги-ловушки вращаются навстречу; каждый удар о них клонирует шар.",
        "params": [
            rng_("trap", "Радиус ловушек", 80, 320, 5, 170, rand=[120, 240]),
            rng_("span", "Длина дуги, °", 60, 170, 1, 140, rand=[100, 160]),
            rng_("spin", "Вращение, °/с", 20, 220, 5, 70, rand=[40, 140]),
            rng_("goal", "Цель: шаров", 16, 400, 1, 128, rand=[64, 256]),
            rng_("chance", "Шанс клона, %", 10, 100, 1, 60, rand=[35, 90]),
            rng_("speed", "Скорость шаров", 200, 1200, 10, 500, rand=[350, 750]),
            rng_("ball", "Размер шара", 4, 20, 1, 9, rand=[6, 12]),
            rng_("gravity", "Гравитация", 0, 1500, 10, 0, rand=[0, 600]),
            rng_("thick", "Толщина дуг", 3, 16, 1, 9, rand=[6, 12]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.A = min(self.W, self.H) / 2 - 16 * s
        self.T = min(p["trap"] * s, self.A * 0.8)
        self.span = math.radians(p["span"])
        self.w = math.radians(p["spin"])
        self.a0 = r.random() * TAU
        self.th = p["thick"] * s
        self.goal = int(p["goal"])
        self.r = p["ball"] * s
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        a = r.random() * TAU
        self.pos = np.array([[self.cx, self.cy]], np.float64)
        self.vel = np.array([[math.cos(a) * self.v0, math.sin(a) * self.v0]], np.float64)
        self.cool = np.zeros(1)
        self.ci = np.zeros(1, np.int64)
        self.traps = True
        self.flash = -9.0

    def trap_angles(self):
        return (self.a0 + self.w * self.t, self.a0 + math.pi - self.w * self.t)

    def progress(self):
        return min(1.0, math.log(len(self.pos)) / math.log(self.goal))

    def step(self, dt):
        self.vel[:, 1] += self.g * dt
        self.pos += self.vel * dt
        d = np.hypot(self.pos[:, 0] - self.cx, self.pos[:, 1] - self.cy) + 1e-9
        nx, ny = (self.pos[:, 0] - self.cx) / d, (self.pos[:, 1] - self.cy) / d
        out = d + self.r > self.A
        if out.any():
            vn = self.vel[:, 0] * nx + self.vel[:, 1] * ny
            hit = out & (vn > 0)
            self.vel[hit, 0] -= 2 * vn[hit] * nx[hit]
            self.vel[hit, 1] -= 2 * vn[hit] * ny[hit]
            self.pos[out, 0] = self.cx + nx[out] * (self.A - self.r)
            self.pos[out, 1] = self.cy + ny[out] * (self.A - self.r)
            if hit.any():
                self.emit("tick", 0.3)
        if not self.traps:
            return
        near = np.abs(d - self.T) < self.r + self.th / 2
        if not near.any():
            return
        ang = np.arctan2(ny, nx)
        half = self.span / 2 + self.r / self.T
        for ta in self.trap_angles():
            rel = (ang - ta + math.pi) % TAU - math.pi
            hit = near & (np.abs(rel) < half)
            for i in np.nonzero(hit)[0]:
                self.hit_trap(i, d[i], nx[i], ny[i])

    def hit_trap(self, i, d, nx, ny):
        side = -1.0 if d < self.T else 1.0
        rr = self.T + side * (self.th / 2 + self.r)
        self.pos[i] = (self.cx + nx * rr, self.cy + ny * rr)
        vn = self.vel[i, 0] * nx + self.vel[i, 1] * ny
        if vn * side < 0:
            self.vel[i, 0] -= 2 * vn * nx
            self.vel[i, 1] -= 2 * vn * ny
        self.emit("bounce", 0.4)
        n = len(self.pos)
        if n >= self.goal or self.cool[i] > self.t:
            return
        self.cool[i] = self.t + 0.2
        if self.rng.random() >= min(1.0, self.p["chance"] / 100.0 * self.ease):
            return
        rot = (0.35 + 0.5 * self.rng.random()) * self.rng.sign()
        c, sn = math.cos(rot), math.sin(rot)
        vx, vy = self.vel[i]
        self.pos = np.vstack([self.pos, self.pos[i:i + 1]])
        self.vel = np.vstack([self.vel, [[vx * c - vy * sn, vx * sn + vy * c]]])
        self.cool = np.append(self.cool, self.t + 0.2)
        self.ci = np.append(self.ci, n % 6)
        self.emit("pop", 0.3 + 0.7 * n / self.goal)
        if n + 1 >= self.goal:
            self.climax()

    def on_climax(self):
        self.traps = False
        self.flash = self.t
        for ta in self.trap_angles():
            self.shatter_arc(self.cx, self.cy, self.T, ta - self.span / 2, ta + self.span / 2, self.col(0), self.th,
                             420 * self.s)

    def draw(self, cv):
        cv.circle(self.cx, self.cy, self.A, dim(self.col(4), 0.5), 2 * self.s)
        if self.traps:
            for j, ta in enumerate(self.trap_angles()):
                cv.arc(self.cx, self.cy, self.T, ta - self.span / 2, ta + self.span / 2, self.col(j), self.th)
        for (x, y), ci in zip(self.pos, self.ci):
            c = self.col(ci + 2)
            cv.ball(x, y, self.r, c, 0.45)
        cv.text(str(len(self.pos)), self.cx, self.cy, 46 * self.s,
                WHITE if self.t - self.flash > 0.4 else self.col(1))
        self.fx.draw(cv, self.t)


class Lasers(Scene):
    META = {
        "id": "lasers", "fill": "hp", "name": "Лазерная битва секторов", "accent": "#FF6B35",
        "description": "Ядра команд крутят лазеры; павшее ядро отдаёт свой сектор победителю.",
        "params": [
            rng_("teams", "Команд", 2, 8, 1, 4, rand=[3, 6]),
            rng_("spin", "Вращение лазеров, °/с", 10, 180, 1, 60, rand=[35, 110]),
            rng_("beams", "Лучей у ядра", 1, 3, 1, 1, rand=[1, 2]),
            rng_("hp", "Прочность ядер, с", 1, 12, 0.5, 4, rand=[2, 6]),
            rng_("core", "Размер ядра", 16, 70, 1, 34, rand=[24, 46]),
            rng_("orbit", "Орбита, °/с", 0, 60, 1, 10, rand=[0, 25]),
            rng_("beam", "Толщина луча", 1, 10, 1, 4, rand=[2, 6]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.n = int(p["teams"])
        self.A = min(self.W, self.H) / 2 - 16 * s
        self.Rc = self.A * 0.56
        self.cr = min(p["core"] * s, self.Rc * math.sin(math.pi / self.n) * 0.8)
        self.hp0 = float(p["hp"])
        self.phase = r.random() * TAU
        self.orbit = math.radians(p["orbit"])
        self.m = int(p["beams"])
        self.cores = []
        for i in range(self.n):
            self.cores.append({"base": self.phase + TAU * i / self.n, "ang": r.random() * TAU,
                               "w": r.sign() * math.radians(p["spin"]) * (0.7 + 0.6 * r.random()),
                               "hp": self.hp0, "alive": True, "zap": 0.0, "hit": -9.0})
        self.owner = list(range(self.n))
        self.beams = []
        self.alive = self.n

    def core_pos(self, i):
        a = self.cores[i]["base"] + self.orbit * self.t
        return self.cx + math.cos(a) * self.Rc, self.cy + math.sin(a) * self.Rc

    def progress(self):
        lost = sum(self.hp0 - max(0.0, c["hp"]) for c in self.cores) / self.hp0
        return min(1.0, lost / (self.n - 1))

    def step(self, dt):
        pos = [self.core_pos(i) for i in range(self.n)]
        self.beams = []
        for i, c in enumerate(self.cores):
            if not c["alive"]:
                continue
            c["ang"] += c["w"] * dt
            x0, y0 = pos[i]
            for j in range(self.m):
                th = c["ang"] + TAU * j / self.m
                ux, uy = math.cos(th), math.sin(th)
                bx, by = x0 - self.cx, y0 - self.cy
                bb = bx * ux + by * uy
                L = -bb + math.sqrt(max(0.0, bb * bb - (bx * bx + by * by - self.A * self.A)))
                hit = -1
                for k, o in enumerate(self.cores):
                    if k == i or not o["alive"]:
                        continue
                    vx, vy = pos[k][0] - x0, pos[k][1] - y0
                    tp = vx * ux + vy * uy
                    if tp <= 0:
                        continue
                    perp2 = vx * vx + vy * vy - tp * tp
                    if perp2 < self.cr * self.cr:
                        th_hit = tp - math.sqrt(self.cr * self.cr - perp2)
                        if th_hit < L:
                            L, hit = th_hit, k
                self.beams.append((x0, y0, x0 + ux * L, y0 + uy * L, i))
                if hit >= 0:
                    o = self.cores[hit]
                    o["hp"] -= dt * self.ease
                    o["hit"] = self.t
                    o["by"] = i
                    c["zap"] -= dt
                    if c["zap"] <= 0:
                        c["zap"] = 0.12
                        self.emit("zap", 0.5)
                        self.burst(x0 + ux * L, y0 + uy * L, 3, 300 * self.s, self.col(i), 0.4, 3 * self.s)
        dying = [k for k, o in enumerate(self.cores) if o["alive"] and o["hp"] <= 0]
        for k in dying:
            o = self.cores[k]
            o["alive"] = False
            self.alive -= 1
            x, y = pos[k]
            self.burst(x, y, 40, 600 * self.s, self.col(k), 1.2, 5 * self.s, kind=1)
            self.shatter_arc(x, y, self.cr, 0, TAU, self.col(k), 4 * self.s, 300 * self.s)
            self.emit("break", 1.0)
            killer = self.cores[k].get("by", k)
            self.owner = [killer if w == k else w for w in self.owner]
        if self.alive <= 1:
            self.climax()

    def on_climax(self):
        for i, c in enumerate(self.cores):
            if c["alive"]:
                x, y = self.core_pos(i)
                self.burst(x, y, 60, 900 * self.s, self.col(i), 1.6, 5 * self.s)

    def force_finish(self):
        best = max(range(self.n), key=lambda i: (self.cores[i]["alive"], self.cores[i]["hp"]))
        for i, c in enumerate(self.cores):
            if i != best and c["alive"]:
                c["hp"] = 0.0
                c["by"] = best
        self.step(0.0)

    def draw(self, cv):
        sec = TAU / self.n
        for i in range(self.n):
            a = self.cores[i]["base"] + self.orbit * self.t
            cv.pie(self.cx, self.cy, self.A, a - sec / 2, a + sec / 2, dim(self.col(self.owner[i]), 0.16))
        for i in range(self.n):
            a = self.cores[i]["base"] + self.orbit * self.t - sec / 2
            cv.line(self.cx, self.cy, self.cx + math.cos(a) * self.A, self.cy + math.sin(a) * self.A,
                    dim(self.col(self.owner[i]), 0.45), 1.5 * self.s)
        cv.circle(self.cx, self.cy, self.A, dim(self.col(0), 0.6), 2 * self.s)
        bw = self.p["beam"] * self.s
        for (x0, y0, x1, y1, i) in self.beams:
            cv.line(x0, y0, x1, y1, self.col(i), bw)
            cv.line(x0, y0, x1, y1, mix(self.col(i), WHITE, 0.7), max(1.0, bw * 0.35))
        for i, c in enumerate(self.cores):
            if not c["alive"]:
                continue
            x, y = self.core_pos(i)
            col = self.col(i)
            hot = self.t - c["hit"] < 0.08
            cv.circle(x, y, self.cr, mix(dim(col, 0.35), WHITE, 0.4) if hot else dim(col, 0.3))
            cv.circle(x, y, self.cr, col, 2 * self.s)
            f = max(0.0, c["hp"]) / self.hp0
            cv.arc(x, y, self.cr + 7 * self.s, -math.pi / 2, -math.pi / 2 + TAU * f, mix(col, WHITE, 0.3), 4 * self.s)
            cv.circle(x, y, self.cr * 0.35, mix(col, WHITE, 0.6))
        self.fx.draw(cv, self.t)


class Snake(Scene):
    META = {
        "id": "snake", "fill": "goal", "name": "Кольцевая змейка", "accent": "#FFD23F",
        "description": "Змейка в круглой арене охотится за едой и растёт, пока не взорвётся радугой.",
        "params": [
            rng_("speed", "Скорость", 150, 900, 10, 420, rand=[300, 600]),
            rng_("turn", "Поворот, °/с", 60, 720, 10, 260, rand=[160, 420]),
            rng_("food", "Еды на поле", 1, 12, 1, 5, rand=[3, 8]),
            rng_("growth", "Рост за еду", 1, 8, 1, 3, rand=[2, 5]),
            rng_("goal", "Цель: длина", 20, 300, 1, 120, rand=[60, 180]),
            rng_("size", "Толщина", 6, 30, 1, 14, rand=[9, 18]),
            rng_("arena", "Арена, %", 50, 100, 1, 92, rand=[75, 96]),
            bool_("rainbow", "Радужное тело", True),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.A = (min(self.W, self.H) / 2 - 12 * s) * p["arena"] / 100.0
        self.size = p["size"] * s
        self.gap = self.size * 0.8
        self.v = p["speed"] * s
        self.turn = math.radians(p["turn"])
        self.x, self.y = self.cx, self.cy
        self.head = r.random() * TAU
        self.len0 = 6
        self.length = float(self.len0)
        self.goal = int(p["goal"])
        self.path = [(self.x, self.y)]
        self.walked = 0.0
        self.food = [self.place() for _ in range(int(p["food"]))]
        self.wob = r.random() * TAU
        self.alive = True

    def place(self):
        r = self.rng
        a, d = r.random() * TAU, math.sqrt(r.random()) * (self.A - self.size * 2)
        return [self.cx + math.cos(a) * d, self.cy + math.sin(a) * d, self.t]

    def progress(self):
        return min(1.0, (self.length - self.len0) / (self.goal - self.len0))

    def step(self, dt):
        if not self.alive:
            return
        if self.food:
            fx, fy, _ = min(self.food, key=lambda f: (f[0] - self.x) ** 2 + (f[1] - self.y) ** 2)
            want = math.atan2(fy - self.y, fx - self.x)
            self.head += clamp(wrap(want - self.head), -self.turn * dt, self.turn * dt)
        self.head += math.sin(self.t * 5 + self.wob) * 0.9 * dt
        v = self.v * clamp(0.8 + 0.2 * self.ease, 0.8, 1.3)
        self.x += math.cos(self.head) * v * dt
        self.y += math.sin(self.head) * v * dt
        dx, dy = self.x - self.cx, self.y - self.cy
        d = math.hypot(dx, dy)
        if d > self.A - self.size:
            nx, ny = dx / d, dy / d
            ux, uy = math.cos(self.head), math.sin(self.head)
            vn = ux * nx + uy * ny
            if vn > 0:
                self.head = math.atan2(uy - 2 * vn * ny, ux - 2 * vn * nx)
                self.emit("bounce", 0.5)
            self.x, self.y = self.cx + nx * (self.A - self.size), self.cy + ny * (self.A - self.size)
        last = self.path[-1]
        if math.hypot(self.x - last[0], self.y - last[1]) >= self.gap * 0.5:
            self.path.append((self.x, self.y))
            keep = int(self.length * 2) + 4
            if len(self.path) > keep:
                del self.path[:len(self.path) - keep]
        for f in self.food:
            if (f[0] - self.x) ** 2 + (f[1] - self.y) ** 2 < (self.size * 1.6) ** 2:
                self.burst(f[0], f[1], 12, 300 * self.s, self.col(int(self.length)), 0.6, 3 * self.s)
                self.length += self.p["growth"] * clamp(self.ease, 0.35, 3.0)
                self.emit("pop", 0.3 + 0.7 * self.progress())
                f[:] = self.place()
                if self.length >= self.goal:
                    self.climax()
                    break

    def body(self):
        """Body points, head first, every `gap` pixels back along the path."""
        n = int(self.length)
        pts = list(reversed(self.path))
        return pts[0:2 * n:2]

    def seg_color(self, i, n):
        if self.p["rainbow"]:
            k = (i / max(1, n)) * (len(self.pal) - 1)
            a = int(k)
            return mix(self.col(a), self.col(a + 1), k - a)
        return self.col(0) if i % 2 == 0 else mix(self.col(0), WHITE, 0.25)

    def on_climax(self):
        self.alive = False
        pts = self.body()
        for i, (x, y) in enumerate(pts):
            self.burst(x, y, 3, 500 * self.s, self.seg_color(i, len(pts)), 1.4, 4 * self.s)
        for f in self.food:
            self.burst(f[0], f[1], 6, 300 * self.s, WHITE, 0.8, 3 * self.s)
        self.food = []

    def draw(self, cv):
        cv.circle(self.cx, self.cy, self.A, dim(self.col(1), 0.55), 3 * self.s)
        for (x, y, t0) in self.food:
            k = min(1.0, (self.t - t0) * 4)
            pulse = 1 + 0.15 * math.sin(self.t * 8 + x)
            cv.circle(x, y, self.size * 0.55 * k * pulse, WHITE)
            cv.circle(x, y, self.size * 0.9 * k * pulse, self.col(3), 2 * self.s)
        if self.alive:
            pts = self.body()
            n = len(pts)
            for i in range(n - 1, -1, -1):
                x, y = pts[i]
                cv.circle(x, y, self.size * (1.0 - 0.35 * i / max(1, n)), self.seg_color(i, n))
            ex, ey = math.cos(self.head), math.sin(self.head)
            for side in (-1, 1):
                px = self.x + ex * self.size * 0.35 - ey * side * self.size * 0.45
                py = self.y + ey * self.size * 0.35 + ex * side * self.size * 0.45
                cv.circle(px, py, self.size * 0.22, WHITE)
        cv.text(str(int(self.length)), self.cx, self.cy - self.A + 40 * self.s, 30 * self.s, dim(WHITE, 0.8))
        self.fx.draw(cv, self.t)
