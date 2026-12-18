"""One run: link or file → analysis → best moments → vertical clips with subtitles.

Everything about a run is kept in <output>/<date title>/_src/project.json, so clips can be edited and
re-rendered later (the downloaded pieces have a margin around each clip for moving its edges)."""
import json
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import (audio, censor, chat, compose, events, facecam, learn, montage, paths, presets, projects, render, scoring,
               settings as cfg,
               sources, transcribe)
from .projects import STAGES, load_project, safe_name, save_project  # noqa: F401
from .log import log, log_exc
from .sources import Cancelled

MARGIN = 15.0   # seconds of extra video kept before/after each clip for the editor



class Job:
    def __init__(self, text, s, chat_file=None, clips=None, range_=None, preset=None, checkpoint=None, over=None):
        self.text, self.s, self.chat_file = text, s, chat_file
        self.over = dict(over or {})           # this run's own choices (start screen) over settings and preset
        self.preset = preset                   # a preset chosen for this run; None = the channel's, if any
        # a file where the run notes what is done (chosen moments, the project folder), so that a run stopped
        # or interrupted by closing the program continues from there instead of starting over
        self.ck_file = Path(checkpoint) if checkpoint else None
        self.ck = {}
        self.want = int(clips or s["clips"])
        self.range = range_                    # optional (from, to) seconds of the source to look in
        self.cancel = threading.Event()
        self.state = {"running": True, "stage": "", "label": "", "progress": 0.0, "detail": "",
                      "error": "", "project": None, "done": False, "started": time.time()}
        self._stage_base = 0.0
        self._stage_span = 0.0

    # --- progress ---
    def stage(self, key, detail=""):
        base = 0.0
        for k, label, share in STAGES:
            if k == key:
                self._stage_base, self._stage_span = base, share
                self.state.update(stage=k, label=label, detail=detail, progress=round(base, 4))
                log(f"stage: {label} {detail}")
                return
            base += share

    def part(self, p, detail=None, speed=None):
        self.state["progress"] = round(self._stage_base + self._stage_span * min(max(p, 0), 1), 4)
        if detail is not None:
            self.state["detail"] = detail
        if speed:
            self.state["detail"] = f"{speed / 2**20:.1f} МБ/с"

    def check(self):
        if self.cancel.is_set():
            raise Cancelled()

    # --- checkpoints ---
    def _ck_load(self, src):
        if not self.ck_file:
            return
        try:
            ck = json.loads(self.ck_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if ck.get("source") == src.get("id") and ck.get("text") == self.text:
            self.ck = ck
            log(f"checkpoint: continuing ({', '.join(k for k in ck if k not in ('source', 'text'))})")

    def _ck_save(self, **kw):
        if not self.ck_file:
            return
        self.ck.update(kw)
        try:
            tmp = self.ck_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.ck, ensure_ascii=False, default=float), encoding="utf-8")
            tmp.replace(self.ck_file)
        except OSError:
            log_exc("checkpoint")

    # --- the run ---
    def run(self):
        try:
            self._run()
            self.state.update(progress=1.0, label="Готово", detail="")
        except Cancelled:
            self.state.update(error="Остановлено", label="Остановлено")
        except Exception as e:
            log_exc("job failed")
            self.state.update(error=str(e) or type(e).__name__, label="Ошибка")
        finally:
            transcribe.unload()
            self.state.update(running=False, done=True)

    def _run(self):
        s = base = self.s
        paths.ensure_dirs()
        self.stage("resolve")
        src = sources.resolve(self.text, s)
        log(f"source: {src}")
        pid = self.preset or (presets.for_channel(s, f"{src['kind']}:{src['channel']}") if src.get("channel") else None)
        if pid:
            s = self.s = presets.apply(s, pid)
            log(f"preset: {pid}")
        if not self.over.get("zones", True):
            self.over.pop("zones")   # none drawn: the channel's own stay
        if self.over:
            s = self.s = cfg.with_focus(dict(s, **self.over), self.over.get("focus"))
            log(f"this run: {self.over}")
        self.style = run_style(base, s)
        self._ck_load(src)
        self.ck.update(source=src.get("id"), text=self.text)
        self.state.update(title=src["title"], kind=src["kind"], channel=src.get("channel", ""),
                          duration=src["duration"])
        if src["duration"] < 20:
            raise ValueError("Видео слишком короткое")
        work = paths.WORK / safe_name(f"{src['kind']}_{src['id']}", 80)
        work.mkdir(parents=True, exist_ok=True)

        self.stage("audio")
        pcm_path = sources.download_audio(src, work / "audio.pcm", s,
                                          lambda p, sp=None: self.part(p, speed=sp), self.cancel)
        pcm = audio.load(pcm_path)
        duration = len(pcm) / audio.SR
        self.check()

        self.stage("events")
        loud = audio.loudness(pcm)
        ev_file = work / "events.npz"
        if ev_file.exists():
            ev = dict(np.load(ev_file))
        else:
            ev = events.analyze(pcm, s, lambda p: self.part(p), self.cancel, loud=loud)
            tmp = work / "events.tmp.npz"       # a stopped run must not leave a broken cache
            np.savez_compressed(tmp, **ev)
            tmp.replace(ev_file)
        chat_total = chat_funny = None
        if self.chat_file:
            msgs = chat.load(self.chat_file)
            log(f"chat: {len(msgs)} messages")
            if msgs:
                chat_total, chat_funny = chat.activity(msgs, len(loud) - 1)
        f = scoring.features(loud, ev, chat_total, chat_funny)
        channel = learn.channel_key(src)                  # None for local files
        s_eff, learn_summary = scoring.tuned(s, channel)  # weights tuned to what the user keeps here
        if learn_summary:
            log(f"learned for {channel}: {learn_summary}")
            self.state["learn_summary"] = learn_summary
        score = scoring.combine(f, s_eff)
        if self.range:
            a, b = int(self.range[0]), int(self.range[1])
            score[:max(0, a)] = -1e9
            score[b:] = -1e9

        self.stage("speech")
        if self.ck.get("chosen"):
            chosen = self.ck["chosen"]
            log(f"chosen (from the checkpoint): {len(chosen)}")
        else:
            n_cand = min(45, max(self.want * 3, self.want + 4))
            peaks = scoring.candidates(score, duration, s, n_cand)
            log(f"candidates: {peaks}")
            if not peaks:
                raise RuntimeError("Не нашёл ярких моментов: попробуй снизить «мин. длину» или убрать ограничения")
            lang = s.get("language") or None
            cands = []
            for i, t in enumerate(peaks):
                self.check()
                self.part(0.9 * i / len(peaks), f"момент {i + 1} из {len(peaks)}")
                a = max(0.0, t - s["max_len"] - 3)
                b = min(duration, t + s["max_len"] * 0.7)
                ws = transcribe.words(audio.piece(pcm, a, b), a, lang, s)
                start, end = scoring.boundaries(ws, t, s, duration)
                start, end = scoring.refine(ws, start, end, t, s, duration)   # whole sentences
                base = float(np.mean(score[int(start):int(end) + 1])) * 0.5 + float(score[t])
                wsc = scoring.word_score(ws, max(start, t - 12), min(end, t + 8))
                cands.append({"peak": t, "start": start, "end": end, "words": ws, "words_range": [a, b],
                              "score": round(base + s["w_words"] * wsc, 3), "title": scoring.title(ws, start, end, t),
                              "signals": {k: round(float(v[t]), 2) for k, v in f.items()}})
            # meaning of the speech, ads, the picture, the language model (if a key is set), what was learned
            self.state["detail"] = "оцениваю моменты"
            transcribe.unload()   # the GPU memory for the picture analysis
            cands = scoring.smart_rank(cands, s_eff, channel=channel,
                                       video=src["path"] if src["kind"] == "local" else None,
                                       cancel=self.cancel, progress=lambda p: self.part(0.9 + 0.1 * p))
            self.check()
            chosen = scoring.pick(cands, self.want, s_eff)
            for c in chosen:
                censor.clean_clip(c, s.get("sub_censor"))
                c["ev"] = montage.tracks(ev, c["start"], c["end"])
            log(f"chosen: {[(c['peak'], c['score'], c['title']) for c in chosen]}")
            self.spare = [_spare(c) for c in cands if all(c is not o for o in chosen) and not c.get("skip")][:30]
            self.curve = _curve(score, duration)

        self._ck_save(chosen=chosen)

        # the project folder
        old = self.ck.get("project")
        if old and projects.is_project(old):
            pdir, proj = Path(old), load_project(old)
            self.state["project"] = str(pdir)
        else:
            out_root = Path(cfg.output_dir(s))
            pdir = out_root / safe_name(time.strftime("%Y-%m-%d %H-%M ") + src["title"], 80)
            projects.side_dir(pdir)
            proj = {"dir": str(pdir), "source": src, "created": time.time(), "work": str(work), "clips": [],
                    "preset": pid, "duration": duration, "spare": getattr(self, "spare", []),
                    "curve": getattr(self, "curve", []), "style": getattr(self, "style", {})}
            if chat_total is not None:
                proj["chat_file"] = str(self.chat_file)
            save_project(proj)
            self._ck_save(project=str(pdir))

        self.stage("video")
        have = {c["n"] for c in proj["clips"] if Path(c.get("seg_file", "")).exists()}
        for i, c in enumerate(chosen):
            self.check()
            n = i + 1
            if n in have:
                continue   # downloaded before the interruption
            seg = pdir / "_src" / f"clip{n:02d}.mp4"
            a, b = max(0.0, c["start"] - MARGIN), min(duration, c["end"] + MARGIN)
            sub = lambda p, sp=None, i=i: self.part((i + p) / len(chosen), f"клип {i + 1} из {len(chosen)}"
                                                    + (f" · {sp / 2**20:.1f} МБ/с" if sp else ""))
            sources.download_section(src, a, b, seg, s, sub, self.cancel)
            seg_audio = audio.extract(seg, settings=s)
            real, conf = audio.align(pcm, seg_audio, a)
            log(f"clip {n}: asked {a:.2f}, piece starts at {real:.2f} (match {conf:.2f})")
            if conf < 0.3:
                real = a
            c.update(n=n, id=f"c{n:02d}", seg_file=str(seg), seg_start=round(real, 3),
                     seg_end=round(real + len(seg_audio) / audio.SR, 3))
            proj["clips"] = [o for o in proj["clips"] if o["n"] != n] + [c]
            proj["clips"].sort(key=lambda o: o["n"])
            save_project(proj)

        self.stage("layout")
        key = f"{src['kind']}:{src['channel']}" if src.get("channel") else None
        remembered = (s.get("channels") or {}).get(key) if key else None
        if remembered and not remembered.get("layout"):
            remembered = None   # only a preset is bound to the channel, no frame remembered
        if proj.get("look"):
            look = proj["look"]   # found before the interruption
        elif s.get("layout") not in (None, "", "auto"):
            look = {"layout": s["layout"], "facecam": s.get("facecam"), "face_x": s.get("face_x", 0.5)}
            if look["layout"] == "facecam" and not look["facecam"]:
                look = dict(facecam.detect(self._frames(proj)), layout="facecam")
        elif remembered:
            look = dict(remembered)
        else:
            look = facecam.detect(self._frames(proj))
        log(f"layout: {look}")
        proj["look"] = look
        for c in proj["clips"]:
            c.update(layout=look["layout"], facecam=look.get("facecam"), face_x=look.get("face_x", 0.5))
            # the rest of a remembered look (camera below, separator, format...) as the clip's own
            c.update({k: v for k, v in look.items() if k in compose.CHANNEL_KEYS and v is not None})
            if s.get("game_x") is not None:   # the gameplay moved in the setup window
                c.setdefault("game_x", s["game_x"])
            apply_style(c, proj.get("style"))
        save_project(proj)

        self.stage("render")
        self.state["project"] = str(pdir)
        self._render_all(proj, pdir, s)
        log(f"done: {pdir}")

    def _render_all(self, proj, pdir, s):
        """Render the clips not rendered yet, render_workers at a time (NVENC takes 2-3 encodes at once)."""
        todo = [c for c in proj["clips"] if not (c.get("file") and Path(c["file"]).exists() and c.get("rendered"))]
        total = len(proj["clips"])
        done0 = total - len(todo)
        prog, lock = {}, threading.Lock()
        failed = []

        def show():
            p = (done0 + sum(prog.values())) / max(1, total)
            finished = done0 + sum(1 for v in prog.values() if v >= 1)
            self.part(p, f"готово {finished} из {total}")

        def one(c):
            if failed:
                return
            self.check()
            out = pdir / f"{c['n']:02d} {safe_name(c['title'], 50) if c['title'] else 'клип'}.mp4"

            def progress(p):
                with lock:
                    prog[c["n"]] = min(p, 0.999)
                    show()
            try:
                render.render(c, s, out, progress, self.cancel)
            except BaseException as e:
                failed.append(e)
                if not isinstance(e, Cancelled):
                    self.cancel.set()   # one clip failed: the others stop, the error is reported
                raise
            with lock:
                c["file"] = str(out)
                c["thumb"] = str(projects.side_file(out, ".jpg"))
                c["rendered"] = time.time()
                prog[c["n"]] = 1.0
                save_project(proj)
                show()

        workers = max(1, min(3, int(s.get("render_workers") or 1)))
        if workers > 1:
            # what a render adds to its clip (the split background) is added now, one by one: project.json is
            # written from other threads while clips render
            for c in todo:
                render.prepare(c, s, animation=False)
        if workers == 1:
            for c in todo:
                one(c)
            return
        with ThreadPoolExecutor(workers) as ex:
            futures = [ex.submit(one, c) for c in todo]
            for f in futures:
                try:
                    f.result()
                except BaseException:
                    pass
        if failed:
            raise next((e for e in failed if not isinstance(e, Cancelled)), failed[0])

    def _frames(self, proj):
        out = []
        for c in proj["clips"]:
            seg_len = c["seg_end"] - c["seg_start"]
            out.append((c["seg_file"], [seg_len * k for k in (0.25, 0.5, 0.75)]))
        return out


