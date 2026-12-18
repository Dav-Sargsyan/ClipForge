"""Presets: the whole look of the clips in one named set — the layout and format, the subtitles, the length and
number of clips. Later layers (satisfying animations, banners, uniqueness) add their keys to KEYS.

    built-in    in this file, can't be changed (a copy can)
    own         %LOCALAPPDATA%/ClipForge/presets/<id>.cfpreset — JSON {"name", "values", "version"}

Applying a preset copies its values into the settings; a channel can have its own preset
(settings["channels"]["twitch:name"]["preset"]) that a run from that channel uses."""
import copy
import json
import random
import re
import time
import uuid
from pathlib import Path

from . import paths, subtitles
from .settings import DEFAULTS

DIR = paths.DATA / "presets"
EXT = ".cfpreset"
VERSION = 1

LOOK = ["layout", "format", "cam_share", "cam_pos", "cam_width", "game_zoom", "sep", "sep_color",
        "split_video", "split_share", "split_zoom", "split_x", "ret_scene", "ret_params",
        "ret_text", "ret_icon", "overlays", "loudness", "hook", "hook_style", "hook_y", "hook_size", "part", "follow", "teaser", "zoom", "shake",
        "pauses", "bar", "bar_color", "tone", "vignette", "particles", "music", "music_vol", "ad", "zones"]
SUBS = ["subtitles", "sub_style"] + ["sub_" + k for k in subtitles.KEYS]
LENGTH = ["clips", "min_len", "max_len", "target_len"]
KEYS = LOOK + SUBS + LENGTH


def _subs(style, **kw):
    """The subtitle keys of a subtitle preset, with changes."""
    p = subtitles.PRESETS[style]
    out = {"subtitles": True, "sub_style": style}
    out.update({"sub_" + k: p[k] for k in subtitles.KEYS if k not in ("censor", "bleep")})   # the user's own
    out.update({"sub_" + k: v for k, v in kw.items()})
    return out


# the edit of a built-in style: every key is named, so one style never leaves its effects to the next
_EDIT = {"hook": "off", "hook_style": "white", "hook_y": 0.0, "hook_size": 62, "part": False, "follow": True, "teaser": False, "zoom": "off",
         "shake": False, "pauses": "off", "bar": False, "tone": "none", "vignette": False, "particles": "none"}


def _style(name, note, layout, lengths, subs, edit=None, **kw):
    clips, a, t, b = lengths
    return {"name": name, "note": note, "values": {"layout": layout, "format": "9:16", "sep": 0, "clips": clips, "min_len": a,
            "target_len": t, "max_len": b, **kw, **_EDIT, **(edit or {}), **subs}}


BUILTIN = {
    "dynamic": _style("Динамичный", "Без пауз, зум на смехе, заголовок в начале", "auto", (10, 15, 26, 40),
                      _subs("red", anim="zoom", words=2), {"hook": "start", "zoom": "soft", "pauses": "soft"}),
    "sticky": _style("Залипалка", "Стрим сверху, снизу анимация, от которой не оторваться", "retention", (10, 15, 28, 45),
                     _subs("pop", words=2), {"hook": "all", "hook_y": 0.07, "hook_size": 54, "pauses": "soft"},
                     split_share=0.56, ret_scene="random"),
    "gaming": _style("Игровой", "Вебка сверху, игра снизу, зум и тряска", "facecam", (8, 18, 32, 55), _subs("pop"),
                     {"zoom": "soft", "shake": True, "tone": "bright"}, cam_pos="top", cam_share=0.36, cam_width=1.0,
                     sep_color="#FFE500"),
    "clean": _style("Чистый", "Спокойные белые субтитры, без эффектов", "auto", (8, 18, 32, 55), _subs("minimal")),
    "podcast": _style("Подкаст", "Обрезка по лицу, мысли целиком", "crop", (6, 30, 55, 90), _subs("cinema", words=4),
                      {"pauses": "soft"}, game_zoom=1.0),
    "film": _style("Фильм", "Кадр целиком, «Часть 1», «Часть 2»", "full", (8, 40, 75, 120), _subs("cinema"),
                   {"hook": "all", "hook_style": "plain", "hook_size": 52, "part": True}),
}


def _slug(name):
    s = re.sub(r"[^\w-]+", "-", name.lower(), flags=re.UNICODE).strip("-")[:32]
    return f"{s or 'preset'}-{uuid.uuid4().hex[:6]}"


def _path(pid):
    if not re.fullmatch(r"[\w-]{1,64}", pid or "", flags=re.UNICODE):
        raise ValueError("Плохое имя пресета")
    return DIR / (pid + EXT)


def clean(values):
    """Only the keys a preset holds, with the defaults' types."""
    out = {}
    for k in KEYS:
        if k not in (values or {}):
            continue
        v, d = values[k], DEFAULTS.get(k)
        try:
            if isinstance(d, bool):
                v = bool(v)
            elif isinstance(d, int) and not isinstance(d, bool):
                v = int(round(float(v)))
            elif isinstance(d, float):
                v = float(v)
            elif isinstance(d, str):
                v = str(v)
        except (TypeError, ValueError):
            continue
        out[k] = v
    return out


def capture(settings):
    """The current settings as preset values."""
    return clean({k: settings.get(k, DEFAULTS.get(k)) for k in KEYS})


def _read(f):
    data = json.loads(Path(f).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("values"), dict):
        raise ValueError("Это не пресет ClipForge")
    return data


