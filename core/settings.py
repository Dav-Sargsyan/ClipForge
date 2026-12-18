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
    "ret_params": {},            # {scene id: {param: value}} tuned by the user; other scenes look different in every clip
    "ret_pool": [],              # scenes «random» picks from ([] = all)
    "ret_text": "",              # a question over the animation («сможет выбраться?»)
    "ret_icon": "",              # a picture on the ball instead of a plain one
    "overlays": [],              # pictures and text over every new clip (core/overlays.py)
    # the edit (core/montage.py)
    "hook": "off",               # the clip's title over the picture: off | start (4 seconds) | all
    "hook_style": "white",       # montage.HOOK_STYLES
    "hook_y": 0.0,               # 0 = by itself (montage.hook_y)
    "hook_size": 62,
    "part": False,               # «Часть N»
    "follow": True,              # the frame goes after the face when the camera is the whole picture
    "teaser": False,             # the brightest seconds first
    "zoom": "off",               # on laughter and screams: off | soft | strong
    "shake": False,              # on shots and screams
    "pauses": "off",             # cut silences out: off | soft | hard
    "bar": False,                # a progress bar at the bottom
    "bar_color": "#FFE500",
    "tone": "none",              # montage.TONES
    "vignette": False,
    "particles": "none",         # montage.PARTICLES
    "music": "",                 # a file, or a folder to pick one per clip
    "music_vol": 0.2,
    "ad": {},                    # {"on", "file", "len", "at", "freeze", "bg", "w", "y", "key", ..., "mark", "sound"}
    "zones": [],                 # hidden parts of the source: [{"x","y","w","h" 0..1, "mode": "blur"|"black"}]
    "loudness": "normal",        # quiet | normal | loud (compose.LOUDNESS)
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
    "sub_censor": "off",         # swear words in the text: off | first (Б***) | stars (censor.MODES)
    "sub_bleep": "off",          # swear words in the sound: off | beep | mute (censor.BLEEPS)
    # smart picking (core/scoring.py SMART_DEFAULTS, core/semantic.py, core/llm.py, core/learn.py)
    "smart_scoring": True,       # False = the old ranking
    "smart_boundaries": True,    # clip edges on whole sentences
    "w_semantic": 0.8,           # hooks, emotions, questions, numbers in the speech
    "w_ad": -3.0,                # sponsor / promo reads
    "ad_threshold": 0.5,
    "ad_skip": 0.8,
    "skip_casino": False,        # no moments where slots, deposits and bets are talked about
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
    "rev": 3,                    # settings format (see load)
    "focus": "balanced",         # what to look for (FOCUS); "custom" = the sliders as set
    # a live stream (core/live.py)
    "live_rate": 6,              # clips per hour of the stream
    "live_every": 5,             # minutes between looks at the new stretch
    "live_keep": 2,              # hours of the recording kept back (for «свой момент» during the stream)
    "live_wait": 180,            # seconds to wait for a dropped stream to come back before ending
    "live_chat": True,           # read the Twitch chat (anonymously, over IRC)
    "live_keep_after": False,    # keep the recording when the stream ends
    # posting (core/publish.py); the accounts are in publish_keys.json, not here
    "pub_mode": "off",           # off | ask (offer, the user approves) | auto: after every finished run
    "auto_pub": "best",          # best | all: which clips of a run
    "auto_pub_count": 3,         # «best»: how many of a run
    "auto_pub_targets": ["youtube"],
    "pub_per_day": 4,            # posts a day, spread over the hours from pub_from to pub_to
    "pub_pace": {},              # {"tiktok": 2}: platforms with a number of their own
    "pub_from": 12,
    "pub_to": 22,
    "tg_send": True,             # send the finished clips to the Telegram chat (core/telegram.py)
    # channels watched by themselves (core/watch.py)
    "auto_day_limit": 4,         # runs a day
    "auto_from": 0,              # the hours when runs may start; equal = any time
    "auto_to": 0,
    "auto_min_free": 10,         # GB left free on the disk
    "intro": True,               # the three steps on the first screen, until «Понятно» or the first run
    "notify": True,              # Windows notifications
    "auto_pub_privacy": "public",
    "channels": {},              # per-channel memory: {"twitch:name": {"facecam": {...}, "layout": "facecam"}}
}


REV = 3   # settings format: raised when old values must change on load

# «what to look for»: the weights of the signals in one choice instead of eight sliders
FOCUS = {
    "balanced": {"name": "Всё яркое", "w_laugh": 1.6, "w_scream": 1.3, "w_words": 1.0, "w_loud": 1.0, "w_gun": 0.8,
                 "w_hype": 0.6, "w_chat": 1.5, "w_music": -0.8, "w_semantic": 0.8},
    "funny": {"name": "Смешное", "w_laugh": 2.6, "w_scream": 0.8, "w_words": 1.2, "w_loud": 0.6, "w_gun": 0.2,
              "w_hype": 0.8, "w_chat": 2.0, "w_music": -1.5, "w_semantic": 0.9},
    "emotion": {"name": "Эмоции и крики", "w_laugh": 1.2, "w_scream": 2.6, "w_words": 2.0, "w_loud": 1.6, "w_gun": 0.5,
                "w_hype": 1.0, "w_chat": 1.4, "w_music": -1.5, "w_semantic": 0.8},
    "action": {"name": "Экшен", "w_laugh": 0.6, "w_scream": 1.5, "w_words": 0.7, "w_loud": 1.8, "w_gun": 2.6,
               "w_hype": 1.2, "w_chat": 1.2, "w_music": -1.0, "w_semantic": 0.4},
    "talk": {"name": "Разговоры и истории", "w_laugh": 1.0, "w_scream": 0.4, "w_words": 2.2, "w_loud": 0.3,
             "w_gun": 0.0, "w_hype": 0.3, "w_chat": 1.0, "w_music": -2.0, "w_semantic": 1.8},
}


def with_focus(s, focus):
    """The settings with the weights of a «what to look for» choice."""
    f = FOCUS.get(focus)
    if not f:
        return s
    return dict(s, focus=focus, **{k: v for k, v in f.items() if k != "name"})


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
    if stored and stored.get("rev", 1) < 3:
        # automatic posting got a choice between «offer me» and «by itself»
        old = stored.get("auto_pub", "off")
        stored["pub_mode"] = "off" if old == "off" else "auto"
        stored["auto_pub"] = old if old in ("best", "all") else "best"
    stored["rev"] = REV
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
