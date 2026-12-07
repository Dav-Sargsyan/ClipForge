"""Where the video comes from: a Twitch/Kick/YouTube/VK link (via yt-dlp) or a file on disk.

Speed: for a link only the audio is downloaded for the analysis (Twitch has an audio-only stream, a few
MB per minute); the video is downloaded afterwards only around the chosen moments."""
import os
import re
import subprocess
import time
from pathlib import Path

from . import paths
from .log import log

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".flv", ".ts", ".webm", ".avi", ".m4v"}


class Cancelled(Exception):
    pass


def kind_of(url):
    u = url.lower()
    if "twitch.tv" in u:
        return "twitch"
    if "kick.com" in u:
        return "kick"
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "vk.com" in u or "vkvideo.ru" in u:
        return "vk"
    return "web"


def is_local(text):
    p = Path(text.strip().strip('"'))
    return p.suffix.lower() in VIDEO_EXT and p.exists()


def _ydl(extra=None, settings=None):
    import yt_dlp
    params = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ffmpeg_location": str(paths.ffmpeg_dir(settings)),
        "concurrent_fragment_downloads": 8,
        "retries": 10,
        "fragment_retries": 10,
        "socket_timeout": 30,
        "noplaylist": True,
        "overwrites": True,
    }
    if extra:
        params.update(extra)
    return yt_dlp.YoutubeDL(params)


def probe_local(path, settings=None):
    out = subprocess.run([paths.ffprobe(settings), "-v", "error", "-show_entries",
                          "format=duration:stream=width,height,codec_type", "-of", "json", str(path)],
                         capture_output=True, text=True, creationflags=0x08000000)
    import json
    d = json.loads(out.stdout or "{}")
    dur = float(d.get("format", {}).get("duration") or 0)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return dur, v.get("width"), v.get("height")


def resolve(text, settings=None):
    """Turn what the user pasted into a source description (dict, JSON-friendly)."""
    text = text.strip().strip('"')
    if is_local(text):
        p = Path(text)
        dur, w, h = probe_local(p, settings)
        return {"kind": "local", "path": str(p), "title": p.stem, "channel": "", "duration": dur,
                "id": re.sub(r"\W+", "_", p.stem)[:40], "url": str(p), "width": w, "height": h}
    if not re.match(r"https?://", text):
        if re.match(r"^(www\.)?(twitch\.tv|kick\.com|youtube\.com|youtu\.be|vk\.com|vkvideo\.ru)/", text):
            text = "https://" + text
        else:
            raise ValueError("Это не ссылка на видео и не видеофайл")
    with _ydl(settings=settings) as ydl:
        info = ydl.extract_info(text, download=False)
    if info.get("_type") == "playlist":
        raise ValueError("Это ссылка на канал или плейлист: вставь ссылку на конкретную запись")
    if info.get("is_live"):
        raise ValueError("Стрим ещё идёт: дождись записи (VOD) после окончания")
    kind = kind_of(text)
    channel = info.get("uploader_id") or info.get("channel_id") or info.get("uploader") or ""
    return {"kind": kind, "url": info.get("webpage_url") or text, "title": info.get("title") or "video",
            "channel": str(channel).lower(), "duration": float(info.get("duration") or 0),
            "id": str(info.get("id") or "video"), "width": info.get("width"), "height": info.get("height")}


def _hook(progress, cancel, base=0.0, span=1.0):
    def hook(d):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            frag, nfrag = d.get("fragment_index"), d.get("fragment_count")
            if nfrag:
                part = (frag or 0) / nfrag
            elif total:
                part = d.get("downloaded_bytes", 0) / total
            else:
                return
            progress(base + span * min(part, 1.0), d.get("speed"))
    return hook


