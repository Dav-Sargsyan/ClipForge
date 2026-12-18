"""The laser duel: emblems fly inside a ring, each tied to the wall by a fan of thin lines.

The wall has SLOTS places and a place belongs to one player at most. Hitting the wall wins the places between the
hit and the player's own nearest lines; flying through somebody's line cuts it. No lines left: out of the game.
The twin is class Duel in ui/retention/retention.js: keep the random calls and the arithmetic in the same order."""
import math

import numpy as np

from . import icons
from .base import TAU, WHITE, Debris, Scene, dim, mix
from .params import CLEAN, rng_

SLOTS = 360
GATES = {2: [0.9], 3: [0.42, 0.9], 4: [0.25, 0.52, 0.9]}   # parts of the clip from which the next player may go out


def q(v):
    """Rounded to 1/1024: the last bits of sin and cos differ between Python and JS, and this game is chaotic."""
    return math.floor(v * 1024.0 + 0.5) / 1024.0


class Duel(Scene):
    META = {
        "id": "duel", "name": "Лазерная дуэль", "accent": "#12C4C8",
        "description": "Значки летают по кругу и тянут за собой лучи от стены. Пролетел сквозь чужие лучи — срезал их. "
                       "Остался без лучей — выбыл.",
        "style": dict(CLEAN, palette="laser", glow=0.12),
        "params": [
            rng_("teams", "Участников", 2, 4, 1, 3, rand=[2, 3]),
            rng_("lines", "Лучей на старте", 20, 85, 1, 72, rand=[56, 84]),
            rng_("reach", "Захват стены за удар", 20, 180, 5, 120, rand=[90, 150]),
            rng_("speed", "Скорость", 0.4, 2, 0.05, 0.9, rand=[0.75, 1.1]),
            rng_("ball", "Размер значка", 34, 80, 1, 56, rand=[50, 62]),
        ],
    }

    def setup(self):
        p, s, r = self.p, self.s, self.rng
        self.Ra = min(self.W, self.H) / 2 - 22 * s
        self.br = p["ball"] * s
        self.fx = Debris(160 * s)
        self.D = self.deadline if self.deadline else 40.0
        n = self.n0 = int(p["teams"])
        self.gates = GATES[n]
        order = r.shuffle(list(range(len(icons.ICONS))))
        self.ax = np.array([q(self.cx + math.cos(i * TAU / SLOTS) * self.Ra) for i in range(SLOTS)])
        self.ay = np.array([q(self.cy + math.sin(i * TAU / SLOTS) * self.Ra) for i in range(SLOTS)])
        self.own = np.full(SLOTS, -1, np.int64)       # who holds the place, -1: nobody
        self.born = np.full(SLOTS, -9.0)              # when the line shot out of the wall
        self.grow = 5.5 * self.Ra                     # how fast it reaches its player, px/s
        self.f = []
        self.texts = []
        self.win = None
        base = r.randint(0, SLOTS - 1)
        half = int(p["lines"]) // 2
        for i in range(n):
            k = base + i * SLOTS // n
            for j in range(-half, half + 1):
                self.own[(k + j) % SLOTS] = i
            a = (k % SLOTS) * TAU / SLOTS
            va = a + math.pi + (r.random() - 0.5) * 2.2
            self.f.append({"x": q(self.cx + math.cos(a) * self.Ra * 0.5), "y": q(self.cy + math.sin(a) * self.Ra * 0.5),
                           "ux": q(math.cos(va)), "uy": q(math.sin(va)), "alive": True, "ci": i, "ic": order[i], "hit": -9.0})

    def part(self):
        return self.t / self.D

    def progress(self):
        return min(1.0, self.part())

    def speed(self):
        """Calm at first, frantic at the end."""
        u = min(1.1, self.part())
        return self.p["speed"] * self.Ra * (1.0 + 2.2 * u * u)

    def alive(self):
        return [f for f in self.f if f["alive"]]

    def count(self, i):
        return int(np.count_nonzero(self.own == i))

    def overdue(self, f, fs):
        """Somebody should have left by now, and f is the weakest."""
        due = 0
        for g in self.gates:
            if self.part() > g + 0.04:
                due += 1
        if len(fs) <= self.n0 - due:
            return False
        c = self.count(f["ci"])
        for o in fs:
            if o is not f and self.count(o["ci"]) < c:
                return False
        return True

    def step(self, dt):
        r = self.rng
        fs = self.alive()
        if self.win is not None:
            return
        v = self.speed() * dt
        lim = self.Ra - self.br
        for f in fs:
            f["x"] += f["ux"] * v
            f["y"] += f["uy"] * v
            dx, dy = f["x"] - self.cx, f["y"] - self.cy
            d = math.sqrt(dx * dx + dy * dy)
            if d > lim and f["ux"] * dx + f["uy"] * dy > 0:
                nx, ny = dx / d, dy / d
                vn = f["ux"] * nx + f["uy"] * ny
                ux, uy = f["ux"] - 2 * vn * nx, f["uy"] - 2 * vn * ny
                t = (r.random() - 0.5) * 0.9                # a slight random turn: no endless polygons
                ux, uy = ux - uy * t, uy + ux * t
                if ux * nx + uy * ny > -0.3:                # never skate along the wall
                    k = -0.3 - (ux * nx + uy * ny)
                    ux, uy = ux + nx * k, uy + ny * k
                self.aim(f, ux, uy)
                f["x"], f["y"] = q(self.cx + nx * lim), q(self.cy + ny * lim)
                self.strike(f, fs, nx, ny)
        for i in range(len(fs)):
            for j in range(i + 1, len(fs)):
                self.collide(fs[i], fs[j])
        for f in fs:
            if f["alive"]:
                self.cut(f, fs)
        if not self.done and len(self.alive()) <= 1:
            self.climax()

    def aim(self, f, ux, uy):
        d = math.sqrt(ux * ux + uy * uy) or 1e-9
        f["ux"], f["uy"] = q(ux / d), q(uy / d)

    def collide(self, a, b):
        dx, dy = a["x"] - b["x"], a["y"] - b["y"]
        d2 = dx * dx + dy * dy
        if d2 >= 4 * self.br * self.br:
            return
        d = math.sqrt(d2) + 1e-9
        nx, ny = dx / d, dy / d
        vn = (a["ux"] - b["ux"]) * nx + (a["uy"] - b["uy"]) * ny
        if vn >= 0:
            return
        ax, ay, bx, by = a["ux"] - vn * nx, a["uy"] - vn * ny, b["ux"] + vn * nx, b["uy"] + vn * ny
        self.aim(a, ax, ay)
        self.aim(b, bx, by)
        ov = (2 * self.br - d) * 0.5
        a["x"], a["y"] = q(a["x"] + nx * ov), q(a["y"] + ny * ov)
        b["x"], b["y"] = q(b["x"] - nx * ov), q(b["y"] - ny * ov)
        mx, my = (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2
        self.burst(mx, my, 7, 260 * self.s, self.col(a["ci"]), 0.6, 4 * self.s)
        self.burst(mx, my, 7, 260 * self.s, self.col(b["ci"]), 0.6, 4 * self.s)
        self.emit("bounce", 0.8)

    def strike(self, f, fs, nx, ny):
        """A hit on the wall: take the free places up to the player's own nearest lines, or just a few."""
        me, own, u = f["ci"], self.own, self.part()
        h = int(math.floor(math.atan2(ny, nx) * SLOTS / TAU + 0.5)) % SLOTS
        weak = self.overdue(f, fs)
        got = []
        if u < 0.82 and not weak:
            for side in (1, -1):
                way = []
                for j in range(0 if side == 1 else 1, int(self.p["reach"])):
                    k = (h + side * j) % SLOTS
                    if own[k] == me:
                        got += way
                        break
                    if own[k] >= 0:
                        break
                    way.append(k)
        few = 1 if weak or u > 0.95 else 2
        if len(got) < 2 * few + 1:
            got = [k for k in [(h + j) % SLOTS for j in range(-few, few + 1)] if own[k] < 0]
        if u < 1.0:
            for k in got:
                own[k] = me
                self.born[k] = self.t
            if got:
                self.texts.append((self.t, self.cx + nx * (self.Ra - 44 * self.s), self.cy + ny * (self.Ra - 44 * self.s),
                                   "+%d" % len(got), me))
        self.burst(self.cx + nx * self.Ra, self.cy + ny * self.Ra, 12, 240 * self.s, self.col(me), 0.6, 4 * self.s)
        self.emit("bounce", 0.45)

    def cut(self, f, fs):
        """f flies through other players' lines."""
        me, own = f["ci"], self.own
        x, y, rr = f["x"], f["y"], self.br * self.br * 0.85
        n = 0
        for o in fs:
            if o is f or not o["alive"]:
                continue
            ks = np.nonzero(own == o["ci"])[0]
            if not len(ks):
                continue
            ax, ay = self.ax[ks], self.ay[ks]
            ex, ey = o["x"] - ax, o["y"] - ay
            ll = ex * ex + ey * ey
            far = np.minimum(1.0, (self.t - self.born[ks]) * self.grow / np.sqrt(ll))
            w = np.minimum(np.maximum(((x - ax) * ex + (y - ay) * ey) / ll, 0.0), far)
            dx, dy = ax + ex * w - x, ay + ey * w - y
            hit = ks[dx * dx + dy * dy < rr]
            if not len(hit):
                continue
            last = len(hit) == len(ks)
            fs_now = self.alive()
            if last and self.part() < self.gates[min(len(self.gates) - 1, self.n0 - len(fs_now))]:
                hit = hit[:-1]                            # too early to leave: one line holds
                last = False
            own[hit] = -1
            n += len(hit)
            if last:
                self.kill(o)
        if n:
            back = math.atan2(-f["uy"], -f["ux"])
            f["hit"] = self.t
            self.burst(x - f["ux"] * self.br * 0.3, y - f["uy"] * self.br * 0.3, min(9, 2 + 2 * n), 330 * self.s,
                       self.col(me), 0.8, 4 * self.s, 0, back - 0.75, back + 0.75)
            self.emit("tick", min(1.0, 0.3 + 0.1 * n))

    def kill(self, f):
        f["alive"] = False
        self.own[self.own == f["ci"]] = -1
        self.burst(f["x"], f["y"], 70, 420 * self.s, self.col(f["ci"]), 1.1, 6 * self.s)
        self.burst(f["x"], f["y"], 24, 300 * self.s, WHITE, 0.8, 5 * self.s)
        self.emit("break", 1.0)

    def force_finish(self):
        fs = self.alive()
        best = fs[0]
        for f in fs[1:]:
            if self.count(f["ci"]) > self.count(best["ci"]):
                best = f
        for f in fs:
            if f is not best:
                self.kill(f)
        self.climax()

    def on_climax(self):
        self.win = self.alive()[0]
        self.burst(self.win["x"], self.win["y"], 50, 520 * self.s, self.col(self.win["ci"]), 1.2, 5 * self.s)

    def draw(self, cv):
        s, br = self.s, self.br
        fade = 1.0
        if self.win is not None:
            fade = 1.0 - 0.85 * min(1.0, (self.t - self.done_t) / 0.35)
        for f in self.alive():
            ks = np.nonzero(self.own == f["ci"])[0]
            if len(ks) and fade > 0.2:
                self.draw_fan(cv, f, ks, dim(self.col(f["ci"]), fade))
        cv.circle(self.cx, self.cy, self.Ra, dim((238, 240, 244), max(0.25, fade)), max(1.5, 5 * s))
        self.texts = [x for x in self.texts if self.t - x[0] < 0.9]
        for (t0, x, y, txt, i) in self.texts:
            cv.text(txt, x, y, 24 * s,
                    dim(mix(self.col(i), WHITE, 0.6), min(1.0, (0.9 - (self.t - t0)) / 0.5) * fade))
        for f in self.alive():
            if f is not self.win:
                self.draw_player(cv, f, f["x"], f["y"], br)
        self.fx.draw(cv, self.t)
        if self.win is not None:
            k = min(1.0, (self.t - self.done_t) / 0.4)
            k = 1 - (1 - k) ** 3
            w = self.win
            self.draw_player(cv, w, w["x"] + (self.cx - w["x"]) * k, w["y"] + (self.cy - 50 * s - w["y"]) * k,
                             br * (1 + 1.5 * k))
            if k > 0.5:
                cv.text(icons.ICONS[w["ic"]]["name"].upper(), self.cx, self.cy + br * 2.5 + 20 * s, 44 * s,
                        dim(WHITE, (k - 0.5) * 2))

    def draw_fan(self, cv, f, ks, c):
        x, y = f["x"], f["y"]
        ax, ay = self.ax[ks], self.ay[ks]
        ex, ey = x - ax, y - ay
        w = np.minimum(1.0, (self.t - self.born[ks]) * self.grow / np.sqrt(ex * ex + ey * ey))
        ends = np.stack([np.stack([ax, ay], 1), np.stack([ax + ex * w, ay + ey * w], 1)], 1)
        runs = []                                        # neighbouring full lines: the sector between them is tinted
        full = w >= 1.0
        a = 0
        n = len(ks)
        while a < n:
            b = a
            while b + 1 < n and ks[b + 1] == ks[b] + 1 and full[b + 1] and full[a]:
                b += 1
            if b > a:
                runs.append(np.concatenate([[[x, y]], ends[a:b + 1, 0]]))
            a = b + 1
        cv.fan(x, y, ends, runs, c, self.Ra, max(1.0, 2 * self.s))

    def draw_player(self, cv, f, x, y, r):
        c = self.col(f["ci"])
        s = r / 56.0
        cv.circle(x, y, r + 3 * s, (0, 0, 0))
        icons.draw(cv, f["ic"], x, y, r - 7 * s)
        cv.circle(x, y, r - 4 * s, mix(c, WHITE, 0.5 if self.t - f["hit"] < 0.06 else 0.12), max(1.5, 6 * s))
