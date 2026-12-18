"""The picture of a clip, built from layers into one ffmpeg filter_complex.

    base        the layout: facecam + game, blurred background, crop, black bars, split with a background video
    separator   a line between the parts of a split picture
    subtitles   the ASS file (core/subtitles.py)

core/montage.py adds the edit: cuts, zooms, the title, the ad. A layer is a function that takes the graph and the
label of the picture so far and returns the label of its result.

The page draws the same geometry in its live preview (ui/subs.js, layoutOps): change both together."""
import hashlib
from pathlib import Path

from . import montage, paths

OW = 1080
FORMATS = {   # id → (name, output height); the width is always 1080
    "9:16": ("9:16 — на весь экран", 1920),
    "4:5": ("4:5 — Instagram", 1350),
    "1:1": ("1:1 — квадрат", 1080),
}
LAYOUTS = {
    "facecam": "Вебка + игра",
    "blur": "Размытый фон",
    "crop": "Обрезка",
    "full": "Чёрные поля",
    "split": "Видео + фон снизу",
    "retention": "Стрим + залипалка",
}
# how loud the clip is made: the loudnorm target, LUFS
LOUDNESS = {"quiet": ("Тише", -17), "normal": ("Обычно", -14), "loud": ("Громче", -11)}
SPLIT_LIKE = ("split", "retention")   # the stream on top, something below
# what a clip may set for itself on top of the settings
LOOK_KEYS = ("layout", "facecam", "face_x", "game_x", "cam_share", "game_zoom", "cam_pos", "cam_width",
             "sep", "sep_color", "format", "split_video", "split_file", "split_offset", "split_share", "split_zoom",
             "split_x", "ret_scene", "ret_seed", "ret_params", "ret_file", "ret_text", "ret_icon", "overlays", "loudness",
             # the edit (core/montage.py)
             "hook", "hook_text", "hook_style", "hook_y", "hook_size", "part", "teaser", "zoom", "shake", "pauses", "bar",
             "bar_color", "tone", "vignette", "particles", "music", "music_vol", "ad", "zones", "follow")
# what the channel memory keeps: the look without the things that belong to one clip
CHANNEL_KEYS = tuple(k for k in LOOK_KEYS if k not in ("split_file", "split_offset", "game_x", "ret_seed",
                                                        "ret_params", "ret_file", "hook_text"))
VIDEO_EXT = (".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v")


def out_size(o):
    return OW, FORMATS.get(o.get("format") or "9:16", FORMATS["9:16"])[1]


def even(v):
    return max(2, int(round(v / 2)) * 2)


def fit(x, y, w, h, aspect, W, H):
    """Shrink rect (pixels) to `aspect` (w/h) around its centre, keep inside the frame."""
    if w / h > aspect:
        nw, nh = h * aspect, h
    else:
        nw, nh = w, w / aspect
    cx, cy = x + w / 2, y + h / 2
    nx = min(max(cx - nw / 2, 0), W - nw)
    ny = min(max(cy - nh / 2, 0), H - nh)
    return even(nw), even(nh), even(nx), even(ny)


def options(clip, settings):
    """The settings with the clip's own look on top."""
    o = dict(settings)
    o.update({k: clip[k] for k in LOOK_KEYS if clip.get(k) is not None})
    return o


def split_source(clip, o):
    """The background video of the split layout: a file, or one file of a folder picked by the clip (the same
    clip always gets the same one, different clips get different ones)."""
    if clip.get("split_file") and Path(clip["split_file"]).is_file():
        return clip["split_file"]
    p = Path(o.get("split_video") or "")
    if p.is_file():
        return str(p)
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT and f.is_file())
        if files:
            key = f"{clip.get('seg_file', '')}|{clip.get('id', '')}"
            return str(files[int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16) % len(files)])
    return None


def layout_of(clip, o):
    layout = o.get("layout") or "blur"
    if layout == "facecam" and not o.get("facecam"):
        return "blur"
    if layout == "split" and not split_source(clip, o):
        return "blur"
    return layout if layout in LAYOUTS else "blur"


