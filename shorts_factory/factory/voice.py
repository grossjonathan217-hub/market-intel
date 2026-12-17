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


_g2p = None
G2P = os.environ.get("SHORTS_G2P", "misaki")  # "misaki" (Kokoro's own pronunciation dictionary) or "espeak"


def _load_g2p():
    from misaki import en
    fb = None
    try:
        import espeakng_loader
        from phonemizer.backend.espeak.wrapper import EspeakWrapper
        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        from misaki import espeak
        fb = {b: espeak.EspeakFallback(british=b) for b in (False, True)}
    except Exception:
        pass
    return {b: en.G2P(trf=False, british=b, fallback=fb[b] if fb else None) for b in (False, True)}


def phonemes(text, british=False, tokens=False):
    """Kokoro was trained on misaki phonemes (gold+silver dictionary, stress, numbers) - much better
    pronunciation than the espeak path inside kokoro-onnx. Lexicon words get exact phonemes; unknown
    words fall back to espeak one word at a time. Returns None if misaki isn't installed."""
    global _g2p
    if G2P != "misaki":
        return None
    try:
        from factory import lexicon
        if _g2p is None:
            _g2p = _load_g2p()
        ph, toks = _g2p[british](lexicon.to_misaki(text, STORY_LEX))
        if tokens:
            return ph, toks
        return ph if ph and "❓" not in ph else None
    except Exception:
        return None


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


NARRATORS = {  # pick per story with "narrator": "<name>"; audition with tools/narrator_pick.py
    "warm": {"voice": "am_michael*0.6+am_onyx*0.25+bm_george*0.15", "speed": 1.0},
    "classic": {"voice": "am_michael*0.7+am_onyx*0.3", "speed": 1.04},
    "deep": {"voice": "am_michael*0.55+am_onyx*0.45", "speed": 0.98},
    "smooth": {"voice": "am_michael*0.5+am_eric*0.3+am_onyx*0.2", "speed": 1.0},
    "british": {"voice": "bm_george*0.7+bm_fable*0.3", "speed": 1.0},
}
NARRATOR = NARRATORS["warm"]  # deep, calm, adult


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


STORY_LEX = {}  # per-story lexicon, set by make_short from story["lexicon"]


def speakable(text):
    from factory import lexicon
    return lexicon.respell(text)


def _polish(x):
    """Broadcast-style chain: rumble cut, warmth, presence, de-ess, soft compression, tiny room."""
    x = sosfilt(butter(2, 70, btype="high", fs=SR, output="sos"), x)
    x = x + 0.28 * _band(x, 120, 350)          # chest / warmth
    x = x + 0.06 * _band(x, 2500, 5000)        # a little presence (more = edgy)
    x = sosfilt(butter(2, 11500, btype="low", fs=SR, output="sos"), x)  # silky top, no fizz
    # de-esser: duck the 5-9 kHz band when it gets hot
    ess = _band(x, 5000, 9000)
    e = np.convolve(np.abs(ess), np.ones(220) / 220, "same")
    red = np.clip((e - 0.035) / 0.06, 0, 1) * 0.5
    x = x - ess * red
    # soft-knee compression
    env = np.convolve(np.abs(x), np.ones(441) / 441, mode="same")
    thr = 0.16
    gain = np.where(env > thr, (thr + (env - thr) * 0.4) / np.maximum(env, 1e-6), 1.0)
    x = x * gain
    x = np.tanh(1.3 * x / (np.max(np.abs(x)) or 1)) / np.tanh(1.3)  # soft analog saturation = warmth
    # very small room (early reflections) so it doesn't sound "dry robotic"
    room = np.zeros_like(x)
    for d, g in ((0.011, .10), (0.019, .07), (0.031, .05), (0.047, .03)):
        k = int(d * SR)
        room[k:] += x[:-k] * g
    x = x + sosfilt(butter(2, 3500, btype="low", fs=SR, output="sos"), room)
    # faint short plate (0.4 s) so the voice sits "in a nice studio", not in a box
    n = int(0.4 * SR)
    ir = np.random.default_rng(3).standard_normal(n) * np.exp(-np.arange(n) / SR * 11)
    wet = np.convolve(x, ir, "full")[:len(x)]
    wet = sosfilt(butter(2, [300, 5000], btype="band", fs=SR, output="sos"), wet)
    x = x + wet / (np.max(np.abs(wet)) or 1) * np.max(np.abs(x)) * 0.05
    return x / (np.max(np.abs(x)) or 1) * 0.89