def _spare(c):
    """A moment that did not make it into the clips, kept so it can be made into one later."""
    text = " ".join(w["w"] for w in c.get("words", []) if c["start"] <= w["s"] <= c["end"])
    return {"start": round(c["start"], 2), "end": round(c["end"], 2), "peak": c["peak"], "score": c["score"],
            "title": c.get("title", ""), "text": text[:220], "reasons": c.get("reasons", [])}


def _curve(score, duration, step=5):
    """The score along the source (0..100 per `step` seconds): the map of the stream on the project page."""
    sc = np.asarray(score, dtype=np.float64)
    n = max(1, int(np.ceil(duration / step)))
    sc = np.where(sc < -1e8, np.nan, sc)
    vals = []
    for i in range(n):
        part = sc[i * step:(i + 1) * step]
        part = part[~np.isnan(part)] if len(part) else part
        vals.append(float(part.max()) if len(part) else np.nan)
    v = np.array(vals)
    ok = ~np.isnan(v)
    if not ok.any():
        return [0] * n
    lo, hi = np.percentile(v[ok], 5), np.max(v[ok])
    v = np.where(ok, (v - lo) / max(1e-9, hi - lo), 0.0)
    return [int(round(x)) for x in np.clip(v, 0, 1) * 100]


# --- adding a moment afterwards: a spare one, or any piece the user points at ---

