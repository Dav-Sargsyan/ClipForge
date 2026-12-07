"""Chat of the stream, if the user has it as a file: messages per second and «funny» reactions.

Supported: JSON from TwitchDownloader (comments[].content_offset_seconds, message.body), a JSON list of
{"t"/"time"/"offset", "text"/"message"}, or text lines "[0:12:34] nick: message" / "754.2 message"."""
import json
import re

import numpy as np

LAUGH = re.compile(r"(kekw|lul|lol|omegalul|xd|хах|ахах|аха|хаха|ору|лол|ржу|😂|🤣|pog|wtf|ебать|жесть|ахуе|охуе|"
                   r"пиздец|нихуя|ничего себе|вау|clip|клип)", re.I)


def _seconds(v):
    if isinstance(v, (int, float)):
        return float(v)
    parts = [float(p) for p in str(v).split(":")]
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


def load(path):
    """[(seconds, text)]"""
    raw = open(path, encoding="utf-8", errors="replace").read()
    out = []
    try:
        d = json.loads(raw)
        items = d.get("comments") if isinstance(d, dict) else d
        for c in items or []:
            if "content_offset_seconds" in c:
                body = (c.get("message") or {}).get("body") or ""
                out.append((float(c["content_offset_seconds"]), body))
            else:
                t = next((c[k] for k in ("t", "time", "offset", "seconds") if k in c), None)
                text = next((c[k] for k in ("text", "message", "body") if k in c), "")
                if t is not None:
                    out.append((_seconds(t), str(text)))
        return out
    except ValueError:
        pass
    for line in raw.splitlines():
        m = re.match(r"\s*\[?(\d+(?::\d+){0,2}(?:\.\d+)?)\]?\s+(.*)", line)
        if m:
            out.append((_seconds(m.group(1)), m.group(2)))
    return out


def activity(messages, seconds, delay=6.0):
    """Two per-second arrays shifted back by the chat's reaction delay: all messages, funny ones."""
    total = np.zeros(seconds + 1, dtype=np.float32)
    funny = np.zeros(seconds + 1, dtype=np.float32)
    for t, text in messages:
        i = int(t - delay)
        if 0 <= i <= seconds:
            total[i] += 1
            if LAUGH.search(text or ""):
                funny[i] += 1
    return total, funny
