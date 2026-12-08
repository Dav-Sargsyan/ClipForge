"""What every scene shares: the clock, sound events, the climax, the pace governor and flying debris.

A scene is stepped at a fixed PHYS_HZ, so the same seed gives the same physics at 30 or 60 fps.
Drawing never touches the random generator: a dry run without drawing stays identical to the real one."""
import math

from .params import palette_colors

TAU = math.pi * 2
WHITE = (255, 255, 255)


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def wrap(a):
    """An angle folded into [-pi, pi)."""
    return (a + math.pi) % TAU - math.pi


def dim(c, k):
    return (clamp(c[0] * k, 0, 255), clamp(c[1] * k, 0, 255), clamp(c[2] * k, 0, 255))


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


class Debris:
    """Sparks (kind 0) and shards (kind 1). Their flight follows from how they were thrown,
    so they cost nothing per physics step."""

    def __init__(self, g):
        self.g = g
        self.items = []

    def add(self, t, x, y, vx, vy, life, size, color, kind=0, ang=0.0, spin=0.0):
        self.items.append((t, x, y, vx, vy, life, size, color, kind, ang, spin))

    def prune(self, t):
        self.items = [it for it in self.items if t - it[0] < it[5]]

    def draw(self, cv, t):
        g = self.g
        for (t0, x, y, vx, vy, life, size, color, kind, ang, spin) in self.items:
            tau = t - t0
            if tau < 0 or tau >= life:
                continue
            a = 1.0 - tau / life
            px = x + vx * tau
            py = y + vy * tau + 0.5 * g * tau * tau
            c = dim(color, 0.35 + 0.65 * a)
            if kind == 0:
                cv.circle(px, py, size * (0.35 + 0.65 * a), c)
            elif kind == 1 or kind == 3:   # 3: a thin thread
                an = ang + spin * tau
                dx, dy = math.cos(an) * size * 0.5, math.sin(an) * size * 0.5
                cv.line(px - dx, py - dy, px + dx, py + dy, c, max(1.5, size * 0.22) if kind == 1 else 1.5)
            else:   # a glass shard: an uneven triangle that catches the light as it turns
                an = ang + spin * tau
                cv.poly([(px + math.cos(an) * size * 0.6, py + math.sin(an) * size * 0.6),
                         (px + math.cos(an + 2.3) * size * 0.35, py + math.sin(an + 2.3) * size * 0.35),
                         (px + math.cos(an + 3.9) * size * 0.45, py + math.sin(an + 3.9) * size * 0.45)],
                        mix(c, WHITE, 0.35 * (0.5 + 0.5 * math.sin(an * 2.0)) * a))