def ret_choice(clip, o):
    """The satisfying animation of a clip: (scene, seed, params). Fixed in the clip once chosen; otherwise the
    scene from the settings (or one picked by the clip, «random»), a seed of the clip, and the scene's
    own parameters from the settings or, when it has not been tuned, random ones in sensible bounds."""
    from . import retention
    ids = retention.scene_ids()
    key = f"{clip.get('seg_file', '')}|{clip.get('id', '')}"
    h = int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16)
    scene = clip.get("ret_scene") or o.get("ret_scene") or "random"
    if scene not in ids:
        pool = [i for i in o.get("ret_pool") or [] if i in ids] or ids
        scene = pool[h % len(pool)]
    seed = int(clip.get("ret_seed") or (h >> 8) % 2_000_000_000 + 1)
    if clip.get("ret_params") and clip.get("ret_scene") == scene:
        params = clip["ret_params"]
    else:
        params = (o.get("ret_params") or {}).get(scene) or retention.randomize(scene, seed)
    return scene, seed, retention.resolve_params(scene, params)


def bottom_h(o):
    """Height of the lower part of the split layouts."""
    OH = out_size(o)[1]
    return OH - even(OH * min(0.8, max(0.3, float(o.get("split_share", 0.6)))))


def subtitle_y(layout, o):
    """Where the subtitles go when the look says «auto» (0..1 of the height)."""
    if layout == "facecam":
        cs = float(o.get("cam_share", 0.36))
        return 1 - cs - 0.07 if o.get("cam_pos") == "bottom" else cs + 0.09
    if layout in SPLIT_LIKE:
        return float(o.get("split_share", 0.6))
    return 0.68


class Graph:
    """The inputs and the filter chains of one ffmpeg run."""

    def __init__(self, src, offset, src_w, src_h):
        self.inputs = [["-ss", f"{offset:.3f}", "-i", str(src)]]
        self.W, self.H = src_w, src_h
        self.parts = []
        self._n = 0
        self.src, self.aud = "0:v", "0:a:0"   # the source picture and sound (montage.cut replaces them)
        self.fps = 30
        self.camera = None    # the way of the frame after the face (camera_path)
        self.moves = []       # zooms and shakes of the stream's part (montage.moves)

    def tmp(self, prefix="t"):
        self._n += 1
        return f"{prefix}{self._n}"

    def add_input(self, args):
        self.inputs.append(list(args))
        return len(self.inputs) - 1

    def chain(self, text):
        self.parts.append(text)

    def filter(self):
        return ";".join(self.parts)

    def input_args(self):
        return [a for group in self.inputs for a in group]


# ---------------------------------------------------------------------------------------------- layers

def _game_crop(W, H, z, x_center, out_w, out_h):
    """A crop of the source for a band out_w x out_h: the whole height at zoom 1, centred on x_center."""
    gw, gh = H / z * out_w / out_h, H / z
    if gw > W:
        gw, gh = W, W * out_h / out_w
    gx = x_center * W - gw / 2
    return fit(gx, (H - gh) / 2, gw, gh, out_w / out_h, W, H)


def camera_path(clip, o, layout, plan, offset):
    """Where the frame goes after the face (core/follow.py): pieces on the clip's clock, or None when it stands still."""
    path = ((clip or {}).get("track") or {}).get("p")
    if not path or not o.get("follow") or (layout != "crop" and layout not in SPLIT_LIKE):
        return None
    from . import follow
    if not plan:        # one frame
        x = follow.at(path, float(clip["seg_start"]) + offset)
        return [[0.0, 1.0, x, x]]
    return follow.on_clip(path, plan)


def pan(g, src, out, w, h, y, out_w, out_h, rows):
    """A crop w x h of the source that moves sideways: scaled first, so that it glides by single pixels."""
    from . import follow
    sw = even(g.W * out_w / w)
    g.chain(f"[{src}]crop={g.W}:{h}:0:{y},scale={sw}:{out_h}:flags=bicubic,"
            f"crop={out_w}:{out_h}:x='clip(iw*({follow.expr(rows)})-{out_w // 2},0,iw-{out_w})':y=0,setsar=1[{out}]")


