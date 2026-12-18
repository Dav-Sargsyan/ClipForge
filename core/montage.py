"""The edit of a clip: what makes it look cut by hand.

    time      the bright moment first (teaser), silences cut out, the picture frozen while an ad is shown
    picture   punch-in zoom on laughter and screams, shake on shots, a colour tone, a vignette, particles,
              a progress bar, blurred zones of the source (casino banners)
    words     a title from the first second, «Часть N»
    sound     music under the speech, made quieter while somebody talks

The edit is a list of pieces on the source («plan»): {"a", "b"} plays the source from a to b, {"a", "len"} holds
the frame at a for len seconds. Everything laid over the picture (subtitles, text, the ad, the animation) lives
on the clip's own clock, the one that comes out of the plan.

ui/montage.js has the same plan, zoom and titles for the live preview: change both together."""
import hashlib
import math
from pathlib import Path

import numpy as np

from . import audio, paths
from .log import log_exc

GRID = 30                # cuts sit on this many frames a second, so the picture and the sound agree
ZOOM = {"off": 0.0, "soft": 0.10, "strong": 0.20}
PAUSES = {"off": None, "soft": (0.85, 0.16), "hard": (0.45, 0.09)}   # shortest silence to cut, what stays at its sides
TEASER = (1.1, 0.9)      # seconds before and after the bright moment shown first
TONES = {                # name, the ffmpeg filter; the page has a CSS filter for each
    "none": ("Как есть", ""),
    "bright": ("Ярче", "eq=contrast=1.06:saturation=1.28:brightness=0.01"),
    "warm": ("Теплее", "colorbalance=rs=0.05:rm=0.06:bm=-0.07:bh=-0.05,eq=saturation=1.08"),
    "cold": ("Холоднее", "colorbalance=rm=-0.05:bs=0.04:bm=0.07:bh=0.04,eq=saturation=1.05"),
    "bw": ("Чёрно-белое", "hue=s=0,eq=contrast=1.08"),
}
PARTICLES = {"none": "Нет", "snow": "Снег", "sparks": "Искры", "confetti": "Конфетти"}
HOOK_STYLES = {
    "white": {"color": "#101114", "box": True, "box_color": "#FFFFFF", "outline_w": 0},
    "dark": {"color": "#FFFFFF", "box": True, "box_color": "#101114", "outline_w": 0},
    "yellow": {"color": "#101114", "box": True, "box_color": "#FFD83D", "outline_w": 0},
    "plain": {"color": "#FFFFFF", "box": False, "outline": "#000000", "outline_w": 7},
}
HOOK_FONT = "MontserratBlack.ttf"
MUSIC_EXT = (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac")
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".m4v")


# --- listening to the clip ------------------------------------------------------------------------------

def tracks(ev, start, end, margin=16):
    """The laughter/screams/shots per second around a clip, kept in it (the stream's own tracks are gone later)."""
    a = max(0, int(start) - margin)
    out = {"from": a}
    for k in ("laugh", "scream", "gun"):
        p = ev.get(k) if ev else None
        if p is not None:
            out[k] = [round(float(x), 2) for x in p[a:int(end) + margin]]
    return out


