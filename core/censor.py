"""Swear words: found in the speech (Whisper's words), hidden in the subtitles («б***» / «****») and bleeped
or muted in the sound. ui/subs.js has the same word list for the live preview."""
import re

# roots of Russian mat and the common English ones; prefixes for «еб» so that «небо», «хлеб», «себе»,
# «требовать» stay untouched
SWEAR = re.compile(
    r"(х[уy][йёеяюи]"
    r"|пизд|п[иі]зж"
    r"|(?:^|[^а-яё])(?:за|на|по|у|вы|от|об|до|раз|роз|про|пере|под|недо|при|из|с[ъь]|въ|взъ|подъ|отъ|объ|разъ|изъ)?[её]б(?:а|л|н|у|ы|и|ё|е|о|ит|к)"
    r"|долбо[её]б|(?:^|[^а-яё])у[её]б(?:ок|ищ|ан)"
    r"|(?:^|[^а-яё])бля"
    r"|(?:^|[^а-яё])сук(?:а|и|у|ой|ам|ами|ах|ин|ен)?(?:$|[^а-яё])"
    r"|(?:^|[^а-яё])суч(?:к|ар|ий|ь)"
    r"|(?:^|[^а-яё])муд(?:ак|ил|оз|оёб|оеб|ень|ач)"
    r"|(?:^|[^а-яё])п[еи]д(?:[оа]р|ик|ри)"
    r"|(?:^|[^а-яё])г[ао]нд[оа]н"
    r"|залуп|шлюх|дроч|(?:^|[^а-яё])манд(?:а|ой|у|ы)(?:$|[^а-яё])"
    r"|fuck|shit|bitch|cunt|motherf|asshole|\bdick(?:head)?\b|\bniggae?r?)",
    re.I)

MODES = {"off": "Как есть", "first": "Б***", "stars": "****"}
BLEEPS = {"off": "Как есть", "beep": "Запикать", "mute": "Заглушить"}


def bleep_filter(g, words, start, end, mode):
    """Swear words in the sound: silence, or silence plus a 1 kHz beep. Adds to the graph; returns the label of
    the sound to use, or None when there is nothing to do."""
    sp = spans(words, start, end) if mode in ("beep", "mute") else []
    if not sp:
        return None
    cond = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in sp)
    g.chain(f"[{g.aud}]volume='if({cond},0,1)':eval=frame[abl0]")
    if mode == "mute":
        return "abl0"
    g.chain(f"sine=frequency=1000:sample_rate=48000:duration={end - start:.3f},"
            f"volume='if({cond},0.22,0)':eval=frame[abp]")
    g.chain("[abl0][abp]amix=inputs=2:duration=first:normalize=0[abl1]")
    return "abl1"


def is_swear(word):
    return bool(SWEAR.search((word or "").lower()))


def mask(word, mode):
    """The word with its letters hidden ("first": the first letter stays), punctuation kept."""
    if mode not in ("first", "stars") or not is_swear(word):
        return word
    m = re.match(r"^(\W*)(.*?)(\W*)$", word, re.S)
    lead, core, tail = m.groups()
    if not core:
        return word
    hidden = core[0] + "*" * (len(core) - 1) if mode == "first" else "*" * len(core)
    return lead + hidden + tail


def spans(words, start=0.0, end=None, pad=0.04):
    """[(a, b)] seconds from `start` of the swear words (with their real timing)."""
    out = []
    for w in words or []:
        if end is not None and w["s"] >= end:
            continue
        if w["e"] <= start or not is_swear(w.get("w", "")):
            continue
        a, b = max(0.0, w["s"] - start - pad), w["e"] - start + pad
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def text(t, mode):
    """A title or a caption with its swear words hidden."""
    if mode not in ("first", "stars") or not t:
        return t
    return re.sub(r"\S+", lambda m: mask(m.group(0), mode), t)


def clean_clip(c, mode):
    """The clip's title and texts for publishing without swear words, when the subtitles hide them."""
    if mode not in ("first", "stars"):
        return
    if c.get("title"):
        c["title"] = text(c["title"], mode)
    p = c.get("publish")
    if isinstance(p, dict):
        for k in ("hook", "title", "description"):
            if isinstance(p.get(k), str):
                p[k] = text(p[k], mode)
