"""Scene parameters: how they are described for the UI, filled with defaults and randomized.

A parameter is a dict:
    {"key", "label", "type": "range", "min", "max", "step", "default"}
    {"key", "label", "type": "color", "default": "#RRGGBB"}
    {"key", "label", "type": "select", "options": [{"value", "label"}], "default"}
    {"key", "label", "type": "bool", "default"}
Optional "rand": [lo, hi] narrows what randomize() picks for a range (a list of values for a select), "rand": False keeps the default."""
import colorsys


def rng_(key, label, mn, mx, step, default, rand=None):
    d = {"key": key, "label": label, "type": "range", "min": mn, "max": mx, "step": step, "default": default}
    if rand is not None:
        d["rand"] = rand
    return d


def color_(key, label, default):
    return {"key": key, "label": label, "type": "color", "default": default}


def select_(key, label, options, default, rand=True):
    d = {"key": key, "label": label, "type": "select",
         "options": [{"value": v, "label": l} for v, l in options], "default": default}
    if rand is not True:
        d["rand"] = rand
    return d


def bool_(key, label, default, rand=True):
    d = {"key": key, "label": label, "type": "bool", "default": default}
    if not rand:
        d["rand"] = False
    return d


PALETTES = {
    "soft": ["#2FD9C0", "#F0616D", "#5B8CFF", "#F2B84B", "#A07CF5", "#E8ECF2"],
    "tide": ["#62E6C6", "#4C43D6", "#3FA7E0", "#8A6BF2", "#2FD9C0", "#E8ECF2"],
    "ember": ["#FFFFFF", "#B5171D", "#3FD6C0", "#F0616D", "#F2B84B", "#E8ECF2"],
    "glass": ["#2FD9C0", "#E2141A", "#1F5272", "#37E0A0", "#8A6BF2", "#F0508C", "#F2C14E"],
    "neon": ["#FF2E88", "#00E5FF", "#B6FF3B", "#FFD23F", "#9B5CFF", "#FF6B35"],
    "gold": ["#D6B675", "#F4E2B0", "#B8914A", "#FFF3D1", "#E0A84E", "#9C7A3C"],
    "sunset": ["#FF5E5B", "#FF9F45", "#FFD166", "#EF476F", "#C77DFF", "#F78C6B"],
    "ice": ["#7DF9FF", "#4CC9F0", "#A0C4FF", "#E0FBFC", "#4895EF", "#B8F2E6"],
    "candy": ["#FF8FAB", "#A0E7E5", "#FFE66D", "#B4F8C8", "#CDB4DB", "#FFAFCC"],
    "acid": ["#CCFF00", "#00FF9C", "#FF00E6", "#00F0FF", "#FFE600", "#7B61FF"],
    "laser": ["#C81EBE", "#12C4C8", "#3CD21E", "#F0A018"],
    "rainbow": ["#FF3B3B", "#FF9F1C", "#FFE23B", "#3BFF6E", "#2EC4FF", "#6A5BFF", "#D45BFF"],
}

COMMON = [
    select_("palette", "Палитра", [("soft", "Спокойная"), ("tide", "Бирюза и синий"), ("ember", "Белый и красный"),
                                   ("glass", "Стекло и красный"), ("gold", "Золото"), ("sunset", "Закат"), ("ice", "Лёд"),
                                   ("candy", "Конфеты"), ("rainbow", "Радуга"), ("neon", "Неон"), ("acid", "Кислота"),
                                   ("custom", "Свой цвет")], "soft", rand=["soft", "tide", "ice", "sunset", "gold"]),
    color_("color", "Свой цвет", "#D6B675"),
    select_("background", "Фон", [("solid", "Сплошной"), ("gradient", "Градиент"), ("grid", "Сетка"),
                                  ("stars", "Звёзды"), ("city", "Ночной город")], "solid", rand=False),
    dict(color_("bg_color", "Цвет фона", "#000000"), rand=False),
    rng_("glow", "Свечение", 0, 2, 0.05, 0.2, rand=False),
    rng_("trail", "Шлейф", 0, 0.95, 0.05, 0.0, rand=False),
    bool_("finish_at_end", "Кульминация в конце", True, rand=False),
]