def listen(x, seg_start, ev=None, peak=None):
    """What the edit needs to know about the sound of a piece: {"hits": [[second, kind, strength]],
    "quiet": [[a, b]], "peak": second}. Seconds of the stream; x is the piece's sound at 16 kHz."""
    hop = audio.SR // 50
    n = len(x) // hop
    if n < 50:
        return {"hits": [], "quiet": [], "peak": None}
    e = np.sqrt(np.mean(np.asarray(x[:n * hop], dtype=np.float32).reshape(n, hop) ** 2, axis=1) + 1e-10)
    db = 20 * np.log10(e)

    def smooth(v, k):   # the ends stay at their own level
        return np.convolve(np.pad(v, k // 2, mode="edge"), np.ones(k) / k, "valid")
    db = smooth(db, 5)
    top = float(np.percentile(db, 90))
    # silences: clearly below the level of the speech
    quiet, i = [], 0
    low = db < top - 22
    while i < n:
        if low[i]:
            j = i
            while j < n and low[j]:
                j += 1
            if j - i >= 15:
                quiet.append([round(seg_start + i / 50, 2), round(seg_start + j / 50, 2)])
            i = j
        else:
            i += 1
    # how much louder it gets within a third of a second
    rise = np.zeros(n)
    c = np.concatenate([[0.0], np.cumsum(db)])
    k = np.arange(15, n)
    rise[15:] = db[15:] - (c[k - 5] - c[k - 15]) / 10
    wide = smooth(np.clip(db, top - 40, None), 25)

    def onset(sec, before=0.6, after=1.4):
        a = max(0, int((sec - seg_start - before) * 50))
        b = min(n, int((sec - seg_start + after) * 50))
        return seg_start + (a + int(np.argmax(rise[a:b]))) / 50 if b - a > 5 else sec
    found = []
    if ev and any(ev.get(k) for k in ("laugh", "scream", "gun")):
        for kind, need in (("scream", 0.3), ("laugh", 0.35), ("gun", 0.35)):
            p = np.array(ev.get(kind) or [], dtype=float)
            for s in range(len(p)):
                if p[s] >= need and p[s] >= p[max(0, s - 2):s + 3].max() and (s == 0 or p[s] > p[s - 1]):
                    t = onset(ev["from"] + s)
                    if seg_start <= t <= seg_start + n / 50:
                        found.append([t, kind, float(min(1.0, p[s] * 1.2))])
    if not any(k != "gun" for _, k, _ in found):   # clips made before 2.0, or a calm talk: the loudest jumps
        med = float(np.median(wide))
        for k in np.argsort(-(wide + 0.5 * np.clip(rise, 0, 20))):
            if wide[k] < med + 5 or len(found) >= 3 + n // 50 // 12:
                break
            t = seg_start + k / 50
            if all(abs(t - h[0]) > 4 for h in found):
                found.append([onset(t, 0.7, 0.2), "loud", float(min(1.0, (wide[k] - med) / 18))])
    hits = []
    for h in sorted(found, key=lambda h: -h[2]):
        if all(abs(h[0] - o[0]) > (1.2 if "gun" in (h[1], o[1]) else 3.2) for o in hits):
            hits.append(h)
    if peak is not None:   # the loudest half second near the moment the clip was chosen for
        a, b = max(0, int((peak - seg_start - 2.5) * 50)), min(n, int((peak - seg_start + 3) * 50))
        peak = seg_start + (a + int(np.argmax(wide[a:b]))) / 50 if b - a > 5 else None
    if peak is None:
        peak = seg_start + int(np.argmax(wide)) / 50
    return {"hits": [[round(float(t), 2), k, round(v, 2)] for t, k, v in sorted(hits)], "quiet": quiet,
            "peak": round(float(peak), 2)}


def heard(clip, settings=None):
    """listen() of a clip, once: it stays in the clip. None when the piece can't be read."""
    h = clip.get("heard")
    if h and h.get("seg") == clip.get("seg_start"):
        return h
    try:
        x = audio.extract(clip["seg_file"], settings=settings)
        h = listen(x, float(clip["seg_start"]), clip.get("ev"), clip.get("peak"))
    except Exception:
        log_exc("montage: listening")
        return None
    h["seg"] = clip.get("seg_start")
    clip["heard"] = h
    return h


def needs_sound(o):
    return bool(o.get("teaser") or (o.get("pauses") or "off") != "off" or (o.get("zoom") or "off") != "off"
                or o.get("shake"))


# --- the plan of the time -------------------------------------------------------------------------------

def _r(v, n=3):
    return math.floor(v * 10 ** n + 0.5) / 10 ** n   # the same rounding as the page's


def ad_of(o):
    """The ad to put into the clip, or None: {"file", "len", "at", "freeze", "bg", ...}."""
    ad = o.get("ad")
    if not isinstance(ad, dict) or not ad.get("on") or not ad.get("file") or not Path(ad["file"]).is_file():
        return None
    return dict({"len": 4.0, "at": 0, "freeze": True, "bg": "dim", "w": 0.9, "y": 0.45, "key": "off",
                 "key_color": "#00FF00", "similarity": 0.25, "blend": 0.08, "mark": "", "sound": True}, **ad)


def _ad_place(words, a, b):
    """Where an ad fits: the end of a phrase near the middle of [a, b], the longer the pause the better."""
    want = a + (b - a) * 0.45
    best, best_v = want, -1e9
    ws = [w for w in words if a < w["e"] < b]
    for i, w in enumerate(ws):
        if not a + (b - a) * 0.25 <= w["e"] <= a + (b - a) * 0.7:
            continue
        gap = (ws[i + 1]["s"] if i + 1 < len(ws) else b) - w["e"]
        v = min(gap, 1.2) * 2 + (1.0 if w["w"][-1:] in ".!?…" else 0.0) - abs(w["e"] - want) / (b - a) * 3
        if gap >= 0.08 and v > best_v:
            best, best_v = w["e"] + min(0.12, gap / 2), v
    return best


def plan(clip, o, snd=None):
    """The pieces of the clip on the source → {"pieces": [...], "dur", "teaser": seconds, "ad": [a, b] | None}.
    Cuts are on the GRID from the piece's own start (seg_start)."""
    s0 = float(clip["seg_start"])

    def q(t):
        return s0 + math.floor((t - s0) * GRID + 0.5) / GRID
    a, b = q(float(clip["start"])), q(float(clip["end"]))
    snd = snd or clip.get("heard") or {}
    ws = clip.get("words") or []
    main = [[a, b]]
    least = PAUSES.get(o.get("pauses") or "off")
    if least:
        for qa, qb in snd.get("quiet") or []:
            x, y = max(a, qa) + least[1], min(b, qb) - least[1]
            for w in ws:   # a quiet word is not a silence
                if w["e"] > x and w["s"] < y:
                    if w["s"] - x >= y - w["e"]:
                        y = w["s"] - least[1]
                    else:
                        x = w["e"] + least[1]
            if y - x < least[0] - 2 * least[1]:
                continue
            x, y = q(x), q(y)
            last = main[-1]
            if x - last[0] >= 0.3 and last[1] - y >= 0.3:
                main[-1:] = [[last[0], x], [y, last[1]]]
    pieces = [{"a": x, "b": y} for x, y in main]
    ad = ad_of(o)
    ad_at = None
    if ad:
        t = float(ad.get("at") or 0)
        src = q(a + t if t > 0 else _ad_place(ws, a, b))
        src = min(max(src, a + 1 / GRID), b - 1 / GRID)
        length = math.floor(min(30.0, max(1.0, float(ad["len"]))) * GRID + 0.5) / GRID
        for i, p in enumerate(pieces):
            if src < p["b"] or i == len(pieces) - 1:
                src = max(src, p["a"])
                if ad["freeze"]:
                    head = [{"a": p["a"], "b": src}] if src - p["a"] > 0.01 else []
                    tail = [{"a": src, "b": p["b"]}] if p["b"] - src > 0.01 else []
                    pieces[i:i + 1] = head + [{"a": src, "len": length}] + tail
                ad_at = src
                break
    teaser = 0.0
    pk = snd.get("peak")
    if o.get("teaser") and pk is not None and b - a >= 9 and a + 4.5 <= pk <= b:
        ta, tb = max(a, pk - TEASER[0]), min(b, pk + TEASER[1])
        for w in ws:
            if w["s"] < ta < w["e"] and ta - w["s"] < 0.5:
                ta = max(a, w["s"] - 0.05)
                break
        ta, tb = q(ta), q(tb)
        if tb - ta >= 0.8:
            pieces.insert(0, {"a": ta, "b": tb, "teaser": True})
            teaser = tb - ta
    t = 0.0
    ad_out = None
    for p in pieces:
        p["t"] = _r(t)
        d = p["len"] if "len" in p else p["b"] - p["a"]
        if "len" in p:
            ad_out = [t, t + d]
        elif ad_at is not None and not ad["freeze"] and not p.get("teaser") and p["a"] <= ad_at < p["b"]:
            ad_out = [t + ad_at - p["a"], t + ad_at - p["a"] + float(ad["len"])]
        t += d
        for k in ("a", "b", "len"):
            if k in p:
                p[k] = _r(p[k], 4)
    if ad_out:
        ad_out = [_r(ad_out[0]), _r(min(ad_out[1], t))]
    return {"pieces": pieces, "dur": _r(t), "teaser": _r(teaser), "ad": ad_out}


def single(pl):
    """The plan plays one stretch of the source: nothing to glue."""
    return len(pl["pieces"]) == 1 and "len" not in pl["pieces"][0]


def to_out(pl, t, teaser=False):
    """The clip's second at which the source second t plays (in the main part), or None when it was cut out."""
    for p in pl["pieces"]:
        if "len" in p or bool(p.get("teaser")) != teaser:
            continue
        if p["a"] - 1e-6 <= t <= p["b"] + 1e-6:
            return p["t"] + t - p["a"]
    return None


def words(clip_words, pl):
    """The words on the clip's clock (a word in the teaser comes twice, a cut one disappears)."""
    out = []
    for p in pl["pieces"]:
        if "len" in p:
            continue
        end = p["t"] + p["b"] - p["a"]
        for w in clip_words or []:
            if not p["a"] <= (w["s"] + w["e"]) / 2 <= p["b"]:
                continue
            s, e = p["t"] + w["s"] - p["a"], p["t"] + w["e"] - p["a"]
            out.append(dict(w, s=round(max(p["t"], s), 3), e=round(min(end, e), 3)))
    return out


def moves(clip, o, pl, snd=None):
    """Zooms and shakes on the clip's clock: [[a, b, zoom, shake]]."""
    snd = snd or clip.get("heard") or {}
    amount = ZOOM.get(o.get("zoom") or "off", 0.0)
    out = []
    for t, kind, v in snd.get("hits") or []:
        for teaser in (True, False):
            x = to_out(pl, t, teaser)
            if x is None:
                continue
            if kind == "gun":
                if o.get("shake"):
                    out.append([_r(x), _r(x + 0.45), 0.05, _r(0.4 + 0.6 * v)])
            elif amount or (o.get("shake") and kind == "scream"):
                long = 1.9 if kind == "laugh" else 1.4
                shake = _r(0.35 * v) if o.get("shake") and kind == "scream" else 0.0
                out.append([_r(max(0.0, x - 0.05)), _r(min(pl["dur"], x + long)),
                            _r(max(amount * (0.6 + 0.4 * v), 0.03 if shake else 0.0)), shake])
    out.sort()
    return out[:24]


# --- words over the picture -----------------------------------------------------------------------------

def wrap(text, size, width=920, lines=3):
    """The title in lines that fit the frame (by the average width of the font's letters)."""
    per = max(6, int(width / (size * 0.66)))
    out, cur = [], ""
    for w in str(text).split():
        if cur and len(cur) + 1 + len(w) > per:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1].rstrip(".,;:!?…") + "…"
    return "\n".join(out)


def hook_text(clip, o):
    t = o.get("hook_text")
    if t is None or not str(t).strip():
        t = (clip.get("publish") or {}).get("hook") or clip.get("title") or ""
    return str(t).strip()


def hook_y(o):
    """Where the title stands: where it was put, or by itself: at the top, but never over the streamer's face."""
    y = float(o.get("hook_y") or 0)
    if y:
        return y
    return 0.74 if o.get("layout") == "facecam" and o.get("cam_pos") != "bottom" else 0.13


def titles(clip, o, pl, frame_h=1920):
    """The title, «Часть N» and the ad with its note as overlays (core/overlays.py draws them)."""
    out = []
    when = o.get("hook") or "off"
    size = float(o.get("hook_size") or 62)
    y = hook_y(o)
    style = HOOK_STYLES.get(o.get("hook_style")) or HOOK_STYLES["white"]
    text = hook_text(clip, o) if when != "off" else ""
    if text:
        from . import censor
        text = censor.text(text, (clip.get("subs") or {}).get("sub_censor") or o.get("sub_censor") or "off")
        out.append(dict(style, type="text", id="hook", text=wrap(text, size), font=HOOK_FONT, size=size, x=0.5, y=y,
                        start=0, end=min(4.0, pl["dur"]) if when == "start" else 0,
                        anim="fade" if when == "start" else "none"))
    if o.get("part") and clip.get("n"):
        rows = len(out[0]["text"].split("\n")) if out else 0
        py = y + (rows * size * 0.59 + (size * 0.35 if style["box"] else 6) + 50) / frame_h if rows else y
        out.append(dict(HOOK_STYLES["white" if o.get("hook_style") == "dark" else "dark"], type="text", id="part",
                        text=f"Часть {clip['n']}", font=HOOK_FONT, size=38, x=0.5, y=_r(py, 4), start=0, end=0))
    if o.get("layout") == "retention" and str(o.get("ret_text") or "").strip():
        out.append({"type": "text", "id": "ask", "text": wrap(o["ret_text"], 44, 960, 2), "font": HOOK_FONT, "size": 44, "color": "#FFFFFF",
                    "outline": "#000000", "outline_w": 4, "x": 0.5, "y": _r(float(o.get("split_share") or 0.6) + 130 / frame_h, 4),
                    "start": 0, "end": 0})
    ad = ad_of(o)
    if ad and pl.get("ad"):
        a, b = pl["ad"]
        out.append({"type": "image", "id": "ad", "file": ad["file"], "x": 0.5, "y": ad["y"], "w": ad["w"],
                    "key": ad["key"], "key_color": ad["key_color"], "similarity": ad["similarity"],
                    "blend": ad["blend"], "start": a, "end": b, "anim": "fade"})
        if str(ad.get("mark") or "").strip():
            out.append({"type": "text", "id": "mark", "text": wrap(ad["mark"], 26, 900, 2), "font": "RubikBlack.ttf",
                        "size": 26, "color": "#FFFFFF", "outline": "#000000", "outline_w": 3, "opacity": 0.85,
                        "x": 0.5, "y": 0.79, "start": a, "end": b})
    return out


# --- ffmpeg ---------------------------------------------------------------------------------------------

def cut(g, clip, pl, fps, has_audio):
    """The pieces glued into one picture and one sound: g.src and g.aud. One input per stretch that plays
    forward; the silences inside it are dropped by frame number."""
    runs = []
    for p in pl["pieces"]:
        if runs and "len" not in p and "len" not in runs[-1][0] and not runs[-1][-1].get("teaser") \
                and runs[-1][-1]["b"] <= p["a"]:
            runs[-1].append(p)
        else:
            runs.append([p])
    s0 = float(clip["seg_start"])
    vs, sounds = [], []
    for i, run in enumerate(runs):
        hold = "len" in run[0]
        at = max(0.0, run[0]["a"] - s0)
        length = 0.2 if hold else run[-1]["b"] - run[0]["a"]
        args = ["-ss", f"{at:.4f}", "-t", f"{length + 0.1:.4f}", "-i", str(clip["seg_file"])]
        if i == 0:
            g.inputs[0] = args
            k = 0
        else:
            k = g.add_input(args)
        v, a = f"pv{i}", f"pa{i}"
        if hold:
            n = int(round(run[0]["len"] * fps))
            g.chain(f"[{k}:v]fps={fps},trim=end_frame=1,loop=loop={n - 1}:size=1:start=0,setpts=N/{fps}/TB,"
                    f"setsar=1,format=yuv420p[{v}]")
            if has_audio:
                g.chain(f"anullsrc=r=48000:cl=stereo,atrim=duration={run[0]['len']:.4f}[{a}]")
        else:
            spans = [(int(round((p["a"] - run[0]["a"]) * fps)), int(round((p["b"] - run[0]["a"]) * fps))) for p in run]
            pick = "+".join(f"between(n,{x},{y - 1})" for x, y in spans)
            g.chain(f"[{k}:v]fps={fps},select='{pick}',setpts=N/{fps}/TB,setsar=1,format=yuv420p[{v}]")
            if has_audio:
                names = [f"{a}s{j}" for j in range(len(run))]
                split = f"asplit={len(run)}" if len(run) > 1 else "anull"
                g.chain(f"[{k}:a:0]aresample=48000,aformat=channel_layouts=stereo,{split}"
                        + "".join(f"[{x}]" for x in names))
                for name, (x, y) in zip(names, spans):
                    d = (y - x) / fps
                    g.chain(f"[{name}]atrim=start={x / fps:.4f}:end={y / fps:.4f},asetpts=PTS-STARTPTS,"
                            f"apad=whole_dur={d:.4f},atrim=duration={d:.4f},"
                            f"afade=t=in:d=0.006,afade=t=out:st={max(0.0, d - 0.008):.4f}:d=0.008[{name}c]")
                if len(names) > 1:
                    g.chain("".join(f"[{x}c]" for x in names) + f"concat=n={len(names)}:v=0:a=1[{a}]")
                else:
                    g.chain(f"[{names[0]}c]anull[{a}]")
        vs.append(f"[{v}]")
        sounds.append(f"[{a}]")
    if len(runs) == 1:
        g.src = "pv0"
        if has_audio:
            g.aud = "pa0"
        return
    g.chain("".join(vs) + f"concat=n={len(vs)}:v=1:a=0[psrc]")
    g.src = "psrc"
    if has_audio:
        g.chain("".join(sounds) + f"concat=n={len(sounds)}:v=0:a=1[paud]")
        g.aud = "paud"


def zones(g, o):
    """Blurred or black rectangles on the source picture (g.src)."""
    W, H = g.W, g.H
    for i, z in enumerate(o.get("zones") or []):
        try:
            w, h = float(z["w"]) * W, float(z["h"]) * H
            x, y = float(z["x"]) * W, float(z["y"]) * H
        except (KeyError, TypeError, ValueError):
            continue
        x, y = max(0, int(x) // 2 * 2), max(0, int(y) // 2 * 2)
        w, h = int(min(W - x, w)) // 2 * 2, int(min(H - y, h)) // 2 * 2
        if w < 8 or h < 8:
            continue
        out = f"zn{i}"
        if z.get("mode") == "black":
            g.chain(f"[{g.src}]drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill[{out}]")
        else:   # shrunk to a few pixels and back: nothing can be read, whatever the size of the letters
            sw, sh = max(2, min(16, w // 24)), max(2, min(16, h // 24))
            g.chain(f"[{g.src}]split=2[{out}a][{out}b]")
            g.chain(f"[{out}b]crop={w}:{h}:{x}:{y},scale={sw}:{sh}:flags=area,scale={w}:{h}:flags=bicubic[{out}c]")
            g.chain(f"[{out}a][{out}c]overlay={x}:{y}[{out}]")
        g.src = out


def motion(g, v, w, h):
    """Punch-in zooms and shakes (g.moves) of one part of the frame."""
    if not g.moves:
        return v

    def env(a, b):
        return f"min(1,max(0,(it-{a:.3f})/0.12))*min(1,max(0,({b:.3f}-it)/0.3))"
    z = "+".join(f"{m[2]:.3f}*{env(m[0], m[1])}" for m in g.moves if m[2])
    sh = "+".join(f"{m[3]:.3f}*{env(m[0], m[1])}" for m in g.moves if m[3])
    x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if sh:
        x += f"+iw*0.012*({sh})*sin(it*71)"
        y += f"+ih*0.012*({sh})*cos(it*57)"
    out = g.tmp("mv")
    g.chain(f"[{v}]fps={g.fps},zoompan=z='1+{z}':x='{x}':y='{y}':d=1:s={w}x{h}:fps={g.fps},setsar=1[{out}]")
    return out


def finish(g, v, o, pl, w, h):
    """What lies over the whole picture and under the text: tone, vignette, the flash, the ad's background."""
    f = []
    tone = TONES.get(o.get("tone") or "none", TONES["none"])[1]
    if tone:
        f.append(tone)
    if o.get("vignette"):
        f.append("vignette=angle=0.62")
    if pl.get("teaser"):
        t = pl["teaser"]
        f.append(f"fade=t=in:st={t:.3f}:d=0.3:color=white:enable='between(t,{t - 0.001:.3f},{t + 0.35:.3f})'")
    if pl.get("ad"):
        a, b = pl["ad"]
        en = f"enable='between(t,{a:.3f},{b:.3f})'"
        bg = (ad_of(o) or {}).get("bg")
        if bg == "blur":
            f.append(f"boxblur=18:2:{en}")
        if bg in ("blur", "dim"):
            f.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{0.6 if bg == 'dim' else 0.25}:t=fill:{en}")
    if f:
        out = g.tmp("fin")
        g.chain(f"[{v}]{','.join(f)}[{out}]")
        v = out
    kind = o.get("particles") or "none"
    if kind in PARTICLES and kind != "none":
        k = g.add_input(["-stream_loop", "-1", "-i", str(particles_file(kind))])
        p, out = g.tmp("pt"), g.tmp("ptd")
        g.chain(f"[{k}:v]scale={w}:-2,format=yuva420p[{p}]")
        g.chain(f"[{v}][{p}]overlay=0:(H-h)/2:eof_action=repeat[{out}]")
        v = out
    return v


def bar(g, v, o, pl, w, h):
    """A line that fills up by the end of the clip."""
    if not o.get("bar"):
        return v
    color = (o.get("bar_color") or "#FFE500").lstrip("#")
    t, out = g.tmp("bar"), g.tmp("bard")
    g.chain(f"color=c=0x{color}:s={w}x10:r={g.fps}:d={pl['dur'] + 1:.2f}[{t}]")
    g.chain(f"[{v}][{t}]overlay=x='-w+w*min(1,t/{pl['dur']:.3f})':y=H-h:eof_action=repeat[{out}]")
    return out


def music_file(clip, o):
    """The track of a clip: the file, or one of the folder (the same clip always gets the same)."""
    if not o.get("music"):
        return None
    p = Path(o["music"])
    if p.is_file():
        return str(p)
    if p.is_dir():
        fs = sorted(f for f in p.iterdir() if f.suffix.lower() in MUSIC_EXT and f.is_file())
        if fs:
            key = f"{clip.get('seg_file', '')}|{clip.get('id', '')}|music"
            return str(fs[int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16) % len(fs)])
    return None


def sound(g, label, clip, o, pl, has_audio):
    """Music under the speech and the ad's own sound, added to `label`. Returns the new label."""
    ad = ad_of(o)
    if ad and pl.get("ad") and ad.get("sound") and Path(ad["file"]).suffix.lower() in VIDEO_EXT and has_audio(ad["file"]):
        a, b = pl["ad"]
        k = g.add_input(["-t", f"{b - a:.3f}", "-i", str(ad["file"])])
        g.chain(f"[{k}:a:0]aresample=48000,aformat=channel_layouts=stereo,"
                f"afade=t=out:st={max(0.0, b - a - 0.2):.2f}:d=0.2,adelay={int(a * 1000)}:all=1[adsnd]")
        out = g.tmp("wad")
        g.chain(f"[{label}][adsnd]amix=inputs=2:duration=first:normalize=0[{out}]")
        label = out
    m = music_file(clip, o)
    if m:
        vol = min(1.0, max(0.0, float(o.get("music_vol", 0.2) or 0)))
        k = g.add_input(["-stream_loop", "-1", "-i", m])
        out = g.tmp("wmus")
        g.chain(f"[{label}]aresample=48000,aformat=channel_layouts=stereo,asplit=2[{out}m][{out}k]")
        g.chain(f"[{k}:a:0]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.3f}[{out}b]")
        g.chain(f"[{out}b][{out}k]sidechaincompress=threshold=0.04:ratio=5:attack=25:release=450[{out}d]")
        g.chain(f"[{out}m][{out}d]amix=inputs=2:duration=first:normalize=0[{out}]")
        label = out
    return label


# --- particles ------------------------------------------------------------------------------------------

LOOP = 6.0   # seconds: every particle does a whole number of falls in this time
SPARK = ("#FFB347", "#FF7A2F", "#FFE08A")
CONFETTI = ("#FF4D6D", "#FFD83D", "#4CC9F0", "#80ED99", "#B388FF", "#FFFFFF")


def _rand(i, k):
    """A number 0..1 for particle i, the same in the page."""
    x = math.sin(i * 127.1 + k * 311.7) * 43758.5453
    return x - math.floor(x)


def particles_at(kind, t):
    """[(x, y, size, alpha, colour index, turn)] of the frame 0..1 at second t of the loop."""
    n = {"snow": 70, "sparks": 46, "confetti": 54}[kind]
    out = []
    for i in range(n):
        ph = (t / LOOP * (1 + (i % 3 == 0)) + _rand(i, 1)) % 1.0
        sway = math.sin(2 * math.pi * (t / LOOP * (1 + i % 2) + _rand(i, 3)))
        x = _rand(i, 2) + 0.03 * sway
        if kind == "sparks":   # up, fading out
            out.append((x, 1.04 - ph * (0.5 + 0.5 * _rand(i, 5)), 0.0022 + 0.003 * _rand(i, 4),
                        (1 - ph) ** 1.4, i % 3, 0.0))
        else:
            size = (0.0028 + 0.0052 * _rand(i, 4)) if kind == "snow" else 0.008 + 0.007 * _rand(i, 4)
            out.append((x, -0.04 + ph * 1.08, size, 0.35 + 0.55 * _rand(i, 6), i % 6,
                        2 * math.pi * (t / LOOP * (2 + i % 3) + _rand(i, 7))))
    return out


def particles_file(kind):
    """The particles as a transparent loop (made once)."""
    import os
    import subprocess
    from PIL import Image, ImageDraw
    out = paths.DATA / "overlay_cache" / f"particles_{kind}_1.mov"
    if out.is_file() and out.stat().st_size:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps = 540, 960, 30
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.tmp.mov")
    p = subprocess.Popen([paths.ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}",
                          "-r", str(fps), "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb", str(tmp)],
                         stdin=subprocess.PIPE, creationflags=0x08000000)
    k = 2   # drawn twice as big, then smoothed down

    def rgb(c):
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    for f in range(int(LOOP * fps)):
        im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for x, y, size, alpha, c, turn in particles_at(kind, f / fps):
            px, py, r = x * w * k, y * h * k, size * w * k
            col = (255, 255, 255) if kind == "snow" else rgb(SPARK[c] if kind == "sparks" else CONFETTI[c])
            fill = col + (int(255 * alpha),)
            if kind == "confetti":
                ca, sa = math.cos(turn), math.sin(turn)
                e = 0.6 * (0.25 + 0.75 * abs(math.cos(turn * 0.5)))
                d.polygon([(px + dx * ca - dy * sa, py + dx * sa + dy * ca) for dx, dy in
                           ((-r, -r * e), (r, -r * e), (r, r * e), (-r, r * e))], fill=fill)
            else:
                d.ellipse((px - r, py - r, px + r, py + r), fill=fill)
        p.stdin.write(im.resize((w, h), Image.BILINEAR).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("Не получилось сделать частицы")
    tmp.replace(out)
    return out