def run_ffmpeg(args, settings=None, duration=None, progress=None, cancel=None, cwd=None):
    """ffmpeg with progress (0..1 of `duration` seconds) and cancelling; raises on failure."""
    cmd = [paths.ffmpeg(settings), "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
           "-progress", "pipe:1", "-nostats"] + [str(a) for a in args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", cwd=cwd, creationflags=0x08000000)
    import threading
    err = []
    t = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    t.start()
    for line in proc.stdout:
        if cancel is not None and cancel.is_set():
            proc.kill()
            raise Cancelled()
        if progress and duration and line.startswith("out_time_us="):
            try:
                progress(min(int(line.split("=")[1]) / 1e6 / duration, 1.0))
            except ValueError:
                pass
    proc.wait()
    t.join(5)
    if proc.returncode != 0:
        msg = (err[0] if err else "").strip()
        log(f"ffmpeg failed ({proc.returncode}): {' '.join(cmd)}\n{msg}")
        raise RuntimeError("ffmpeg: " + (msg.splitlines()[-1] if msg else f"код {proc.returncode}"))


def download_audio(src, out_pcm, settings=None, progress=None, cancel=None):
    """The whole stream's sound as 16 kHz mono 16-bit raw PCM (for the analysis)."""
    out_pcm = Path(out_pcm)
    if out_pcm.exists() and out_pcm.stat().st_size > 16000 * 2 * max(10, src["duration"] - 30):
        return out_pcm  # already there from an earlier attempt
    if src["kind"] == "local":
        run_ffmpeg(["-i", src["path"], "-vn", "-ac", 1, "-ar", 16000, "-f", "s16le", out_pcm], settings,
                   src["duration"], progress, cancel)
        return out_pcm
    work = out_pcm.parent
    for old in work.glob("audio_dl.*"):
        old.unlink(missing_ok=True)
    t0 = time.time()
    opts = {"format": "ba/wa/w", "outtmpl": str(work / "audio_dl.%(ext)s"),
            "progress_hooks": [_hook(progress, cancel, 0.0, 0.85)]}
    with _ydl(opts, settings) as ydl:
        ydl.download([src["url"]])
    got = next((p for p in work.glob("audio_dl.*") if not p.name.endswith((".part", ".ytdl"))), None)
    if not got:
        raise RuntimeError("Не удалось скачать звук")
    log(f"audio downloaded in {time.time() - t0:.0f}s: {got.name} {got.stat().st_size >> 20} MB")
    run_ffmpeg(["-i", got, "-vn", "-ac", 1, "-ar", 16000, "-f", "s16le", out_pcm], settings, src["duration"],
               (lambda p: progress(0.85 + 0.15 * p)) if progress else None, cancel)
    got.unlink(missing_ok=True)
    return out_pcm


def download_section(src, start, end, out_mp4, settings=None, progress=None, cancel=None):
    """Video of [start, end] seconds of the source into out_mp4 (re-cut on keyframes, so it may begin a
    little earlier: the real start is measured and returned)."""
    out_mp4 = Path(out_mp4)
    start, end = max(0.0, start), min(end, src["duration"] or end)
    if src["kind"] == "local":
        # stream copy: instant; starts at the keyframe before `start`
        run_ffmpeg(["-ss", f"{start:.3f}", "-i", src["path"], "-t", f"{end - start:.3f}", "-map", "0:v:0",
                    "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero", out_mp4], settings,
                   end - start, progress, cancel)
        return start
    import yt_dlp.utils
    h = int(settings.get("max_height", 1080)) if settings else 1080
    for old in out_mp4.parent.glob(out_mp4.stem + ".*"):
        old.unlink(missing_ok=True)
    opts = {
        "format": f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_mp4.with_suffix(".%(ext)s")),
        "download_ranges": yt_dlp.utils.download_range_func(None, [(start, end)]),
        "force_keyframes_at_cuts": False,
        "progress_hooks": [_hook(progress, cancel)],
    }
    with _ydl(opts, settings) as ydl:
        ydl.download([src["url"]])
    if not out_mp4.exists():
        got = next((p for p in out_mp4.parent.glob(out_mp4.stem + ".*") if p.suffix in VIDEO_EXT), None)
        if not got:
            raise RuntimeError("Не удалось скачать кусок видео")
        os.replace(got, out_mp4)
    return start
