"""An optional language model that reads the candidates' speech and judges them like an editor.

Off by default: ClipForge picks moments with local rules (semantic.py). With the user's own key (or a local
Ollama) it asks the model, per candidate: is the story complete, how funny/interesting is it, where should
the clip start and end inside the transcribed window, a hook line, a title, a description and hashtags per
platform. The answer must be strict JSON; anything invalid, missing, refused or late falls back to the local
rules for that candidate, so a run never fails because of the model.

Providers (plain HTTP with `requests`):
  anthropic  — Claude Messages API (default model claude-sonnet-5-5)
  openai     — any OpenAI-compatible /chat/completions: OpenAI, OpenRouter, LM Studio, Ollama
               (default base URL http://localhost:11434/v1, so it is local unless the user changes it)
  gemini     — Google Generative Language API

Keys are never logged: every error text that leaves this module passes through mask()."""
import json
import re
import time

import requests

from .log import log

PROVIDERS = {
    "anthropic": {"model": "claude-sonnet-5-5", "base": "https://api.anthropic.com", "key": True},
    "openai": {"model": "qwen2.5:7b", "base": "http://localhost:11434/v1", "key": False},
    "gemini": {"model": "gemini-2.5-flash", "base": "https://generativelanguage.googleapis.com/v1beta",
               "key": True},
}
PLATFORMS = ("tiktok", "youtube", "instagram", "vk")
ANTHROPIC_VERSION = "2026-10-21"
# models that take `effort` and the server-side refusal fallback
_CLAUDE_NEW = re.compile(r"^claude-(opus-5|sonnet-5|fable-5|haiku-5)")
_CLAUDE_FALLBACK = re.compile(r"^claude-(fable-5-[12]|opus-5|sonnet-5-5)")


class LLMError(Exception):
    pass


# --- settings ------------------------------------------------------------------------------------

def config(s):
    """{"provider", "model", "base", "key", "timeout"} from settings, or None when the model is off."""
    prov = (s.get("llm_provider") or "off").lower()
    if prov not in PROVIDERS:
        return None
    d = PROVIDERS[prov]
    keys = s.get("llm_keys") or {}
    return {"provider": prov,
            "model": (s.get("llm_model") or "").strip() or d["model"],
            "base": ((s.get("llm_base_url") or "").strip() or d["base"]).rstrip("/"),
            "key": (keys.get(prov) or s.get("llm_key") or "").strip(),
            "timeout": float(s.get("llm_timeout") or 120)}


def mask(text, key=None):
    """The text with the key (and anything that looks like one) replaced by its last 4 characters."""
    text = str(text)
    if key:
        text = text.replace(key, f"…{key[-4:]}" if len(key) > 8 else "…")
    text = re.sub(r"(key=)[^&\s\"']+", r"\1…", text)
    text = re.sub(r"\b(sk-[A-Za-z0-9_-]{4})[A-Za-z0-9_-]{8,}", r"\1…", text)
    text = re.sub(r"\b(AIza)[A-Za-z0-9_-]{12,}", r"\1…", text)
    text = re.sub(r"(Bearer\s+)\S+", r"\1…", text)
    return text


# --- one request ---------------------------------------------------------------------------------

def _post(cfg, url, headers, body):
    try:
        r = requests.post(url, headers=headers, json=body, timeout=cfg["timeout"])
    except requests.Timeout:
        raise LLMError(f"нет ответа за {cfg['timeout']:.0f} с") from None
    except requests.RequestException as e:
        raise LLMError(mask(f"сеть: {type(e).__name__}: {e}", cfg["key"])) from None
    if r.status_code >= 400:
        detail = ""
        try:
            j = r.json()
            err = j.get("error") if isinstance(j, dict) else None
            if isinstance(j, list) and j and isinstance(j[0], dict):
                err = j[0].get("error")
            detail = err.get("message", "") if isinstance(err, dict) else str(err or "")
        except ValueError:
            detail = r.text[:200]
        raise LLMError(mask(f"ошибка {r.status_code}: {detail}".strip(": "), cfg["key"]))
    try:
        return r.json()
    except ValueError:
        raise LLMError("ответ не JSON") from None