def base(g, layout, o, clip=None):
    """[0:v] → the picture in its layout, OW x OH. Returns (label, boundaries) — boundaries: y of the seams
    between parts (for the separator)."""
    W, H = g.W, g.H
    OH = out_size(o)[1]
    z = max(1.0, float(o.get("game_zoom", 1.0)))
    out = g.tmp("base")
    if layout == "facecam":
        cam_h = even(OH * float(o.get("cam_share", 0.36)))
        game_h = OH - cam_h
        cam_w = even(OW * min(1.0, max(0.3, float(o.get("cam_width", 1.0)))))
        r = o["facecam"]
        rx, ry, rw, rh = r["x"] * W, r["y"] * H, r["w"] * W, r["h"] * H
        gw, gh, gx, gy = _game_crop(W, H, z, float(o.get("game_x", 0.5)), OW, game_h)
        cv, gv = g.tmp("cam"), g.tmp("game")
        if cam_w >= OW:
            cw, ch, cx, cy = fit(rx, ry, rw, rh, OW / cam_h, W, H)
            g.chain(f"[{g.src}]split=2[{cv}i][{gv}i]")
            g.chain(f"[{cv}i]crop={cw}:{ch}:{cx}:{cy},scale={OW}:{cam_h}:flags=lanczos,setsar=1[{cv}]")
        else:
            # a narrower camera in the middle of its band, the band filled with a blurred copy of it
            bw, bh, bx, by = fit(rx, ry, rw, rh, OW / cam_h, W, H)
            cw, ch, cx, cy = fit(rx, ry, rw, rh, cam_w / cam_h, W, H)
            g.chain(f"[{g.src}]split=3[{cv}b][{cv}f][{gv}i]")
            g.chain(f"[{cv}b]crop={bw}:{bh}:{bx}:{by},scale={even(OW / 4)}:{even(cam_h / 4)},boxblur=8:2,"
                    f"eq=brightness=-0.12,scale={OW}:{cam_h},setsar=1[{cv}bg]")
            g.chain(f"[{cv}f]crop={cw}:{ch}:{cx}:{cy},scale={cam_w}:{cam_h}:flags=lanczos,setsar=1[{cv}fg]")
            g.chain(f"[{cv}bg][{cv}fg]overlay=(W-w)/2:0[{cv}]")
        g.chain(f"[{gv}i]crop={gw}:{gh}:{gx}:{gy},scale={OW}:{game_h}:flags=lanczos,setsar=1[{gv}]")
        cv = montage.motion(g, cv, OW, cam_h)   # the streamer's face comes closer, the game stays
        if o.get("cam_pos") == "bottom":
            g.chain(f"[{gv}][{cv}]vstack=2[{out}]")
            return out, [game_h]
        g.chain(f"[{cv}][{gv}]vstack=2[{out}]")
        return out, [cam_h]

    if layout in SPLIT_LIKE:
        top_h = even(OH * min(0.8, max(0.3, float(o.get("split_share", 0.6)))))
        bot_h = OH - top_h
        sz = max(1.0, float(o.get("split_zoom", 1.0)))
        tw, th, tx, ty = _game_crop(W, H, sz, float(o.get("split_x", 0.5)), OW, top_h)
        ret = (clip or {}).get("ret_file")
        if layout == "split":
            k = g.add_input(["-stream_loop", "-1", "-ss", f"{float(o.get('split_offset', 0)):.2f}",
                             "-i", split_source(clip or {}, o)])
        elif ret and Path(ret).is_file():
            # the animation was made for this clip's length: its climax lands at the end
            k = g.add_input(["-i", ret])
        else:   # a preview frame before the animation is made
            k = g.add_input(["-f", "lavfi", "-i", f"color=c=0x101218:s={OW}x{bot_h}:r=30"])
        tv, bv = g.tmp("top"), g.tmp("bot")
        if g.camera:
            pan(g, g.src, tv, tw, th, ty, OW, top_h, g.camera)
        else:
            g.chain(f"[{g.src}]crop={tw}:{th}:{tx}:{ty},scale={OW}:{top_h}:flags=lanczos,setsar=1[{tv}]")
        g.chain(f"[{k}:v]scale={OW}:{bot_h}:force_original_aspect_ratio=increase,crop={OW}:{bot_h},"
                f"setsar=1,fps={g.fps}[{bv}]")
        tv = montage.motion(g, tv, OW, top_h)
        g.chain(f"[{tv}][{bv}]vstack=2:shortest=1[{out}]")
        return out, [top_h]

    if layout == "crop":
        ch = H / z
        cw = ch * OW / OH
        cx = float(o.get("face_x", 0.5)) * W - cw / 2
        cw, ch, cx, cy = fit(cx, (H - ch) / 2, cw, ch, OW / OH, W, H)
        if g.camera:
            pan(g, g.src, out, cw, ch, cy, OW, OH, g.camera)
        else:
            g.chain(f"[{g.src}]crop={cw}:{ch}:{cx}:{cy},scale={OW}:{OH}:flags=lanczos,setsar=1[{out}]")
        return montage.motion(g, out, OW, OH), []

    if layout == "full":
        g.chain(f"[{g.src}]scale={OW}:{OH}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={OW}:{OH}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[{out}]")
        return montage.motion(g, out, OW, OH), []

    # blur: the whole picture in the middle over a blurred, darker copy of itself
    fw = even(OW * z)
    fg = f"scale={fw}:-2:flags=lanczos" + (f",crop={OW}:ih" if z > 1 else "")
    b, f, bg, fgl = g.tmp("b"), g.tmp("f"), g.tmp("bg"), g.tmp("fg")
    g.chain(f"[{g.src}]split=2[{b}][{f}]")
    g.chain(f"[{b}]scale=270:{even(270 * OH / OW)}:force_original_aspect_ratio=increase,"
            f"crop=270:{even(270 * OH / OW)},boxblur=12:2,eq=brightness=-0.12:saturation=1.2,scale={OW}:{OH}[{bg}]")
    g.chain(f"[{f}]{fg}[{fgl}]")
    g.chain(f"[{bg}][{fgl}]overlay=(W-w)/2:(H-h)/2,setsar=1[{out}]")
    return montage.motion(g, out, OW, OH), []


