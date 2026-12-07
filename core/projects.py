"""Нарезки on disk: <output>/<date title>/project.json. Light module (no AI libraries): the window uses it."""
import json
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
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text or "").strip(" .")
    return re.sub(r"\s+", " ", text)[:n].strip() or "video"


def save_project(proj):
    p = Path(proj["dir"]) / "project.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def load_project(folder):
    proj = json.loads((Path(folder) / "project.json").read_text(encoding="utf-8"))
    proj["dir"] = str(Path(folder))
    return proj


def list_projects(s):
    root = Path(cfg.output_dir(s))
    out = []
    if root.exists():
        for d in root.iterdir():
            f = d / "project.json"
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
        Path(c["file"]).with_suffix(".ass").unlink(missing_ok=True)
    proj["clips"].remove(c)
    save_project(proj)
