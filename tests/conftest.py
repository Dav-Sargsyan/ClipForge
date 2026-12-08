import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# keep the tests' log and learning files out of the user's %LOCALAPPDATA%\ClipForge (paths reads it on import)
_DATA = tempfile.mkdtemp(prefix="clipforge-tests-")
os.environ["LOCALAPPDATA"] = _DATA


def make_words(text, t0=0.0, word=0.3, gap=0.05, pause=0.6):
    """Whisper-like words for `text`: each word `word` s long, `pause` s of silence after . ! ? …"""
    out, t = [], t0
    for w in text.split():
        out.append({"w": w, "s": round(t, 3), "e": round(t + word, 3), "p": 0.9})
        t += word + (pause if re.search(r"[.!?…]$", w) else gap)
    return out


@pytest.fixture
def words():
    return make_words


def _find_ffmpeg():
    cands = [os.environ.get("CLIPFORGE_FFMPEG_DIR", ""), str(ROOT / "bin"),
             str(Path.home() / "Desktop" / "Клиппер" / "bin")]
    for c in cands:
        if c and (Path(c) / "ffmpeg.exe").exists():
            return c
    found = shutil.which("ffmpeg")
    return str(Path(found).parent) if found else None


@pytest.fixture(scope="session")
def ffmpeg_dir():
    d = _find_ffmpeg()
    if not d:
        pytest.skip("ffmpeg not found (set CLIPFORGE_FFMPEG_DIR)")
    return d


SETTINGS = {"min_len": 18, "max_len": 55, "target_len": 32, "min_gap": 60, "skip_start": 120, "skip_end": 60,
            "language": "ru", "w_loud": 1.0, "w_laugh": 1.6, "w_scream": 1.3, "w_gun": 0.8, "w_hype": 0.6,
            "w_music": -0.8, "w_chat": 1.5, "w_words": 1.0}


@pytest.fixture
def settings():
    return dict(SETTINGS)
