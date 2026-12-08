"""TikTok-style subtitles: a few words at a time, the spoken word highlighted.

A look is a set of values (font, colours, outline, background, effects, position). Ready-made looks are
PRESETS; the settings keep the values with a "sub_" prefix, and a clip can override any of them. The page
draws the same look in its live preview (ui/app.js, subPreview), so both follow the numbers below."""
import re
import struct
from pathlib import Path

from . import censor, paths

W, H = 1080, 1920

# the values of a look (settings keys are "sub_" + key)
KEYS = ["font", "size", "upper", "words", "color", "hl", "outline_color", "outline", "shadow",
        "box", "box_color", "box_alpha", "effect", "anim", "pos", "censor", "bleep"]
NOT_STYLE = ("pos", "censor", "bleep")   # the user's own, kept when a ready-made style is chosen

EFFECTS = {   # how the spoken word stands out
    "none": "Только цвет", "pop": "Толчок", "bounce": "Прыжок", "glow": "Свечение",
    "reveal": "Появление", "karaoke": "Заливка",
}
ANIMS = {     # how a new line comes in
    "none": "Сразу", "fade": "Плавно", "rise": "Снизу", "zoom": "Удар",
}
BOXES = {"none": "Нет", "line": "Под строкой", "word": "Под словом"}

_BASE = {"font": "Montserrat Black", "size": 84, "upper": True, "words": 3, "color": "#FFFFFF", "hl": "#FFE500",
         "outline_color": "#000000", "outline": 7, "shadow": 3, "box": "none", "box_color": "#000000",
         "box_alpha": 0.6, "effect": "pop", "anim": "none", "pos": 0.0, "censor": "off", "bleep": "off"}


def _p(name, **kw):
    return dict(_BASE, name=name, **kw)


PRESETS = {
    "pop": _p("Жёлтое слово"),
    "green": _p("Зелёное слово", hl="#5AFF40"),
    "red": _p("Красный акцент", hl="#FF3B3B", effect="bounce"),
    "karaoke": _p("Появление", hl="#FFFFFF", effect="reveal"),
    "fill": _p("Заливка", hl="#FFD400", effect="karaoke"),
    "neon": _p("Неон", hl="#F05CFF", outline_color="#7A20B0", outline=5, shadow=0, effect="glow"),
    "box": _p("Плашка", hl="#FFFFFF", outline=0, shadow=0, box="word", box_color="#7C4DFF", box_alpha=1.0,
              effect="pop"),
    "comic": _p("Комикс", font="Russo One", size=90, color="#FFE14D", hl="#FFFFFF", outline=9, shadow=5,
                effect="bounce", anim="zoom"),
    "fire": _p("Огонь", font="Impact", size=100, hl="#FF8A00", outline=6, shadow=2, effect="glow", anim="rise"),
    "retro": _p("Ретро", font="Press Start 2P", size=56, hl="#39E6FF", outline=6, shadow=4, effect="pop"),
    "minimal": _p("Минимал", size=70, upper=False, words=4, hl="#FFFFFF", outline=3, shadow=0, effect="none",
                  anim="fade"),
    "cinema": _p("Кино", font="Rubik Black", size=62, upper=False, words=5, hl="#FFFFFF", outline=0, shadow=0,
                 box="line", box_color="#000000", box_alpha=0.6, effect="none", anim="fade"),
    "classic": _p("Классика", hl="#FFFFFF", outline=6, shadow=2, effect="none"),
}

# fonts: our own files (fonts/) and two that come with Windows
FONTS = {
    "Montserrat Black": "MontserratBlack.ttf",
    "Rubik Black": "RubikBlack.ttf",
    "Russo One": "RussoOne-Regular.ttf",
    "Lobster": "Lobster-Regular.ttf",
    "Press Start 2P": "PressStart2P-Regular.ttf",
    "Arial Black": None,
    "Impact": None,
}
_SYSTEM_FONTS = {"Arial Black": "ariblk.ttf", "Impact": "impact.ttf"}


def font_file(name):
    if FONTS.get(name):
        return paths.FONTS / FONTS[name]
    win = Path(r"C:\Windows\Fonts") / _SYSTEM_FONTS.get(name, "")
    return win if win.is_file() else None


