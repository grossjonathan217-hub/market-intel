"""Offline listening helpers: what a listener would understand (Parakeet; pocketsphinx as fallback), pitch glitches, clicks."""
import os
import re

import numpy as np
from scipy.signal import resample_poly

SR = 44100
_dec = None
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "58": "fifty eight", "500": "five hundred"}


_pk = None
PK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "parakeet")


def parakeet(y, threads=3):
    """Accurate recognizer (~20x faster than real time). Returns (text, [(word, start_seconds)]) or None if not installed."""
    global _pk
    if _pk is None:
        try:
            import sherpa_onnx
            f = lambda n: os.path.join(PK, n)  # noqa: E731
            _pk = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=f("encoder.int8.onnx"), decoder=f("decoder.int8.onnx"), joiner=f("joiner.int8.onnx"),
                tokens=f("tokens.txt"), num_threads=threads, model_type="nemo_transducer") if os.path.exists(f("tokens.txt")) else False
        except ImportError:
            _pk = False
    if not _pk:
        return None
    st = _pk.create_stream()
    st.accept_waveform(16000, resample_poly(np.asarray(y, np.float64), 160, 441).astype(np.float32))
    _pk.decode_stream(st)
    ws = []
    for tok, t in zip(st.result.tokens, st.result.timestamps):
        if tok.startswith(" ") or not ws:
            ws.append([tok.strip(), t])
        else:
            ws[-1][0] += tok
    return st.result.text, [tuple(w) for w in ws]


def recognize(y):
    global _dec
    r = parakeet(y)
    if r:
        return r[0]
    from pocketsphinx import Decoder
    if _dec is None:
        _dec = Decoder(samprate=16000, loglevel="FATAL")
    x = resample_poly(np.asarray(y, np.float64), 160, 441)
    pcm = (np.clip(x / (np.max(np.abs(x)) or 1) * .8, -1, 1) * 32767).astype(np.int16).tobytes()
    _dec.start_utt()
    _dec.process_raw(pcm, full_utt=True)
    _dec.end_utt()
    h = _dec.hyp()
    return h.hypstr if h else ""


def _spell(m):
    from num2words import num2words
    return " " + " ".join(num2words(int(x)) for x in re.split(r"[.:]", m.group()) if x).replace("-", " ") + " "


def words(t):
    t = re.sub(r"\b([ap])\.?\s?m\b\.?", r"\1m", t.lower())
    try:
        t = re.sub(r"\d+(?:[.:]\d+)?", _spell, t).replace("-", " ")
    except ImportError:
        pass
    t = re.sub(r"\d+", lambda m: NUM.get(m.group(), m.group()), t.lower())
    return re.findall(r"[a-z']+", t)


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        prev, d[0] = d.copy(), i
        for j in range(1, len(h) + 1):
            d[j] = min(prev[j] + 1, d[j - 1] + 1, prev[j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(h)] / max(1, len(r))


def f0_track(x):
    frame, hop, out = 2048, 512, []
    for i in range(0, len(x) - frame, hop):
        seg = x[i:i + frame] * np.hanning(frame)
        if np.sqrt(np.mean(seg ** 2)) < 0.02:
            out.append(0.0)
            continue
        ac = np.correlate(seg, seg, "full")[frame - 1:]
        lo, hi = int(SR / 300), int(SR / 60)
        k = lo + np.argmax(ac[lo:hi])
        out.append(SR / k if ac[k] > 0.35 * ac[0] else 0.0)
    return np.array(out)


def pitch_glitches(x):
    """Sudden pitch jumps (> ~5 semitones between neighbouring voiced frames) = warble/crack."""
    from scipy.signal import medfilt
    f = medfilt(f0_track(x), 5)  # single-frame octave flips are tracker errors, not something you hear
    v = (f[1:] > 0) & (f[:-1] > 0)
    r = np.abs(np.log2(np.where(v, f[1:], 1) / np.where(v, f[:-1], 1))) * 12
    return int(np.sum(r[v] > 5))


def clicks(y):
    dd = np.abs(np.diff(y))
    loc = np.convolve(dd, np.ones(441) / 441, "same") + 1e-4
    return int(np.sum(dd > 12 * loc + 0.05))


def score(text, y):
    """Lower is better."""
    return wer(text, recognize(y)) + 0.04 * pitch_glitches(y) + 0.1 * clicks(y)
