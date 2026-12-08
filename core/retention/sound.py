"""The click track: short sounds made with numpy and mixed at the scene's sound events."""
import wave

import numpy as np

RATE = 44100
# the closest two sounds of one kind may be (s): dense bounces turn into a rattle, not noise
MIN_GAP = {"bounce": 0.035, "tick": 0.045, "pop": 0.04, "break": 0.06, "zap": 0.1, "finish": 0.5}
GAIN = {"bounce": 0.55, "tick": 0.25, "pop": 0.5, "break": 0.75, "zap": 0.22, "finish": 0.9}


def _env(n, decay):
    return np.exp(-np.arange(n) / (RATE * decay))


def _samples():
    rng = np.random.default_rng(7)
    t = lambda sec: np.arange(int(RATE * sec)) / RATE
    out = {}
    for k, f in enumerate((1800.0, 2300.0, 2900.0)):
        x = t(0.05)
        s = np.sin(2 * np.pi * f * x) * _env(len(x), 0.008) + rng.standard_normal(len(x)) * _env(len(x), 0.002) * 0.5
        out[("bounce", k)] = s
        x = t(0.02)
        out[("tick", k)] = rng.standard_normal(len(x)) * _env(len(x), 0.0015) * 0.6 + \
            np.sin(2 * np.pi * (f * 1.8) * x) * _env(len(x), 0.003) * 0.4
    for k, (f0, f1) in enumerate(((900.0, 300.0), (1150.0, 380.0), (1400.0, 460.0))):
        x = t(0.09)
        freq = f1 + (f0 - f1) * np.exp(-x / 0.02)
        out[("pop", k)] = np.sin(2 * np.pi * np.cumsum(freq) / RATE) * _env(len(x), 0.03)
    for k, lp in enumerate((0.15, 0.25, 0.35)):
        x = t(0.25)
        noise = rng.standard_normal(len(x))
        smooth = np.empty_like(noise)
        acc = 0.0
        for i, v in enumerate(noise):      # a one-pole low-pass: a crunch, not a hiss
            acc += lp * (v - acc)
            smooth[i] = acc
        thump = np.sin(2 * np.pi * (110 + 30 * k) * x) * _env(len(x), 0.05)
        out[("break", k)] = (smooth * 2.2 * _env(len(x), 0.06) + thump * 0.8)
    for k, f in enumerate((1100.0, 1300.0, 1500.0)):
        x = t(0.08)
        saw = 2 * ((x * (f + 80 * np.sin(2 * np.pi * 40 * x))) % 1.0) - 1
        out[("zap", k)] = saw * _env(len(x), 0.03) * 0.6
    x = t(1.4)
    chord = np.zeros(len(x))
    for i, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
        start = int(i * 0.07 * RATE)
        y = x[:len(x) - start]
        tone = (np.sin(2 * np.pi * f * y) + 0.35 * np.sin(2 * np.pi * 2 * f * y)) * _env(len(y), 0.45)
        chord[start:] += tone * 0.45
    out[("finish", 0)] = out[("finish", 1)] = out[("finish", 2)] = chord
    return out


_cache = None


def mix(events, duration):
    """Mono float32 track of `duration` seconds with a sound at every (t, kind, strength) event."""
    global _cache
    if _cache is None:
        _cache = _samples()
    n = int(round(duration * RATE))
    track = np.zeros(n, np.float32)
    last = {}
    for i, (t, kind, strength) in enumerate(sorted(events, key=lambda e: e[0])):
        if kind not in MIN_GAP or t < 0 or t >= duration:
            continue
        if t - last.get(kind, -9.0) < MIN_GAP[kind]:
            continue
        last[kind] = t
        smp = _cache[(kind, i % 3)]
        a = int(t * RATE)
        b = min(n, a + len(smp))
        track[a:b] += smp[:b - a] * GAIN[kind] * (0.25 + 0.75 * float(strength))
    return np.tanh(track * 0.9).astype(np.float32)


def write_wav(path, track):
    pcm = (np.clip(track, -1, 1) * 32000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
