"""TikTok-style subtitles: a few words at a time, the spoken word highlighted and «popping»."""
import re

W, H = 1080, 1920

# colours are ASS &HAABBGGRR
STYLES = {
    "pop":     {"name": "Жёлтое слово",  "text": "&H00FFFFFF", "hl": "&H0000E5FF", "outline": "&H00000000", "bord": 7, "shadow": 3, "pop": True},
    "green":   {"name": "Зелёное слово", "text": "&H00FFFFFF", "hl": "&H0040FF5A", "outline": "&H00000000", "bord": 7, "shadow": 3, "pop": True},
    "karaoke": {"name": "Появление",     "text": "&H00FFFFFF", "hl": "&H00FFFFFF", "outline": "&H00000000", "bord": 7, "shadow": 3, "pop": True, "reveal": True},
    "neon":    {"name": "Неон",          "text": "&H00FFFFFF", "hl": "&H00FF5CF0", "outline": "&H00B0207A", "bord": 5, "shadow": 0, "pop": True, "blur": 2},
    "classic": {"name": "Классика",      "text": "&H00FFFFFF", "hl": "&H00FFFFFF", "outline": "&H00000000", "bord": 6, "shadow": 2, "pop": False},
}
FONTS = ["Montserrat Black", "Rubik Black", "Russo One", "Lobster", "Press Start 2P", "Arial Black", "Impact"]


def _ts(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _clean(word, upper):
    w = word.strip()
    w = re.sub(r"^[,.;:…\"«»]+|[,.;:…\"«»]+$", "", w)
    w = w.replace("{", "(").replace("}", ")").replace("\\", "/")
    return w.upper() if upper else w


def chunks(words, max_words=3, max_chars=20):
    """Group words into short lines, breaking at pauses and sentence ends."""
    out, cur = [], []
    for i, w in enumerate(words):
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


def build(words, clip_start, clip_end, s, layout="blur"):
    """ASS text for the clip; `words` have stream times, the result is relative to clip_start."""
    st = STYLES.get(s.get("sub_style"), STYLES["pop"])
    upper = s.get("sub_upper", True)
    size = int(s.get("sub_size", 84))
    font = s.get("sub_font") or "Montserrat Black"
    y = s.get("sub_pos") or default_y(layout, s.get("cam_share", 0.36))
    ypx = int(H * y)
    ws = [dict(w, s=w["s"] - clip_start, e=w["e"] - clip_start) for w in words
          if w["e"] > clip_start + 0.05 and w["s"] < clip_end - 0.05]
    ws = [w for w in ws if _clean(w["w"], upper)]
    length = clip_end - clip_start

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},{size},{st['text']},{st['hl']},{st['outline']},&H80000000,0,0,0,0,100,100,1,0,1,{st['bord']},{st['shadow']},5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    groups = chunks(ws, int(s.get("sub_words", 3)), 22 if int(s.get("sub_words", 3)) > 2 else 16)
    blur = f"\\blur{st['blur']}" if st.get("blur") else ""
    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else length
        g_end = min(nxt, g[-1]["e"] + 0.35, length)
        for j, w in enumerate(g):
            a = max(0.0, g[0]["s"] if j == 0 else w["s"])
            b = g[j + 1]["s"] if j + 1 < len(g) else g_end
            if b - a < 0.02:
                continue
            parts = []
            for k, x in enumerate(g):
                t = _clean(x["w"], upper)
                if k == j:
                    tag = f"{{\\c{st['hl']}"
                    if st.get("pop"):
                        tag += "\\fscx118\\fscy118\\t(0,90,\\fscx100\\fscy100)"
                    parts.append(tag + "}" + t + f"{{\\c{st['text']}\\fscx100\\fscy100}}")
                elif k > j and st.get("reveal"):
                    parts.append("{\\alpha&HFF&}" + t + "{\\alpha&H00&}")
                else:
                    parts.append(t)
            text = " ".join(parts)
            lines.append(f"Dialogue: 0,{_ts(a)},{_ts(b)},Sub,,0,0,0,,{{\\pos(540,{ypx}){blur}}}{text}")
    return head + "\n".join(lines) + "\n"
