#!/usr/bin/env python3
"""Audition narrator voices: renders one sample per voice/blend + objective stats.

    python tools/voice_audition.py                      # all male voices + blends
    python tools/voice_audition.py am_michael "am_michael*0.6+am_fenrir*0.4"

Writes output/audition/<voice>.wav and output/audition/all.wav (every voice in a row,
separated by a ding), and prints: median pitch (Hz, lower = deeper), pitch movement
(semitones, ~2.5-4 = lively but calm), pause ratio (lower = more fluent), words/sec.
"""
import os
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from factory import voice, sfx  # noqa: E402

SAMPLE = ("In this town, everybody goes out partying. Except me. "
          "Every Saturday, the whole town dances until sunrise, but every single kitchen closes at midnight. "
          "So Maya has an idea. And within ten minutes, the line wraps around the whole block.")
DEFAULT = ["am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx", "am_adam",
           "bm_george", "bm_fable", "bm_lewis", "bm_daniel",
           "am_michael*0.6+am_fenrir*0.4", "am_michael*0.5+bm_george*0.5", "am_fenrir*0.5+am_onyx*0.5",
           "am_michael*0.7+am_onyx*0.3"]


def f0_track(x, sr=voice.SR):
    frame, hop = 2048, 512
    f0 = []
    for i in range(0, len(x) - frame, hop):
        seg = x[i:i + frame] * np.hanning(frame)
        if np.sqrt(np.mean(seg ** 2)) < 0.02:
            continue
        ac = np.correlate(seg, seg, "full")[frame - 1:]
        lo, hi = int(sr / 300), int(sr / 60)
        k = lo + np.argmax(ac[lo:hi])
        if ac[k] > 0.35 * ac[0]:
            f0.append(sr / k)
    return np.array(f0)


def stats(x):
    f0 = f0_track(x)
    st = 12 * np.log2(f0 / np.median(f0))
    env = np.convolve(np.abs(x), np.ones(441) / 441, "same")
    pause = float(np.mean(env < 0.01))
    return np.median(f0), float(np.std(st)), pause, len(SAMPLE.split()) / (len(x) / voice.SR)


def main():
    voices = sys.argv[1:] or DEFAULT
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output", "audition")
    os.makedirs(out, exist_ok=True)
    allp = []
    print(f"{'voice':34s} pitch  movement  pauses  words/s")
    for v in voices:
        y = voice.synth(SAMPLE, v, speed=1.0)
        sf.write(os.path.join(out, v.replace("*", "x").replace("+", "_") + ".wav"), y, voice.SR)
        p, mv, pa, wps = stats(y)
        print(f"{v:34s} {p:5.0f}Hz  {mv:5.2f}st   {pa:5.2f}   {wps:4.2f}")
        allp += [y, np.zeros(int(.3 * voice.SR)), sfx.get("ding") * .2, np.zeros(int(.4 * voice.SR))]
    sf.write(os.path.join(out, "all.wav"), np.concatenate(allp).astype(np.float32), voice.SR)
    print("listen:", os.path.join(out, "all.wav"))


if __name__ == "__main__":
    main()
