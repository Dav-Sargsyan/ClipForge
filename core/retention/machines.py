"""Scenes with a machine in the middle: the hex breaker and the rotating spiral funnel."""
import math

import numpy as np

from .base import TAU, WHITE, Scene, clamp, dim, mix
from .params import rng_

SQ3 = math.sqrt(3.0)


class Breaker(Scene):
    META = {
        "id": "breaker", "fill": "layers", "name": "Разрушитель", "accent": "#9B5CFF",
        "description": "Быстрые шары разбивают сотовый кластер по одной ячейке, ускоряясь с каждым ударом.",
        "params": [
            rng_("layers", "Слоёв сот", 2, 9, 1, 4, rand=[3, 6]),
            rng_("hex", "Размер соты", 14, 40, 1, 26, rand=[18, 32]),
            rng_("hp", "Прочность", 1, 5, 1, 1, rand=[1, 2]),
            rng_("balls", "Шаров", 1, 6, 1, 3, rand=[2, 5]),
            rng_("speed", "Скорость", 300, 2000, 10, 1000, rand=[700, 1400]),
            rng_("speedup", "Ускорение за удар, %", 0, 5, 0.1, 1.0, rand=[0, 2]),
            rng_("ball", "Размер шара", 6, 30, 1, 12, rand=[8, 18]),
            rng_("gravity", "Гравитация", 0, 1500, 10, 0, rand=[0, 500]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        L = int(p["layers"])
        self.A = min(self.W, self.H) / 2 - 16 * s
        h = min(p["hex"] * s, self.A * 0.62 / (SQ3 * L + 1))
        self.h = h
        xs, ys, ring = [], [], []
        for q in range(-L, L + 1):
            for rr in range(max(-L, -q - L), min(L, -q + L) + 1):
                xs.append(self.cx + h * SQ3 * (q + rr / 2.0))
                ys.append(self.cy + h * 1.5 * rr)
                ring.append(max(abs(q), abs(rr), abs(-q - rr)))
        self.xs, self.ys = np.array(xs), np.array(ys)
        self.ring = np.array(ring)
        self.hp0 = float(p["hp"])
        self.hp = np.full(len(xs), self.hp0)
        self.flash = np.full(len(xs), -9.0)
        self.cr = h * 0.93
        self.v0 = p["speed"] * s
        self.g = p["gravity"] * s
        self.balls = []
        for i in range(int(p["balls"])):
            a = r.random() * TAU
            br = p["ball"] * s
            d = self.A - br - 4 * s
            aim = a + math.pi + (r.random() - 0.5) * 1.2
            self.balls.append([self.cx + math.cos(a) * d, self.cy + math.sin(a) * d,
                               math.cos(aim) * self.v0, math.sin(aim) * self.v0, br, i])
        self.total = self.hp.sum()

    def progress(self):
        return 1.0 - np.clip(self.hp, 0, None).sum() / self.total

    def step(self, dt):
        for b in self.balls:
            b[3] += self.g * dt
            sp = math.hypot(b[2], b[3])
            nsub = max(1, int(math.ceil(sp * dt / (0.5 * min(b[4], self.cr)))))
            h = dt / nsub
            for _ in range(nsub):
                b[0] += b[2] * h
                b[1] += b[3] * h
                self.walls(b)
                self.cells(b)

    def walls(self, b):
        dx, dy = b[0] - self.cx, b[1] - self.cy
        d = math.hypot(dx, dy) or 1e-9
        if d + b[4] > self.A:
            nx, ny = dx / d, dy / d
            b[0], b[1] = self.cx + nx * (self.A - b[4]), self.cy + ny * (self.A - b[4])
            vn = b[2] * nx + b[3] * ny
            if vn > 0:
                b[2] -= 2 * vn * nx
                b[3] -= 2 * vn * ny
                self.emit("tick", 0.4)
            sp = math.hypot(b[2], b[3])
            if sp < self.v0 * 0.5:
                b[2], b[3] = b[2] / sp * self.v0, b[3] / sp * self.v0

    def cells(self, b):
        dx, dy = b[0] - self.xs, b[1] - self.ys
        d2 = dx * dx + dy * dy
        rr = (self.cr + b[4]) ** 2
        cand = (self.hp > 0) & (d2 < rr)
        if not cand.any():
            return
        i = int(np.argmin(np.where(cand, d2, np.inf)))
        d = math.sqrt(d2[i]) or 1e-9
        nx, ny = dx[i] / d, dy[i] / d
        b[0], b[1] = self.xs[i] + nx * (self.cr + b[4]), self.ys[i] + ny * (self.cr + b[4])
        vn = b[2] * nx + b[3] * ny
        if vn >= 0:
            return
        b[2] -= 2 * vn * nx
        b[3] -= 2 * vn * ny
        sp = math.hypot(b[2], b[3])
        k = min(1.0 + self.p["speedup"] / 100.0, self.v0 * 3 / max(sp, 1e-6))
        b[2] *= k
        b[3] *= k
        self.hp[i] -= self.ease
        self.flash[i] = self.t
        if self.hp[i] <= 0:
            self.smash(i)
        else:
            self.emit("bounce", 0.6)

    def smash(self, i):
        c = self.col(self.ring[i])
        self.burst(self.xs[i], self.ys[i], 7, 380 * self.s, c, 1.0, self.h * 0.7, kind=1)
        self.burst(self.xs[i], self.ys[i], 5, 250 * self.s, WHITE, 0.5, 3 * self.s)
        self.emit("break", 0.5 + 0.5 * self.progress())
        if not (self.hp > 0).any():
            self.climax()

    def force_finish(self):
        for i in np.nonzero(self.hp > 0)[0]:
            self.hp[i] = 0
            self.burst(self.xs[i], self.ys[i], 3, 500 * self.s, self.col(self.ring[i]), 1.2, self.h * 0.7, kind=1)
        self.emit("break", 1.0)
        self.climax()

    def on_climax(self):
        self.burst(self.cx, self.cy, 60, 900 * self.s, WHITE, 1.4, 4 * self.s)

    def draw(self, cv):
        cv.circle(self.cx, self.cy, self.A, dim(self.col(1), 0.5), 2 * self.s)
        ang = [math.radians(30 + 60 * k) for k in range(6)]
        ox = [math.cos(a) * self.h * 0.92 for a in ang]
        oy = [math.sin(a) * self.h * 0.92 for a in ang]
        for i in np.nonzero(self.hp > 0)[0]:
            x, y = self.xs[i], self.ys[i]
            c = self.col(self.ring[i])
            pts = [(x + ox[k], y + oy[k]) for k in range(6)]
            f = self.hp[i] / self.hp0
            fill = mix(c, WHITE, 0.6) if self.t - self.flash[i] < 0.1 else dim(c, 0.15 + 0.3 * f)
            cv.poly(pts, fill)
            cv.poly(pts, c if f > 0.99 else dim(c, 0.6), fill=False, th=2 * self.s)
        for b in self.balls:
            c = self.col(b[5] + 3)
            cv.circle(b[0], b[1], b[4], c)
            cv.circle(b[0], b[1], b[4] * 0.5, mix(c, WHITE, 0.75))
        self.fx.draw(cv, self.t)


class Spiral(Scene):
    META = {
        "id": "spiral", "fill": "balls", "name": "Спиральные жёлоба", "accent": "#4CC9F0",
        "description": "Вращающаяся спираль, как архимедов винт, гонит шары по жёлобу в центр.",
        "params": [
            rng_("turns", "Витков", 2, 6, 1, 4, rand=[3, 5]),
            rng_("inner", "Радиус центра", 30, 140, 1, 60, rand=[45, 90]),
            rng_("groove", "Ширина жёлоба", 30, 120, 1, 70, rand=[50, 90]),
            rng_("spin", "Вращение, °/с", 10, 240, 5, 100, rand=[60, 160]),
            rng_("balls", "Шаров", 5, 120, 1, 40, rand=[20, 70]),
            rng_("ball", "Размер шара", 5, 30, 1, 13, rand=[9, 17]),
            rng_("gravity", "Гравитация", 300, 3000, 10, 1500, rand=[900, 2000]),
            rng_("thick", "Толщина стенки", 3, 14, 1, 7, rand=[5, 10]),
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
        self.total = int(p["balls"])
        pts = []
        for _ in range(self.total * 60):
            if len(pts) >= self.total:
                break
            a = r.random() * TAU
            d = r0 + b + (self.Ro - r0 - b) * math.sqrt(r.random())
            u = (d - r0) / b - ((a - self.rot) % TAU) / TAU
            fr = u - math.floor(u)
            k = math.floor(u)
            room = self.th / 2 + self.br * 1.05
            outer = self.r0 + self.b * (k + 1 + ((a - self.rot) % TAU) / TAU)
            if k < 0 or fr * b < room or (k + 1 < self.turns and (1 - fr) * b < room) or d + self.br > min(outer, self.Ro) - (self.th / 2 if k + 1 < self.turns else 0):
                continue
            x, y = self.cx + math.cos(a) * d, self.cy + math.sin(a) * d
            if any((x - q[0]) ** 2 + (y - q[1]) ** 2 < (2.1 * self.br) ** 2 for q in pts):
                continue
            pts.append((x, y))
        self.total = len(pts)
        self.pos = np.array(pts, np.float64).reshape(-1, 2)
        self.vel = np.zeros_like(self.pos)
        self.ci = np.arange(len(pts)) % 6
        self.collected = 0
        self.w = math.radians(p["spin"])

    def progress(self):
        return self.collected / max(1, self.total)

    def step(self, dt):
        if len(self.pos) == 0:
            return
        w = self.w * clamp(self.ease, 0.4, 3.0)
        self.rot += w * dt
        self.vel[:, 1] += self.g * dt
        self.pos += self.vel * dt
        self.pairs()
        dx, dy = self.pos[:, 0] - self.cx, self.pos[:, 1] - self.cy
        d = np.hypot(dx, dy) + 1e-9
        phi = np.arctan2(dy, dx)
        th_b = (phi - self.rot) % TAU
        u = (d - self.r0) / self.b - th_b / TAU
        k = np.floor(u)
        gone = k < 0
        if gone.any():
            for i in np.nonzero(gone)[0]:
                self.burst(self.pos[i, 0], self.pos[i, 1], 8, 260 * self.s, self.col(self.ci[i]), 0.6, 3 * self.s)
                self.collected += 1
                self.emit("pop", 0.4 + 0.6 * self.collected / self.total)
            keep = ~gone
            self.pos, self.vel, self.ci = self.pos[keep], self.vel[keep], self.ci[keep]
            dx, dy, d, phi, th_b, k = dx[keep], dy[keep], d[keep], phi[keep], th_b[keep], k[keep]
            if self.collected >= self.total:
                self.climax()
                return
        self.walls(w, dx, dy, d, phi, th_b, k)

    def walls(self, w, dx, dy, d, phi, th_b, k):
        rp = self.b / TAU
        cphi, sphi = np.cos(phi), np.sin(phi)
        # outward normal of the spiral arm near the ball (tilted a little from the radius)
        nx, ny = d * cphi + rp * sphi, d * sphi - rp * cphi
        nn = np.hypot(nx, ny)
        nx, ny = nx / nn, ny / nn
        wvx, wvy = -w * dy, w * dx
        half = self.th / 2 + self.br
        r_in = self.r0 + self.b * (th_b / TAU + k)
        pen_in = (r_in + half) - d
        hit_in = (k >= 0) & (k <= self.turns - 1) & (pen_in > 0)
        self.contact(hit_in, pen_in, nx, ny, cphi, sphi, wvx, wvy, 1.0)
        r_out = self.r0 + self.b * (th_b / TAU + k + 1)
        arm = k + 1 <= self.turns - 1
        pen_out = np.where(arm, d - (r_out - half), d - (self.Ro - self.br))
        hit_out = pen_out > 0
        self.contact(hit_out & arm, pen_out, nx, ny, cphi, sphi, wvx, wvy, -1.0)
        self.contact(hit_out & ~arm, pen_out, cphi, sphi, cphi, sphi, 0 * wvx, 0 * wvy, -1.0)

    def contact(self, m, pen, nx, ny, cphi, sphi, wvx, wvy, sign):
        if not m.any():
            return
        self.pos[m, 0] += sign * cphi[m] * pen[m]
        self.pos[m, 1] += sign * sphi[m] * pen[m]
        n_x, n_y = sign * nx[m], sign * ny[m]
        rvx, rvy = self.vel[m, 0] - wvx[m], self.vel[m, 1] - wvy[m]
        vn = rvx * n_x + rvy * n_y
        imp = np.where(vn < 0, -1.25 * vn, 0.0)
        rvx, rvy = rvx + imp * n_x, rvy + imp * n_y
        vn2 = rvx * n_x + rvy * n_y
        tx, ty = rvx - vn2 * n_x, rvy - vn2 * n_y
        rvx, rvy = rvx - 0.003 * tx, rvy - 0.003 * ty
        self.vel[m, 0], self.vel[m, 1] = rvx + wvx[m], rvy + wvy[m]
        strong = imp > 250 * self.s
        if strong.any():
            self.emit("tick", min(1.0, float(imp.max()) / (900 * self.s)))

    def pairs(self):
        n = len(self.pos)
        if n < 2:
            return
        dp = self.pos[:, None, :] - self.pos[None, :, :]
        d2 = (dp ** 2).sum(-1)
        lim = (2 * self.br) ** 2
        I, J = np.nonzero(np.triu(d2 < lim, 1))
        if len(I) == 0:
            return
        d = np.sqrt(d2[I, J]) + 1e-9
        n_ = dp[I, J] / d[:, None]
        ov = (2 * self.br - d) * 0.5
        np.add.at(self.pos, I, n_ * ov[:, None])
        np.add.at(self.pos, J, -n_ * ov[:, None])
        rv = self.vel[I] - self.vel[J]
        vn = (rv * n_).sum(-1)
        imp = np.where(vn < 0, -0.6 * vn, 0.0)
        np.add.at(self.vel, I, n_ * imp[:, None])
        np.add.at(self.vel, J, -n_ * imp[:, None])

    def force_finish(self):
        for i in range(len(self.pos)):
            self.burst(self.pos[i, 0], self.pos[i, 1], 6, 300 * self.s, self.col(self.ci[i]), 0.7, 3 * self.s)
        self.collected = self.total
        self.pos = self.pos[:0]
        self.vel = self.vel[:0]
        self.ci = self.ci[:0]
        self.emit("pop", 1.0)
        self.climax()

    def on_climax(self):
        self.burst(self.cx, self.cy, 60, 800 * self.s, WHITE, 1.4, 4 * self.s)

    def draw(self, cv):
        flash = self.done and self.t - self.done_t < 0.6
        n = 48 * self.turns
        pts = []
        for i in range(n + 1):
            th = TAU * self.turns * i / n
            rr = self.r0 + self.b * th / TAU
            a = th + self.rot
            pts.append((self.cx + math.cos(a) * rr, self.cy + math.sin(a) * rr))
        c = mix(self.col(0), WHITE, 0.6) if flash else self.col(0)
        cv.poly(pts, c, fill=False, th=self.th, closed=False)
        cv.circle(self.cx, self.cy, self.Ro, dim(self.col(1), 0.9), self.th)
        cv.circle(self.cx, self.cy, self.r0 * 0.75, dim(self.col(2), 0.35))
        for (x, y), ci in zip(self.pos, self.ci):
            col = self.col(ci + 1)
            cv.circle(x, y, self.br, col)
            cv.circle(x, y, self.br * 0.45, mix(col, WHITE, 0.7))
        cv.text(str(self.collected), self.cx, self.cy, max(14.0, self.r0 * 0.55), WHITE)
        self.fx.draw(cv, self.t)
