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


def _env(x, win=0.02):
    k = max(1, int(win * SR))
    return np.sqrt(np.convolve(x ** 2, np.ones(k) / k, "same"))


def _fade(x, ms=12):
    k = min(len(x) // 2, int(ms / 1000 * SR))
    if k > 1:
        r = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
        x = x.copy()
        x[:k] *= r
        x[-k:] *= r[::-1]
    return x


def _trim(x, rel=0.012, pre=0.09, post=0.16):
    """Cut leading/trailing silence without clipping soft onsets (h, f, s) or word tails."""
    e = _env(x)
    idx = np.where(e > rel * (e.max() or 1))[0]
    if len(idx) == 0:
        return x
    a = max(0, idx[0] - int(pre * SR))
    b = min(len(x), idx[-1] + int(post * SR))
    return _fade(x[a:b], 15)


NARRATOR = {"voice": "am_michael*0.7+am_onyx*0.3", "speed": 1.04}  # deep, calm, adult


def _band(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="band", fs=SR, output="sos"), x)


def _tighten(x, max_gap=0.30, rel=0.015, xf=0.03):
    """Shorten only long pauses inside a line; splice with an equal-power crossfade (no clicks)."""
    e = _env(x, 0.03)
    quiet = e < rel * (e.max() or 1)
    n, keep, k = len(x), int(max_gap * SR), int(xf * SR)
    out = np.zeros(0)
    i = 0
    while i < n:
        j = i
        while j < n and quiet[j] == quiet[i]:
            j += 1
        seg = x[i:j]
        if quiet[i] and len(seg) > keep + 2 * k:
            h = keep // 2
            a_, b_ = seg[:h + k], seg[-(h + k):]
            r = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
            seg = np.concatenate([a_[:-k], a_[-k:] * r[::-1] + b_[:k] * r, b_[k:]])
        out = np.concatenate([out, seg])
        i = j
    return out


SUBS = [  # things Kokoro tends to mispronounce -> spoken form (captions keep the original text)
    # (A.M. / P.M. are left as written: Kokoro says them correctly - verified with tools/speech_check.py)
    (r"\b(\d+):00\b", r"\1 o'clock"), (r"\b(\d+):(\d\d)\b", r"\1 \2"),
    (r"(\d+)\s*km\b", r"\1 kilometers"), (r"(\d+)\s*×", r"\1 times"), (r"(\d+)K\b", r"\1 thousand"),
    (r"\bMrs\.", "Missus"), (r"\bMr\.", "Mister"), (r"\bDr\.", "Doctor"),
    (r"\.\.\.", ","), (r"…", ","), (r"\s+—\s+", ", "),
]


def speakable(text):
    import re as _re
    for a, b in SUBS:
        text = _re.sub(a, b, text)
    return text


def _polish(x):
    """Broadcast-style chain: rumble cut, warmth, presence, de-ess, soft compression, tiny room."""
    x = sosfilt(butter(2, 70, btype="high", fs=SR, output="sos"), x)
    x = x + 0.22 * _band(x, 110, 320)          # chest / warmth
    x = x + 0.12 * _band(x, 2500, 5000)        # presence, intelligibility
    # de-esser: duck the 5-9 kHz band when it gets hot
    ess = _band(x, 5000, 9000)
    e = np.convolve(np.abs(ess), np.ones(220) / 220, "same")
    red = np.clip((e - 0.04) / 0.06, 0, 1) * 0.35
    x = x - ess * red
    # soft-knee compression
    env = np.convolve(np.abs(x), np.ones(441) / 441, mode="same")
    thr = 0.16
    gain = np.where(env > thr, (thr + (env - thr) * 0.4) / np.maximum(env, 1e-6), 1.0)
    x = x * gain
    # very small room (early reflections) so it doesn't sound "dry robotic"
    room = np.zeros_like(x)
    for d, g in ((0.011, .10), (0.019, .07), (0.031, .05), (0.047, .03)):
        k = int(d * SR)
        room[k:] += x[:-k] * g
    x = x + sosfilt(butter(2, 3500, btype="low", fs=SR, output="sos"), room)
    return x / (np.max(np.abs(x)) or 1) * 0.89


def synth(text, voice, speed=1.04, lang="en-us", raw=False):
    os.makedirs(CACHE, exist_ok=True)
    text = speakable(text)
    key = hashlib.sha1(json.dumps([text, voice, speed, lang, 5, raw]).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, key + ".wav")
    if os.path.exists(path):
        x, _ = sf.read(path, dtype="float32")
        return x
    if "+" in voice or "*" in voice:  # blend: "am_michael*0.6+am_fenrir*0.4"
        eng = _engine()
        parts = [(p.split("*")[0], float(p.split("*")[1]) if "*" in p else 1.0) for p in voice.split("+")]
        tot = sum(w for _, w in parts)
        style = sum(eng.get_voice_style(n) * (w / tot) for n, w in parts)
        y, sr = eng.create(text, voice=style, speed=speed, lang=lang)
    else:
        y, sr = _engine().create(text, voice=voice, speed=speed, lang=lang)
    y = resample_poly(y.astype(np.float64), 147, 80) if sr == 24000 else y  # 24k -> 44.1k
    y = (y / (np.max(np.abs(y)) or 1) * .89 if raw else _polish(_tighten(_trim(y)))).astype(np.float32)
    sf.write(path, y, SR)
    return y


def _variants(v, speed):
    """Three 'takes' of the same voice: base, slightly slower+deeper, slightly faster+brighter."""
    m = re.match(r"^(\w+)\*([\d.]+)\+(\w+)\*([\d.]+)$", v)
    if m:
        a, wa, b, wb = m.group(1), float(m.group(2)), m.group(3), float(m.group(4))
        return [(v, speed), (f"{a}*{wa - .05:.2f}+{b}*{wb + .05:.2f}", speed * .97),
                (f"{a}*{wa + .05:.2f}+{b}*{wb - .05:.2f}", speed * 1.03)]
    return [(v, speed), (v, speed * .97), (v, speed * 1.03)]


def synth_best(text, v, speed):
    """Record 3 takes and keep the clearest one (offline recognizer + pitch-glitch + click check)."""
    key = hashlib.sha1(json.dumps(["best", speakable(text), v, speed, 1]).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, key + ".json")
    if os.path.exists(path):
        cv, cs = json.load(open(path))
        return synth(text, cv, cs)
    from factory import asr
    best = None
    for cv, cs in _variants(v, speed):
        y = synth(text, cv, cs)
        sc = asr.score(speakable(text), y)
        if best is None or sc < best[0] - 1e-6:
            best = (sc, cv, cs, y)
    os.makedirs(CACHE, exist_ok=True)
    json.dump([best[1], best[2]], open(path, "w"))
    return best[3]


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
