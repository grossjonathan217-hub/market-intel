#!/usr/bin/env python3
"""Hear every narrator preset back to back, so you can pick one by ear (no tokens needed).

    python tools/narrator_pick.py            # -> output/audition/narrators.wav (+ one wav per preset)

Each sample starts with the preset announcing its own name ("Voice: warm."). Put the one you like
into a story as  "narrator": "warm"  (or change the default in factory/voice.py: NARRATOR).
Also prints clarity (lower = clearer) from the offline recognizer.
"""
import os
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from factory import voice, asr  # noqa: E402

TEXT = ("In this town, everybody goes out partying. Except me. "
        "Every Saturday, the whole town dances until sunrise. "
        "So Maya has an idea, and within ten minutes, the line wraps around the whole block.")
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output", "audition")
os.makedirs(out, exist_ok=True)
gap = np.zeros(int(voice.SR * .8), np.float32)
allw = []
for name, p in voice.NARRATORS.items():
    tag = voice.synth(f"Voice: {name}.", p["voice"], p["speed"])
    y = voice.synth(TEXT, p["voice"], p["speed"])
    sf.write(os.path.join(out, f"narrator_{name}.wav"), y, voice.SR)
    allw += [tag, gap[:len(gap) // 2], y, gap]
    print(f"{name:8s} clarity {asr.wer(voice.speakable(TEXT), asr.recognize(y)):.2f}  {p['voice']} @ {p['speed']}")
sf.write(os.path.join(out, "narrators.wav"), np.concatenate(allw), voice.SR)
print("->", os.path.join(out, "narrators.wav"))
