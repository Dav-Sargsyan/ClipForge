"""Where everything lives: our own folders, ffmpeg, the AI models.

Installed by setup.exe the program folder looks like this:
    ClipForge/ClipForge.exe      the launcher
    ClipForge/app/               this code (replaced by updates)
    ClipForge/runtime/python/    Python with PyTorch, faster-whisper, yt-dlp...
    ClipForge/runtime/bin/       ffmpeg, ffprobe, deno
    ClipForge/models/            whisper-large-v3-turbo, ast
Run from a source folder next to Клиппер, it borrows Клиппер's Python, ffmpeg and models instead.
Every path can be overridden in settings.json ("ffmpeg_dir", "models_dir")."""
import os
import shutil
from pathlib import Path

ROOT = Path(os.path.abspath(__file__)).parent.parent   # the program code folder
UI = ROOT / "ui"
FONTS = ROOT / "fonts"
OWN_MODELS = ROOT / "models"
YUNET = OWN_MODELS / "face_detection_yunet_2023mar.onnx"


def version():
    try:
        return (ROOT / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "0"

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ClipForge"   # settings, cache, logs
WORK = DATA / "work"                                                       # downloads for one job
SETTINGS = DATA / "settings.json"
LOG = DATA / "log.txt"

INSTALL = ROOT.parent                                  # the installed program, when app/ sits in it
RUNTIME = INSTALL / "runtime"
INSTALLED = (RUNTIME / "python").is_dir()
KLIPPER = ROOT.parent / "Клиппер"
KLIPPER_MODELS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Klipper" / "models"


def default_output():
    videos = Path.home() / "Videos"
    return str(videos / "ClipForge")


def ffmpeg_dir(settings=None):
    """Folder with ffmpeg.exe and ffprobe.exe."""
    candidates = []
    if settings and settings.get("ffmpeg_dir"):
        candidates.append(Path(settings["ffmpeg_dir"]))
    candidates += [ROOT / "bin", RUNTIME / "bin", KLIPPER / "bin"]
    for c in candidates:
        if (c / "ffmpeg.exe").exists():
            return c
    found = shutil.which("ffmpeg")
    if found:
        return Path(found).parent
    raise FileNotFoundError("Не найден ffmpeg.exe: положи его в папку bin программы")


def ffmpeg(settings=None):
    return str(ffmpeg_dir(settings) / "ffmpeg.exe")


def ffprobe(settings=None):
    return str(ffmpeg_dir(settings) / "ffprobe.exe")


def model_dir(name, settings=None):
    """A local copy of an AI model folder (whisper-large-v3-turbo, ast, clip, e5), or None."""
    roots = []
    if settings and settings.get("models_dir"):
        roots.append(Path(settings["models_dir"]))
    roots += [OWN_MODELS] + ([INSTALL / "models"] if INSTALLED else []) + [KLIPPER_MODELS]
    for r in roots:
        if (r / name / "config.json").exists():
            return r / name
    return None


def add_tools_to_path(settings=None):
    """ffmpeg and deno (yt-dlp solves YouTube's JavaScript with it) found by name."""
    dirs = [str(ffmpeg_dir(settings))] + [str(d) for d in (RUNTIME / "bin", KLIPPER / "bin") if d.is_dir()]
    os.environ["PATH"] = os.pathsep.join(dirs + [os.environ.get("PATH", "")])


def ensure_dirs():
    for d in (DATA, WORK):
        d.mkdir(parents=True, exist_ok=True)
