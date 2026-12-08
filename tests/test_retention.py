"""Tests for core/retention (the "залипалки" engine).

    python -m pytest tests/test_retention.py
    python tests/test_retention.py          # the same tests without pytest
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import retention  # noqa: E402
from core.retention import engine  # noqa: E402

SMALL = (270, 240)


def find_ffmpeg():
    env = os.environ.get("CLIPFORGE_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        from core import paths
        return paths.ffmpeg()
    except Exception:
        pass
    for up in ROOT.parents:     # a worktree deep inside the project: look for Клиппер next to an ancestor
        cand = up / "Клиппер" / "bin" / "ffmpeg.exe"
        if cand.exists():
            return str(cand)
    return shutil.which("ffmpeg")


FFMPEG = find_ffmpeg()


def need_ffmpeg():
    if not FFMPEG:
        try:
            import pytest
            pytest.skip("ffmpeg not found")
        except ImportError:
            raise SkipTest("ffmpeg not found")


class SkipTest(Exception):
    pass


def frames_hash(scene, seed, seconds=1.5, params=None, size=SMALL, finish=False):
    frames, events = retention.simulate(scene, params, seed, seconds, 30, size, finish_at_end=finish)
    h = hashlib.sha1()
    n = 0
    for f in frames:
        h.update(f.tobytes())
        n += 1
    return h.hexdigest(), n, events


# ------------------------------------------------------------------ metadata

def test_at_least_twelve_scenes_with_valid_params():
    ids = retention.scene_ids()
    assert len(ids) >= 12
    assert len(set(ids)) == len(ids)
    for s in retention.SCENES:
        assert s["name"] and s["description"] and s["accent"].startswith("#")
        keys = [p["key"] for p in s["params"]]
        assert len(keys) == len(set(keys)), s["id"]
        assert "finish_at_end" in keys
        for p in s["params"]:
            assert p["type"] in ("range", "color", "select", "bool")
            if p["type"] == "range":
                assert p["min"] <= p["default"] <= p["max"], (s["id"], p["key"])
            if p["type"] == "select":
                assert p["default"] in [o["value"] for o in p["options"]]
        if s.get("fill"):
            assert s["fill"] in keys


def test_scenes_json_is_up_to_date(tmp_path):
    fresh = json.loads(Path(engine.export_scenes_json(tmp_path / "scenes.json")).read_text(encoding="utf-8"))
    shipped = json.loads((ROOT / "ui" / "retention" / "scenes.json").read_text(encoding="utf-8"))
    assert fresh == shipped, "run: python -m core.retention  (rewrites ui/retention/scenes.json)"


def test_rng_matches_the_js_port():
    r = retention.Rng(42)
    got = [round(r.random(), 12) for _ in range(4)]
    assert got == [0.60110375192, 0.448290558998, 0.85246579349, 0.669734041439]   # RetentionPreview.Rng(42)


def test_randomize_stays_in_range_and_runs():
    for sid in retention.scene_ids():
        meta = next(s for s in retention.SCENES if s["id"] == sid)
        for seed in (1, 2, 3):
            p = retention.randomize(sid, seed)
            assert retention.resolve_params(sid, p) == retention.resolve_params(sid, retention.resolve_params(sid, p))
            for d in meta["params"]:
                if d["type"] == "range":
                    assert d["min"] <= p[d["key"]] <= d["max"], (sid, d["key"], p[d["key"]])
            sc = retention.make_scene(sid, p, seed, SMALL)
            for _ in range(120):
                sc.update(1 / 120)
        assert retention.randomize(sid, 5) == retention.randomize(sid, 5)


# ------------------------------------------------------------------ simulation

def test_same_seed_gives_identical_frames():
    for sid in ("escape", "plinko", "hourglass", "spiral"):
        a, n, ev_a = frames_hash(sid, 11)
        b, _, ev_b = frames_hash(sid, 11)
        assert n == 45
        assert a == b, sid
        assert ev_a == ev_b, sid
        c, _, _ = frames_hash(sid, 12)
        assert c != a, sid


def test_physics_independent_of_fps():
    """Physics runs at a fixed rate: the sound events of 30 and 60 fps renders match."""
    f30, e30 = retention.simulate("escape", None, 4, 3.0, 30, SMALL, finish_at_end=False)
    f60, e60 = retention.simulate("escape", None, 4, 3.0, 60, SMALL, finish_at_end=False)
    assert sum(1 for _ in f30) == 90 and sum(1 for _ in f60) == 180
    assert [e[1] for e in e30] == [e[1] for e in e60][:len(e30)]


def test_every_scene_simulates_two_seconds():
    for sid in retention.scene_ids():
        frames, events = retention.simulate(sid, None, 3, 2.0, 30, SMALL, finish_at_end=False)
        n = 0
        lit = 0
        for f in frames:
            assert f.shape == (SMALL[1], SMALL[0], 3) and f.dtype.name == "uint8"
            lit = max(lit, int(f.max()))
            n += 1
        assert n == 60, sid
        assert lit > 100, f"{sid}: nothing bright was drawn"
        for t, kind, strength in events:
            assert kind in engine.sound.MIN_GAP and 0 <= strength <= 1 and 0 <= t <= 2.0, (sid, kind)


def test_climax_lands_at_the_end():
    duration = 8.0
    for sid in retention.scene_ids():
        frames, events = retention.simulate(sid, None, 3, duration, 30, SMALL, finish_at_end=True)
        for _ in frames:
            pass
        fins = [t for t, kind, _ in events if kind == "finish"]
        assert len(fins) == 1, (sid, fins)
        assert duration - 1.5 <= fins[0] <= duration, (sid, fins[0])


def test_climax_at_end_for_a_long_clip():
    for sid in ("escape", "plinko", "colorsort"):
        rate, deadline, force_at, p = retention.plan_finish(sid, None, 9, 30.0, SMALL)
        sc = retention.make_scene(sid, p, 9, SMALL, deadline)
        while not sc.done and sc.t < 60:
            sc.update(1 / retention.PHYS_HZ)
        play_t = sc.done_t / rate
        if force_at is not None:
            play_t = min(play_t, force_at)
        assert 30.0 - 2.0 <= play_t <= 30.0, (sid, play_t)


# ------------------------------------------------------------------ render + cache

def test_every_scene_renders_two_seconds(tmp_path):
    need_ffmpeg()
    for sid in retention.scene_ids():
        out = retention.render(sid, None, 1, 2.0, None, fps=30, size=SMALL, ffmpeg=FFMPEG, encoder="x264",
                               cache=tmp_path)
        assert Path(out).exists() and Path(out).stat().st_size > 1000, sid
        assert Path(out).with_suffix(".wav").exists()
    probe = Path(FFMPEG).with_name("ffprobe.exe")
    if probe.exists():
        r = subprocess.run([str(probe), "-v", "error", "-show_entries", "stream=codec_type,width,height",
                            "-of", "json", out], capture_output=True, text=True)
        streams = json.loads(r.stdout)["streams"]
        assert {s["codec_type"] for s in streams} == {"video", "audio"}
        v = next(s for s in streams if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == SMALL


def test_second_render_is_a_cache_hit(tmp_path, monkeypatch):
    need_ffmpeg()
    first = retention.render("comet", {"rings": 3}, 5, 1.0, None, size=SMALL, ffmpeg=FFMPEG, encoder="x264",
                             cache=tmp_path)
    stamp = Path(first).stat().st_mtime_ns

    def boom(*a, **k):
        raise AssertionError("encoded again instead of using the cache")

    monkeypatch.setattr(engine, "_encode", boom)
    again = retention.render("comet", {"rings": 3}, 5, 1.0, None, size=SMALL, ffmpeg=FFMPEG, encoder="x264",
                             cache=tmp_path)
    assert again == first and Path(again).stat().st_mtime_ns == stamp
    copy = retention.render("comet", {"rings": 3}, 5, 1.0, tmp_path / "out" / "layer.mp4", size=SMALL,
                            ffmpeg=FFMPEG, encoder="x264", cache=tmp_path)
    assert Path(copy).read_bytes() == Path(first).read_bytes()
    k1 = retention.cache_key("comet", {"rings": 3}, 5, 1.0, 30, SMALL)
    assert k1 != retention.cache_key("comet", {"rings": 4}, 5, 1.0, 30, SMALL)
    assert k1 != retention.cache_key("comet", {"rings": 3}, 6, 1.0, 30, SMALL)
    assert k1 != retention.cache_key("comet", {"rings": 3}, 5, 1.0, 60, SMALL)


# ------------------------------------------------------------------ run without pytest

if __name__ == "__main__":
    import inspect
    import time

    class _Patch:
        def __init__(self):
            self.undo = []

        def setattr(self, obj, name, value):
            self.undo.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

    failed = 0
    for name, fn in list(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        args, tmp, patch = [], None, _Patch()
        for a in inspect.signature(fn).parameters:
            if a == "tmp_path":
                tmp = Path(tempfile.mkdtemp(prefix="cf_test_"))
                args.append(tmp)
            elif a == "monkeypatch":
                args.append(patch)
        t0 = time.time()
        try:
            fn(*args)
            print(f"PASS {name} ({time.time() - t0:.1f}s)")
        except SkipTest as e:
            print(f"SKIP {name}: {e}")
        except Exception as e:
            failed += 1
            print(f"FAIL {name}: {type(e).__name__}: {e}")
        finally:
            for obj, attr, old in reversed(patch.undo):
                setattr(obj, attr, old)
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
    print("failed:", failed)
    sys.exit(1 if failed else 0)
