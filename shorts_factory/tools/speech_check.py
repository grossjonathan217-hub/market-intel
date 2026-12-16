#!/usr/bin/env python3
"""Pronunciation / smoothness check of the narrator (offline, no tokens).

    python tools/speech_check.py stories/*.json            # check every line, list the worst
    python tools/speech_check.py --compare stories/*.json  # compare voice settings

Per line:
  wer    word error rate of an offline recognizer (pocketsphinx) vs the script: higher = less clear
         (the recognizer itself is weak, so compare settings and look at outliers, not absolute values)
  clicks sample discontinuities (splices / glitches)
  onset  how abruptly the line starts (cut-off first sound if > 0.35)
"""
import json
import os
import re
import sys

import numpy as np
from scipy.signal import resample_poly

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from factory import voice  # noqa: E402

_dec = None


def recognize(y):
    global _dec
    from pocketsphinx import Decoder
    if _dec is None:
        _dec = Decoder(samprate=16000, loglevel="FATAL")
    x = resample_poly(y.astype(np.float64), 160, 441)
    pcm = (np.clip(x / (np.max(np.abs(x)) or 1) * .8, -1, 1) * 32767).astype(np.int16).tobytes()
    _dec.start_utt()
    _dec.process_raw(pcm, full_utt=True)
    _dec.end_utt()
    h = _dec.hyp()
    return h.hypstr if h else ""


NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine", "10": "ten", "58": "fifty eight", "11": "eleven", "500": "five hundred"}


def words(t):
    t = voice.speakable(t).lower()
    t = re.sub(r"\d+", lambda m: NUM.get(m.group(), m.group()), t)
    return re.findall(r"[a-z']+", t)


def wer(ref, hyp):
    r, h = words(ref), hyp.lower().split()
    d = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        prev, d[0] = d.copy(), i
        for j in range(1, len(h) + 1):
            d[j] = min(prev[j] + 1, d[j - 1] + 1, prev[j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(h)] / max(1, len(r))


def clicks(y):
    dd = np.abs(np.diff(y))
    loc = np.convolve(dd, np.ones(441) / 441, "same") + 1e-4
    return int(np.sum(dd > 12 * loc + 0.05))


def onset(y):
    e = np.sqrt(np.convolve(y ** 2, np.ones(220) / 220, "same"))
    return float(e[: int(.012 * voice.SR)].max() / (e.max() or 1))


def lines_of(paths):
    for p in paths:
        s = json.load(open(p))
        for b in s["beats"]:
            for ln in b["lines"]:
                if ln.get("who") != "crowd":
                    yield os.path.basename(p), ln["text"]


def measure(text, v, speed, raw=False):
    y = voice.synth(text, v, speed=speed, raw=raw)
    return wer(text, recognize(y)), clicks(y), onset(y)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    L = list(lines_of(args))
    if "--compare" in sys.argv:
        nv = voice.NARRATOR["voice"]
        configs = [("raw kokoro (no processing)", nv, voice.NARRATOR["speed"], True),
                   ("current chain", nv, voice.NARRATOR["speed"], False),
                   ("current chain @1.11 speed", nv, 1.11, False),
                   ("pure am_michael", "am_michael", voice.NARRATOR["speed"], False),
                   ("michael .8 + onyx .2", "am_michael*0.8+am_onyx*0.2", voice.NARRATOR["speed"], False)]
        print(f"{'setting':30s}  WER   clicks/line  abrupt starts")
        for name, v, sp, raw in configs:
            m = np.array([measure(t, v, sp, raw) for _, t in L])
            print(f"{name:30s}  {m[:, 0].mean():.3f}  {m[:, 1].mean():6.2f}      {int((m[:, 2] > .35).sum())}/{len(L)}")
        return
    rows = []
    for f, t in L:
        w, c, o = measure(t, voice.NARRATOR["voice"], voice.NARRATOR["speed"])
        rows.append((w, c, o, f, t))
    rows.sort(reverse=True)
    print(f"{len(rows)} lines  mean WER {np.mean([r[0] for r in rows]):.3f}  clicks {sum(r[1] for r in rows)}  "
          f"abrupt starts {sum(r[2] > .35 for r in rows)}")
    print("least clear lines (rewrite or simplify if a word is unusual):")
    for w, c, o, f, t in rows[:8]:
        print(f"  wer {w:.2f} clicks {c} onset {o:.2f}  {f}: {t[:80]}")


if __name__ == "__main__":
    main()
