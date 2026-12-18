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


# --- smarter picking (2.0): speech meaning, picture, an optional language model, the user's taste ------
#
# Nothing above changes: features/combine/candidates/boundaries/word_score/title behave as before. The
# functions below are called by the pipeline on top of them; with "smart_scoring": False smart_rank() and
# pick() reproduce the old order and overlap rule exactly.

from . import semantic  # noqa: E402  (semantic never imports scoring)

SMART_DEFAULTS = {
    "smart_scoring": True,       # False = the old ranking (base score + no-overlap rule only)
    "smart_boundaries": True,    # clip edges on whole sentences (semantic.refine)
    "w_semantic": 0.8,           # hooks, emotions, questions, numbers in the speech (semantic.analyze total 0..3)
    "w_ad": -3.0,                # sponsor/promo reads (× ad share 0..1) when above ad_threshold
    "ad_threshold": 0.5,
    "ad_skip": 0.8,              # an ad share this high: never a clip
    "topic_dedupe": 0.6,         # cosine of word stems above which two clips are "about the same"; 0 = off
    "visual_signals": False,     # look at the picture around the top candidates (needs a readable video)
    "visual_top": 12,            # how many candidates to look at
    "w_visual": 0.6,             # scene cuts, motion, faces (video_signals.score total 0..2)
    "llm_provider": "off",       # off | anthropic | openai | gemini
    "llm_keys": {},              # {"anthropic": "...", "openai": "...", "gemini": "..."}
    "llm_model": "",             # "" = the provider's default (llm.PROVIDERS)
    "llm_base_url": "",          # "" = the provider's default (openai → http://localhost:11434/v1, Ollama)
    "llm_timeout": 120,          # seconds per request
    "llm_max_cands": 24,         # how many of the best candidates the model reads
    "llm_boundaries": True,      # use the model's start/end when it is valid
    "w_llm": 1.5,                # model verdict 0..1 → ±3 points at 1.5
    "learn": True,               # tune weights per channel from 👍/👎, deleted, published, re-rendered
    "w_learn": 1.0,              # learned "would keep" probability → ±1 point
}
WEIGHT_KEYS = ("w_loud", "w_laugh", "w_scream", "w_gun", "w_hype", "w_music", "w_chat", "w_words",
               "w_semantic", "w_visual", "w_llm")
SIGNAL_NAMES = {"loud": "громко", "laugh": "смех", "scream": "крики", "gun": "выстрелы", "hype": "овации",
                "chat": "чат оживился"}


def opt(s, key):
    """A setting with the 2.0 default when settings.json does not have it yet."""
    return s[key] if key in s and s[key] is not None else SMART_DEFAULTS[key]


def tuned(s, channel=None):
    """(settings with signal weights tuned to what the user keeps on this channel, human summary).
    Use the returned settings for combine() so the peaks themselves follow the user's taste."""
    if not channel or not opt(s, "learn"):
        return s, ""
    from . import learn
    w = {k: opt(s, k) if k in SMART_DEFAULTS else s.get(k, 0.0) for k in WEIGHT_KEYS}
    new, summary = learn.adjust(w, channel)
    return dict(s, **new), summary


def refine(ws, start, end, peak, s, duration):
    """boundaries() result moved to whole sentences (when smart_boundaries is on)."""
    if not opt(s, "smart_boundaries"):
        return start, end
    return semantic.refine(ws, start, end, peak, s, duration)


def rescore(c, s, learn_model=None):
    """c["score"] = the pipeline's score (kept in c["base_score"]) + the 2.0 signals; c["why"] = the points
    each signal gave, {name: {"value", "points"}}. Safe to call again (always starts from base_score)."""
    base = c.setdefault("base_score", c["score"])
    why = {"base": {"value": round(base, 3), "points": round(base, 3)}}
    if "words_score" in c:
        why["words"] = {"value": c["words_score"], "points": round(s.get("w_words", 1.0) * c["words_score"], 3)}
    total = base
    sem = c.get("semantic")
    if sem:
        pts = opt(s, "w_semantic") * sem["total"]
        why["semantic"] = {"value": sem["total"], "points": round(pts, 3)}
        total += pts
        if sem["ad"] >= opt(s, "ad_threshold"):
            pts = opt(s, "w_ad") * sem["ad"]
            why["ad"] = {"value": sem["ad"], "points": round(pts, 3)}
            total += pts
        if sem["ad"] >= opt(s, "ad_skip"):
            c["skip"] = "реклама"
    if s.get("skip_casino") and semantic.casino(c.get("words") or [], c["start"], c["end"]):
        c["skip"] = "казино"
    vis = c.get("visual")
    if vis:
        pts = opt(s, "w_visual") * vis["total"]
        why["visual"] = {"value": vis["total"], "points": round(pts, 3)}
        total += pts
    v = c.get("llm")
    if v and v.get("source") == "llm":
        pts = opt(s, "w_llm") * (v["score"] - 0.5) * 4
        why["llm"] = {"value": v["score"], "points": round(pts, 3)}
        total += pts
    c["why"] = why
    if learn_model:
        from . import learn
        p = learn.predict(None, c, learn_model)
        if p is not None:
            pts = opt(s, "w_learn") * (p - 0.5) * 2
            why["learn"] = {"value": round(p, 3), "points": round(pts, 3)}
            total += pts
    c["score"] = round(total, 3)
    return c


