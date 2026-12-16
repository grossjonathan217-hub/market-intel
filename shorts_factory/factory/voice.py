"""Natural-sounding narration with Kokoro (local ONNX, no API, no tokens).

- Lines are synthesized one at a time and cached on disk by content hash.
- Leading/trailing silence is trimmed so pacing is tighter than a human read.
- Word timestamps are estimated from syllable counts inside the voiced region,
  which is plenty for 1-3 word TikTok captions.
"""
import hashlib
import json
import os
import re

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, butter, sosfilt

SR = 44100
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.path.join(ROOT, "models", "kokoro-v1.0.onnx")
VOICES = os.path.join(ROOT, "models", "voices-v1.0.bin")
CACHE = os.path.join(ROOT, "cache", "tts")
_kokoro = None


def _engine():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(MODEL, VOICES)
    return _kokoro


def _trim(x, thresh=0.012, pad=0.03):
    idx = np.where(np.abs(x) > thresh)[0]
    if len(idx) == 0:
        return x
    a = max(0, idx[0] - int(pad * SR))
    b = min(len(x), idx[-1] + int(pad * 2 * SR))
    return x[a:b]


def _polish(x):
    """Light 'studio' chain: rumble cut, a touch of presence, soft compression."""
    x = sosfilt(butter(2, 75, btype="high", fs=SR, output="sos"), x)
    pres = sosfilt(butter(2, [2500, 6000], btype="band", fs=SR, output="sos"), x)
    x = x + 0.18 * pres
    # soft-knee compression via smoothed envelope
    env = np.abs(x)
    k = int(SR * 0.01)
    env = np.convolve(env, np.ones(k) / k, mode="same")
    thr = 0.18
    gain = np.where(env > thr, (thr + (env - thr) * 0.45) / np.maximum(env, 1e-6), 1.0)
    x = x * gain
    return x / (np.max(np.abs(x)) or 1) * 0.89


def synth(text, voice, speed=1.06, lang="en-us"):
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(json.dumps([text, voice, speed, lang, 3]).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, key + ".wav")
    if os.path.exists(path):
        x, _ = sf.read(path, dtype="float32")
        return x
    if "+" in voice:  # blend two voices, e.g. "af_heart+af_bella"
        a, b = voice.split("+")
        eng = _engine()
        style = (eng.get_voice_style(a) + eng.get_voice_style(b)) / 2
        y, sr = eng.create(text, voice=style, speed=speed, lang=lang)
    else:
        y, sr = _engine().create(text, voice=voice, speed=speed, lang=lang)
    y = resample_poly(y.astype(np.float64), 147, 80) if sr == 24000 else y  # 24k -> 44.1k
    y = _polish(_trim(y)).astype(np.float32)
    sf.write(path, y, SR)
    return y


def crowd_chant(text, voices, speed=1.0):
    """Layer several voices with tiny offsets -> group chant ("Huss! Huss! Huss!")."""
    layers = []
    for i, v in enumerate(voices):
        y = synth(text, v, speed=speed * (1 + 0.02 * (i - len(voices) / 2)))
        off = np.zeros(int(SR * 0.012 * i))
        layers.append(np.concatenate([off, y]))
    n = max(len(l) for l in layers)
    out = sum(np.pad(l, (0, n - len(l))) for l in layers)
    return (out / (np.max(np.abs(out)) or 1) * 0.85).astype(np.float32)


def _syllables(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 1 if re.search(r"\d", word) else 0.5
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups)
    if w.endswith("e") and n > 1 and not w.endswith("le"):
        n -= 1
    return max(1, n)


def word_timings(text, audio, offset):
    """Return [(word, start_s, end_s)] for display words in `text`."""
    words = text.split()
    idx = np.where(np.abs(audio) > 0.03)[0]
    a = idx[0] / SR if len(idx) else 0
    b = idx[-1] / SR if len(idx) else len(audio) / SR
    weights = []
    for w in words:
        wt = _syllables(w) + 0.35
        if re.search(r"[,;:]$", w):
            wt += 0.9  # comma pause
        elif re.search(r"[.!?]$", w) or w.endswith("..."):
            wt += 1.4  # sentence pause
        weights.append(wt)
    tot = sum(weights)
    out, t = [], a
    for w, wt in zip(words, weights):
        d = (b - a) * wt / tot
        out.append((w, offset + t, offset + t + d))
        t += d
    return out
