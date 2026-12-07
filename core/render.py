"""Making the vertical 1080x1920 video of one clip with ffmpeg (on the NVIDIA card when there is one)."""
import subprocess
from pathlib import Path

from . import paths, subtitles
from .log import log
from .sources import probe_local, run_ffmpeg

OW, OH = 1080, 1920
_nvenc = None


def has_nvenc(settings=None):
    global _nvenc
    if _nvenc is None:
        r = subprocess.run([paths.ffmpeg(settings), "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True,
                           creationflags=0x08000000)
        _nvenc = r.returncode == 0
        log(f"nvenc: {_nvenc}")
    return _nvenc


def _even(v):
    return max(2, int(round(v / 2)) * 2)


def _fit(x, y, w, h, aspect, W, H):
    """Shrink rect (pixels) to `aspect` (w/h) around its centre, keep inside the frame."""
    if w / h > aspect:
        nw, nh = h * aspect, h
    else:
        nw, nh = w, w / aspect
    cx, cy = x + w / 2, y + h / 2
    nx = min(max(cx - nw / 2, 0), W - nw)
    ny = min(max(cy - nh / 2, 0), H - nh)
    return _even(nw), _even(nh), _even(nx), _even(ny)


def video_filter(layout, W, H, opts):
    """filter_complex for one input → [v] 1080x1920."""
    z = max(1.0, float(opts.get("game_zoom", 1.0)))
    if layout == "facecam" and opts.get("facecam"):
        cam_h = _even(OH * float(opts.get("cam_share", 0.36)))
        game_h = OH - cam_h
        r = opts["facecam"]
        cw, ch, cx, cy = _fit(r["x"] * W, r["y"] * H, r["w"] * W, r["h"] * H, OW / cam_h, W, H)
        gw, gh = H / z * OW / game_h, H / z
        if gw > W:
            gw, gh = W, W * game_h / OW
        gx = float(opts.get("game_x", 0.5)) * W - gw / 2
        gw, gh, gx, gy = _fit(gx, (H - gh) / 2, gw, gh, OW / game_h, W, H)
        return (f"[0:v]split=2[c][g];"
                f"[c]crop={cw}:{ch}:{cx}:{cy},scale={OW}:{cam_h}:flags=lanczos,setsar=1[cv];"
                f"[g]crop={gw}:{gh}:{gx}:{gy},scale={OW}:{game_h}:flags=lanczos,setsar=1[gv];"
                f"[cv][gv]vstack=2[v]")
    if layout == "crop":
        ch = H / z
        cw = ch * OW / OH
        cx = float(opts.get("face_x", 0.5)) * W - cw / 2
        cw, ch, cx, cy = _fit(cx, (H - ch) / 2, cw, ch, OW / OH, W, H)
        return f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale={OW}:{OH}:flags=lanczos,setsar=1[v]"
    if layout == "full":
        return (f"[0:v]scale={OW}:{OH}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={OW}:{OH}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[v]")
    # blur: the whole picture in the middle over a blurred, darker copy of itself
    fw = _even(OW * z)
    fg = f"scale={fw}:-2:flags=lanczos" + (f",crop={OW}:ih" if z > 1 else "")
    return (f"[0:v]split=2[b][f];"
            f"[b]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:2,"
            f"eq=brightness=-0.12:saturation=1.2,scale={OW}:{OH}[bg];"
            f"[f]{fg}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]")


def _esc(p):
    return "'" + str(p).replace("\\", "/").replace(":", "\\:") + "'"


def render(clip, settings, out_mp4, progress=None, cancel=None):
    """clip: {"seg_file", "seg_start", "start", "end", "words", "layout", "facecam", "face_x", ...}"""
    out_mp4 = Path(out_mp4)
    seg = clip["seg_file"]
    _, W, H = probe_local(seg, settings)
    if not W or not H:
        raise RuntimeError("В скачанном куске нет видео")
    opts = dict(settings)
    opts.update({k: clip[k] for k in ("facecam", "face_x", "game_x", "cam_share", "game_zoom") if clip.get(k) is not None})
    layout = clip.get("layout") or "blur"
    if layout == "facecam" and not opts.get("facecam"):
        layout = "blur"
    offset = max(0.0, clip["start"] - clip["seg_start"])
    dur = clip["end"] - clip["start"]
    fc = video_filter(layout, W, H, opts)
    sub_opts = subtitles.merge(settings, clip.get("subs"))
    ass = out_mp4.with_suffix(".ass")
    if sub_opts.get("subtitles", True) and clip.get("words"):
        ass.write_text(subtitles.build(clip["words"], clip["start"], clip["end"], sub_opts, layout), encoding="utf-8")
        fc = fc[:-3] + "[v0];[v0]ass=" + _esc(ass.name) + ":fontsdir=" + _esc(paths.FONTS) + "[v]"
    else:
        ass.unlink(missing_ok=True)
    q = int(settings.get("quality", 21))
    enc = settings.get("encoder", "auto")
    if enc == "nvenc" or (enc == "auto" and has_nvenc(settings)):
        venc = ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", q, "-b:v", "0",
                "-maxrate", "14M", "-bufsize", "28M", "-profile:v", "high"]
    else:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", q, "-profile:v", "high"]
    af = f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=in:d=0.12,afade=t=out:st={max(0.0, dur - 0.25):.2f}:d=0.25"
    tmp = out_mp4.with_name(out_mp4.stem + ".tmp.mp4")
    args = ["-ss", f"{offset:.3f}", "-i", seg, "-t", f"{dur:.3f}", "-filter_complex", fc, "-map", "[v]",
            "-map", "0:a:0?", "-af", af, *venc, "-pix_fmt", "yuv420p", "-r", "60" if _fps(seg, settings) > 40 else "30",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", tmp]
    run_ffmpeg(args, settings, dur, progress, cancel, cwd=str(out_mp4.parent))
    tmp.replace(out_mp4)
    thumb(out_mp4, min(dur / 2, 3.0), settings)
    return out_mp4


def _fps(video, settings):
    r = subprocess.run([paths.ffprobe(settings), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=avg_frame_rate", "-of", "default=nw=1:nk=1", str(video)],
                       capture_output=True, text=True, creationflags=0x08000000)
    try:
        a, b = r.stdout.strip().split("/")
        return float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        return 30.0


def thumb(video, at, settings):
    out = Path(video).with_suffix(".jpg")
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(out)],
                   capture_output=True, creationflags=0x08000000)
    return out


def still(clip, settings, at, out_jpg, width=540):
    """One frame of the clip in its layout, without subtitles: the page draws the subtitles live on top."""
    seg = clip["seg_file"]
    _, W, H = probe_local(seg, settings)
    opts = dict(settings)
    opts.update({k: clip[k] for k in ("facecam", "face_x", "game_x", "cam_share", "game_zoom") if clip.get(k) is not None})
    layout = clip.get("layout") or "blur"
    if layout == "facecam" and not opts.get("facecam"):
        layout = "blur"
    fc = video_filter(layout, W, H, opts)[:-3] + f"[v0];[v0]scale={width}:-2[v]"
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(seg),
                    "-filter_complex", fc, "-map", "[v]", "-frames:v", "1", "-q:v", "3", str(out_jpg)],
                   capture_output=True, creationflags=0x08000000)
    return out_jpg


def frame(video, at, settings, out_jpg, width=960):
    """A still of the source (for the facecam editor)."""
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video),
                    "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(out_jpg)],
                   capture_output=True, creationflags=0x08000000)
    return out_jpg
