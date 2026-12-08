"""Scenes driven by gravity: multiplier gates, Plinko, spike shaft, ball race, hourglass, colour sort."""
import colorsys
import math

import numpy as np

from .base import TAU, WHITE, Scene, clamp, dim, mix, wrap
from .params import rng_

GREY = (150, 150, 165)


class Multiply(Scene):
    META = {
        "id": "multiply", "fill": "goal", "name": "Множители x1–x4", "accent": "#FFD23F",
        "description": "Шары падают сквозь движущиеся ворота x2, x3, x4 и множатся до цели.",
        "params": [
            rng_("rows", "Рядов ворот", 1, 5, 1, 3, rand=[2, 4]),
            rng_("maxmul", "Макс. множитель", 2, 4, 1, 4, rand=[3, 4]),
            rng_("gate_speed", "Скорость ворот", 0, 3, 0.1, 1.0, rand=[0.4, 1.8]),
            rng_("rate", "Шаров в секунду", 1, 20, 0.5, 4, rand=[2, 8]),
            rng_("goal", "Цель", 100, 5000, 10, 1000, rand=[300, 2000]),
            rng_("gravity", "Гравитация", 300, 2000, 10, 900, rand=[600, 1300]),
            rng_("ball", "Размер шара", 4, 16, 1, 7, rand=[5, 10]),
        ],
    }
    MAXB = 320

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.g = p["gravity"] * s
        self.br = p["ball"] * s
        self.goal = int(p["goal"])
        maxm = int(p["maxmul"])
        n = int(p["rows"])
        top, bot = self.H * 0.28, self.H * 0.84
        span = self.W * 0.84
        self.rows = []
        for j in range(n):
            ng = 2 + (1 if r.random() < 0.5 else 0)
            cell = span / ng
            gw = cell * (0.62 + 0.2 * r.random())
            muls = [1 if r.random() < 0.2 else r.randint(2, maxm) for _ in range(ng)]
            if max(muls) < 2:
                muls[r.randint(0, ng - 1)] = maxm
            self.rows.append({"y": top + (bot - top) * (j + 0.5) / n, "n": ng, "w": gw, "cell": cell, "muls": muls,
                              "phase": r.random() * TAU, "amp": (cell - gw) / 2 + self.W * 0.03,
                              "speed": p["gate_speed"] * (0.6 + 0.8 * r.random()) * r.sign()})
        self.pos = np.zeros((0, 2))
        self.vel = np.zeros((0, 2))
        self.used = np.zeros(0, np.int64)
        self.ci = np.zeros(0, np.int64)
        self.count = 0
        self.acc = 0.0
        self.flash = -9.0

    def gate_x(self, row, i):
        base = self.cx - self.W * 0.42 + row["cell"] * (i + 0.5)
        return base + row["amp"] * math.sin(row["phase"] + row["speed"] * self.t)

    def progress(self):
        return min(1.0, self.count / self.goal)

    def step(self, dt):
        r = self.rng
        if not self.done:
            self.acc += dt * self.p["rate"] * clamp(self.ease, 0.35, 3.0)
            while self.acc >= 1.0:
                self.acc -= 1.0
                if len(self.pos) < self.MAXB:
                    self.pos = np.vstack([self.pos, [[self.cx + (r.random() - 0.5) * 40 * self.s, self.H * 0.07]]])
                    self.vel = np.vstack([self.vel, [[(r.random() - 0.5) * 260 * self.s, 80 * self.s]]])
                    self.used = np.append(self.used, 0)
                    self.ci = np.append(self.ci, 0)
                    self.emit("tick", 0.25)
        if len(self.pos) == 0:
            return
        prev_y = self.pos[:, 1].copy()
        self.vel[:, 1] += self.g * dt
        self.pos += self.vel * dt
        lo, hi = self.br, self.W - self.br
        left, right = self.pos[:, 0] < lo, self.pos[:, 0] > hi
        self.pos[left, 0] = lo
        self.vel[left, 0] = np.abs(self.vel[left, 0])
        self.pos[right, 0] = hi
        self.vel[right, 0] = -np.abs(self.vel[right, 0])
        for j, row in enumerate(self.rows):
            y = row["y"]
            if len(prev_y) < len(self.pos):     # copies start where they were made
                prev_y = np.concatenate([prev_y, self.pos[len(prev_y):, 1]])
            crossed = (prev_y < y) & (self.pos[:, 1] >= y) & ((self.used >> j) & 1 == 0)
            if not crossed.any():
                continue
            for gi in range(row["n"]):
                if len(crossed) < len(self.pos):     # copies made by the previous gate are not crossing
                    crossed = np.concatenate([crossed, np.zeros(len(self.pos) - len(crossed), bool)])
                inside = crossed &(np.abs(self.pos[:, 0] - self.gate_x(row, gi)) < row["w"] / 2)
                idx = np.nonzero(inside)[0]
                if len(idx) == 0:
                    continue
                m = row["muls"][gi]
                self.used[idx] |= 1 << j
                self.ci[idx] = m
                if m > 1:
                    self.split(idx, m)
                    self.emit("pop", 0.3 + 0.2 * m)
        out = self.pos[:, 1] > self.H + self.br
        if out.any():
            self.count += int(out.sum())
            keep = ~out
            self.pos, self.vel, self.used, self.ci = self.pos[keep], self.vel[keep], self.used[keep], self.ci[keep]
            self.emit("tick", 0.4)
        if not self.done and self.count >= self.goal:
            self.climax()

    def split(self, idx, m):
        new_p, new_v = [], []
        for k in range(1, m):
            off = (1 if k % 2 else -1) * ((k + 1) // 2) * 90 * self.s
            for i in idx:
                new_p.append(self.pos[i])
                new_v.append((self.vel[i, 0] + off, self.vel[i, 1]))
        room = self.MAXB - len(self.pos)
        if len(new_p) > room:
            self.count += len(new_p) - max(0, room)
            new_p, new_v = new_p[:max(0, room)], new_v[:max(0, room)]
        if new_p:
            n = len(new_p)
            src = np.repeat(idx, m - 1)[:n] if len(idx) else idx
            self.pos = np.vstack([self.pos, np.array(new_p)])
            self.vel = np.vstack([self.vel, np.array(new_v)])
            self.used = np.append(self.used, self.used[src])
            self.ci = np.append(self.ci, np.full(n, m))

    def force_finish(self):
        self.count = max(self.count, self.goal)
        self.climax()

    def on_climax(self):
        self.flash = self.t
        self.burst(self.cx, self.H * 0.12, 70, 900 * self.s, self.col(3), 1.5, 5 * self.s)

    def gate_color(self, m):
        return GREY if m <= 1 else self.col(m - 2)

    def draw(self, cv):
        s = self.s
        for row in self.rows:
            y = row["y"]
            for gi in range(row["n"]):
                x = self.gate_x(row, gi)
                m = row["muls"][gi]
                c = self.gate_color(m)
                cv.rect(x - row["w"] / 2, y - 10 * s, x + row["w"] / 2, y + 10 * s, dim(c, 0.3))
                cv.rect(x - row["w"] / 2, y - 10 * s, x + row["w"] / 2, y + 10 * s, c, fill=False, th=2 * s)
                cv.text("x%d" % m, x, y - 30 * s, 26 * s, c)
        cv.circle(self.cx, self.H * 0.07, 22 * s, dim(self.col(1), 0.5))
        cv.circle(self.cx, self.H * 0.07, 22 * s, self.col(1), 3 * s)
        for (x, y), ci in zip(self.pos, self.ci):
            c = self.gate_color(ci) if ci > 1 else WHITE
            cv.circle(x, y, self.br, c)
        hot = self.done and self.t - self.flash < 0.6
        cv.text(str(min(self.count, 999999)), 40 * s, 60 * s, 46 * s, self.col(3) if hot else WHITE, align="left")
        cv.text("/ %d" % self.goal, 40 * s, 112 * s, 22 * s, dim(WHITE, 0.6), align="left")
        self.fx.draw(cv, self.t)


class Plinko(Scene):
    META = {
        "id": "plinko", "fill": "balls", "name": "Плинко", "accent": "#00FF9C",
        "description": "Шарики сыплются сквозь треугольник штырьков и раскладываются по корзинам.",
        "params": [
            rng_("rows", "Рядов штырьков", 6, 16, 1, 11, rand=[8, 14]),
            rng_("balls", "Шаров всего", 20, 600, 5, 150, rand=[80, 300]),
            rng_("rate", "Шаров в секунду", 1, 40, 0.5, 8, rand=[4, 16]),
            rng_("ball", "Размер шара", 4, 16, 1, 8, rand=[6, 11]),
            rng_("peg", "Размер штырька", 3, 14, 1, 6, rand=[4, 8]),
            rng_("gravity", "Гравитация", 400, 2500, 10, 1300, rand=[900, 1800]),
            rng_("bounce", "Упругость", 0.2, 0.9, 0.05, 0.5, rand=[0.35, 0.65]),
        ],
    }

    def setup(self):
        p, s = self.p, self.s
        R = self.R = int(p["rows"])
        self.br = p["ball"] * s
        self.pr = p["peg"] * s
        self.dx = min(self.W * 0.9 / (R + 2), (self.H * 0.62) / max(1, R - 1) / 0.87)
        self.dx = max(self.dx, 2.4 * (self.br + self.pr))
        self.dy = self.dx * 0.87
        self.y0 = self.H * 0.1
        self.ylast = self.y0 + (R - 1) * self.dy
        self.bin_top = self.ylast + self.dy * 0.6
        self.floor = self.H - 6 * s
        half = (R + 2) / 2.0 * self.dx
        pegs = [self.cx + (i - (R + 1) / 2.0) * self.dx for i in range(R + 2)]
        self.bounds = [self.cx - half] + pegs + [self.cx + half]
        self.nb = len(self.bounds) - 1
        self.counts = [0] * self.nb
        mid = (self.nb - 1) / 2.0
        vals = ["0.5", "1", "2", "3", "5", "10", "25", "50", "100"]
        self.labels = [vals[min(len(vals) - 1, int(abs(i - mid)))] for i in range(self.nb)]
        self.flash = np.full((R, R + 2), -9.0)
        self.total = int(p["balls"])
        self.spawned = 0
        self.landed = 0
        self.acc = 1.0
        self.pos = np.zeros((0, 2))
        self.vel = np.zeros((0, 2))
        self.bi = np.zeros(0, np.int64)
        self.hot = [-9.0] * self.nb

    def progress(self):
        return self.landed / self.total

    def half_width(self, y):
        j = np.clip((y - self.y0) / self.dy, -1.0, self.R - 1)
        return (j + 2) / 2.0 * self.dx + 0.5 * self.dx

    def step(self, dt):
        r = self.rng
        if self.spawned < self.total:
            self.acc += dt * self.p["rate"] * clamp(self.ease, 0.35, 3.0)
            while self.acc >= 1.0 and self.spawned < self.total:
                self.acc -= 1.0
                self.spawned += 1
                self.pos = np.vstack([self.pos, [[self.cx + (r.random() - 0.5) * self.dx * 0.6, self.y0 - self.dy * 1.2]]])
                self.vel = np.vstack([self.vel, [[(r.random() - 0.5) * 40 * self.s, 0.0]]])
                self.bi = np.append(self.bi, -1)
        if len(self.pos) == 0:
            return
        self.vel[:, 1] += self.g() * dt
        self.pos += self.vel * dt
        x, y = self.pos[:, 0], self.pos[:, 1]
        e = self.p["bounce"]
        # pegs: only the nearest row can touch
        j = np.clip(np.round((y - self.y0) / self.dy), 0, self.R - 1).astype(np.int64)
        near = (np.abs(y - (self.y0 + j * self.dy)) < self.pr + self.br) & (self.bi < 0)
        if near.any():
            base = np.round((x - self.cx) / self.dx + (j + 1) / 2.0).astype(np.int64)
            for di in (-1, 0, 1):
                i = base + di
                ok = near & (i >= 0) & (i <= j + 1)
                px = self.cx + (i - (j + 1) / 2.0) * self.dx
                py = self.y0 + j * self.dy
                ddx, ddy = x - px, y - py
                d = np.hypot(ddx, ddy) + 1e-9
                hit = ok & (d < self.pr + self.br)
                if not hit.any():
                    continue
                nx, ny = ddx[hit] / d[hit], ddy[hit] / d[hit]
                nx = np.where(np.abs(nx) < 0.08, np.where(np.arange(len(nx)) % 2 == 0, 0.08, -0.08), nx)
                self.pos[hit, 0] = px[hit] + nx * (self.pr + self.br)
                self.pos[hit, 1] = py[hit] + ny * (self.pr + self.br)
                vn = self.vel[hit, 0] * nx + self.vel[hit, 1] * ny
                imp = np.where(vn < 0, -(1 + e) * vn, 0.0)
                self.vel[hit, 0] += imp * nx
                self.vel[hit, 1] += imp * ny
                self.flash[j[hit], np.clip(i[hit], 0, self.R + 1)] = self.t
                self.emit("tick", min(1.0, float(imp.max()) / (700 * self.s)))
                x, y = self.pos[:, 0], self.pos[:, 1]
        # side guides of the triangle, then the bins
        free = self.bi < 0
        hw = self.half_width(y) - self.br
        out = free & (np.abs(x - self.cx) > hw)
        if out.any():
            sg = np.sign(x[out] - self.cx)
            self.pos[out, 0] = self.cx + sg * hw[out]
            self.vel[out, 0] = -sg * np.abs(self.vel[out, 0]) * e
        enter = free & (self.pos[:, 1] > self.bin_top)
        if enter.any():
            self.bi[enter] = np.clip(np.searchsorted(self.bounds, self.pos[enter, 0]) - 1, 0, self.nb - 1)
        inbin = self.bi >= 0
        if inbin.any():
            b = self.bi[inbin]
            lo = np.array(self.bounds)[b] + self.br
            hi = np.array(self.bounds)[b + 1] - self.br
            xx = self.pos[inbin, 0]
            vx = self.vel[inbin, 0]
            vx = np.where((xx < lo) | (xx > hi), -vx * 0.5, vx)
            self.pos[inbin, 0] = np.clip(xx, lo, np.maximum(lo, hi))
            self.vel[inbin, 0] = vx
            top = np.array([self.stack_top(k) for k in b])
            landed = np.zeros(len(self.pos), bool)
            landed[np.nonzero(inbin)[0][self.pos[inbin, 1] + self.br >= top]] = True
            if landed.any():
                for k in self.bi[landed]:
                    self.counts[k] += 1
                    self.hot[k] = self.t
                self.landed += int(landed.sum())
                self.emit("pop", 0.35)
                keep = ~landed
                self.pos, self.vel, self.bi = self.pos[keep], self.vel[keep], self.bi[keep]
        if self.landed >= self.total:
            self.climax()

    def g(self):
        return self.p["gravity"] * self.s

    def per_row(self, k):
        return max(1, int((self.bounds[k + 1] - self.bounds[k]) / (2 * self.br)))

    def stack_top(self, k):
        rows = math.ceil(self.counts[k] / self.per_row(k))
        return max(self.bin_top + self.br, self.floor - rows * 2 * self.br)

    def force_finish(self):
        r = self.rng
        while self.landed < self.total:
            k = min(self.nb - 1, max(0, int(self.nb / 2 + (r.random() + r.random() + r.random() - 1.5) * self.nb / 3)))
            self.counts[k] += 1
            self.landed += 1
        self.pos, self.vel, self.bi = self.pos[:0], self.vel[:0], self.bi[:0]
        self.spawned = self.total
        self.climax()

    def on_climax(self):
        best = max(range(self.nb), key=lambda k: self.counts[k])
        x = (self.bounds[best] + self.bounds[best + 1]) / 2
        self.burst(x, self.floor - 60 * self.s, 60, 900 * self.s, self.col(2), 1.4, 5 * self.s)

    def draw(self, cv):
        s = self.s
        for side in (-1, 1):
            cv.line(self.cx + side * 1.5 * self.dx, self.y0 - self.dy,
                    self.cx + side * self.half_width(self.ylast), self.ylast, dim(self.col(1), 0.6), 2 * s)
        for j in range(self.R):
            for i in range(j + 2):
                px = self.cx + (i - (j + 1) / 2.0) * self.dx
                py = self.y0 + j * self.dy
                hot = self.t - self.flash[j, i] < 0.15
                cv.circle(px, py, self.pr * (1.35 if hot else 1.0), WHITE if hot else self.col(1))
        for k in range(self.nb):
            x0, x1 = self.bounds[k], self.bounds[k + 1]
            c = self.col(abs(k - (self.nb - 1) // 2) + 2)
            cv.line(x0, self.bin_top, x0, self.floor, dim(c, 0.7), 2 * s)
            n, per = self.counts[k], self.per_row(k)
            rows_vis = int((self.floor - self.bin_top) / (2 * self.br))
            shown = min(n, rows_vis * per)
            for q in range(shown):
                rr, cc = divmod(q, per)
                bx = x0 + (cc + 0.5) * (x1 - x0) / per
                cv.circle(bx, self.floor - self.br - rr * 2 * self.br, self.br * 0.92, c)
            hot = self.t - self.hot[k] < 0.12
            cv.text(self.labels[k], (x0 + x1) / 2, self.bin_top - 2 * s, max(9.0, min(18 * s, (x1 - x0) * 0.32)),
                    WHITE if hot else dim(c, 0.9))
        cv.line(self.bounds[-1], self.bin_top, self.bounds[-1], self.floor, dim(self.col(2), 0.7), 2 * s)
        for (x, y) in self.pos:
            cv.circle(x, y, self.br, self.col(0))
        cv.text("%d/%d" % (self.landed, self.total), 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), align="left")
        self.fx.draw(cv, self.t)


class Spikes(Scene):
    MAX_TRAIL = 0.25
    META = {
        "id": "spikes", "fill": "plats", "name": "Шахта с шипами", "accent": "#EF476F",
        "description": "Шар прыгает по полкам шахты, ломает их или проскальзывает в щель — до финиша.",
        "params": [
            rng_("plats", "Полок", 5, 40, 1, 15, rand=[8, 24]),
            rng_("spacing", "Шаг полок", 120, 400, 5, 220, rand=[170, 300]),
            rng_("gap", "Ширина щели", 40, 300, 5, 110, rand=[70, 160]),
            rng_("gap_speed", "Скорость щели", 0, 4, 0.1, 1.2, rand=[0.5, 2.2]),
            rng_("hp", "Прочность полки", 1, 8, 1, 3, rand=[2, 5]),
            rng_("gravity", "Гравитация", 600, 3000, 10, 1600, rand=[1200, 2200]),
            rng_("ball", "Размер шара", 10, 40, 1, 18, rand=[13, 24]),
            rng_("width", "Ширина шахты, %", 40, 95, 1, 70, rand=[55, 85]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.n = int(p["plats"])
        self.sp = p["spacing"] * s
        ws = self.W * p["width"] / 100.0
        self.xl, self.xr = self.cx - ws / 2, self.cx + ws / 2
        self.br = p["ball"] * s
        self.gw = clamp(p["gap"] * s, self.br * 2.4, ws * 0.7)
        self.g = p["gravity"] * s
        self.pt = 14 * s
        self.hp0 = float(p["hp"])
        self.plats = []
        for i in range(self.n):
            self.plats.append({"y": (i + 1) * self.sp, "hp": self.hp0, "alive": True, "phase": r.random() * TAU,
                               "speed": p["gap_speed"] * (0.7 + 0.6 * r.random()) * r.sign(), "hit": -9.0})
        self.amp = (ws - self.gw) / 2 - 8 * s
        self.floor_y = (self.n + 1) * self.sp
        self.x, self.y = self.cx + (r.random() - 0.5) * ws * 0.3, self.sp * 0.3
        self.vx, self.vy = (r.random() - 0.5) * 200 * s, 0.0
        self.kick = math.sqrt(2 * self.g * self.sp * 0.55)
        self.k = 0
        self.cam = self.y - self.H * 0.38

    def gap_x(self, pl):
        return self.cx + self.amp * math.sin(pl["phase"] + pl["speed"] * self.t)

    def progress(self):
        if self.k >= self.n:
            return 1.0
        part = 1.0 - max(0.0, self.plats[self.k]["hp"]) / self.hp0
        return (self.k + part * 0.6) / self.n

    def step(self, dt):
        s, r = self.s, self.rng
        py = self.y
        self.vy += self.g * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.x < self.xl + self.br or self.x > self.xr - self.br:
            side = -1 if self.x < self.cx else 1
            self.x = self.cx + side * ((self.xr - self.xl) / 2 - self.br)
            self.vx = -side * max(abs(self.vx), 150 * s)
            self.emit("tick", 0.5)
        while self.k < self.n and (not self.plats[self.k]["alive"] or self.y - self.br > self.plats[self.k]["y"] + self.pt / 2):
            self.k += 1
        if self.k < self.n and self.vy > 0:
            pl = self.plats[self.k]
            top = pl["y"] - self.pt / 2
            if py + self.br <= top + 1e-6 < self.y + self.br or (top < self.y + self.br < pl["y"] + self.pt / 2):
                if abs(self.x - self.gap_x(pl)) >= self.gw / 2 - self.br * 0.8:
                    self.land(pl, top)
        if self.y + self.br >= self.floor_y and self.vy > 0:
            self.y = self.floor_y - self.br
            self.vy = -max(self.vy * 0.6, self.kick * 0.8)
            self.emit("bounce", 0.8)
            self.climax()
        target = self.y - self.H * 0.38
        self.cam += (target - self.cam) * min(1.0, dt * 5)

    def land(self, pl, top):
        s, r = self.s, self.rng
        self.y = top - self.br
        self.vy = -max(self.vy * 0.75, self.kick)
        self.vx = clamp(self.vx + (r.random() - 0.5) * 300 * s, -520 * s, 520 * s)
        pl["hp"] -= self.ease
        pl["hit"] = self.t
        if pl["hp"] <= 0:
            pl["alive"] = False
            self.shatter_plat(pl)
            self.vy = -self.kick * 0.35
        else:
            self.emit("bounce", 0.7)

    def shatter_plat(self, pl):
        c = self.col(self.plats.index(pl))
        gx = self.gap_x(pl)
        for (a, b) in ((self.xl, gx - self.gw / 2), (gx + self.gw / 2, self.xr)):
            n = max(2, int((b - a) / (30 * self.s)))
            for i in range(n):
                x = a + (b - a) * (i + 0.5) / n
                self.fx.add(self.t, x, pl["y"], (self.rng.random() - 0.5) * 500 * self.s,
                            -self.rng.random() * 400 * self.s, 0.9 + 0.5 * self.rng.random(), (b - a) / n,
                            c, 1, 0.0, (self.rng.random() - 0.5) * 8)
        self.emit("break", 0.5 + 0.5 * self.progress())

    def force_finish(self):
        for pl in self.plats[self.k:]:
            if pl["alive"]:
                pl["alive"] = False
                if pl["y"] - self.cam < self.H + 50 * self.s:
                    self.shatter_plat(pl)
        self.k = self.n
        self.climax()

    def on_climax(self):
        self.burst(self.x, self.y, 60, 900 * self.s, self.col(3), 1.5, 5 * self.s)

    def draw(self, cv):
        s, cam = self.s, self.cam
        wall = dim(self.col(4), 0.8)
        cv.line(self.xl, 0, self.xl, self.H, wall, 3 * s)
        cv.line(self.xr, 0, self.xr, self.H, wall, 3 * s)
        step = 46 * s
        y = math.floor(cam / step) * step
        while y < cam + self.H + step:
            sy = y - cam
            cv.poly([(self.xl, sy), (self.xl + 18 * s, sy + step / 2), (self.xl, sy + step)], dim(self.col(4), 0.55))
            cv.poly([(self.xr, sy), (self.xr - 18 * s, sy + step / 2), (self.xr, sy + step)], dim(self.col(4), 0.55))
            y += step
        for i, pl in enumerate(self.plats):
            if not pl["alive"]:
                continue
            sy = pl["y"] - cam
            if sy < -40 * s or sy > self.H + 40 * s:
                continue
            c = self.col(i)
            f = pl["hp"] / self.hp0
            fill = mix(c, WHITE, 0.6) if self.t - pl["hit"] < 0.08 else dim(c, 0.3 + 0.7 * f)
            gx = self.gap_x(pl)
            for (a, b) in ((self.xl + 2 * s, gx - self.gw / 2), (gx + self.gw / 2, self.xr - 2 * s)):
                if b > a:
                    cv.rect(a, sy - self.pt / 2, b, sy + self.pt / 2, fill)
            if f < 0.99:
                for q in range(int((1 - f) * 4) + 1):
                    x = self.xl + (q + 1) * (self.xr - self.xl) / 6
                    if abs(x - gx) > self.gw / 2:
                        cv.line(x - 6 * s, sy - self.pt / 2, x + 4 * s, sy + self.pt / 2, (10, 10, 14), 2 * s)
        fy = self.floor_y - cam
        if fy < self.H + 30 * s:
            sq = 24 * s
            n = int((self.xr - self.xl) / sq) + 1
            for q in range(n):
                for rr in range(2):
                    if (q + rr) % 2 == 0:
                        x = self.xl + q * sq
                        cv.rect(x, fy + rr * sq, min(x + sq, self.xr), fy + (rr + 1) * sq, WHITE)
        c = self.col(3)
        cv.circle(self.x, self.y - cam, self.br, c)
        cv.circle(self.x, self.y - cam, self.br * 0.5, mix(c, WHITE, 0.75))
        cv.text("%d/%d" % (min(self.k, self.n), self.n), 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), align="left")
        self.fx_draw_cam(cv)

    def fx_draw_cam(self, cv):
        cam = self.cam
        for (t0, x, y, vx, vy, life, size, color, kind, ang, spin) in self.fx.items:
            tau = self.t - t0
            if tau < 0 or tau >= life:
                continue
            a = 1.0 - tau / life
            px = x + vx * tau
            py = y + vy * tau + 0.5 * self.fx.g * tau * tau - cam
            c = dim(color, 0.35 + 0.65 * a)
            if kind == 0:
                cv.circle(px, py, size * (0.35 + 0.65 * a), c)
            else:
                an = ang + spin * tau
                dx, dy = math.cos(an) * size * 0.5, math.sin(an) * size * 0.5
                cv.line(px - dx, py - dy, px + dx, py + dy, c, max(1.5, size * 0.22))


def _seg_hit(px, py, r, x0, y0, x1, y1, th):
    """Closest point of a segment to a ball: (penetration, nx, ny, qx, qy) or None."""
    ex, ey = x1 - x0, y1 - y0
    L2 = ex * ex + ey * ey or 1e-9
    t = clamp(((px - x0) * ex + (py - y0) * ey) / L2, 0.0, 1.0)
    qx, qy = x0 + ex * t, y0 + ey * t
    dx, dy = px - qx, py - qy
    d = math.hypot(dx, dy)
    pen = r + th / 2 - d
    if pen <= 0:
        return None
    if d < 1e-9:
        return pen, -ey / math.sqrt(L2), ex / math.sqrt(L2), qx, qy
    return pen, dx / d, dy / d, qx, qy


class Race(Scene):
    MAX_TRAIL = 0.25
    META = {
        "id": "race", "fill": "length", "name": "Гонка шаров", "accent": "#C77DFF",
        "description": "Цветные шары мчатся вниз сквозь рампы, вертушки и штырьки — кто первым на финише?",
        "params": [
            rng_("racers", "Участников", 3, 10, 1, 6, rand=[4, 8]),
            rng_("length", "Длина трассы", 2000, 12000, 100, 5000, rand=[3000, 7000]),
            rng_("gravity", "Гравитация", 500, 2500, 10, 1300, rand=[1000, 1700]),
            rng_("ball", "Размер шара", 10, 30, 1, 17, rand=[13, 22]),
            rng_("bounce", "Упругость", 0.2, 0.9, 0.05, 0.45, rand=[0.3, 0.6]),
            rng_("spinners", "Вертушки, %", 0, 100, 1, 35, rand=[15, 60]),
            rng_("pegs", "Штырьки, %", 0, 100, 1, 35, rand=[15, 60]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.L = p["length"] * s
        self.xl, self.xr = self.W * 0.1, self.W * 0.9
        tw = self.xr - self.xl
        self.br = p["ball"] * s
        self.e = p["bounce"]
        self.segs, self.spins, self.pegs = [], [], []
        self.sec = 480 * s
        y = 260 * s
        th = 10 * s
        while y < self.L - 300 * s:
            u = r.random()
            if u < p["spinners"] / 100.0 * 0.6:
                count = 1 if r.random() < 0.5 else 2
                for k in range(count):
                    x = self.cx + (r.random() - 0.5) * tw * 0.3 if count == 1 else self.xl + tw * (0.27 + 0.46 * k)
                    self.spins.append([x, y + self.sec * 0.4, tw * (0.2 + 0.08 * r.random()), r.random() * TAU,
                                       r.sign() * (1.6 + 1.6 * r.random())])
            elif u < p["spinners"] / 100.0 * 0.6 + p["pegs"] / 100.0 * 0.6:
                gap = 78 * s
                rows = 4
                for j in range(rows):
                    n = int(tw / gap)
                    for i in range(n + (j % 2)):
                        x = self.xl + gap * (i + (0.5 if j % 2 == 0 else 0.0)) + gap * 0.25
                        if self.xl + 12 * s < x < self.xr - 12 * s:
                            self.pegs.append((x, y + j * gap * 0.85, 8 * s))
            elif r.random() < 0.5:
                gapw = self.br * 4.2
                self.segs.append((self.xl, y, self.cx - gapw / 2, y + tw * 0.2, th))
                self.segs.append((self.xr, y, self.cx + gapw / 2, y + tw * 0.2, th))
            else:
                left = r.random() < 0.5
                drop = tw * 0.3
                if left:
                    self.segs.append((self.xl, y, self.xr - self.br * 4.5, y + drop, th))
                else:
                    self.segs.append((self.xr, y, self.xl + self.br * 4.5, y + drop, th))
            y += self.sec
        self.floor = self.L + 220 * s
        self.segs.append((self.xl, self.floor, self.xr, self.floor, th))
        self.balls = []
        n = int(p["racers"])
        for i in range(n):
            x = self.xl + tw * (i + 0.5) / n
            self.balls.append({"x": x, "y": 80 * s + r.random() * 30 * s, "vx": (r.random() - 0.5) * 80 * s, "vy": 0.0,
                               "i": i, "still": 0.0, "place": 0})
        self.cols = [self.col(i) if i < len(self.pal) else
                     tuple(int(v * 255) for v in colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.75, 1.0)) for i in range(n)]
        self.order = []
        self.cam = 0.0

    def progress(self):
        lead = max(b["y"] for b in self.balls)
        return clamp(lead / self.L, 0.0, 1.0)

    def spin_seg(self, sp):
        cx, cy, L, a0, w = sp
        a = a0 + w * self.t
        dx, dy = math.cos(a) * L / 2, math.sin(a) * L / 2
        return cx - dx, cy - dy, cx + dx, cy + dy, w

    def step(self, dt):
        s, r = self.s, self.rng
        g = self.p["gravity"] * s * clamp(self.ease, 0.45, 1.6)
        for b in self.balls:
            b["vy"] += g * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            if b["x"] < self.xl + self.br:
                b["x"], b["vx"] = self.xl + self.br, abs(b["vx"]) * self.e
            elif b["x"] > self.xr - self.br:
                b["x"], b["vx"] = self.xr - self.br, -abs(b["vx"]) * self.e
            y0, y1 = b["y"] - self.sec, b["y"] + self.sec
            for (ax, ay, bx, by, th) in self.segs:
                if max(ay, by) < y0 or min(ay, by) > y1:
                    continue
                h = _seg_hit(b["x"], b["y"], self.br, ax, ay, bx, by, th)
                if h:
                    self.resolve(b, h, 0.0, 0.0)
            for sp in self.spins:
                if abs(sp[1] - b["y"]) > sp[2]:
                    continue
                ax, ay, bx, by, w = self.spin_seg(sp)
                h = _seg_hit(b["x"], b["y"], self.br, ax, ay, bx, by, 10 * s)
                if h:
                    qx, qy = h[3] - sp[0], h[4] - sp[1]
                    self.resolve(b, h, -w * qy, w * qx)
            for (px, py, pr) in self.pegs:
                if abs(py - b["y"]) > 40 * s:
                    continue
                dx, dy = b["x"] - px, b["y"] - py
                d = math.hypot(dx, dy)
                if d < pr + self.br and d > 1e-9:
                    self.resolve(b, (pr + self.br - d, dx / d, dy / d, px, py), 0.0, 0.0)
            sp_ = math.hypot(b["vx"], b["vy"])
            b["still"] = b["still"] + dt if sp_ < 30 * s else 0.0
            if b["still"] > 0.6:
                b["vx"], b["vy"], b["still"] = r.sign() * 260 * s, -200 * s, 0.0
            if not b["place"] and b["y"] >= self.L:
                self.order.append(b["i"])
                b["place"] = len(self.order)
                if len(self.order) == 1:
                    self.climax()
                else:
                    self.emit("pop", 0.8)
        bs = self.balls
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                a, c = bs[i], bs[j]
                dx, dy = a["x"] - c["x"], a["y"] - c["y"]
                d = math.hypot(dx, dy)
                if 1e-9 < d < 2 * self.br:
                    nx, ny = dx / d, dy / d
                    ov = (2 * self.br - d) / 2
                    a["x"] += nx * ov
                    a["y"] += ny * ov
                    c["x"] -= nx * ov
                    c["y"] -= ny * ov
                    vn = (a["vx"] - c["vx"]) * nx + (a["vy"] - c["vy"]) * ny
                    if vn < 0:
                        imp = -vn * 0.9
                        a["vx"] += nx * imp
                        a["vy"] += ny * imp
                        c["vx"] -= nx * imp
                        c["vy"] -= ny * imp
        lead = max(b["y"] for b in self.balls)
        target = clamp(lead - self.H * 0.6, -60 * s, self.floor + 60 * s - self.H)
        self.cam += (target - self.cam) * min(1.0, dt * 4)

    def resolve(self, b, h, wx, wy):
        pen, nx, ny = h[0], h[1], h[2]
        b["x"] += nx * pen
        b["y"] += ny * pen
        rvx, rvy = b["vx"] - wx, b["vy"] - wy
        vn = rvx * nx + rvy * ny
        if vn < 0:
            rvx -= (1 + self.e) * vn * nx
            rvy -= (1 + self.e) * vn * ny
            if vn < -250 * self.s:
                self.emit("bounce", min(1.0, -vn / (1200 * self.s)))
        b["vx"], b["vy"] = rvx + wx, rvy + wy

    def force_finish(self):
        lead = max(self.balls, key=lambda b: b["y"])
        if not lead["place"]:
            self.order.append(lead["i"])
            lead["place"] = 1
        self.climax()

    def on_climax(self):
        for k in range(5):
            self.burst(self.xl + (self.xr - self.xl) * (k + 0.5) / 5, self.L, 16, 900 * self.s, self.col(k), 1.6,
                       5 * self.s, kind=1, a0=-math.pi * 0.95, a1=-math.pi * 0.05)

    def draw(self, cv):
        s, cam = self.s, self.cam
        wall = dim(self.col(5), 0.7)
        cv.line(self.xl, 0, self.xl, self.H, wall, 3 * s)
        cv.line(self.xr, 0, self.xr, self.H, wall, 3 * s)
        lo, hi = cam - 60 * s, cam + self.H + 60 * s
        for (ax, ay, bx, by, th) in self.segs:
            if max(ay, by) < lo or min(ay, by) > hi:
                continue
            cv.line(ax, ay - cam, bx, by - cam, self.col(1), th)
        for sp in self.spins:
            if sp[1] < lo - sp[2] or sp[1] > hi + sp[2]:
                continue
            ax, ay, bx, by, _ = self.spin_seg(sp)
            cv.line(ax, ay - cam, bx, by - cam, self.col(3), 10 * s)
            cv.circle(sp[0], sp[1] - cam, 7 * s, WHITE)
        for (px, py, pr) in self.pegs:
            if lo < py < hi:
                cv.circle(px, py - cam, pr, self.col(2))
        fy = self.L - cam
        if -40 * s < fy < self.H + 40 * s:
            sq = 20 * s
            n = int((self.xr - self.xl) / sq) + 1
            for q in range(n):
                for rr in range(2):
                    if (q + rr) % 2 == 0:
                        x = self.xl + q * sq
                        cv.rect(x, fy + rr * sq, min(x + sq, self.xr), fy + (rr + 1) * sq, dim(WHITE, 0.9))
        for b in sorted(self.balls, key=lambda b: b["y"]):
            c = self.cols[b["i"]]
            y = b["y"] - cam
            cv.circle(b["x"], y, self.br, c)
            cv.circle(b["x"], y, self.br * 0.62, dim(c, 0.35))
            cv.text(str(b["i"] + 1), b["x"], y, self.br * 0.8, WHITE)
        # progress rail on the right
        x = self.W - 30 * s
        y0, y1 = 40 * s, self.H - 40 * s
        cv.line(x, y0, x, y1, dim(WHITE, 0.35), 2 * s)
        for b in self.balls:
            f = clamp(b["y"] / self.L, 0.0, 1.0)
            cv.circle(x, y0 + (y1 - y0) * f, 8 * s, self.cols[b["i"]])
        if self.order:
            w = self.cols[self.order[0]]
            cv.text("#%d" % (self.order[0] + 1), 40 * s, 44 * s, 34 * s, w, align="left")
        self.fx_draw_cam(cv)

    fx_draw_cam = Spikes.fx_draw_cam


class Hourglass(Scene):
    META = {
        "id": "hourglass", "fill": "fill", "name": "Песочные часы", "accent": "#F4E2B0",
        "description": "Цветной песок пересыпается сквозь горлышко и складывается в полосатую горку.",
        "params": [
            rng_("cell", "Песчинка", 3, 12, 1, 6, rand=[4, 8]),
            rng_("width", "Ширина колбы, %", 30, 90, 1, 62, rand=[45, 80]),
            rng_("fill", "Заполнение, %", 30, 100, 1, 85, rand=[60, 95]),
            rng_("flow", "Поток, песчинок/с", 20, 600, 5, 160, rand=[80, 300]),
            rng_("neck", "Горлышко", 1, 5, 1, 2, rand=[1, 3]),
            rng_("gravity", "Гравитация", 300, 2500, 10, 1300, rand=[800, 1800]),
            rng_("stripes", "Полос", 1, 12, 1, 6, rand=[3, 9]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        c = self.c = max(2, int(round(p["cell"] * s)))
        self.rows = int(self.H * 0.44 / c)
        self.Hh = self.rows * c
        wb = min(self.W * p["width"] / 100.0, self.Hh * 2.4)
        self.cols = int(wb / c) | 1
        self.mid = self.cols // 2
        self.nw = int(p["neck"]) * c
        self.wb = self.cols * c
        self.g = p["gravity"] * s
        rows, cols = self.rows, self.cols
        xoff = [abs(i - self.mid) * c for i in range(cols)]
        # bottom: number of cells that fit in each column (from the bottom up)
        self.cap = [sum(1 for k in range(rows) if xoff[i] <= self.w(self.Hh - (k + 0.5) * c) - c * 0.5) for i in range(cols)]
        # top: first row above the neck that is inside the glass
        self.floor_t = []
        for i in range(cols):
            f = rows
            for k in range(rows):
                if xoff[i] <= self.w((k + 0.5) * c) - c * 0.5:
                    f = k
                    break
            self.floor_t.append(f)
        level = int(rows * p["fill"] / 100.0)
        self.top_h = [max(0, level - self.floor_t[i]) for i in range(cols)]
        self.bot_h = [0] * cols
        self.top_img = np.zeros((rows, cols, 3), np.uint8)
        self.bot_img = np.zeros((rows, cols, 3), np.uint8)
        nst = int(p["stripes"])
        for i in range(cols):
            for k in range(self.floor_t[i], self.floor_t[i] + self.top_h[i]):
                band = int(k / max(1, level) * nst)
                base = self.col(band)
                j = 0.6 + 0.2 * r.random()     # a bit dim: a big bright area would drown in its own glow
                self.top_img[rows - 1 - k, i] = dim(base, j)
        self.total = sum(self.top_h)
        self.left = self.total
        self.landed = 0
        self.grains = []
        self.acc = 0.0
        self.flip = None

    def w(self, u):
        """Half width of the glass at distance u from the neck."""
        f = math.sin(math.pi / 2 * min(1.0, max(0.0, u) / (self.Hh * 0.8))) ** 0.75
        return self.nw / 2 + (self.wb / 2 - self.nw / 2) * f

    def progress(self):
        return self.landed / max(1, self.total)

    # ---- the top bulb
    def take_grain(self):
        """A grain from the surface above the neck: the sand sinks into a crater and the stripes come
        down in order."""
        i = self.mid
        if self.top_h[i] == 0:
            self.settle_top(1)
            if self.top_h[i] == 0:
                self.settle_top(0)
            if self.top_h[i] == 0:
                return None
        rows, k = self.rows, self.floor_t[i] + self.top_h[i] - 1
        color = tuple(int(v) for v in self.top_img[rows - 1 - k, i])
        self.top_img[rows - 1 - k, i] = 0
        self.top_h[i] -= 1
        self.left -= 1
        self.settle_top(1)
        return color

    def settle_top(self, thr):
        """Grains slide toward the middle while a column stands more than thr cells above its inner neighbour."""
        rows, mid = self.rows, self.mid
        moved = True
        while moved:
            moved = False
            for d in range(1, self.mid + 1):
                for i in (mid - d, mid + d):
                    if i < 0 or i >= self.cols or self.top_h[i] == 0:
                        continue
                    j = i + 1 if i < mid else i - 1
                    li = self.floor_t[i] + self.top_h[i]
                    lj = self.floor_t[j] + self.top_h[j]
                    if li > lj + thr:
                        self.top_img[rows - lj - 1, j] = self.top_img[rows - li, i]
                        self.top_img[rows - li, i] = 0
                        self.top_h[i] -= 1
                        self.top_h[j] += 1
                        moved = True

    # ---- the bottom bulb
    def deposit(self, i, color):
        cols = self.cols
        i = int(clamp(i, 0, cols - 1))
        if self.bot_h[i] >= self.cap[i]:
            for d in range(1, cols):
                for j in (i - d, i + d):
                    if 0 <= j < cols and self.bot_h[j] < self.cap[j]:
                        i = j
                        break
                else:
                    continue
                break
            else:
                return
        while True:
            options = [j for j in (i - 1, i + 1) if 0 <= j < cols and self.bot_h[j] < self.cap[j]
                       and self.bot_h[i] - self.bot_h[j] >= 1]
            if not options:
                break
            if len(options) == 2:
                lo = min(self.bot_h[j] for j in options)
                options = [j for j in options if self.bot_h[j] == lo]
            i = options[0] if len(options) == 1 else options[int(self.rng.random() * 2)]
        self.bot_img[self.rows - 1 - self.bot_h[i], i] = color
        self.bot_h[i] += 1
        self.landed += 1

    def step(self, dt):
        s, r = self.s, self.rng
        if self.left > 0:
            self.acc += dt * self.p["flow"] * clamp(self.ease, 0.35, 3.0)
            while self.acc >= 1.0 and self.left > 0:
                self.acc -= 1.0
                color = self.take_grain()
                if color is None:
                    break
                self.grains.append([self.cx + (r.random() - 0.5) * self.nw * 0.6, self.cy,
                                    (r.random() - 0.5) * 30 * s, 60 * s, color])
        keep = []
        floor = self.cy + self.Hh
        for gr in self.grains:
            gr[3] += self.g * dt
            gr[0] += gr[2] * dt
            gr[1] += gr[3] * dt
            i = int(round((gr[0] - self.cx) / self.c)) + self.mid
            i = int(clamp(i, 0, self.cols - 1))
            if gr[1] >= floor - self.bot_h[i] * self.c:
                self.deposit(i, gr[4])
                if self.landed % 4 == 0:
                    self.emit("tick", 0.15)
            else:
                keep.append(gr)
        self.grains = keep
        if self.left <= 0 and not self.grains and not self.done:
            self.climax()

    def force_finish(self):
        for gr in self.grains:
            self.deposit(int(round((gr[0] - self.cx) / self.c)) + self.mid, gr[4])
        self.grains = []
        while self.left > 0:
            color = self.take_grain()
            if color is None:
                break
            self.deposit(self.mid + int((self.rng.random() - 0.5) * 4), color)
        self.left = 0
        self.climax()

    def on_climax(self):
        self.burst(self.cx, self.cy + self.Hh * 0.6, 70, 800 * self.s, self.col(0), 1.5, 4 * self.s)

    def draw(self, cv):
        s, c = self.s, self.c
        x0 = self.cx - (self.mid + 0.5) * c
        cv.image(self.top_img, x0, self.cy - self.Hh, c)
        cv.image(self.bot_img, x0, self.cy, c)
        for gr in self.grains:
            cv.circle(gr[0], gr[1], c * 0.45, gr[4])
        glass = mix(self.col(1), WHITE, 0.3)
        n = 40
        for side in (-1, 1):
            for top in (-1, 1):
                pts = [(self.cx + side * (self.w(self.Hh * k / n) + c * 0.6), self.cy + top * self.Hh * k / n)
                       for k in range(n + 1)]
                cv.poly(pts, glass, fill=False, th=3 * s, closed=False)
        cap = self.wb / 2 + c * 2
        for top in (-1, 1):
            y = self.cy + top * (self.Hh + 6 * s)
            cv.rect(self.cx - cap, y - 5 * s, self.cx + cap, y + 5 * s, dim(self.col(0), 0.8))
        self.fx.draw(cv, self.t)


class ColorSort(Scene):
    META = {
        "id": "colorsort", "fill": "per", "name": "Сортировка цветов", "accent": "#FF8FAB",
        "description": "Пушка целится и отправляет каждый шар в колбу его цвета, пока всё не разложено.",
        "params": [
            rng_("colors", "Цветов", 2, 8, 1, 5, rand=[3, 6]),
            rng_("per", "Шаров на цвет", 3, 16, 1, 8, rand=[5, 10]),
            rng_("interval", "Пауза между выстрелами, с", 0.05, 1.0, 0.05, 0.3, rand=[0.15, 0.45]),
            rng_("flight", "Время полёта, с", 0.3, 1.2, 0.05, 0.6, rand=[0.45, 0.8]),
            rng_("turn", "Поворот пушки, °/с", 90, 1440, 10, 600, rand=[300, 900]),
            rng_("gravity", "Гравитация", 600, 3000, 10, 1600, rand=[1200, 2000]),
            rng_("ball", "Размер шара", 8, 30, 1, 16, rand=[12, 20]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        K, M = int(p["colors"]), int(p["per"])
        self.K, self.M = K, M
        if K <= len(self.pal):
            self.cols = list(self.pal[:K])
        else:
            self.cols = [tuple(int(v * 255) for v in colorsys.hsv_to_rgb(i / K, 0.75, 1.0)) for i in range(K)]
        br = p["ball"] * s
        sp = self.W * 0.88 / K
        br = min(br, sp / 3.2, (self.H * 0.52) / (2 * M + 3))
        self.br = br
        self.tw = br * 2.5
        self.bottom = self.H - 24 * s
        self.top = self.bottom - (2 * M + 2.5) * br
        self.tx = [self.cx + (i - (K - 1) / 2.0) * sp for i in range(K)]
        self.seq = [i for i in range(K) for _ in range(M)]
        r.shuffle(self.seq)
        self.qi = 0
        self.g = p["gravity"] * s
        self.lx, self.ly = self.cx, self.H * 0.2
        self.barrel = 48 * s
        self.aim = math.pi / 2
        self.timer = 0.4
        self.flying = []
        self.tubes = [[] for _ in range(K)]
        self.settled = 0
        self.total = K * M

    def progress(self):
        return self.settled / self.total

    def launch(self, tb):
        T = self.p["flight"] + 0.25 * abs(self.tx[tb] - self.lx) / self.W
        sx, sy = self.lx, self.ly
        dx, dy = self.tx[tb] - sx, (self.top - self.br) - sy
        vx = dx / T
        vy = (dy - 0.5 * self.g * T * T) / T
        return vx, vy

    def step(self, dt):
        s = self.s
        if self.qi < len(self.seq):
            tb = self.seq[self.qi]
            vx, vy = self.launch(tb)
            want = math.atan2(vy, vx)
            turn = math.radians(self.p["turn"]) * dt
            self.aim += clamp(wrap(want - self.aim), -turn, turn)
            self.timer -= dt * clamp(self.ease, 0.35, 3.0)
            if self.timer <= 0 and abs(wrap(want - self.aim)) < 0.03:
                self.flying.append([self.lx, self.ly, vx, vy, tb])
                self.qi += 1
                self.timer = self.p["interval"]
                self.emit("pop", 0.5)
        keep = []
        for f in self.flying:
            f[3] += self.g * dt
            f[0] += f[2] * dt
            f[1] += f[3] * dt
            tb = f[4]
            if f[3] > 0 and f[1] >= self.top - self.br:
                self.tubes[tb].append([f[1], f[3] * 0.7, False])
            else:
                keep.append(f)
        self.flying = keep
        for tb, balls in enumerate(self.tubes):
            for k, b in enumerate(balls):
                if b[2]:
                    continue
                rest = self.bottom - self.br - k * 2 * self.br
                b[1] += self.g * dt
                b[0] += b[1] * dt
                if b[0] >= rest:
                    b[0] = rest
                    if b[1] > 160 * s:
                        self.emit("bounce", min(1.0, b[1] / (1500 * s)))
                        b[1] = -b[1] * 0.35
                    else:
                        b[1] = 0.0
                        b[2] = True
                        self.settled += 1
                        if len(balls) == self.M and all(q[2] for q in balls):
                            self.burst(self.tx[tb], self.top, 20, 400 * s, self.cols[tb], 0.9, 4 * s)
                            self.emit("break", 0.6)
        if self.settled >= self.total:
            self.climax()

    def force_finish(self):
        self.flying = []
        for tb in range(self.K):
            n = self.seq.count(tb)
            self.tubes[tb] = [[self.bottom - self.br - k * 2 * self.br, 0.0, True] for k in range(n)]
        self.qi = len(self.seq)
        self.settled = self.total
        self.climax()

    def on_climax(self):
        for tb in range(self.K):
            self.burst(self.tx[tb], self.top, 18, 700 * self.s, self.cols[tb], 1.3, 4 * self.s)

    def draw(self, cv):
        s, br = self.s, self.br
        for tb in range(self.K):
            x, c = self.tx[tb], self.cols[tb]
            full = len(self.tubes[tb]) == self.M and all(q[2] for q in self.tubes[tb])
            hw = self.tw / 2
            pts = [(x - hw, self.top), (x - hw, self.bottom), (x + hw, self.bottom), (x + hw, self.top)]
            cv.poly(pts, c if full else dim(c, 0.55), fill=False, th=(4 if full else 2.5) * s, closed=False)
            for b in self.tubes[tb]:
                cv.circle(x, b[0], br * 0.94, c)
                cv.circle(x - br * 0.3, b[0] - br * 0.3, br * 0.3, mix(c, WHITE, 0.6))
        # the feed pipe with what comes next
        pw = br * 1.25
        cv.poly([(self.lx - pw, 0), (self.lx - pw, self.ly - 8 * s)], dim(WHITE, 0.4), fill=False, th=2 * s,
                closed=False)
        cv.poly([(self.lx + pw, 0), (self.lx + pw, self.ly - 8 * s)], dim(WHITE, 0.4), fill=False, th=2 * s,
                closed=False)
        for k in range(6):
            q = self.qi + k
            if q >= len(self.seq):
                break
            y = self.ly - 30 * s - k * 2.1 * br
            if y < -br:
                break
            cv.circle(self.lx, y, br * 0.9, self.cols[self.seq[q]])
        ex, ey = self.lx + math.cos(self.aim) * self.barrel, self.ly + math.sin(self.aim) * self.barrel
        cv.line(self.lx, self.ly, ex, ey, mix(self.col(0), WHITE, 0.3), 16 * s)
        cv.circle(self.lx, self.ly, 26 * s, dim(WHITE, 0.25))
        cv.circle(self.lx, self.ly, 26 * s, dim(WHITE, 0.8), 3 * s)
        for f in self.flying:
            cv.circle(f[0], f[1], br, self.cols[f[4]])
        cv.text("%d/%d" % (self.settled, self.total), 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), align="left")
        self.fx.draw(cv, self.t)