def why_text(c):
    """«Почему выбран»: short Russian lines for the UI, strongest first."""
    out = []
    sig = c.get("signals") or {}
    heard = [SIGNAL_NAMES[k] for k, v in sorted(sig.items(), key=lambda kv: -kv[1]) if k in SIGNAL_NAMES and v >= 1.0]
    if heard:
        out.append("слышно: " + ", ".join(heard[:3]))
    if sig.get("music", 0) >= 1.5:
        out.append("играет музыка — минус")
    out += (c.get("semantic") or {}).get("reasons", [])
    out += (c.get("visual") or {}).get("reasons", [])
    v = c.get("llm")
    if v and v.get("source") == "llm":
        out.append(f"ИИ: {round(v['score'] * 10)}/10" + (f" — {v['reason']}" if v.get("reason") else ""))
    elif v and v.get("error"):
        out.append(f"ИИ недоступен ({v['error'][:60]}), оценка по правилам")
    lr = (c.get("why") or {}).get("learn")
    if lr:
        out.append(f"похоже на клипы, которые ты оставляешь ({lr['value']:.0%})" if lr["value"] >= 0.5
                   else f"на такие ты обычно ставишь 👎 ({1 - lr['value']:.0%})")
    if c.get("skip"):
        out.append(f"пропущен: {c['skip']}")
    return out


def _video_for(video, c):
    return video(c) if callable(video) else video


def smart_rank(cands, s, channel=None, video=None, cancel=None, progress=None):
    """Score the transcribed candidates with every 2.0 signal; returns them best first.

    cands: the pipeline's candidate dicts ({"peak", "start", "end", "words", "words_range", "score",
    "signals", "title"}). Adds "base_score", "words_score", "semantic", "visual", "llm", "publish"
    ({"hook", "title", "description", "hashtags"}), "why", "reasons", maybe "skip"; may move "start"/"end"
    and "title" when the language model suggests better ones.
    video: a path/URL ffmpeg can read with the same timeline as the candidates, or c → path, or None."""
    if not opt(s, "smart_scoring"):
        return sorted(cands, key=lambda c: -c["score"])
    from . import llm
    step = lambda p: progress(min(1.0, p)) if progress else None  # noqa: E731
    for c in cands:
        ws = c.get("words") or []
        c["semantic"] = semantic.analyze(ws, c["start"], c["end"], c["peak"])
        c["words_score"] = round(word_score(ws, max(c["start"], c["peak"] - 12), min(c["end"], c["peak"] + 8)), 3)
        rescore(c, s)
    step(0.1)

    if video and opt(s, "visual_signals"):
        from . import video_signals
        top = sorted(cands, key=lambda c: -c["score"])[:int(opt(s, "visual_top"))]
        for i, c in enumerate(top):
            if cancel is not None and cancel.is_set():
                break
            src = _video_for(video, c)
            sig = video_signals.safe_analyze(src, max(0.0, c["peak"] - 8), c["peak"] + 8, s) if src else None
            if sig:
                c["visual"] = video_signals.score(sig, c["peak"])
                rescore(c, s)
            step(0.1 + 0.3 * (i + 1) / len(top))

    if llm.config(s):
        top = sorted(cands, key=lambda c: -c["score"])[:int(opt(s, "llm_max_cands"))]
        verdicts = llm.rank(top, s, cancel=cancel, progress=lambda p: step(0.4 + 0.5 * p))
        for c, v in zip(top, verdicts):
            c["llm"] = v
            if v.get("source") == "llm":
                if opt(s, "llm_boundaries") and v.get("bounds") == "llm":
                    c["start"], c["end"] = v["start"], v["end"]
                    c["semantic"] = semantic.analyze(c.get("words") or [], c["start"], c["end"], c["peak"])
                if v.get("title"):
                    c["title"] = v["title"]
    step(0.9)

    model = None
    if channel and opt(s, "learn"):
        from . import learn
        model = learn.load(channel).get("model")
    for c in cands:
        rescore(c, s, model)
        v = c.get("llm") or llm.local_verdict(c, s)
        c["publish"] = {k: v.get(k) for k in ("hook", "title", "description", "hashtags")}
        if c.get("title"):
            c["publish"]["title"] = c["title"]
        c["reasons"] = why_text(c)
    step(1.0)
    return sorted(cands, key=lambda c: -c["score"])


def _free(c, chosen):
    return all(c["end"] <= o["start"] + 2 or c["start"] >= o["end"] - 2 for o in chosen)


def pick(cands, want, s):
    """The clips to make from ranked candidates: no overlaps (as before); with smart_scoring also no ad
    reads and no two clips on the same topic (a repeat is used only if there are not enough others)."""
    chosen = []
    if not opt(s, "smart_scoring"):
        for c in cands:
            if _free(c, chosen):
                chosen.append(c)
            if len(chosen) >= want:
                break
        return chosen
    pool = [c for c in cands if not c.get("skip")]
    th = float(opt(s, "topic_dedupe") or 0)
    first = semantic.dedupe(pool, th) if th > 0 else pool
    for group in (first, pool):
        for c in group:
            if len(chosen) >= want:
                break
            if all(c is not o for o in chosen) and _free(c, chosen):
                chosen.append(c)
    chosen.sort(key=lambda c: -c["score"])
    return chosen
