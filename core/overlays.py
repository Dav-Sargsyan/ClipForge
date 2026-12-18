"""Overlays on top of the clip: pictures (with a chroma key that cuts out a green, blue, black or any colour
background) and text. Each is a dict in clip["overlays"] (or settings["overlays"] for every new clip):

    common  id, type ("image" | "text"), x, y (centre, 0..1 of the frame), rot (degrees), opacity (0..1),
            start, end (seconds from the clip's start; end 0 = to the end), anim ("none" | "fade" | "pop")
    image   file, w (width, 0..1 of the frame), key ("off" | "auto" | "green" | "blue" | "black" | "white" |
            "custom"), key_color ("#RRGGBB"), similarity (0.01..0.6), blend (0..0.5)
    text    text, font (a file in fonts/), size (px of a 1080-wide frame), color, outline, outline_w, box,
            box_color

The page draws the same thing live (ui/app.js, overlay layer); text is rendered to a PNG here with Pillow
so the clip and the preview use the same font."""
import hashlib
import json
from pathlib import Path

from . import paths

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MOTION_EXT = {".gif", ".mp4", ".webm", ".mov", ".mkv", ".m4v"}
KEYS = {"green": "#00FF00", "blue": "#0000FF", "black": "#000000", "white": "#FFFFFF"}
FONTS = ["RussoOne-Regular.ttf", "MontserratBlack.ttf", "RubikBlack.ttf", "Lobster-Regular.ttf",
         "PressStart2P-Regular.ttf"]

TEXT_DEFAULTS = {"type": "text", "x": 0.5, "y": 0.15, "rot": 0, "opacity": 1.0, "start": 0, "end": 0,
                 "anim": "none", "text": "Текст", "font": FONTS[0], "size": 72, "color": "#FFFFFF",
                 "outline": "#000000", "outline_w": 6, "box": False, "box_color": "#000000"}
IMAGE_DEFAULTS = {"type": "image", "x": 0.5, "y": 0.5, "rot": 0, "opacity": 1.0, "start": 0, "end": 0,
                  "anim": "none", "file": "", "w": 0.5, "key": "off", "key_color": "#00FF00",
                  "similarity": 0.25, "blend": 0.08}


def clean(ov):
    """An overlay with every field, typed and in range; None when it can't be drawn."""
    if not isinstance(ov, dict):
        return None
    base = TEXT_DEFAULTS if ov.get("type") == "text" else IMAGE_DEFAULTS
    o = dict(base)
    o.update({k: ov[k] for k in base if k in ov})
    o["id"] = str(ov.get("id") or "")
    for k in ("x", "y"):
        o[k] = min(1.2, max(-0.2, float(o[k])))
    o["opacity"] = min(1.0, max(0.0, float(o["opacity"])))
    o["rot"] = float(o["rot"]) % 360
    o["start"], o["end"] = max(0.0, float(o["start"])), max(0.0, float(o["end"]))
    if o["type"] == "image":
        o["w"] = min(2.0, max(0.02, float(o["w"])))
        o["similarity"] = min(0.6, max(0.01, float(o["similarity"])))
        o["blend"] = min(0.5, max(0.0, float(o["blend"])))
        if not o["file"] or not Path(o["file"]).is_file():
            return None
    else:
        o["size"] = min(400, max(8, float(o["size"])))
        o["outline_w"] = min(30, max(0, float(o["outline_w"])))
        if not str(o["text"]).strip():
            return None
        if o["font"] not in FONTS:
            o["font"] = FONTS[0]
    return o


def _rgb(h, default=(255, 255, 255)):
    h = str(h or "").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return default


