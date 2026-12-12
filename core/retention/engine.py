"""Running a scene: frames, sound events, the "climax at the end" planner, and the cached mp4 render."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import arena, falling, glass, machines, params as P, rings, sound
from .canvas import Canvas
from .rng import Rng

ENGINE_VERSION = 1          # bump when the physics or drawing change: old cached videos are then ignored
PHYS_HZ = 120               # physics steps per second of scene time, whatever the fps
RATE_MIN, RATE_MAX = 0.7, 1.4   # how much "climax at the end" may slow down or speed up playback
NO_WINDOW = 0x08000000

CLASSES = [rings.Escape, falling.Multiply, machines.Breaker, rings.Lasers, rings.Comet, rings.Duplicator,
           falling.Spikes, machines.Spiral, falling.Plinko, falling.Race, rings.Snake, falling.Hourglass,
           falling.ColorSort, glass.Glass, glass.Strings, glass.MultiRim, glass.Grow, glass.GlassGates,
           arena.Duel, arena.Erode, arena.Bricks, arena.HexSpiral]
BY_ID = {c.META["id"]: c for c in CLASSES}
SCENES = [dict(c.META, params=P.all_params(c.META)) for c in CLASSES]


def scene_ids():
    return [c.META["id"] for c in CLASSES]


def _cls(scene_id):
    if scene_id not in BY_ID:
        raise KeyError(f"unknown retention scene: {scene_id}")
    return BY_ID[scene_id]


def resolve_params(scene_id, params=None):
    return P.resolve(_cls(scene_id).META, params)


def randomize(scene_id, rng=None):
    """Sensible random parameters; rng: an int seed, Rng, random.Random or numpy Generator (anything with .random())."""
    if rng is None:
        rng = Rng(int(time.time() * 1000))
    elif isinstance(rng, int):
        rng = Rng(rng)
    return P.randomize(_cls(scene_id).META, rng)


def make_scene(scene_id, params, seed, size, deadline=None):
    W, H = size
    return _cls(scene_id)(resolve_params(scene_id, params), Rng(seed), int(W), int(H), deadline)


def _end_margin(duration):
    return min(0.8, max(0.25, duration * 0.08))


def _scale_content(cls, p, k):
    """The scene's "fill" parameter (how much there is to do) times k, within its range; None if unchanged."""
    key = cls.META.get("fill")
    if not key:
        return None
    d = next(x for x in cls.META["params"] if x["key"] == key)
    v = min(max(p[key] * k, d["min"]), d["max"])
    if isinstance(d["step"], int):
        v = int(round(v))
    if v == p[key]:
        return None
    q = dict(p)
    q[key] = v
    return q


def plan_finish(scene_id, params, seed, duration, size=(1080, 960)):
    """For "climax at the end": (rate, deadline, force_at, params).
    The scene runs with a pace governor aimed at `deadline` (scene seconds) and plays back `rate` times
    faster, so its climax lands about `margin` before the end. When even that cannot stretch or squeeze
    it, the scene's "fill" parameter (rings, balls, goal...) is scaled to the clip and the returned params
    are the ones to run. force_at (playback seconds) is when to force the climax if it still has not come."""
    cls = _cls(scene_id)
    p = resolve_params(scene_id, params)
    W, H = int(size[0]), int(size[1])
    target = max(0.5, duration - _end_margin(duration))
    deadline = target
    best = None
    dt = 1.0 / PHYS_HZ
    for _ in range(6):
        sc = cls(p, Rng(seed), W, H, deadline)
        for _ in range(int(target * RATE_MAX * PHYS_HZ) + 1):
            sc.update(dt)
            if sc.done:
                break
        tc = sc.done_t
        if tc is None:
            cand = (RATE_MAX, deadline, target, 99.0, p)
            q = _scale_content(cls, p, 0.6)
        else:
            rate = tc / target
            if RATE_MIN <= rate <= RATE_MAX:
                return rate, deadline, None, p
            cand = (min(max(rate, RATE_MIN), RATE_MAX), deadline, target if rate > RATE_MAX else None,
                    abs(rate - 1.0), p)
            q = _scale_content(cls, p, 1.0 / rate)
        if best is None or cand[3] < best[3]:
            best = cand
        if q is not None:
            p, deadline = q, target
        else:
            deadline *= 0.7 if tc is None else target / tc
    return best[0], best[1], best[2], best[4]


def simulate(scene_id, params=None, seed=1, duration=10.0, fps=30, size=(1080, 960), finish_at_end=None):
    """(frames, events): frames is an iterator of BGR uint8 frames (H x W x 3), events a list of
    (t, kind, strength) that fills while the frames are taken; t in seconds of the video,
    kind in bounce|tick|pop|break|zap|finish."""
    p = resolve_params(scene_id, params)
    fin = p["finish_at_end"] if finish_at_end is None else bool(finish_at_end)
    W, H = int(size[0]), int(size[1])
    rate, deadline, force_at = 1.0, None, None
    if fin:
        rate, deadline, force_at, p = plan_finish(scene_id, p, seed, duration, (W, H))
    events = []

    def frames():
        sc = _cls(scene_id)(p, Rng(seed), W, H, deadline)
        cv = Canvas(W, H, p, sc.pal, seed)
        cv.trail = min(cv.trail, sc.MAX_TRAIL)
        dt = 1.0 / PHYS_HZ
        steps = 0
        seen = 0
        for i in range(int(round(duration * fps))):
            t_play = i / fps
            if force_at is not None and t_play >= force_at and not sc.done:
                sc.force_finish()
            want = int(round(rate * t_play * PHYS_HZ))
            while steps < want:
                sc.update(dt)
                steps += 1
            for (t, kind, strength) in sc.events[seen:]:
                events.append((t / rate, kind, strength))
            seen = len(sc.events)
            cv.begin()
            sc.draw(cv)
            yield cv.end()

    return frames(), events