# the look of a run with a preset / start-page choices: the clips keep it, so a later re-render (which starts
# from the settings) does not lose it
STYLE_SKIP = ("layout", "facecam", "face_x", "game_x", "split_file", "split_offset", "ret_seed", "ret_params", "ret_file",
              "hook_text")


def run_style(base, s):
    keys = [k for k in compose.LOOK_KEYS if k not in STYLE_SKIP] + list(presets.SUBS)
    out = {k: s.get(k) for k in keys if s.get(k) != base.get(k)}
    if out.get("ret_scene") == "random":
        out.pop("ret_scene")   # chosen per clip anyway
    return out


def apply_style(c, style):
    if not style:
        return
    for k, v in style.items():   # chosen for this run: over a channel's remembered frame too
        if k in presets.SUBS:
            c.setdefault("subs", {})[k] = v
        else:
            c[k] = v


def add_moment(proj, start, end, s, progress=None):
    """Download [start, end] of the source, transcribe it and render it as a new clip of the project."""
    src = proj["source"]
    duration = float(proj.get("duration") or src.get("duration") or end)
    start, end = max(0.0, float(start)), min(duration, float(end))
    if end - start < 3:
        raise ValueError("Момент слишком короткий: нужно хотя бы 3 секунды")
    report = progress or (lambda p: None)
    pdir = Path(proj["dir"])
    n = max([c["n"] for c in proj["clips"]] + [0]) + 1
    seg = projects.side_dir(pdir) / f"clip{n:02d}.mp4"
    a, b = max(0.0, start - MARGIN), min(duration, end + MARGIN)
    if src.get("live"):   # a stream recorded live: the piece is glued from the kept recording
        from . import live
        pieces = live.load_pieces(proj.get("work", ""))
        if proj.get("live") == "done" or not pieces:
            raise RuntimeError("Запись этого эфира уже удалена: остались только готовые клипы")
        live.cut(pieces, a, b, seg, s)
    else:
        sources.download_section(src, a, b, seg, s, lambda p, sp=None: report(0.4 * p))
    seg_audio = audio.extract(seg, settings=s)
    real = a
    pcm_path = Path(proj.get("work", "")) / "audio.pcm"
    if pcm_path.is_file():
        found, conf = audio.align(audio.load(pcm_path), seg_audio, a)
        if conf >= 0.3:
            real = found
    seg_end = real + len(seg_audio) / audio.SR
    report(0.45)
    ws = transcribe.words(seg_audio, real, s.get("language") or None, s)
    transcribe.unload()
    report(0.6)
    look = proj.get("look") or {"layout": "blur"}
    c = {"n": n, "id": f"c{n:02d}", "seg_file": str(seg), "seg_start": round(real, 3), "seg_end": round(seg_end, 3),
         "start": max(real, start), "end": min(seg_end, end), "peak": int((start + end) / 2), "score": 0,
         "words": ws, "words_range": [real, seg_end], "added": True,
         "title": scoring.title(ws, start, end, int((start + end) / 2)) or "клип"}
    c.update(layout=look["layout"], facecam=look.get("facecam"), face_x=look.get("face_x", 0.5))
    c.update({k: v for k, v in look.items() if k in compose.CHANNEL_KEYS and v is not None})
    apply_style(c, proj.get("style"))
    censor.clean_clip(c, (c.get("subs") or {}).get("sub_censor") or s.get("sub_censor"))
    out = pdir / f"{n:02d} {safe_name(c['title'], 50)}.mp4"
    render.render(c, s, out, lambda p: report(0.6 + 0.4 * p))
    c.update(file=str(out), thumb=str(projects.side_file(out, ".jpg")), rendered=time.time())
    proj["clips"].append(c)
    proj["spare"] = [m for m in proj.get("spare", []) if m["end"] <= start or m["start"] >= end]
    save_project(proj)
    return c


