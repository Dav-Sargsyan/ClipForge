"""Making the vertical 1080x1920 video of one clip with ffmpeg (on the NVIDIA card when there is one)."""
import hashlib
import subprocess
from pathlib import Path

from . import censor, compose, montage, paths, projects, subtitles
from .log import log
from .sources import probe_local, run_ffmpeg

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


def _split_offset(clip, o, settings):
    """Where in the background video a clip starts: different for every clip, the same on a re-render."""
    if o.get("split_offset") is not None:
        return float(o["split_offset"])
    src = compose.split_source(clip, o)
    dur, _, _ = probe_local(src, settings)
    room = int(max(0.0, (dur or 0) - (clip["end"] - clip["start"]) - 1) * 10)
    if room <= 0:
        return 0.0
    key = f"{clip.get('seg_file', '')}|{clip.get('id', '')}"
    return round(int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16) % room / 10, 1)


def prepare(clip, settings, animation=True, progress=None, dur=None):
    """The source size, the merged look and its layout; dur: the finished clip's length. What the layout adds is fixed in the clip: the split
    background and its start point; the satisfying animation (made now unless animation=False)."""
    seg = clip["seg_file"]
    _, W, H = probe_local(seg, settings)
    if not W or not H:
        raise RuntimeError("В скачанном куске нет видео")
    o = compose.options(clip, settings)
    layout = compose.layout_of(clip, o)
    if animation and o.get("follow") and (layout == "crop" or layout in compose.SPLIT_LIKE):
        tr = clip.get("track")
        if not tr or tr["a"] > clip["start"] + 0.05 or tr["b"] < clip["end"] - 0.05:
            from . import follow
            try:
                clip["track"] = follow.track(seg, clip["seg_start"], clip["start"], clip["end"], clip["seg_end"], settings)
            except Exception as e:      # the clip is made anyway, only the frame stands still
                log(f"follow: {e}")
    if layout == "split":
        clip["split_file"] = compose.split_source(clip, o)
        clip.setdefault("split_offset", _split_offset(clip, o, settings))
    if layout == "retention":
        scene, seed, params = compose.ret_choice(clip, o)
        dur = round(dur or clip["end"] - clip["start"], 2)
        size = (compose.OW, compose.bottom_h(o))
        clip.update(ret_scene=scene, ret_seed=seed, ret_params=params)
        old = clip.get("ret_file")
        if animation:
            from . import retention
            clip["ret_file"] = retention.render(scene, params, seed, duration=dur, size=size,
                                                ffmpeg=paths.ffmpeg(settings), encoder=_ret_encoder(settings), icon=o.get("ret_icon"),
                                                progress=progress)
        elif old and Path(old).is_file():
            pass   # keep the one made before (the still may differ a little if the look changed)
    return W, H, o, layout


def _ret_encoder(settings):
    enc = settings.get("encoder", "auto")
    return "nvenc" if enc == "nvenc" or (enc == "auto" and has_nvenc(settings)) else "x264"


