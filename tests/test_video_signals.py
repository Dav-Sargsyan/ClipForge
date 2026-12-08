"""Visual signals on a synthetic video made with ffmpeg (test pattern → red → fractal: two hard cuts)."""
import subprocess
from pathlib import Path

import pytest

from core import video_signals


@pytest.fixture(scope="module")
def scenes(ffmpeg_dir, tmp_path_factory):
    out = tmp_path_factory.mktemp("vid") / "scenes.mp4"
    cmd = [str(Path(ffmpeg_dir) / "ffmpeg.exe"), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=4",
           "-f", "lavfi", "-i", "color=c=red:size=640x360:rate=25:duration=3",
           "-f", "lavfi", "-i", "mandelbrot=size=640x360:rate=25",
           "-filter_complex", "[2]trim=duration=3,setpts=PTS-STARTPTS[m];[0][1][m]concat=n=3:v=1:a=0[v]",
           "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out)]
    subprocess.run(cmd, check=True, timeout=120)
    return out


def test_analyze_finds_cuts_and_motion(scenes, ffmpeg_dir):
    s = {"ffmpeg_dir": ffmpeg_dir}
    sig = video_signals.analyze(scenes, 1.0, 9.5, s, fps=4)
    assert sig["start"] == 1.0
    cuts = sig["cuts"]
    assert any(abs(c - 4.0) <= 0.5 for c in cuts), cuts
    assert any(abs(c - 7.0) <= 0.5 for c in cuts), cuts
    assert 7 <= len(sig["motion"]) <= 9
    # the static red part moves least
    assert min(sig["motion"]) == pytest.approx(min(sig["motion"][3:6]))
    assert sig["faces"] and all(n == 0 for _, n in sig["faces"])
    assert sig["face_events"] == []
    sc = video_signals.score(sig, 4.0)
    assert sc["cuts"] > 0 and sc["total"] > 0 and "смена сцены" in sc["reasons"]
    far = video_signals.score(sig, 1.5, near=1.0)
    assert far["cuts"] == 0


def test_make_proxy(scenes, ffmpeg_dir, tmp_path):
    s = {"ffmpeg_dir": ffmpeg_dir}
    p = video_signals.make_proxy(scenes, tmp_path / "proxy.mp4", s, height=160, fps=5)
    assert p.exists() and p.stat().st_size < scenes.stat().st_size
    sig = video_signals.analyze(p, 0, 10, s, faces=False)
    assert any(abs(c - 4.0) <= 0.5 for c in sig["cuts"]) and sig["faces"] == []


def test_safe_analyze_never_raises(ffmpeg_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(video_signals, "log", lambda t: None)
    assert video_signals.safe_analyze(tmp_path / "missing.mp4", 0, 5, {"ffmpeg_dir": ffmpeg_dir}) is None


def test_face_events_debounced():
    counts = [(0, 0), (1, 0), (2, 1), (3, 1), (4, 0), (5, 1), (6, 1), (7, 0), (8, 0)]
    assert video_signals.face_events(counts) == [(2, "appear"), (7, "disappear")]


def test_score_motion_rise():
    sig = {"start": 100.0, "motion": [1.0] * 10 + [12.0] + [1.0] * 10, "cuts": [], "face_events": []}
    hi = video_signals.score(sig, 110.0)
    lo = video_signals.score(sig, 101.0, near=2)
    assert hi["motion"] > 1.0 and lo["motion"] == 0
    assert video_signals.score(None, 5)["total"] == 0