def separator(g, v, seams, o):
    """A line across the seams of a split picture."""
    t = int(o.get("sep") or 0)
    if t <= 0 or not seams:
        return v
    color = (o.get("sep_color") or "#FFFFFF").lstrip("#")
    out = g.tmp("sep")
    boxes = ",".join(f"drawbox=x=0:y={max(0, y - t // 2)}:w={OW}:h={t}:color=0x{color}@1:t=fill" for y in seams)
    g.chain(f"[{v}]{boxes}[{out}]")
    return out


def _esc(p):
    return "'" + str(p).replace("\\", "/").replace(":", "\\:") + "'"


def subtitles(g, v, ass_name):
    out = g.tmp("subs")
    g.chain(f"[{v}]ass={_esc(ass_name)}:fontsdir={_esc(paths.FONTS)}[{out}]")
    return out


def build(clip, settings, src_w, src_h, offset, ass_name=None, still_width=None, overlays=True, plan=None, fps=30,
          has_audio=True):
    """The whole picture of a clip → (Graph, final label). ass_name: the subtitle file next to the output
    (ffmpeg runs in the output folder); still_width: scale the result down for a preview frame; plan: the edit
    (montage.plan), None for a still."""
    o = options(clip, settings)
    layout = layout_of(clip, o)
    w, h = OW, out_size(o)[1]
    g = Graph(clip["seg_file"], offset, src_w, src_h)
    g.fps = fps
    if plan:
        if not montage.single(plan):
            montage.cut(g, clip, plan, fps, has_audio)
        g.moves = montage.moves(clip, o, plan)
    montage.zones(g, o)
    g.camera = camera_path(clip, o, layout, plan, offset)
    v, seams = base(g, layout, o, clip)
    v = separator(g, v, seams, o)
    if plan:
        v = montage.finish(g, v, o, plan, w, h)
    if overlays:   # pictures and text (core/overlays.py), under the subtitles
        from . import overlays as ovl
        items = list(o.get("overlays") or []) + (montage.titles(clip, dict(o, layout=layout), plan, h) if plan else [])
        if items:
            v = ovl.add(g, v, items, w, h, plan["dur"] if plan else clip["end"] - clip["start"])
    if plan:
        v = montage.bar(g, v, o, plan, w, h)
    if ass_name:
        v = subtitles(g, v, ass_name)
    if still_width:
        out = g.tmp("small")
        g.chain(f"[{v}]scale={still_width}:-2[{out}]")
        v = out
    return g, v
