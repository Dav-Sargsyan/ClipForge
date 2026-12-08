"""Retention backgrounds ("залипалки"): seeded 2D physics scenes with a neon glow, rendered to video.

    from core import retention
    retention.SCENES                       # [{id, name, description, accent, params: [...]}, ...]
    p = retention.randomize("escape", 42)  # sensible random parameters
    frames, events = retention.simulate("escape", p, seed=7, duration=10, fps=30)
    path = retention.render("escape", p, seed=7, duration=clip_len, out_mp4=None)   # cached mp4

The JS preview in ui/retention/retention.js runs the same scenes; ui/retention/scenes.json is
written by export_scenes_json() (python -m core.retention)."""
from .engine import (PHYS_HZ, SCENES, cache_dir, cache_key, export_scenes_json, make_scene, plan_finish, randomize,
                     render, resolve_params, scene_ids, simulate)
from .rng import Rng

__all__ = ["SCENES", "PHYS_HZ", "Rng", "cache_dir", "cache_key", "export_scenes_json", "make_scene", "plan_finish",
           "randomize", "render", "resolve_params", "scene_ids", "simulate"]