def font_scale(path):
    """libass sizes a font by its OS/2 win height, CSS by its em: css_px = ass_size * unitsPerEm / winHeight."""
    try:
        data = Path(path).read_bytes()
        n = struct.unpack(">H", data[4:6])[0]
        tables = {}
        for i in range(n):
            tag, _, off, _ = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
            tables[tag] = off
        upem = struct.unpack(">H", data[tables[b"head"] + 18: tables[b"head"] + 20])[0]
        os2 = tables[b"OS/2"]
        win_a, win_d = struct.unpack(">HH", data[os2 + 74: os2 + 78])
        return upem / (win_a + win_d)
    except Exception:
        return 0.82


def fonts_info():
    """For the page: name, file (to load it there), size scale."""
    out = []
    for name in FONTS:
        f = font_file(name)
        out.append({"name": name, "file": str(f) if f and FONTS.get(name) else "",
                    "scale": round(font_scale(f), 4) if f else 0.82})
    return out


def resolve(s):
    """The look's values: the chosen preset, then whatever the settings / the clip set on top."""
    base = PRESETS.get(s.get("sub_style")) or PRESETS["pop"]
    out = {k: base[k] for k in KEYS}
    for k in KEYS:
        v = s.get("sub_" + k)
        if v is not None and v != "":
            out[k] = v
    return out