def synth(text, voice, speed=1.04, lang="en-us", raw=False):
    os.makedirs(CACHE, exist_ok=True)
    text = speakable(text)
    key = hashlib.sha1(json.dumps([text, voice, speed, lang, 7, raw, G2P, sorted(STORY_LEX.items())]).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, key + ".wav")
    if os.path.exists(path):
        x, _ = sf.read(path, dtype="float32")
        return x
    eng = _engine()
    if "+" in voice or "*" in voice:  # blend: "am_michael*0.6+am_fenrir*0.4"
        parts = [(p.split("*")[0], float(p.split("*")[1]) if "*" in p else 1.0) for p in voice.split("+")]
        tot = sum(w for _, w in parts)
        style = sum(eng.get_voice_style(n) * (w / tot) for n, w in parts)
    else:
        style = voice
    ph = phonemes(text, british=voice.startswith("b")) if lang.startswith("en") else None
    if ph:
        y, sr = eng.create(ph, voice=style, speed=speed, lang=lang, is_phonemes=True)
    else:
        y, sr = eng.create(text, voice=style, speed=speed, lang=lang)
    y = resample_poly(y.astype(np.float64), 147, 80) if sr == 24000 else y  # 24k -> 44.1k
    y = (y / (np.max(np.abs(y)) or 1) * .89 if raw else _polish(_tighten(_trim(y)))).astype(np.float32)
    sf.write(path, y, SR)
    return y


def _variants(v, speed):
    """Three 'takes' of the same voice: base, slightly slower+deeper, slightly faster+brighter."""
    parts = [(p.split("*")[0], float(p.split("*")[1])) for p in v.split("+")] if "*" in v else []
    if len(parts) >= 2:
        def shift(d):
            q = [list(x) for x in parts]; q[0][1] += d; q[1][1] -= d
            return "+".join(f"{n}*{w:.2f}" for n, w in q)
        return [(v, speed), (shift(-.05), speed * .97), (shift(.05), speed * 1.03)]
    return [(v, speed), (v, speed * .97), (v, speed * 1.03)]


def synth_best(text, v, speed):
    """Record 3 takes and keep the clearest one (offline recognizer + pitch-glitch + click check)."""
    key = hashlib.sha1(json.dumps(["best", speakable(text), v, speed, 2, G2P, sorted(STORY_LEX.items())]).encode()).hexdigest()[:16]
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


def breath(seed=0, dur=0.26):
    """A soft, natural in-breath (filtered noise with a slow swell), the tiny sound real narrators make
    before a longer sentence. Very quiet: it should be felt, not heard."""
    r = np.random.default_rng(100 + seed)
    n = int(SR * dur * (0.85 + 0.3 * r.random()))
    x = r.standard_normal(n)
    x = sosfilt(butter(2, [350, 2600], btype="band", fs=SR, output="sos"), x)
    f = 900 + 500 * r.random()
    x = x + 0.6 * sosfilt(butter(2, [f * .8, f * 1.25], btype="band", fs=SR, output="sos"), x)
    u = np.linspace(0, 1, n)
    env = np.sin(np.pi * u ** 0.7) ** 1.6
    x = x * env
    return (x / (np.max(np.abs(x)) or 1) * 0.05).astype(np.float32)