class Scene:
    """Subclasses set META and implement setup(), step(dt), draw(cv) and progress();
    force_finish() should make the climax happen right now."""
    META = None
    MAX_TRAIL = 0.95     # scenes with a moving camera keep trails short: they smear the whole picture

    def __init__(self, p, rng, W, H, deadline=None):
        self.p, self.rng, self.W, self.H = p, rng, W, H
        self.s = min(W / 1080.0, H / 960.0)
        self.cx, self.cy = W / 2.0, H / 2.0
        self.t = 0.0
        self.steps = 0
        self.deadline = deadline
        self.ease = 1.0
        self.ease_i = 1.0
        self.done_t = None
        self.events = []
        self.pal = palette_colors(p)
        self.fx = Debris(700 * self.s)
        self.setup()

    # ---- helpers
    def col(self, i):
        return self.pal[int(i) % len(self.pal)]

    def emit(self, kind, strength=1.0):
        self.events.append((self.t, kind, clamp(float(strength), 0.0, 1.0)))

    @property
    def done(self):
        return self.done_t is not None

    def climax(self):
        if self.done_t is None:
            self.done_t = self.t
            self.emit("finish", 1.0)
            self.on_climax()

    def on_climax(self):
        pass

    def burst(self, x, y, n, speed, color, life=0.9, size=4.0, kind=0, a0=0.0, a1=TAU, vx=0.0, vy=0.0):
        r = self.rng
        for _ in range(int(n)):
            a = a0 + (a1 - a0) * r.random()
            v = speed * (0.35 + 0.65 * r.random())
            self.fx.add(self.t, x, y, vx + math.cos(a) * v, vy + math.sin(a) * v, life * (0.6 + 0.4 * r.random()),
                        size * (0.7 + 0.6 * r.random()), color, kind, r.random() * TAU, (r.random() - 0.5) * 12)

    def shatter_arc(self, x, y, R, a0, a1, color, th, speed, w=0.0):
        """Break an arc (a0..a1) into flying shards; w is the ring's spin (rad/s)."""
        r = self.rng
        n = int(clamp((a1 - a0) * R / (22 * self.s), 4, 70))
        for i in range(n):
            a = a0 + (a1 - a0) * (i + 0.5) / n
            px, py = x + math.cos(a) * R, y + math.sin(a) * R
            v = speed * (0.4 + 0.6 * r.random())
            vx = math.cos(a) * v - math.sin(a) * R * w
            vy = math.sin(a) * v + math.cos(a) * R * w
            self.fx.add(self.t, px, py, vx, vy, 0.9 + 0.8 * r.random(), (a1 - a0) * R / n * 0.9, color, 1,
                        a + math.pi / 2, (r.random() - 0.5) * 10)
        for _ in range(n // 2):
            a = a0 + (a1 - a0) * r.random()
            self.fx.add(self.t, x + math.cos(a) * R, y + math.sin(a) * R, math.cos(a) * speed * 1.4 * r.random(),
                        math.sin(a) * speed * 1.4 * r.random(), 0.5 + 0.5 * r.random(), th * 0.6, WHITE, 0)

    def shatter_glass(self, x, y, R, a0, a1, color, th, speed, w=0.0):
        """Break an arc like glass: triangular shards that tumble and fall, and a spray of glints."""
        r = self.rng
        n = int(clamp((a1 - a0) * R / (16 * self.s), 6, 90))
        for i in range(n):
            a = a0 + (a1 - a0) * (i + r.random()) / n
            rr = R + (r.random() - 0.5) * th
            px, py = x + math.cos(a) * rr, y + math.sin(a) * rr
            v = speed * (0.3 + 0.7 * r.random())
            vx = math.cos(a) * v - math.sin(a) * R * w
            vy = math.sin(a) * v + math.cos(a) * R * w - speed * 0.3 * r.random()
            self.fx.add(self.t, px, py, vx, vy, 1.0 + 0.9 * r.random(), max(th * 1.4, 10 * self.s) * (0.6 + 0.8 * r.random()),
                        color, 2, r.random() * TAU, (r.random() - 0.5) * 14)
        for _ in range(n // 2):
            a = a0 + (a1 - a0) * r.random()
            v = speed * 1.5 * r.random()
            self.fx.add(self.t, x + math.cos(a) * R, y + math.sin(a) * R, math.cos(a) * v, math.sin(a) * v,
                        0.4 + 0.5 * r.random(), max(1.5, th * 0.35), WHITE, 0)

    # ---- the loop
    def update(self, dt):
        self.govern(dt)
        self.step(dt)
        self.t += dt
        self.steps += 1
        if self.steps % 60 == 0:
            self.fx.prune(self.t)

    def govern(self, dt):
        """With a deadline, nudge `ease` (0.35..3) so progress() reaches 1 about at the deadline:
        above 1 the scene helps itself along, below 1 it holds back."""
        if self.deadline is None or self.done_t is not None:
            return
        err = min(1.0, self.t / self.deadline) - self.progress()
        self.ease_i = clamp(self.ease_i * math.exp(2.5 * err * dt), 0.35, 3.0)
        self.ease = clamp(self.ease_i * (1.0 + 1.5 * err), 0.35, 3.0)

    def setup(self):
        raise NotImplementedError

    def step(self, dt):
        raise NotImplementedError

    def draw(self, cv):
        raise NotImplementedError

    def progress(self):
        return 0.0

    def force_finish(self):
        self.climax()