def auto_key(file):
    """The background of a picture by its corners: (colour, "chroma" | "rgb") or None when the corners are not
    one plain colour (a photo: nothing is cut). A colourful background (green, blue) is keyed by colour; a
    grey, black or white one by RGB, so the photo's own greys stay."""
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(file)
        im.seek(0)
        im = im.convert("RGB")
    except Exception:
        return None
    w, h = im.size
    k = max(1, min(w, h) // 20)
    px = []
    for x0, y0 in ((0, 0), (w - k, 0), (0, h - k), (w - k, h - k)):
        px.append(np.asarray(im.crop((x0, y0, x0 + k, y0 + k))).reshape(-1, 3))
    allpx = np.concatenate(px).astype(float)
    med = np.median(allpx, axis=0)
    spread = np.mean(np.median(np.abs(allpx - med), axis=0))
    apart = np.mean(np.abs(np.array([np.median(p, axis=0) for p in px]) - med))
    if spread > 18 or apart > 30:
        return None   # the corners differ: not a plain background
    col = "#%02X%02X%02X" % tuple(med.astype(int))
    return col, "chroma" if med.max() - med.min() > 60 else "rgb"


def key_color(ov):
    """(colour, "chroma" | "rgb") or None."""
    if ov["key"] == "auto":
        return auto_key(ov["file"])
    if ov["key"] == "custom":
        c = _rgb(ov["key_color"])
        return ov["key_color"], "chroma" if max(c) - min(c) > 60 else "rgb"
    c = KEYS.get(ov["key"])
    return (c, "rgb" if ov["key"] in ("black", "white") else "chroma") if c else None


def text_png(ov):
    """The text as a transparent PNG (cached by its look)."""
    from PIL import Image, ImageDraw, ImageFont
    look = {k: ov[k] for k in ("text", "font", "size", "color", "outline", "outline_w", "box", "box_color")}
    key = hashlib.md5(json.dumps(look, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    out = paths.DATA / "overlay_cache" / f"text_{key}.png"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype(str(paths.FONTS / ov["font"]), int(round(ov["size"])))
    sw = int(round(ov["outline_w"]))
    lines = str(ov["text"]).split("\n")
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    boxes = [probe.textbbox((0, 0), ln or " ", font=font, stroke_width=sw) for ln in lines]
    lh = int(ov["size"] * 1.18)
    width = max(b[2] - b[0] for b in boxes)
    pad = int(ov["size"] * 0.35) if ov["box"] else sw + 2
    W, H = width + pad * 2, lh * len(lines) + pad * 2
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if ov["box"]:
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=int(ov["size"] * 0.25), fill=_rgb(ov["box_color"], (0, 0, 0)) + (230,))
    for i, (ln, b) in enumerate(zip(lines, boxes)):
        x = (W - (b[2] - b[0])) / 2 - b[0]
        y = pad + i * lh + (lh - ov["size"]) / 2 - b[1] * 0.0
        d.text((x, y), ln, font=font, fill=_rgb(ov["color"]) + (255,), stroke_width=sw,
               stroke_fill=_rgb(ov["outline"], (0, 0, 0)) + (255,))
    im.save(out)
    return out


def _input(ov, src):
    ext = Path(src).suffix.lower()
    if ext == ".gif":
        return ["-ignore_loop", "0", "-i", str(src)]
    if ext in MOTION_EXT:
        return ["-stream_loop", "-1", "-i", str(src)]
    return ["-loop", "1", "-i", str(src)]


def add(g, v, overlays, frame_w, frame_h, dur):
    """Put the overlays over label v of the graph; returns the new label."""
    for i, raw in enumerate(overlays or []):
        ov = clean(raw)
        if not ov:
            continue
        src = text_png(ov) if ov["type"] == "text" else Path(ov["file"])
        k = g.add_input(_input(ov, src))
        chain = ["format=rgba"]
        if ov["type"] == "image":
            kk = key_color(ov) if ov["key"] != "off" else None
            if kk:
                kc, mode = kk
                hexc = "0x" + kc.lstrip("#").upper()
                f = "colorkey" if mode == "rgb" else "chromakey"
                chain.append(f"{f}={hexc}:{ov['similarity']:.3f}:{ov['blend']:.3f}")
                if f == "chromakey":
                    chain.append("despill=type=" + ("blue" if _rgb(kc)[2] > _rgb(kc)[1] else "green") + ":mix=0.6")
                    chain.append("format=rgba")
            chain.append(f"scale={max(2, int(round(ov['w'] * frame_w)))}:-1")
            if ov["start"] > 0 and src.suffix.lower() in MOTION_EXT:   # a video starts playing when it appears
                chain.append(f"setpts=PTS-STARTPTS+{ov['start']:.3f}/TB")
        if ov["rot"]:
            r = f"{ov['rot'] * 3.141592653589793 / 180:.5f}"
            chain.append(f"rotate={r}:c=none:ow=rotw({r}):oh=roth({r})")
        a, b = ov["start"], ov["end"] if ov["end"] > ov["start"] else 0.0
        if ov["opacity"] < 1:
            chain.append(f"colorchannelmixer=aa={ov['opacity']:.3f}")
        if ov["anim"] == "fade":
            chain.append(f"fade=t=in:st={a:.2f}:d=0.35:alpha=1")
            if b:
                chain.append(f"fade=t=out:st={max(a, b - 0.35):.2f}:d=0.35:alpha=1")
        ol, out = g.tmp(f"ov{i}"), g.tmp(f"ovd{i}")
        g.chain(f"[{k}:v]{','.join(chain)}[{ol}]")
        x, y = ov["x"] * frame_w, ov["y"] * frame_h
        if ov["anim"] == "pop":   # drops in from above
            y_expr = f"{y:.1f}-overlay_h/2-max(0\\,0.35-(t-{a:.2f}))/0.35*{frame_h * 0.12:.1f}"
        else:
            y_expr = f"{y:.1f}-overlay_h/2"
        enable = f"between(t\\,{a:.2f}\\,{b:.2f})" if b else f"gte(t\\,{a:.2f})"
        g.chain(f"[{v}][{ol}]overlay=x={x:.1f}-overlay_w/2:y={y_expr}:enable='{enable}':eof_action=repeat[{out}]")
        v = out
    return v
