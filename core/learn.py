"""Learning what this user likes, per channel.

Every clip carries the signals it was picked by (laughter, screams, chat, speech...). When the user rates a
clip 👍/👎, deletes it, publishes it or re-renders it, that becomes a label. Per channel a logistic
regression (numpy only, L2-regularised, standardised features) learns which signals go with clips the user
keeps; adjust() turns its coefficients into multipliers on the scoring weights — shrunk towards 1 while there
are few labels — with a human summary such as "смех ×1.4, музыка ×0.6".

Stored in %LOCALAPPDATA%\\ClipForge\\learn\\<channel>.json:
    {"samples": [{"key", "x": {signal: value}, "events": {event: time}}], "model": {...}}"""
import json
import math
import re
import time

import numpy as np

from . import paths

DIR = paths.DATA / "learn"
FEATURES = ["loud", "laugh", "scream", "gun", "hype", "music", "chat", "words", "semantic", "visual", "llm"]
NAMES = {"loud": "громкость", "laugh": "смех", "scream": "крики", "gun": "выстрелы", "hype": "овации",
         "music": "музыка", "chat": "чат", "words": "эмоции в речи", "semantic": "смысл речи",
         "visual": "картинка", "llm": "оценка ИИ"}
EVENTS = ("like", "dislike", "unrate", "deleted", "published", "rerendered")
MIN_LABELS = 6          # fewer than this (or no 👍 or no 👎 among them): no tuning yet
MAX_SAMPLES = 2000
SHRINK = 25.0           # confidence = n / (n + SHRINK)


def channel_key(src_or_key):
    """A file-safe channel name from a source dict ({"kind", "channel"}) or a "kind:channel" string."""
    if isinstance(src_or_key, dict):
        if not src_or_key.get("channel"):
            return None
        src_or_key = f"{src_or_key.get('kind', '')}:{src_or_key['channel']}"
    if not src_or_key:
        return None
    return re.sub(r"[^\w.-]+", "_", str(src_or_key).lower(), flags=re.U).strip("_")[:80] or None


def _file(channel):
    return DIR / f"{channel_key(channel)}.json"


def load(channel):
    try:
        d = json.loads(_file(channel).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("samples"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"samples": [], "model": None}


def _save(channel, d):
    DIR.mkdir(parents=True, exist_ok=True)
    f = _file(channel)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def vector(clip):
    """The feature values of a clip: its per-signal values at the peak plus the speech/visual/model scores."""
    sig = clip.get("signals") or {}
    br = clip.get("why") or {}
    x = {k: float(sig[k]) for k in FEATURES if k in sig}
    for k in ("words", "semantic", "visual", "llm"):
        if k in br and k not in x:
            v = br[k]
            x[k] = float(v.get("value", 0.0) if isinstance(v, dict) else v)
    return {k: round(v, 4) for k, v in x.items()}


def label(sample):
    """(y, weight) of a sample from its events, or None if it has no label yet.
    An explicit 👍/👎 wins; then published (keep), deleted (reject), re-rendered (cared enough to fix)."""
    ev = sample.get("events", {})
    if "like" in ev or "dislike" in ev:
        return (1.0, 1.0) if "like" in ev else (0.0, 1.0)      # record() keeps only one of them
    if "published" in ev:
        return 1.0, 0.8
    if "deleted" in ev:
        return 0.0, 0.6
    if "rerendered" in ev:
        return 1.0, 0.3
    return None


def record(channel, clip, event, project=None, refit=True):
    """Remember what the user did with a clip. event: like | dislike | unrate | deleted | published |
    rerendered. Returns the number of labelled samples of the channel."""
    if event not in EVENTS:
        raise ValueError(f"unknown event {event!r}")
    if not channel_key(channel):
        return 0
    d = load(channel)
    key = f"{project or ''}|{clip.get('id', '')}|{clip.get('peak', '')}"
    sample = next((x for x in d["samples"] if x.get("key") == key), None)
    if sample is None:
        sample = {"key": key, "x": vector(clip), "events": {}}
        d["samples"].append(sample)
    ev = sample["events"]
    now = time.time()
    if event == "unrate":
        ev.pop("like", None)
        ev.pop("dislike", None)
    elif event in ("like", "dislike"):
        ev.pop("dislike" if event == "like" else "like", None)
        ev[event] = now
    else:
        ev[event] = now
    if len(d["samples"]) > MAX_SAMPLES:
        d["samples"] = d["samples"][-MAX_SAMPLES:]
    if refit:
        d["model"] = fit_samples(d["samples"])
    _save(channel, d)
    return sum(1 for x in d["samples"] if label(x))


def fit_samples(samples, l2=1.0, iters=400, lr=0.3):
    """Logistic regression on the labelled samples. None if there is not enough to learn from."""
    rows = [(x["x"], *label(x)) for x in samples if label(x)]
    ys = [r[1] for r in rows]
    if len(rows) < MIN_LABELS or sum(ys) < 2 or len(ys) - sum(ys) < 2:
        return None
    feats = [k for k in FEATURES if sum(1 for r in rows if k in r[0]) >= max(3, len(rows) // 3)]
    if not feats:
        return None
    X = np.array([[r[0].get(k, 0.0) for k in feats] for r in rows], np.float64)
    y = np.array(ys, np.float64)
    w = np.array([r[2] for r in rows], np.float64)
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd < 1e-6] = 1.0
    Z = (X - mu) / sd
    beta = np.zeros(len(feats))
    bias = math.log((y @ w + 1) / ((1 - y) @ w + 1))
    wsum = w.sum()
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Z @ beta + bias)))
        g = (w * (p - y))
        beta -= lr * (Z.T @ g / wsum + l2 * beta / wsum)
        bias -= lr * g.sum() / wsum
    return {"features": feats, "coef": [round(float(b), 5) for b in beta], "bias": round(float(bias), 5),
            "mean": [round(float(v), 5) for v in mu], "std": [round(float(v), 5) for v in sd],
            "n": len(rows), "positive": int(sum(ys)), "fitted": time.time()}


