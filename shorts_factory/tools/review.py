#!/usr/bin/env python3
"""Critic for a finished short: scores voice, sound, pacing and picture, and lists what to improve.
No tokens: everything is measured offline. Run it after rendering:

    python tools/review.py stories/06_the_clumsy_dancer.json          # uses output/<id>.mp4
    python tools/review.py stories/06_*.json --fast                    # skip per-line speech recognition

Prints a score out of 100 and a short IMPROVE list (each item says where and what to change).
Writes output/<id>_review.json for tools/agents.
"""
import json
import os
import re
import subprocess
import sys

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
args = sys.argv[1:]
sys.argv = sys.argv[:1]
import make_short as m  # noqa: E402
from factory import voice, asr  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "tools"))
import qc  # noqa: E402

rms = lambda a: 20 * np.log10(np.sqrt(np.mean(np.square(a))) + 1e-9)  # noqa: E731
nz = lambda y: (y / (np.max(np.abs(y)) + 1e-9) * .89).astype(np.float32)  # noqa: E731


def review(path):
    st = json.load(open(path))
    sid = os.path.splitext(os.path.basename(path))[0]
    mp4 = os.path.join(m.OUT, sid + ".mp4")
    tl = m.build_timeline(st)
    issues, score = [], 100.0

    def flag(pts, where, msg):
        nonlocal score
        score -= pts
        issues.append((pts, where, msg))

    # ---------- file / loudness / frozen frames ----------
    dur, w, h, has_a = qc.probe(mp4)
    lufs, tp = qc.loudness(mp4)
    if (w, h) != (1080, 1920): flag(15, "video", f"size {w}x{h}, want 1080x1920")
    if dur < 61: flag(10, "story", f"only {dur:.0f}s, want >60s (add a line to the longest beat)")
    if dur > 95: flag(4, "story", f"{dur:.0f}s is long for shorts; cut a line")
    if lufs is None or abs(lufs + 14) > 1.5: flag(6, "audio", f"loudness {lufs} LUFS, want -14")
    fr = qc.frames(mp4)
    still = np.mean(np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2)) < .6) if len(fr) > 2 else 0
    if still > .05: flag(6, "video", f"{still:.0%} of half-seconds look frozen")

    # ---------- audio: voice vs music/sfx balance, clarity ----------
    wav = os.path.join(m.OUT, sid + ".wav")
    if not os.path.exists(wav):  # the renderer cleans it up: take the audio from the mp4
        wav = os.path.join(m.OUT, sid + "_review.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-ac", "1", "-ar", str(m.SR), wav], check=True)
    x, sr = sf.read(wav)
    x = x.mean(1) if x.ndim > 1 else x
    if sr != m.SR: x = resample_poly(x, m.SR, sr)
    v = tl["voice"][:len(x)]; x = x[:len(v)]
    sp = np.abs(v) > .02
    g = float(np.dot(x[sp], v[sp]) / (np.dot(v[sp], v[sp]) + 1e-9))
    bed = x - g * v
    bal = rms(bed[sp]) - rms(g * v[sp])
    bed_free = rms(bed[~sp]) - rms(g * v[sp])
    if bal < -24: flag(6, "music", f"music/sfx {bal:.0f} dB under the voice: barely audible (raise music level_db / duck_db)")
    if bal > -9: flag(8, "music", f"music/sfx only {-bal:.0f} dB under the voice: voice gets masked (lower duck_db)")
    gaps, run = [], 0
    for k in range(int(tl["lines"][0]["start"] * m.SR), int(tl["lines"][-1]["end"] * m.SR), 2205):
        run = run + .05 if not sp[k:k + 2205].any() else 0
        if run > .75: gaps.append(k / m.SR); run = -99
    if gaps: flag(2 * len(gaps), "pacing", f"dead air > 0.75 s at {', '.join(f'{t:.1f}s' for t in gaps[:4])}")

    per_line = []
    if "--fast" not in args:
        for i, ln in enumerate(tl["lines"]):
            if ln["who"] == "crowd": continue
            a, b = int(ln["start"] * m.SR), int(ln["end"] * m.SR)
            ref = ln["text"] if st.get("voice_engine") == "eleven" else voice.speakable(ln["text"])
            e_v = asr.wer(ref, asr.recognize(nz(v[a:b])))
            e_m = asr.wer(ref, asr.recognize(nz(x[a:b])))
            gl = asr.pitch_glitches(v[a:b])
            per_line.append(dict(i=i, t=round(ln["start"], 1), voice_wer=round(e_v, 2), mix_wer=round(e_m, 2), glitches=gl, text=ln["text"]))
            if e_v > .5: flag(3, f"line @{ln['start']:.1f}s", f"unclear even without music (wer {e_v:.2f}): rewrite simpler or add \"say\": {ln['text']!r}")
            elif e_m - e_v > .35: flag(2, f"line @{ln['start']:.1f}s", f"music/sfx masks this line (wer {e_v:.2f} -> {e_m:.2f}); move or soften the effect here")
            if gl >= 6: flag(2, f"line @{ln['start']:.1f}s", f"{gl} pitch wobbles; rephrase or split the sentence")
        cv = np.mean([p["voice_wer"] for p in per_line]); cm = np.mean([p["mix_wer"] for p in per_line])
    else:
        cv = cm = None

    # pronunciation dictionary check
    el = st.get("voice_engine") == "eleven"  # ElevenLabs reads names and times itself; the recognizer above is the check
    r = subprocess.run([sys.executable, "tools/pron_check.py", path] if not el else ["true"], capture_output=True, text=True)
    pr = [l.strip() for l in r.stdout.splitlines() if re.search(r"GUESS|CAPS|DIGIT|CHOPPY", l)]
    for l in pr:
        flag(1 if "GUESS" in l else 2, "pronunciation", l)

    # ---------- pacing / story structure ----------
    for b in tl["beats"]:
        d = b["end"] - b["start"]
        if d > (18 if st.get("concept") else 13.5): flag(3, f"beat {b['index']} {b.get('label','')}", f"{d:.1f}s without new info (split it or cut a line)")
        if d < (3 if st.get("concept") else 5) and b["index"] < len(tl["beats"]) - 1: flag(2, f"beat {b['index']} {b.get('label','')}", f"only {d:.1f}s, feels rushed")
        words = sum(len(l["text"].split()) for l in tl["lines"] if b["start"] <= l["start"] < b["end"])
        wps = words / max(d, .1)
        if wps > (3.8 if el else 3.4): flag(2, f"beat {b['index']}", f"{wps:.1f} words/s: too fast to follow")
    if tl["lines"][0]["end"] > 3.2: flag(4, "hook", f"first line ends at {tl['lines'][0]['end']:.1f}s; hook should land < 3 s")
    shots = [c["end"] - c["start"] for c in tl["cuts"]] if tl["cuts"] and "end" in tl["cuts"][0] else []
    if shots:
        long_ = [s for s in shots if s > 2.6]
        if len(long_) > 3: flag(3, "editing", f"{len(long_)} shots longer than 2.6 s")
    if len(st["cast"]) < 3: flag(5, "story", "fewer than 3 characters")
    if not any(b.get("energy") == "happy" for b in st["beats"]) and st.get("part", 2) == st.get("parts", 2):  # part 1 = cliffhanger flag(8, "story", "no happy ending beat")

    # ---------- picture follows script ----------
    vis = tl["vis"]
    shown = 0; narr = [l for l in tl["lines"] if l["who"] == "narrator"]
    for l in narr:
        hit = any(l["start"] - .3 <= s["t"] <= l["end"] for s in vis["stickers"]) or \
              any(a["start"] < l["end"] and a["end"] > l["start"] for a in vis["actions"]) or \
              any(l["start"] <= i["start"] <= l["end"] for i in vis["inserts"])
        shown += bool(hit or l.get("shots"))
    cover = shown / max(1, len(narr))
    if cover < .7: flag(4, "picture", f"only {cover:.0%} of narrator lines show what is said (use action words: dances, sleeps, line, eats...)")

    score = max(0, round(score))
    rep = dict(id=sid, score=score, duration=round(dur, 1), lufs=lufs, music_vs_voice_db=round(bal, 1),
               music_in_gaps_db=round(bed_free, 1), clarity_voice=cv and round(cv, 3), clarity_mix=cm and round(cm, 3),
               picture_coverage=round(cover, 2), issues=[dict(points=p, where=w, fix=t) for p, w, t in sorted(issues, reverse=True)],
               lines=per_line)
    json.dump(rep, open(os.path.join(m.OUT, sid + "_review.json"), "w"), indent=1)
    print(f"== {sid}: {score}/100  ({dur:.0f}s, {lufs} LUFS, music {bal:+.0f} dB under voice, "
          f"clarity voice {cv if cv is None else round(cv, 2)} / mix {cm if cm is None else round(cm, 2)}, picture {cover:.0%})")
    for p, w, t in sorted(issues, reverse=True)[:12]:
        print(f"  -{p:<2} {w}: {t}")
    if not issues: print("  nothing to improve found")
    return score


for p in [a for a in args if a.endswith(".json")]:
    review(p)
