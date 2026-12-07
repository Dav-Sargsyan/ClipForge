"""The stream's sound: 16 kHz mono int16 raw PCM, read through a memory map (a 6-hour stream is 700 MB)."""
import subprocess

import numpy as np

from . import paths

SR = 16000


def load(pcm_path):
    return np.memmap(pcm_path, dtype=np.int16, mode="r")


def piece(pcm, start, end):
    """float32 samples of [start, end] seconds."""
    a, b = max(0, int(start * SR)), min(len(pcm), int(end * SR))
    return pcm[a:b].astype(np.float32) / 32768.0


def loudness(pcm, step=1.0):
    """RMS level in dB for every `step` seconds."""
    n = int(SR * step)
    count = len(pcm) // n
    out = np.empty(count, dtype=np.float32)
    chunk = 600  # seconds per pass, to keep memory small
    for i in range(0, count, chunk):
        j = min(count, i + chunk)
        x = pcm[i * n:j * n].astype(np.float32).reshape(j - i, n) / 32768.0
        out[i:j] = 10 * np.log10(np.mean(x * x, axis=1) + 1e-10)
    return out


def extract(video, start=None, duration=None, settings=None):
    """16 kHz mono float32 samples of a video file (optionally a part of it)."""
    cmd = [paths.ffmpeg(settings), "-v", "error", "-nostdin"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(video)]
    if duration is not None:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, creationflags=0x08000000).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _envelope(x, hop=160):
    """Loudness envelope at 100 per second (robust to codec differences)."""
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    e = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1) + 1e-9)
    e = np.log(e)
    return (e - e.mean()) / (e.std() + 1e-6)


def align(pcm, seg_audio, guess, search=8.0, probe=40.0):
    """Where (in stream seconds) does `seg_audio` start? Cross-correlates the loudness envelope of the
    first `probe` seconds of the piece with the stream around `guess`. Returns (start, confidence)."""
    seg = _envelope(seg_audio[:int(probe * SR)])
    lo = max(0.0, guess - search)
    ref = _envelope(piece(pcm, lo, guess + search + probe))
    if len(seg) < 200 or len(ref) <= len(seg):
        return guess, 0.0
    # normalized cross-correlation via FFT
    n = len(ref) + len(seg)
    size = 1 << (n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(ref, size) * np.conj(np.fft.rfft(seg, size)), size)[:len(ref) - len(seg) + 1]
    best = int(np.argmax(corr))
    conf = float(corr[best] / len(seg))
    return lo + best / 100.0, conf
