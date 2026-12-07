"""What is heard, second by second: laughter, screams, gunshots, cheering, music, speech.

Audio Spectrogram Transformer trained on AudioSet (527 sound classes), run over the whole stream in
10-second windows with a 5-second step. On a GTX 1650 a 2-hour stream takes about a minute."""
import numpy as np

from . import audio, paths
from .log import log

GROUPS = {
    "laugh": ["Laughter", "Giggle", "Belly laugh", "Chuckle, chortle", "Snicker", "Baby laughter"],
    "scream": ["Screaming", "Shout", "Yell", "Whoop", "Gasp", "Battle cry", "Children shouting"],
    "gun": ["Gunshot, gunfire", "Machine gun", "Explosion", "Artillery fire", "Cap gun", "Fusillade", "Boom"],
    "hype": ["Cheering", "Applause", "Crowd", "Clapping"],
    "music": ["Music", "Musical instrument", "Pop music", "Electronic music", "Song", "Jingle (music)"],
    "speech": ["Speech", "Male speech, man speaking", "Female speech, woman speaking", "Conversation"],
}
HF_NAME = "MIT/ast-finetuned-audioset-10-10-0.4593"
WIN, HOP = 10.0, 10.0


def _fast_fp16(torch):
    """float16 only pays off with tensor cores (RTX, compute 7.0+ except GTX 16xx); on a GTX 1650 it is 3x
    slower than float32."""
    try:
        name = torch.cuda.get_device_name(0)
        major, _ = torch.cuda.get_device_capability(0)
        return major >= 7 and "GTX" not in name.upper()
    except Exception:
        return False


def analyze(pcm, settings=None, progress=None, cancel=None, batch=8, loud=None):
    """{group: np.array per second (max probability of the group's classes)}.
    `loud`: per-second dB; windows quieter than the stream's usual level are skipped (nothing to hear)."""
    import torch
    from transformers import ASTFeatureExtractor, ASTForAudioClassification

    src = paths.model_dir("ast", settings) or HF_NAME
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" and _fast_fp16(torch) else torch.float32
    fe = ASTFeatureExtractor.from_pretrained(str(src))
    model = ASTForAudioClassification.from_pretrained(str(src), dtype=dtype,
                                                      attn_implementation="sdpa").to(device).eval()
    labels = model.config.id2label
    idx = {g: [i for i, name in labels.items() if name in names] for g, names in GROUPS.items()}

    total = len(pcm) / audio.SR
    seconds = int(total)
    starts = np.arange(0, max(total - 1.0, 1.0), HOP)
    if loud is not None and len(loud) > 60:
        floor = np.percentile(loud, 15) - 3
        starts = np.array([s for s in starts if loud[int(s):int(s + WIN)].max(initial=-200) > floor])
    probs = {g: np.zeros(seconds + 1, dtype=np.float32) for g in GROUPS}
    log(f"sound events: {len(starts)} windows on {device} {dtype}")
    try:
        for b in range(0, len(starts), batch):
            if cancel is not None and cancel.is_set():
                from .sources import Cancelled
                raise Cancelled()
            chunk = starts[b:b + batch]
            waves = [audio.piece(pcm, s, s + WIN) for s in chunk]
            waves = [w if len(w) > 1600 else np.zeros(1600, np.float32) for w in waves]
            feats = fe(waves, sampling_rate=audio.SR, return_tensors="pt")["input_values"].to(device, dtype)
            with torch.inference_mode():
                p = torch.sigmoid(model(input_values=feats).logits.float()).cpu().numpy()
            for k, s in enumerate(chunk):
                a, z = int(s), min(seconds, int(s + WIN))
                for g, ids in idx.items():
                    v = p[k, ids].max() if ids else 0.0
                    np.maximum(probs[g][a:z], v, out=probs[g][a:z])
            if progress:
                progress(min(1.0, (b + batch) / len(starts)))
    finally:
        del model
        if device == "cuda":
            torch.cuda.empty_cache()
    return probs
