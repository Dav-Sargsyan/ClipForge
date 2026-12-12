"""Нарезки on disk: <output>/<date title>/ holds only the clips; everything else (project.json, the
downloaded pieces, subtitles, thumbnails) is in its hidden _src folder. Light module (no AI libraries)."""
import json
import os
import re
from pathlib import Path

from . import settings as cfg

STAGES = [  # (key, label, share of the progress bar)
    ("resolve", "Открываю видео", 0.02),
    ("audio", "Скачиваю звук для анализа", 0.18),
    ("events", "Слушаю: смех, крики, выстрелы", 0.12),
    ("speech", "Распознаю речь в лучших моментах", 0.25),
    ("video", "Скачиваю видео моментов", 0.20),
    ("layout", "Ищу вебку", 0.03),
    ("render", "Монтирую клипы", 0.20),
]


def safe_name(text, n=60):
    text = (text or "").replace("*", "\uff0a")   # «Б****» stays readable: «*» is not allowed in a file name
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text).strip(" .")
    return re.sub(r"\s+", " ", text)[:n].strip() or "video"


SIDE = "_src"   # the service folder of a project, hidden in Explorer


def side_dir(folder):
    d = Path(folder) / SIDE
    if not d.exists():
        d.mkdir(parents=True, exist_ok=True)
        hide(d)
    return d


def side_file(out_mp4, ext):
    """A clip's subtitles (.ass) or thumbnail (.jpg): in the service folder, not next to the clip."""
    p = Path(out_mp4)
    return side_dir(p.parent) / (p.stem + ext)


def hide(path):
    if os.name == "nt":
        try:
            import ctypes
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != -1 and attrs != 0xFFFFFFFF:
                ctypes.windll.kernel32.SetFileAttributesW(str(path), attrs | 0x2)
        except Exception:
            pass


def project_file(folder):
    """_src/project.json; older runs kept it next to the clips."""
    new = Path(folder) / SIDE / "project.json"
    old = Path(folder) / "project.json"
    return old if old.exists() and not new.exists() else new


def tidy(proj):
    """A run from before 1.3: its project.json, subtitles and thumbnails move into the hidden _src."""
    folder = Path(proj["dir"])
    hide(side_dir(folder))
    for c in proj.get("clips", []):
        if not c.get("file"):
            continue
        f = Path(c["file"])
        f.with_suffix(".ass").unlink(missing_ok=True)   # written again on every render
        jpg = f.with_suffix(".jpg")
        if jpg.exists():
            try:
                jpg.replace(side_file(f, ".jpg"))
                c["thumb"] = str(side_file(f, ".jpg"))
            except OSError:
                pass
    save_project(proj)
    (folder / "project.json").unlink(missing_ok=True)


def is_project(folder):
    return project_file(folder).exists()


def save_project(proj):
    p = Path(proj["dir"]) / SIDE / "project.json"
    if not p.parent.exists():
        side_dir(proj["dir"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def load_project(folder):
    f = project_file(folder)
    proj = json.loads(f.read_text(encoding="utf-8"))
    proj["dir"] = str(Path(folder))
    if f.parent == Path(folder):
        try:
            tidy(proj)
        except OSError:
            pass
    return proj


def list_projects(s):
    root = Path(cfg.output_dir(s))
    out = []
    if root.exists():
        for d in root.iterdir():
            f = project_file(d)
            if f.exists():
                try:
                    p = json.loads(f.read_text(encoding="utf-8"))
                    done = [c for c in p.get("clips", []) if c.get("file")]
                    out.append({"dir": str(d), "title": p["source"]["title"], "created": p.get("created", 0),
                                "clips": len(done), "kind": p["source"]["kind"],
                                "channel": p["source"].get("channel", ""),
                                "thumbs": [c.get("thumb") for c in done[:3]]})
                except (OSError, ValueError, KeyError):
                    pass
    return sorted(out, key=lambda x: -x["created"])


def delete_clip(proj, clip_id):
    c = next(c for c in proj["clips"] if c["id"] == clip_id)
    for k in ("file", "thumb", "seg_file"):
        if c.get(k):
            Path(c[k]).unlink(missing_ok=True)
    if c.get("file"):
        side_file(c["file"], ".ass").unlink(missing_ok=True)
        Path(c["file"]).with_suffix(".ass").unlink(missing_ok=True)   # older runs
    proj["clips"].remove(c)
    save_project(proj)