def list_all():
    out = [{"id": pid, "name": p["name"], "note": p.get("note", ""), "builtin": True, "values": p["values"]}
           for pid, p in BUILTIN.items()]
    own = []
    if DIR.is_dir():
        for f in DIR.glob("*" + EXT):
            try:
                d = _read(f)
            except (OSError, ValueError):
                continue
            own.append({"id": f.stem, "name": str(d.get("name") or f.stem), "note": str(d.get("note") or ""),
                        "builtin": False, "values": clean(d["values"]), "created": d.get("created", 0)})
    own.sort(key=lambda p: p.get("created", 0))
    return out + own


def get(pid):
    if pid in BUILTIN:
        p = BUILTIN[pid]
        return {"id": pid, "name": p["name"], "note": p.get("note", ""), "builtin": True,
                "values": copy.deepcopy(p["values"])}
    f = _path(pid)
    if not f.exists():
        return None
    d = _read(f)
    return {"id": pid, "name": str(d.get("name") or pid), "note": str(d.get("note") or ""), "builtin": False,
            "values": clean(d["values"])}


def save(name, values, pid=None, note=""):
    """Create (pid None) or overwrite one of your own presets. Returns its id."""
    if pid in BUILTIN:
        raise ValueError("Встроенный пресет нельзя изменить: сделай копию")
    name = (name or "").strip()[:60] or "Мой пресет"
    pid = pid or _slug(name)
    f = _path(pid)
    created = time.time()
    if f.exists():
        try:
            created = _read(f).get("created", created)
        except (OSError, ValueError):
            pass
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"name": name, "note": note, "version": VERSION, "created": created,
                               "values": clean(values)}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return pid


def rename(pid, name):
    p = get(pid)
    if not p:
        raise ValueError("Пресет не найден")
    return save(name, p["values"], pid, p["note"])


def duplicate(pid):
    p = get(pid)
    if not p:
        raise ValueError("Пресет не найден")
    return save(p["name"] + " — копия", p["values"], note=p["note"])


def delete(pid):
    if pid in BUILTIN:
        raise ValueError("Встроенный пресет нельзя удалить")
    _path(pid).unlink(missing_ok=True)


def export(pid, dest):
    p = get(pid)
    if not p:
        raise ValueError("Пресет не найден")
    data = {"name": p["name"], "note": p["note"], "version": VERSION, "values": p["values"]}
    for k in ("split_video", "music", "ad", "zones", "ret_icon"):   # files on this computer, places on one channel's picture
        data["values"].pop(k, None)
    Path(dest).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(dest)


def import_file(src):
    d = _read(src)
    return save(str(d.get("name") or Path(src).stem), d["values"], note=str(d.get("note") or ""))


def apply(settings, pid):
    """The settings with a preset's values on top (a new dict)."""
    p = get(pid) if pid else None
    s = dict(settings)
    if p:
        s.update(p["values"])
        s["preset"] = pid
    return s


def for_channel(settings, key):
    """The preset bound to a channel ("twitch:name"), or None."""
    ch = (settings.get("channels") or {}).get(key) or {}
    pid = ch.get("preset")
    return pid if pid and get(pid) else None


def bind(settings, key, pid):
    """Bind a preset to a channel (pid None/"" unbinds). Changes settings in place."""
    chans = settings.setdefault("channels", {})
    ch = chans.setdefault(key, {})
    if pid:
        ch["preset"] = pid
    else:
        ch.pop("preset", None)
        if not ch:
            chans.pop(key, None)
    return settings


def random_values(settings, seed=None):
    """A random look in sensible bounds: what «Рандом» gives. Keeps the layout choice and the clip lengths."""
    r = random.Random(seed)
    style = r.choice(list(subtitles.PRESETS))
    v = _subs(style)
    colors = ["#FFE500", "#5AFF40", "#FF3B3B", "#39E6FF", "#F05CFF", "#FF8A00", "#FFFFFF", "#7C4DFF"]
    v.update(sub_hl=r.choice(colors), sub_effect=r.choice(list(subtitles.EFFECTS)),
             sub_anim=r.choice(list(subtitles.ANIMS)), sub_words=r.choice([1, 2, 2, 3, 3, 4]),
             sub_size=r.randrange(70, 108, 2), sub_outline=r.randint(3, 9), sub_shadow=r.randint(0, 5),
             sub_pos=0.0)
    if r.random() < 0.25:
        v.update(sub_box=r.choice(["line", "word"]), sub_box_color=r.choice(["#000000", "#7C4DFF", "#FF3B3B"]),
                 sub_box_alpha=round(r.uniform(0.55, 1.0), 2))
    else:
        v["sub_box"] = "none"
    v.update(cam_pos=r.choice(["top", "top", "bottom"]), cam_share=round(r.uniform(0.3, 0.45), 2),
             cam_width=r.choice([1.0, 1.0, 0.8, 0.7]), sep=r.choice([0, 0, 4, 6, 8]),
             sep_color=r.choice(["#FFFFFF", "#FFE500", "#000000", v["sub_hl"]]),
             split_share=round(r.uniform(0.5, 0.65), 2))
    return clean(v)


def migrate(settings):
    """Once: a look changed from the defaults before presets existed becomes the preset «Мой стиль»."""
    if DIR.exists():
        return None
    DIR.mkdir(parents=True, exist_ok=True)
    cur = capture(settings)
    if all(cur.get(k) == DEFAULTS.get(k) for k in cur):
        return None
    return save("Мой стиль", cur, note="Твои настройки до появления пресетов")