def complete(cfg, system, user, max_tokens=4096):
    """The model's text answer to one system + user message."""
    p = cfg["provider"]
    if PROVIDERS[p]["key"] and not cfg["key"]:
        raise LLMError("не задан ключ")
    if p == "anthropic":
        headers = {"x-api-key": cfg["key"], "anthropic-version": ANTHROPIC_VERSION,
                   "content-type": "application/json"}
        body = {"model": cfg["model"], "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}]}
        if _CLAUDE_NEW.match(cfg["model"]):
            body["output_config"] = {"effort": "low"}
        if _CLAUDE_FALLBACK.match(cfg["model"]):
            # a declined request is re-run on a fallback model inside the same call
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
            body["fallbacks"] = "default"
        j = _post(cfg, cfg["base"] + "/v1/messages", headers, body)
        if j.get("stop_reason") == "refusal":
            raise LLMError("модель отказалась отвечать")
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
    elif p == "openai":
        headers = {"content-type": "application/json"}
        if cfg["key"]:
            headers["authorization"] = f"Bearer {cfg['key']}"
        body = {"model": cfg["model"], "messages": [{"role": "system", "content": system},
                                                    {"role": "user", "content": user}],
                "max_tokens": max_tokens}
        j = _post(cfg, cfg["base"] + "/chat/completions", headers, body)
        try:
            text = j["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise LLMError("неожиданный ответ") from None
    else:  # gemini
        headers = {"x-goog-api-key": cfg["key"], "content-type": "application/json"}
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_tokens}}
        j = _post(cfg, f"{cfg['base']}/models/{cfg['model']}:generateContent", headers, body)
        try:
            parts = j["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("неожиданный ответ (возможно, заблокирован фильтром)") from None
        text = "".join(x.get("text", "") for x in parts)
    if not text.strip():
        raise LLMError("пустой ответ")
    return text


def parse_json(text):
    """The JSON object in a model's answer (tolerates ```json fences and words around it)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        pass
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise LLMError("в ответе нет JSON")
    try:
        return json.loads(t[a:b + 1])
    except ValueError as e:
        raise LLMError(f"битый JSON: {e}") from None


def check(s):
    """For the «Проверить ключ» button: {"ok", "message", "provider", "model", "seconds"}."""
    cfg = config(s)
    if cfg is None:
        return {"ok": False, "message": "Модель выключена: выбери провайдера", "provider": "off", "model": ""}
    t0 = time.time()
    out = {"provider": cfg["provider"], "model": cfg["model"]}
    try:
        text = complete(dict(cfg, timeout=min(cfg["timeout"], 30)),
                        "Reply with JSON only.", 'Return exactly this JSON: {"ok": true}', max_tokens=256)
        ok = parse_json(text).get("ok") is True
        dt = time.time() - t0
        out.update(ok=ok, seconds=round(dt, 1),
                   message=f"Работает: {cfg['model']}, {dt:.1f} с" if ok else "Отвечает, но не по формату JSON")
    except LLMError as e:
        out.update(ok=False, seconds=round(time.time() - t0, 1), message=mask(f"Не работает: {e}", cfg["key"]))
    except Exception as e:     # never let a key escape in an unexpected error either
        out.update(ok=False, seconds=round(time.time() - t0, 1),
                   message=mask(f"Не работает: {type(e).__name__}: {e}", cfg["key"]))
    log(f"llm check: {cfg['provider']} {cfg['model']} ok={out['ok']}")
    return out


# --- ranking candidates --------------------------------------------------------------------------

SYSTEM = """You are a short-form video editor. You get transcripts of moments from a livestream or video;
each moment will become a vertical clip of {min_len}-{max_len} seconds for TikTok, YouTube Shorts,
Instagram Reels and VK Clips. For every moment judge it as a standalone clip for a viewer who never saw the
stream, and answer with JSON only, no prose, in exactly this shape:
{{"clips": [{{"id": <int, the moment id>,
  "complete": <0-10, does the clip tell a finished story or joke with setup and payoff>,
  "interest": <0-10, would a stranger watch to the end>,
  "funny": <0-10>,
  "start": <seconds from the start of the moment's transcript where the clip should begin>,
  "end": <seconds, where it should end; end-start between {min_len} and {max_len}>,
  "hook": <the first line a viewer hears or reads, max 80 chars>,
  "title": <a short catchy title, max 70 chars>,
  "description": <1-2 sentences for the post>,
  "hashtags": {{"tiktok": [...], "youtube": [...], "instagram": [...], "vk": [...]}},
  "reason": <why, max 120 chars>}}]}}
Rules: start on a sentence that does not depend on earlier context and end after the payoff, not mid-thought;
loud sounds (laughter, screams) mark reactions, keep them inside the clip. Sponsor reads, promo codes and
donation thanks are worth 0 interest. Write hook, title, description and hashtags in {lang}.
Hashtags start with #, no spaces, 3-8 per platform."""


def _lines(ws, t0):
    from .semantic import sentences
    return "\n".join(f"[{s['s'] - t0:.1f}-{s['e'] - t0:.1f}] {s['text']}" for s in sentences(ws))


def _window(c):
    wr = c.get("words_range")
    if wr:
        return float(wr[0]), float(wr[1])
    ws = c.get("words") or []
    lo = min([c["start"]] + [w["s"] for w in ws])
    hi = max([c["end"]] + [w["e"] for w in ws])
    return float(lo), float(hi)


def _prompt(batch, s):
    parts = []
    for i, c in batch:
        t0, t1 = _window(c)
        sig = c.get("signals") or {}
        loud = ", ".join(f"{k} {v:.1f}" for k, v in sig.items() if v and v >= 0.8 and k != "music")
        parts.append(
            f"### moment id {i}\n"
            f"transcript window: 0.0-{t1 - t0:.1f} s; current clip {c['start'] - t0:.1f}-{c['end'] - t0:.1f} s; "
            f"loudest point at {c['peak'] - t0:.1f} s" + (f" ({loud})" if loud else "") + "\n"
            + (_lines([w for w in c.get("words") or [] if t0 <= w["s"] <= t1], t0) or "(no speech)"))
    return "\n\n".join(parts)


def _num(v, lo, hi, default):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:      # NaN
        return default
    return min(hi, max(lo, x))


def _text(v, n):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v[:n].rstrip() if len(v) > n else v


def _tags(v, fallback):
    out = []
    for t in (v if isinstance(v, list) else str(v or "").split()):
        t = re.sub(r"[^\w]", "", str(t), flags=re.U)
        if t and f"#{t}" not in out:
            out.append(f"#{t}")
    return out[:8] or list(fallback)


def validate(item, c, s, local):
    """One model verdict → a clean result, falling back field by field to `local`."""
    t0, t1 = _window(c)
    mn, mx = float(s["min_len"]), float(s["max_len"])
    res = dict(local)
    res["source"] = "llm"
    res["complete"] = _num(item.get("complete"), 0, 10, local["complete"] * 10) / 10
    res["interest"] = _num(item.get("interest"), 0, 10, local["interest"] * 10) / 10
    res["funny"] = _num(item.get("funny"), 0, 10, local["funny"] * 10) / 10
    a = _num(item.get("start"), -1e9, 1e9, None)
    b = _num(item.get("end"), -1e9, 1e9, None)
    if a is not None and b is not None:
        a, b = t0 + a, t0 + b
        if t0 - 0.5 <= a < b <= t1 + 0.5 and mn - 0.5 <= b - a <= mx + 0.5:
            from .semantic import snap_to_words
            a, b = snap_to_words(c.get("words") or [], a, b)
            res["start"], res["end"], res["bounds"] = round(max(0.0, a), 2), round(b, 2), "llm"
    for k, n in (("hook", 80), ("title", 70), ("description", 300), ("reason", 160)):
        v = _text(item.get(k), n)
        if v:
            res[k] = v
    tags = item.get("hashtags") if isinstance(item.get("hashtags"), dict) else {}
    res["hashtags"] = {p: _tags(tags.get(p), local["hashtags"].get(p, [])) for p in PLATFORMS}
    res["score"] = round(0.35 * res["complete"] + 0.4 * res["interest"] + 0.25 * res["funny"], 3)
    return res


def local_verdict(c, s):
    """The same fields from local rules only (no model)."""
    from . import scoring, semantic
    ws = c.get("words") or []
    sem = c.get("semantic") or semantic.analyze(ws, c["start"], c["end"], c.get("peak"))
    sig = c.get("signals") or {}
    complete = float(sem.get("complete", 0.0))
    interest = max(0.0, min(1.0, sem.get("total", 0.0) / 2.5 - sem.get("ad", 0.0)))
    funny = max(0.0, min(1.0, sig.get("laugh", 0.0) / 2.0 + 0.1 * sem.get("emotion", 0.0)))
    title = c.get("title") or scoring.title(ws, c["start"], c["end"], c.get("peak", c["start"]))
    kw = semantic.keywords(ws, c["start"], c["end"], 3)
    base = ["#" + re.sub(r"[^\w]", "", k, flags=re.U) for k in kw if re.sub(r"[^\w]", "", k, flags=re.U)]
    ru = (s.get("language") or "ru") == "ru"
    extra = {"tiktok": ["#рек", "#стрим"] if ru else ["#fyp", "#stream"],
             "youtube": ["#shorts", "#стрим"] if ru else ["#shorts", "#stream"],
             "instagram": ["#reels", "#стрим"] if ru else ["#reels", "#stream"],
             "vk": ["#клипы", "#стрим"] if ru else ["#clips", "#stream"]}
    return {"source": "local", "complete": complete, "interest": round(interest, 3), "funny": round(funny, 3),
            "start": c["start"], "end": c["end"], "bounds": "local",
            "hook": sem.get("hook_text") or title, "title": title, "description": title,
            "hashtags": {p: (base + extra[p])[:8] for p in PLATFORMS},
            "reason": "; ".join(sem.get("reasons", [])[:3]),
            "score": round(0.35 * complete + 0.4 * interest + 0.25 * funny, 3)}


def rank(cands, s, batch=6, cancel=None, progress=None):
    """A verdict per candidate, in input order. Never raises: on any problem a candidate gets the local
    verdict (source "local", with "error" saying why when the model was asked)."""
    local = [local_verdict(c, s) for c in cands]
    cfg = config(s)
    if cfg is None or not cands:
        return local
    out = list(local)
    lang = {"ru": "Russian", "en": "English", "uk": "Ukrainian"}.get(s.get("language") or "",
                                                                     "the transcript's language")
    system = SYSTEM.format(min_len=s["min_len"], max_len=s["max_len"], lang=lang)
    idx = list(range(len(cands)))
    for b in range(0, len(idx), batch):
        if cancel is not None and cancel.is_set():
            break
        chunk = [(i, cands[i]) for i in idx[b:b + batch]]
        t0 = time.time()
        try:
            data = parse_json(complete(cfg, system, _prompt(chunk, s), max_tokens=1200 * len(chunk)))
            items = data.get("clips") if isinstance(data, dict) else None
            if not isinstance(items, list):
                raise LLMError("нет списка clips")
            got = 0
            for it in items:
                if not isinstance(it, dict):
                    continue
                try:
                    i = int(it.get("id"))
                except (TypeError, ValueError):
                    continue
                if i in idx[b:b + batch]:
                    out[i] = validate(it, cands[i], s, local[i])
                    got += 1
            log(f"llm: {cfg['provider']} {cfg['model']} {got}/{len(chunk)} moments in {time.time() - t0:.1f}s")
        except LLMError as e:
            msg = mask(str(e), cfg["key"])
            log(f"llm: {cfg['provider']} batch failed, local rules instead: {msg}")
            for i, _ in chunk:
                out[i] = dict(local[i], error=msg)
        except Exception as e:
            msg = mask(f"{type(e).__name__}: {e}", cfg["key"])
            log(f"llm: unexpected error, local rules instead: {msg}")
            for i, _ in chunk:
                out[i] = dict(local[i], error=msg)
        if progress:
            progress(min(1.0, (b + batch) / len(idx)))
    return out