def _ts(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _col(hex_rgb, alpha=0.0):
    """#RRGGBB (+ transparency 0..1) → ASS &HAABBGGRR"""
    h = (hex_rgb or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    a = max(0, min(255, int(round(alpha * 255))))
    return f"&H{a:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _clean(word, upper):
    w = word.strip()
    w = re.sub(r"^[,.;:…\"«»]+|[,.;:…\"«»]+$", "", w)
    w = w.replace("{", "(").replace("}", ")").replace("\\", "/")
    return w.upper() if upper else w


def chunks(words, max_words=3, max_chars=20):
    """Group words into short lines, breaking at pauses and sentence ends."""
    out, cur = [], []
    for w in words:
        if cur:
            gap = w["s"] - cur[-1]["e"]
            chars = sum(len(x["w"]) + 1 for x in cur) + len(w["w"])
            if len(cur) >= max_words or chars > max_chars or gap > 0.45 or re.search(r"[.!?…]$", cur[-1]["w"]):
                out.append(cur)
                cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def default_y(layout, cam_share):
    if layout == "facecam":
        return cam_share + 0.09
    return 0.68


SCALE_FX = {  # (start tags, tags at the end) of the spoken word
    "pop": ("\\fscx118\\fscy118\\t(0,90,\\fscx100\\fscy100)", "\\fscx100\\fscy100"),
    "bounce": ("\\fscx78\\fscy78\\t(0,90,\\fscx122\\fscy122)\\t(90,180,\\fscx100\\fscy100)", "\\fscx100\\fscy100"),
}


def build(words, clip_start, clip_end, s, layout="blur", frame_h=H, auto_y=None):
    """ASS text for the clip; `words` have stream times, the result is relative to clip_start.
    frame_h: the picture's height (1920, 1350 or 1080); auto_y: where «auto» puts the text (compose.subtitle_y)."""
    st = resolve(s)
    upper = bool(st["upper"])
    size = int(st["size"])
    font = st["font"] or "Montserrat Black"
    y = float(st["pos"] or 0) or auto_y or default_y(layout, float(s.get("cam_share", 0.36)))
    ypx = int(frame_h * y)
    bord, shad = float(st["outline"]), float(st["shadow"])
    text_c, hl_c, out_c = _col(st["color"]), _col(st["hl"]), _col(st["outline_color"])
    box = st["box"] if st["box"] in BOXES else "none"
    box_a = 1 - float(st["box_alpha"])
    box_c = _col(st["box_color"], box_a)
    box_ah = f"&H{int(round(box_a * 255)):02X}&"
    pad = max(6, round(size * 0.16))
    effect = st["effect"] if st["effect"] in EFFECTS else "none"
    anim = st["anim"] if st["anim"] in ANIMS else "none"

    ws = [dict(w, s=w["s"] - clip_start, e=w["e"] - clip_start) for w in words
          if w["e"] > clip_start + 0.05 and w["s"] < clip_end - 0.05]
    ws = [w for w in ws if _clean(w["w"], upper)]
    if st.get("censor") in ("first", "stars"):   # swear words: «б***» or «****»
        ws = [dict(w, w=censor.mask(w["w"], st["censor"])) for w in ws]
    length = clip_end - clip_start

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {frame_h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},{size},{text_c},{text_c},{out_c},&H80000000,0,0,0,0,100,100,1,0,1,{bord:g},{shad:g},5,60,60,0,1
Style: Box,{font},{size},&HFF000000,&HFF000000,{box_c},&HFF000000,0,0,0,0,100,100,1,0,3,{pad},0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    sep = " \\h" if box == "word" else " "     # a box under one word needs room around it
    n_words = int(st["words"])
    groups = chunks(ws, n_words, 22 if n_words > 2 else 16)

    def line_tags(first):
        """position and the coming-in animation (only when the line appears)"""
        if first and anim == "rise":
            pos = f"\\move(540,{ypx + int(size * 0.7)},540,{ypx},0,160)"
        else:
            pos = f"\\pos(540,{ypx})"
        if first and anim == "fade":
            pos += "\\fad(140,0)"
        if first and anim == "zoom":
            pos += "\\fscx132\\fscy132\\t(0,150,\\fscx100\\fscy100)"
        return pos

    def emit(a, b, layer_texts, first):
        for layer, style, text in layer_texts:
            lines.append(f"Dialogue: {layer},{_ts(a)},{_ts(b)},{style},,0,0,0,,{{{line_tags(first)}}}{text}")

    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else length
        g_end = min(nxt, g[-1]["e"] + 0.35, length)
        g_start = max(0.0, g[0]["s"])
        toks = [_clean(x["w"], upper) for x in g]

        if effect == "karaoke":
            # one line per group: each word fills from the text colour to the highlight as it is said
            parts, t = [], g_start
            for k, x in enumerate(g):
                nxt_s = g[k + 1]["s"] if k + 1 < len(g) else max(x["e"], x["s"] + 0.1)
                if x["s"] > t + 0.01:
                    parts.append(f"{{\\k{int(round((x['s'] - t) * 100))}}}")
                dur = max(1, int(round((nxt_s - max(x["s"], t)) * 100)))
                parts.append(f"{{\\kf{dur}}}{toks[k]}" + (" " if k + 1 < len(g) else ""))
                t = nxt_s
            text = f"{{\\1c{hl_c}\\2c{text_c}}}" + "".join(parts)
            out = [(1, "Sub", text)]
            if box != "none":
                out.insert(0, (0, "Box", " ".join(toks)))
            emit(g_start, g_end, out, True)
            continue

        for j in range(len(g)):
            a = g_start if j == 0 else max(0.0, g[j]["s"])
            b = g[j + 1]["s"] if j + 1 < len(g) else g_end
            if b - a < 0.02:
                continue
            first = j == 0
            zoom_now = first and anim == "zoom"      # the whole line is scaling: no word scaling on top
            txt, bx = [], []
            for k, t in enumerate(toks):
                hidden = effect == "reveal" and k > j
                if k == j:
                    # glow: the letters stay light, the outline turns into a halo of the highlight colour
                    pre, post = (f"\\c{text_c}" if effect == "glow" else f"\\c{hl_c}"), f"\\c{text_c}"
                    if effect in SCALE_FX and not zoom_now:
                        pre += SCALE_FX[effect][0]
                        post += SCALE_FX[effect][1]
                    gpre, gpost = "", ""
                    if effect == "glow":
                        gpre = f"\\3c{hl_c}\\blur4\\bord{max(bord, 4) + 3:g}"
                        gpost = f"\\3c{out_c}\\blur0\\bord{bord:g}"
                    txt.append(f"{{{pre}{gpre}}}{t}{{{post}{gpost}}}")
                    scale_pre = SCALE_FX[effect][0] if effect in SCALE_FX and not zoom_now else ""
                    scale_post = SCALE_FX[effect][1] if effect in SCALE_FX and not zoom_now else ""
                    bx.append(f"{{\\3a{box_ah}{scale_pre}}}{t}{{{scale_post}}}")
                elif hidden:
                    txt.append(f"{{\\alpha&HFF&}}{t}{{\\alpha&H00&}}")
                    bx.append(f"{{\\3a&HFF&}}{t}")
                else:
                    txt.append(t)
                    bx.append((f"{{\\3a{box_ah}}}" if box == "line" else "{\\3a&HFF&}") + t)
            out = [(1, "Sub", sep.join(txt))]
            if box != "none":
                out.insert(0, (0, "Box", sep.join(bx)))
            emit(a, b, out, first)
    return head + "\n".join(lines) + "\n"


def merge(settings, subs):
    """The settings with a clip's own subtitle choices on top. A clip edited before looks had colours and
    effects keeps only "sub_style": its preset's values come first then."""
    out = dict(settings)
    subs = subs or {}
    p = PRESETS.get(subs.get("sub_style")) if "sub_effect" not in subs else None
    if p:
        out.update({"sub_" + k: p[k] for k in KEYS if k not in NOT_STYLE})
    out.update(subs)
    return out