# The look of the crisp scenes: pure black, no smear, a hint of light. META["style"] fixes these values for a scene.
CLEAN = {"background": "solid", "bg_color": "#000000", "glow": 0.3, "trail": 0.0}


def hex_rgb(h):
    h = str(h).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (214, 182, 117)


def rgb_hex(c):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(v))) for v in c)


def palette_colors(p):
    """The scene's colours as (r, g, b) tuples."""
    name = p.get("palette", "soft")
    if name == "custom":
        r, g, b = (v / 255.0 for v in hex_rgb(p.get("color", "#D6B675")))
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        out = []
        for i, (dh, dl) in enumerate([(0, 0), (0.04, 0.12), (-0.04, -0.08), (0.08, 0.2), (-0.08, 0.05), (0.02, -0.15)]):
            rr, gg, bb = colorsys.hls_to_rgb((h + dh) % 1.0, max(0.15, min(0.9, l + dl)), s)
            out.append((int(rr * 255), int(gg * 255), int(bb * 255)))
        return out
    return [hex_rgb(c) for c in PALETTES.get(name, PALETTES["soft"])]


def all_params(meta):
    """The scene's own parameters and the common ones; those in meta["style"] are locked to the scene's value,
    those in meta["look"] only start from it."""
    style, look = meta.get("style") or {}, meta.get("look") or {}
    out = list(meta["params"])
    for d in COMMON:
        if d["key"] in look:        # the scene's own default: [the value, what randomize() may pick] or just the value
            v = look[d["key"]]
            d = dict(d, default=v[0], rand=v[1]) if isinstance(v, (list, tuple)) else dict(d, default=v, rand=False)
        if d["key"] in style:
            d = dict(d, default=style[d["key"]], rand=False, lock=True)
            if d["type"] == "select" and d["default"] not in [o["value"] for o in d["options"]]:
                d["options"] = d["options"] + [{"value": d["default"], "label": "Своя"}]
        out.append(d)
    return out


def resolve(meta, params):
    """Every parameter of the scene: the given value (clamped, typed) or the default."""
    params = params or {}
    out = {}
    for d in all_params(meta):
        k = d["key"]
        v = d["default"] if d.get("lock") else params.get(k, d["default"])
        t = d["type"]
        try:
            if t == "range":
                v = float(v)
                v = min(max(v, d["min"]), d["max"])
                if isinstance(d["step"], int) and float(d["step"]).is_integer() and float(d["min"]).is_integer():
                    v = int(round(v))
            elif t == "bool":
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
            elif t == "select":
                if v not in [o["value"] for o in d["options"]]:
                    v = d["default"]
            elif t == "color":
                v = rgb_hex(hex_rgb(v))
        except (TypeError, ValueError):
            v = d["default"]
        out[k] = v
    return out


def randomize(meta, rng):
    """Random but sensible values: ranges inside their "rand" window, snapped to the step."""
    out = {}
    for d in all_params(meta):
        k, t = d["key"], d["type"]
        if d.get("rand") is False:
            out[k] = d["default"]
            continue
        if t == "range":
            lo, hi = d.get("rand") or (d["min"], d["max"])
            v = lo + (hi - lo) * rng.random()
            st = d["step"]
            v = round(round(v / st) * st, 6)
            v = min(max(v, d["min"]), d["max"])
            if isinstance(st, int):
                v = int(round(v))
            out[k] = v
        elif t == "bool":
            out[k] = rng.random() < 0.5
        elif t == "select":
            out[k] = rng.choice(d["rand"]) if d.get("rand") else rng.choice(d["options"])["value"]
        elif t == "color":
            h = rng.random()
            r, g, b = colorsys.hls_to_rgb(h, 0.6, 0.9)
            out[k] = rgb_hex((r * 255, g * 255, b * 255))
    return out