# ---------------------------------------------------------------- render + cache

def cache_dir():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ClipForge" / "retention_cache"


def cache_key(scene_id, params, seed, duration, fps, size, finish_at_end=None, audio=True):
    p = resolve_params(scene_id, params)
    if finish_at_end is not None:
        p["finish_at_end"] = bool(finish_at_end)
    blob = json.dumps({"v": ENGINE_VERSION, "scene": scene_id, "p": p, "seed": int(seed),
                       "d": round(float(duration), 3), "fps": int(fps), "size": [int(size[0]), int(size[1])],
                       "audio": bool(audio)}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:20]


_nvenc = {}


def _has_nvenc(ff):
    if ff not in _nvenc:
        try:
            r = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-c:v", "h264_nvenc",
                                "-f", "null", "-"], capture_output=True, creationflags=NO_WINDOW, timeout=30)
            _nvenc[ff] = r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _nvenc[ff] = False
    return _nvenc[ff]


def _venc(ff, encoder):
    if encoder == "nvenc" or (encoder == "auto" and _has_nvenc(ff)):
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def _ffmpeg(ffmpeg):
    if ffmpeg:
        return str(ffmpeg)
    from .. import paths
    return paths.ffmpeg()


def _encode(frames, events, out_mp4, wav_path, W, H, fps, duration, ff, encoder, audio, progress):
    """Frames → video (piped to ffmpeg), then the click track muxed in."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="cf_ret_", dir=str(Path(out_mp4).parent)))
    try:
        video = tmp_dir / "v.mp4"
        cmd = [ff, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
               "-i", "-"] + _venc(ff, encoder) + ["-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
        errf = open(tmp_dir / "err.txt", "wb")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errf,
                                creationflags=NO_WINDOW)
        total = int(round(duration * fps))
        try:
            for i, fr in enumerate(frames):
                proc.stdin.write(fr.tobytes())
                if progress and i % 10 == 0:
                    progress(i / max(1, total))
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        rc = proc.wait()
        errf.close()
        if rc != 0 or not video.exists():
            raise RuntimeError("ffmpeg (retention video) failed: " +
                               (tmp_dir / "err.txt").read_text(encoding="utf-8", errors="replace")[-800:])
        final = tmp_dir / "final.mp4"
        if audio:
            sound.write_wav(wav_path, sound.mix(events, duration))
            r = subprocess.run([ff, "-v", "error", "-y", "-i", str(video), "-i", str(wav_path), "-map", "0:v",
                                "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                                "-movflags", "+faststart", str(final)], capture_output=True, creationflags=NO_WINDOW)
            if r.returncode != 0:
                raise RuntimeError("ffmpeg (retention audio) failed: " + r.stderr.decode("utf-8", "replace")[-800:])
        else:
            final = video
        os.replace(final, out_mp4)
        if progress:
            progress(1.0)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render(scene_id, params=None, seed=1, duration=10.0, out_mp4=None, fps=30, size=(1080, 960), ffmpeg=None,
           finish_at_end=None, audio=True, encoder="auto", cache=None, progress=None):
    """Render the scene to an mp4 (H.264, with an AAC click track unless audio=False) and return its path.

    The video is made once per (scene, params, seed, duration, fps, size) and kept in
    %LOCALAPPDATA%/ClipForge/retention_cache/<key>.mp4 (cache= another folder); the click track also
    stays there as <key>.wav. With out_mp4 the cached file is copied there."""
    W, H = int(size[0]) // 2 * 2, int(size[1]) // 2 * 2
    folder = Path(cache) if cache else cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    key = cache_key(scene_id, params, seed, duration, fps, (W, H), finish_at_end, audio)
    cached = folder / f"{key}.mp4"
    if not cached.exists() or cached.stat().st_size == 0:
        ff = _ffmpeg(ffmpeg)
        frames, events = simulate(scene_id, params, seed, duration, fps, (W, H), finish_at_end)
        _encode(frames, events, cached, folder / f"{key}.wav", W, H, fps, duration, ff, encoder, audio, progress)
        with open(folder / f"{key}.json", "w", encoding="utf-8") as f:
            json.dump({"scene": scene_id, "seed": seed, "duration": duration, "fps": fps, "size": [W, H],
                       "params": resolve_params(scene_id, params), "events": len(events)}, f, ensure_ascii=False)
    elif progress:
        progress(1.0)
    if out_mp4:
        out = Path(out_mp4)
        if out.resolve() != cached.resolve():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cached, out)
        return str(out)
    return str(cached)


def export_scenes_json(path=None):
    """Write the scene list for the JS preview (ui/retention/scenes.json)."""
    if path is None:
        path = Path(__file__).resolve().parent.parent.parent / "ui" / "retention" / "scenes.json"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": ENGINE_VERSION, "phys_hz": PHYS_HZ, "rate_min": RATE_MIN, "rate_max": RATE_MAX,
            "palettes": P.PALETTES, "scenes": SCENES}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(path)