# --- editing a clip afterwards ---

def rerender(proj, clip_id, changes, s, progress=None):
    c = next(c for c in proj["clips"] if c["id"] == clip_id)
    if changes.get("split_file") and changes["split_file"] != c.get("split_file"):
        c.pop("split_offset", None)   # another background video: a new start point inside it
    for k in ("start", "end", "title", "subs", *compose.LOOK_KEYS):
        if k in changes:
            c[k] = changes[k]
    c["start"] = max(c["seg_start"], float(c["start"]))
    c["end"] = min(c["seg_end"], float(c["end"]))
    if c["end"] - c["start"] < 2:
        raise ValueError("Клип слишком короткий")
    if "words" in changes:
        c["words"] = changes["words"]
    elif c["start"] < c["words_range"][0] or c["end"] > c["words_range"][1]:
        # the edges moved past the transcribed part: transcribe the whole downloaded piece
        samples = audio.extract(c["seg_file"], settings=s)
        c["words"] = transcribe.words(samples, c["seg_start"], s.get("language") or None, s)
        c["words_range"] = [c["seg_start"], c["seg_end"]]
        transcribe.unload()
    pdir = Path(proj["dir"])
    old = Path(c["file"]) if c.get("file") else None
    out = pdir / f"{c['n']:02d} {safe_name(c['title'], 50) if c.get('title') else 'клип'}.mp4"
    render.render(c, s, out, progress)
    if old and old != out and old.exists():
        old.unlink(missing_ok=True)
        for ext in (".jpg", ".ass"):
            old.with_suffix(ext).unlink(missing_ok=True)   # older runs
            projects.side_file(old, ext).unlink(missing_ok=True)
    c["file"], c["thumb"], c["rendered"] = str(out), str(projects.side_file(out, ".jpg")), time.time()
    save_project(proj)
    _learn(proj, c, "rerendered")
    return c


def _learn(proj, c, event):
    """A label for learning what the user keeps on this channel (core/learn.py). Never fails the caller."""
    try:
        ch = learn.channel_key(proj.get("source") or {})
        if ch and c.get("peak") is not None:
            learn.record(ch, c, event, project=proj.get("dir"))
    except Exception:
        log_exc("learn")


def clear_work(src_work):
    shutil.rmtree(src_work, ignore_errors=True)
