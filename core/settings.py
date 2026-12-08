"""User settings, kept in %LOCALAPPDATA%\\ClipForge\\settings.json."""
import copy
import json

from . import paths

DEFAULTS = {
    "output_dir": "",            # "" = Видео\ClipForge
    "clips": 8,                  # how many clips to make
    "min_len": 18,               # seconds
    "max_len": 55,
    "target_len": 32,            # what the clip tends to when the speech allows
    "min_gap": 60,               # seconds between two clips' peaks
    "skip_start": 120,           # ignore the first/last seconds of a stream (intro, outro)
    "skip_end": 60,
    "language": "ru",            # speech language for Whisper ("" = detect)
    # how much each signal counts when picking moments
    "w_loud": 1.0,               # sudden loudness
    "w_laugh": 1.6,              # laughter (AudioSet: Laughter, Giggle, Belly laugh)
    "w_scream": 1.3,             # screams, shouts, yells, gasps
    "w_gun": 0.8,                # gunshots, explosions
    "w_hype": 0.6,               # cheering, applause, crowd
    "w_music": -0.8,             # music: background songs, casino jingles (negative = avoid)
    "w_chat": 1.5,               # chat activity (if a chat file is given)
    "w_words": 1.0,              # emotional words in the speech
    # look
    "layout": "auto",            # auto | facecam | blur | crop | full | split (see compose.LAYOUTS)
    "format": "9:16",            # 9:16 | 4:5 | 1:1 (see compose.FORMATS)
    "facecam": None,             # {"x","y","w","h"} normalized, None = find automatically
    "cam_share": 0.36,           # facecam layout: part of the height for the camera
    "cam_pos": "top",            # facecam layout: the camera above or below the game
    "cam_width": 1.0,            # facecam layout: <1 = a narrower camera over a blurred band
    "game_zoom": 1.0,            # facecam/crop layouts: >1 zooms the gameplay in
    "sep": 0,                    # a line between the parts of the frame, px (0 = none)
    "sep_color": "#FFFFFF",
    "split_video": "",           # split layout: a video file, or a folder to pick one per clip
    "split_share": 0.6,          # split layout: part of the height for the stream
    "split_zoom": 1.0,           # split layout: >1 zooms the stream in
    "split_x": 0.5,              # split layout: which part of the stream to keep, 0..1
    "ret_scene": "random",       # retention layout: the satisfying animation (core/retention), "random" = per clip
    "ret_random_params": True,   # each clip its own random parameters of the scene (a different look every time)
    "ret_params": {},            # {scene id: {param: value}} when not random
    "ret_volume": 0.25,          # its clicks under the stream's sound (0 = silent)
    "subtitles": True,
    # the subtitle look (see subtitles.PRESETS): the preset it started from, then every value
    "sub_style": "pop",
    "sub_font": "Montserrat Black",
    "sub_size": 84,
    "sub_upper": True,
    "sub_words": 3,              # max words on screen at once
    "sub_color": "#FFFFFF",      # the text
    "sub_hl": "#FFE500",         # the spoken word
    "sub_outline_color": "#000000",
    "sub_outline": 7,
    "sub_shadow": 3,
    "sub_box": "none",           # none | line | word: a background under the line or the spoken word
    "sub_box_color": "#000000",
    "sub_box_alpha": 0.6,
    "sub_effect": "pop",         # see subtitles.EFFECTS
    "sub_anim": "none",          # see subtitles.ANIMS
    "sub_pos": 0.0,              # 0 = automatic; otherwise vertical position 0..1
    # smart picking (core/scoring.py SMART_DEFAULTS, core/semantic.py, core/llm.py, core/learn.py)
    "smart_scoring": True,       # False = the old ranking
    "smart_boundaries": True,    # clip edges on whole sentences
    "w_semantic": 0.8,           # hooks, emotions, questions, numbers in the speech
    "w_ad": -3.0,                # sponsor / promo reads
    "ad_threshold": 0.5,
    "ad_skip": 0.8,
    "topic_dedupe": 0.6,         # two clips about the same: 0 = allow
    "visual_signals": False,     # look at the picture around the best moments (local files)
    "visual_top": 12,
    "w_visual": 0.6,
    "llm_provider": "off",       # off | anthropic | openai | gemini
    "llm_keys": {},              # secret: never sent to the page (main.Api._pub)
    "llm_model": "",
    "llm_base_url": "",
    "llm_timeout": 120,
    "llm_max_cands": 24,
    "llm_boundaries": True,
    "w_llm": 1.5,
    "learn": True,               # tune the weights per channel from ratings, deletions, re-renders
    "w_learn": 1.0,
    "max_height": 1080,          # source quality to download
    "encoder": "auto",           # auto | nvenc | x264
    "auto_update": True,         # look for a new version on start
    "render_workers": 1,         # clips rendered at once (NVENC: up to 3)
    "quality": 21,               # lower = better (CQ/CRF)
    "full_analysis": False,      # transcribe the whole stream, not only candidate moments (slow)
    "ffmpeg_dir": "",
    "models_dir": "",
    "preset": "",                # the preset the look was last taken from (core/presets.py)
    "channels": {},              # per-channel memory: {"twitch:name": {"facecam": {...}, "layout": "facecam"}}
}


def load():
    s = copy.deepcopy(DEFAULTS)
    try:
        stored = json.loads(paths.SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stored = {}
    if stored and "sub_effect" not in stored:
        # settings from before the look had colours and effects: start from the preset that was chosen
        from .subtitles import PRESETS
        p = PRESETS.get(stored.get("sub_style")) or PRESETS["pop"]
        s.update({"sub_" + k: v for k, v in p.items() if k != "name"})
    s.update(stored)
    return s


def save(s):
    paths.ensure_dirs()
    clean = {k: s[k] for k in DEFAULTS if k in s}
    tmp = paths.SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(paths.SETTINGS)


def output_dir(s):
    return s.get("output_dir") or paths.default_output()
