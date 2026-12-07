"""Where everything lives: our own folders, ffmpeg, the AI models.

The program runs on the Python that Клиппер installed (it already has PyTorch with CUDA, faster-whisper,
yt-dlp...), and reuses its ffmpeg and its downloaded AI models when they are there. Every path can be
overridden in settings.json ("ffmpeg_dir", "models_dir")."""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the program folder
UI = ROOT / "ui"
FONTS = ROOT / "fonts"
OWN_MODELS = ROOT / "models"
YUNET = OWN_MODELS / "face_detection_yunet_2023mar.onnx"

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ClipForge"   # settings, cache, logs
WORK = DATA / "work"                                                       # downloads for one job
SETTINGS = DATA / "settings.json"
LOG = DATA / "log.txt"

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
    candidates += [ROOT / "bin", KLIPPER / "bin"]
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
    roots += [OWN_MODELS, KLIPPER_MODELS]
    for r in roots:
        if (r / name / "config.json").exists():
            return r / name
    return None


def ensure_dirs():
    for d in (DATA, WORK):
        d.mkdir(parents=True, exist_ok=True)