def fit(channel):
    d = load(channel)
    d["model"] = fit_samples(d["samples"])
    if d["samples"]:
        _save(channel, d)
    return d["model"]


def predict(channel, clip_or_x, model=None):
    """Probability (0..1) that the user keeps a clip like this, or None without a trained model."""
    m = model if model is not None else load(channel).get("model")
    if not m:
        return None
    x = clip_or_x if all(isinstance(v, (int, float)) for v in clip_or_x.values()) else vector(clip_or_x)
    z = m["bias"] + sum(c * (x.get(k, mu) - mu) / sd
                        for k, c, mu, sd in zip(m["features"], m["coef"], m["mean"], m["std"]))
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def multipliers(model):
    """How much each signal should count more (>1) or less (<1) for this user, 0.5..2."""
    if not model:
        return {}
    conf = model["n"] / (model["n"] + SHRINK)
    return {k: round(math.exp(max(-0.7, min(0.7, c * conf))), 2) for k, c in zip(model["features"], model["coef"])}


def adjust(weights, channel, model=None):
    """Tuned weights and a human summary: ({"w_laugh": 2.2, ...}, "смех ×1.4, музыка ×0.6").

    `weights` maps signal names or settings keys ("laugh" / "w_laugh") to weights. A multiplier m makes a
    signal help more (m > 1) or less (m < 1): positive weights are multiplied by m, negative ones (music
    counts against) divided by it, so ×0.6 on music means it is avoided more. Weights of 0 stay 0."""
    m = model if model is not None else (load(channel).get("model") if channel_key(channel) else None)
    out = dict(weights)
    if not m:
        n = sum(1 for x in load(channel)["samples"] if label(x)) if channel_key(channel) else 0
        return out, (f"мало оценок: {n} из {MIN_LABELS}, веса пока не подстраиваются" if n else "")
    mult = multipliers(m)
    parts = []
    for key, w in weights.items():
        name = key[2:] if key.startswith("w_") else key
        k = mult.get(name)
        if k is None or not isinstance(w, (int, float)) or w == 0:
            continue
        out[key] = round(w * k if w > 0 else w / k, 3)
        if abs(k - 1) >= 0.1:
            parts.append((abs(math.log(k)), f"{NAMES.get(name, name)} ×{k:.1f}"))
    parts.sort(reverse=True)
    summary = ", ".join(p for _, p in parts) or "оценки не меняют веса"
    return out, summary


def stats(channel):
    d = load(channel)
    labelled = [label(x) for x in d["samples"] if label(x)]
    return {"samples": len(d["samples"]), "labelled": len(labelled),
            "positive": int(sum(y for y, _ in labelled)), "trained": bool(d.get("model"))}


def forget(channel):
    try:
        _file(channel).unlink()
    except OSError:
        pass
