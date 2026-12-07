"""Speech to text with word timings (faster-whisper, large-v3-turbo). One model kept loaded per run."""
import os
import threading
from pathlib import Path

import numpy as np

from . import audio, paths
from .log import log

_model = None
_lock = threading.Lock()


def _cuda_dlls():
    """ctranslate2 needs cuBLAS: PyTorch's CUDA build carries a copy in torch\\lib."""
    try:
        import torch
        lib = Path(torch.__file__).parent / "lib"
        if lib.exists():
            os.add_dll_directory(str(lib))
            os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")
        return torch.cuda.is_available()
    except Exception:
        return False


def model(settings=None):
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            src = paths.model_dir("whisper-large-v3-turbo", settings)
            name = str(src) if src else "large-v3-turbo"
            if _cuda_dlls():
                try:
                    import torch
                    from .events import _fast_fp16
                    # GTX 16xx: no fast float16 (int8_float16 7.9x realtime vs int8_float32 10.9x on a 1650)
                    ct = "int8_float16" if _fast_fp16(torch) else "int8_float32"
                    _model = WhisperModel(name, device="cuda", compute_type=ct)
                    log(f"whisper on cuda ({ct})")
                    return _model
                except Exception as e:
                    log(f"whisper on cuda failed, using the processor: {e}")
            _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=max(2, os.cpu_count() - 1))
            log("whisper on cpu (int8)")
        return _model


def unload():
    global _model
    with _lock:
        _model = None
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def words(samples, offset=0.0, language="ru", settings=None):
    """[{"w": text, "s": start, "e": end, "p": probability}] with times + offset."""
    if len(samples) < audio.SR // 2:
        return []
    m = model(settings)
    segs, _ = m.transcribe(np.asarray(samples, dtype=np.float32), language=language or None,
                           word_timestamps=True, vad_filter=True,
                           vad_parameters={"min_silence_duration_ms": 400},
                           beam_size=5, condition_on_previous_text=False,
                           no_speech_threshold=0.6, hallucination_silence_threshold=2.0)
    out = []
    for seg in segs:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                out.append({"w": text, "s": round(w.start + offset, 3), "e": round(w.end + offset, 3),
                            "p": round(float(w.probability), 3)})
    return clean(out)


HALLUCINATIONS = ("субтитры", "продолжение следует", "редактор субтитров", "спасибо за просмотр",
                  "подписывайтесь на канал", "amara.org", "dimatorzok")


def clean(ws):
    """Drop Whisper's well-known hallucinations on silence/music and endless repeats."""
    text = " ".join(w["w"].lower() for w in ws)
    if any(h in text for h in HALLUCINATIONS):
        keep, i = [], 0
        while i < len(ws):
            joined = " ".join(w["w"].lower() for w in ws[i:i + 6])
            if any(joined.startswith(h.split()[0]) and h in joined for h in HALLUCINATIONS):
                i += len(next(h for h in HALLUCINATIONS if h in joined).split())
                continue
            keep.append(ws[i])
            i += 1
        ws = keep
    out = []
    for w in ws:
        # the same word 4+ times in a row: keep 3
        if len(out) >= 3 and all(o["w"].lower() == w["w"].lower() for o in out[-3:]):
            continue
        out.append(w)
    return out