def render(clip, settings, out_mp4, progress=None, cancel=None):
    """clip: {"seg_file", "seg_start", "start", "end", "words", "layout", "facecam", "face_x", ...}"""
    out_mp4 = Path(out_mp4)
    o = compose.options(clip, settings)
    anim = compose.layout_of(clip, o) == "retention"
    if montage.needs_sound(o):
        montage.heard(clip, settings)   # laughter, screams, silences: what the cuts and zooms follow
    plan = montage.plan(clip, o)
    dur = plan["dur"]
    # with an animation to make: it takes the first half of the progress
    W, H, o, layout = prepare(clip, settings, dur=dur,
                              progress=(lambda p: progress(0.5 * p)) if anim and progress else None)
    if anim and progress:
        whole = progress
        progress = lambda p: whole(0.5 + 0.5 * p)  # noqa: E731
    offset = max(0.0, plan["pieces"][0]["a"] - clip["seg_start"])
    words = montage.words(clip.get("words"), plan)   # on the finished clip's clock
    fps = 60 if _fps(clip["seg_file"], settings) > 40 else 30
    has_audio = _has_audio(clip["seg_file"], settings)
    sub_opts = subtitles.merge(o, clip.get("subs"))
    ass = projects.side_file(out_mp4, ".ass")
    ass_name = None
    if sub_opts.get("subtitles", True) and words:
        ass.write_text(subtitles.build(words, 0.0, dur, sub_opts, layout,
                                       frame_h=compose.out_size(o)[1], auto_y=compose.subtitle_y(layout, o)),
                       encoding="utf-8")
        ass_name = f"{projects.SIDE}/{ass.name}"
    else:
        ass.unlink(missing_ok=True)
    g, v = compose.build(clip, settings, W, H, offset, ass_name, plan=plan, fps=fps, has_audio=has_audio)
    q = int(settings.get("quality", 21))
    enc = settings.get("encoder", "auto")
    if enc == "nvenc" or (enc == "auto" and has_nvenc(settings)):
        venc = ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", q, "-b:v", "0",
                "-maxrate", "14M", "-bufsize", "28M", "-profile:v", "high"]
    else:
        venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", q, "-profile:v", "high"]
    lufs = compose.LOUDNESS.get(o.get("loudness"), compose.LOUDNESS["normal"])[1]
    af = f"loudnorm=I={lufs}:TP=-1.5:LRA=11,afade=t=in:d=0.12,afade=t=out:st={max(0.0, dur - 0.25):.2f}:d=0.25"
    tmp = out_mp4.with_name(out_mp4.stem + ".tmp.mp4")
    # swear words bleeped or muted (core/censor.py), by the words' timing
    snd = censor.bleep_filter(g, words, 0.0, dur, subtitles.resolve(sub_opts).get("bleep")) if has_audio else None
    if has_audio:
        snd = montage.sound(g, snd or g.aud, clip, o, plan, lambda f: _has_audio(f, settings))
        if snd == "0:a:0":
            snd = None   # the source's sound as it is
    if snd:
        g.chain(f"[{snd}]{af}[aout]")
        amap = ["-map", "[aout]"]
    else:
        amap = ["-map", "0:a:0?", "-af", af]
    args = [*g.input_args(), "-t", f"{dur:.3f}", "-filter_complex", g.filter(), "-map", f"[{v}]",
            *amap, *venc, "-pix_fmt", "yuv420p",
            "-r", str(fps),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", tmp]
    run_ffmpeg(args, settings, dur, progress, cancel, cwd=str(out_mp4.parent))
    tmp.replace(out_mp4)
    thumb(out_mp4, min(dur / 2, 3.0), settings)
    return out_mp4


def _has_audio(file, settings):
    r = subprocess.run([paths.ffprobe(settings), "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=index", "-of", "csv=p=0", str(file)],
                       capture_output=True, text=True, creationflags=0x08000000)
    return bool(r.stdout.strip())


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
    out = projects.side_file(video, ".jpg")
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(out)],
                   capture_output=True, creationflags=0x08000000)
    return out


def still(clip, settings, at, out_jpg, width=540):
    """One frame of the clip in its look, without subtitles: the page draws the subtitles live on top."""
    W, H, o, layout = prepare(clip, settings, animation=False)
    g, v = compose.build(clip, settings, W, H, at, None, still_width=width, overlays=False)   # the page draws them
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", *g.input_args(), "-filter_complex", g.filter(),
                    "-map", f"[{v}]", "-frames:v", "1", "-q:v", "3", str(out_jpg)],
                   capture_output=True, creationflags=0x08000000)
    return out_jpg


def frame(video, at, settings, out_jpg, width=960):
    """A still of the source (for the facecam editor)."""
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video),
                    "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(out_jpg)],
                   capture_output=True, creationflags=0x08000000)
    return out_jpg
