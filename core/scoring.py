"""Picking the moments.

1. Every second gets a score from the sound (sudden loudness, laughter, screams, shots, cheering; music
   counts against), and from the chat if there is one.
2. The best peaks, far enough apart, become candidates (3x as many as clips wanted).
3. Each candidate's speech is transcribed; emotional words add to its score, and the clip's start and
   end are moved to pauses between phrases, so it never begins or ends mid-word."""
import re

import numpy as np


def _smooth(x, width):
    if width <= 1:
        return x
    k = np.ones(int(width), dtype=np.float32) / width
    return np.convolve(x, k, mode="same")


def _rolling_median(x, width):
    """Median in a sliding window, approximated on a coarse grid (fast for hours of seconds)."""
    step = max(1, width // 10)
    pts = np.arange(0, len(x), step)
    med = np.array([np.median(x[max(0, p - width // 2):p + width // 2 + 1]) for p in pts], dtype=np.float32)
    return np.interp(np.arange(len(x)), pts, med).astype(np.float32)


def _rise(x, width=180):
    """How much x stands out from its surroundings, in robust units, 0..4."""
    base = _rolling_median(x, width)
    dev = np.abs(x - base)
    scale = 1.4826 * np.median(dev) + 1e-3
    return np.clip((x - base) / scale, 0, 8) / 2


def _prob(p):
    """A probability track relative to how common the sound is in this stream, 0..3."""
    med = float(np.median(p))
    top = float(np.percentile(p, 98))
    return np.clip((p - med) / max(0.15, top - med), 0, 3)


def features(loud_db, ev, chat_total=None, chat_funny=None):
    n = len(loud_db)
    f = {"loud": _rise(_smooth(loud_db, 2), 120)}
    for g in ("laugh", "scream", "gun", "hype", "music"):
        p = ev.get(g) if ev else None
        f[g] = _prob(p[:n]) if p is not None and len(p) >= n else np.zeros(n, np.float32)
    if chat_total is not None:
        c = _smooth(chat_total[:n], 8)
        cf = _smooth(chat_funny[:n], 8)
        f["chat"] = np.clip(_rise(c, 300) + 0.7 * _rise(cf, 300), 0, 5)
    return f


def combine(f, s):
    w = {"loud": s["w_loud"], "laugh": s["w_laugh"], "scream": s["w_scream"], "gun": s["w_gun"],
         "hype": s["w_hype"], "music": s["w_music"], "chat": s["w_chat"]}
    total = np.zeros_like(f["loud"])
    for k, v in f.items():
        if k == "music":
            # music only counts against when it plays for a while (casino jingles, background songs)
            total += w[k] * _smooth(v, 15)
        else:
            total += w.get(k, 0) * v
    return _smooth(total, 5)


def candidates(score, duration, s, count):
    """Peak seconds, best first, at least min_gap apart."""
    lo = int(s["skip_start"]) if duration > s["skip_start"] * 4 else 0
    hi = int(len(score) - s["skip_end"]) if duration > s["skip_end"] * 4 else len(score)
    order = np.argsort(-score)
    picked = []
    gap = s["min_gap"]
    for t in order:
        if not lo <= t < hi:
            continue
        if score[t] <= 0:
            break
        if all(abs(int(t) - p) >= gap for p in picked):
            picked.append(int(t))
            if len(picked) >= count:
                break
    return picked


# --- speech -------------------------------------------------------------------------------------

EMO = re.compile(
    r"(ха|ах|хе|ору|ржу|бля|бляд|пизд|ху[йеяи]|еба|ёба|еб[ау]|сука|нах|нихуя|охуе|ахуе|пипец|капец|жесть|"
    r"вау|ого|ничего себе|что\?|чё|какого|стоп|подожди|нет-нет|не-не|мама|господи|боже|блин|ёмаё|"
    r"офиге|обалде|кошмар|ужас|офиг|красав|изи|ez|оу|ааа|ооо|wtf|omg|what|no way|holy|damn|fuck|shit|lol)",
    re.I)


def word_score(ws, start, end):
    """Emotion in the speech of [start, end]: emotional words, exclamations, laughter, a fast pace."""
    inside = [w for w in ws if start <= w["s"] < end]
    if not inside:
        return 0.0
    emo = sum(1 for w in inside if EMO.search(w["w"]))
    excl = sum(1 for w in inside if "!" in w["w"] or "?" in w["w"])
    pace = len(inside) / max(1.0, end - start)          # words per second; 2.5+ is excited talk
    return min(3.0, 0.35 * emo + 0.15 * excl + max(0.0, pace - 2.0) * 0.6)


def _pauses(ws, lo, hi, min_gap=0.35):
    """Times between phrases inside [lo, hi]: (time, strength). Sentence ends count more."""
    out = []
    for a, b in zip(ws, ws[1:]):
        gap = b["s"] - a["e"]
        t = (a["e"] + b["s"]) / 2
        if lo <= t <= hi and gap >= min_gap:
            strength = min(gap, 1.5) + (0.8 if re.search(r"[.!?…]$", a["w"]) else 0.0)
            out.append((t, strength))
    return out


def boundaries(ws, peak, s, duration):
    """Clip [start, end] around a peak, cut at pauses in the speech."""
    tgt, mn, mx = s["target_len"], s["min_len"], s["max_len"]
    want_start = peak - tgt * 0.62       # most of the clip is the build-up, then the reaction
    want_end = peak + tgt * 0.38
    if not ws:
        a, b = want_start, want_end
    else:
        first = min(w["s"] for w in ws)
        last = max(w["e"] for w in ws)
        starts = _pauses(ws, peak - mx + 4, peak - 4) + [(first - 0.2, 1.0)]
        ends = _pauses(ws, peak + 2, peak + mx - 4) + [(last + 0.3, 1.0)]
        best, best_cost = None, 1e9
        for ta, sa in starts:
            for tb, sb in ends:
                length = tb - ta
                if not mn <= length <= mx or not ta < peak < tb:
                    continue
                cost = abs(ta - want_start) * 0.6 + abs(tb - want_end) * 0.8 - (sa + sb) * 2.0
                if cost < best_cost:
                    best, best_cost = (ta, tb), cost
        a, b = best if best else (want_start, want_end)
        # don't start in the middle of a word / end before the last word of the phrase ends
        for w in ws:
            if w["s"] < a < w["e"]:
                a = w["s"] - 0.1
            if w["s"] < b < w["e"]:
                b = w["e"] + 0.15
    a = max(0.0, a)
    b = min(duration, max(b, a + mn))
    return round(a, 2), round(b, 2)


def title(ws, start, end, peak):
    """A caption for the clip: the most emotional phrase near the peak."""
    inside = [w for w in ws if start <= w["s"] < end]
    if not inside:
        return ""
    phrases, cur = [], [inside[0]]
    for a, b in zip(inside, inside[1:]):
        if b["s"] - a["e"] > 0.6 or re.search(r"[.!?…]$", a["w"]):
            phrases.append(cur)
            cur = []
        cur.append(b)
    phrases.append(cur)

    def rank(ph):
        mid = (ph[0]["s"] + ph[-1]["e"]) / 2
        emo = sum(1 for w in ph if EMO.search(w["w"]))
        return emo * 2 - abs(mid - peak) / 10 + min(len(ph), 8) / 8
    best = max(phrases, key=rank)
    text = " ".join(w["w"] for w in best).strip(" ,.-")
    if len(text) > 70:
        text = text[:70].rsplit(" ", 1)[0] + "…"
    return text[:1].upper() + text[1:]
