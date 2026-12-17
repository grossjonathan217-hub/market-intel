"""Procedural background beat that follows the story's energy.

sections: list of (start_s, end_s, energy) with energy in {"low","mid","high","happy"}.
"low"   -> filtered pad + soft pluck, no drums (problem / sad moments)
"mid"   -> pad + pluck + hats + soft kick
"high"  -> full beat (hook, plan)
"happy" -> full beat, major progression, extra sparkle melody (ending)
"""
import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7,
        "G#": 8, "A": 9, "A#": 10, "B": 11}
MINOR_PROG = [(0, "m"), (8, "M"), (3, "M"), (10, "M")]   # i  VI  III VII
MAJOR_PROG = [(0, "M"), (7, "M"), (9, "m"), (5, "M")]    # I  V   vi  IV


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _lp(x, f):
    return sosfilt(butter(2, f, btype="low", fs=SR, output="sos"), x)


def _hp(x, f):
    return sosfilt(butter(2, f, btype="high", fs=SR, output="sos"), x)


def _kick():
    t = np.arange(int(SR * .35)) / SR
    f = 45 + 110 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def _clap(rng):
    n = int(SR * .18)
    x = _hp(rng.standard_normal(n), 1200) * np.exp(-np.arange(n) / SR * 22)
    return x * .6


def _hat(rng, open_=False):
    n = int(SR * (.18 if open_ else .05))
    return _hp(rng.standard_normal(n), 7000) * np.exp(-np.arange(n) / SR * (14 if open_ else 70)) * .35


def _pluck(f, dur):
    t = np.arange(int(SR * dur)) / SR
    x = (np.sin(2 * np.pi * f * t) + .35 * np.sin(2 * np.pi * 2 * f * t) + .12 * np.sin(2 * np.pi * 3 * f * t))
    return x * np.exp(-t * 5.5) * np.minimum(1, t * 400)


def _pad(freqs, dur):
    t = np.arange(int(SR * dur)) / SR
    x = np.zeros_like(t)
    for f in freqs:
        for det in (-0.12, 0.12):
            ph = 2 * np.pi * f * (1 + det / 100) * t
            x += 2 * ((ph / (2 * np.pi)) % 1.0) - 1
    x = _lp(x, 1100) / (len(freqs) * 2)
    fade = np.minimum(1, np.minimum(t / .25, (dur - t) / .25))
    return x * fade


def _sub(f, dur):
    t = np.arange(int(SR * dur)) / SR
    return np.sin(2 * np.pi * f * t) * np.minimum(1, np.minimum(t / .01, (dur - t) / .05))


def _add(buf, x, i):
    if i >= len(buf):
        return
    j = min(len(buf), i + len(x))
    buf[i:j] += x[: j - i]


def _lead(f, dur):
    t = np.arange(int(SR * dur)) / SR
    ph = 2 * np.pi * f * t * (1 + .003 * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, t * 4))  # gentle vibrato
    x = np.tanh(2.2 * np.sin(ph)) + .25 * np.sin(2 * ph)  # rounded square: playful game tone
    env = np.minimum(1, t * 250) * np.exp(-t * 2.2) * np.minimum(1, (dur - t) / .03)
    return _lp(x * env, 3200)


def _bell(f, dur):
    t = np.arange(int(SR * dur)) / SR
    x = np.sin(2 * np.pi * f * t + 1.8 * np.sin(2 * np.pi * f * 3.5 * t) * np.exp(-t * 6))
    return x * np.exp(-t * 2.5) * np.minimum(1, t * 300)


def _motif(rng):
    """Two bars of rhythm + chord degrees (0-2 chord tones, 3+ an octave up): short, singable, repeats."""
    rhythms = [[0, .75, 1.5, 2, 3], [0, .5, 1, 2.5, 3, 3.5], [0, 1, 1.5, 2, 2.75], [.5, 1, 2, 2.5, 3.5]]
    bars = []
    for b in range(2):
        rh = rhythms[rng.integers(len(rhythms))]
        notes = []
        for k, pos in enumerate(rh):
            nxt = rh[k + 1] if k + 1 < len(rh) else 4
            notes.append((pos, int(rng.integers(0, 5)), min(.9, nxt - pos) * .9))
        bars.append(notes)
    bars[1] = bars[1][:-1] + [(bars[1][-1][0], 0, bars[1][-1][2])]  # resolve to the root
    return bars


def _verb(x):
    ir_n = int(SR * 1.2)
    ir = np.random.default_rng(5).standard_normal(ir_n) * np.exp(-np.arange(ir_n) / SR * 4.5)
    from scipy.signal import fftconvolve
    w = fftconvolve(x, ir)[:len(x)]
    w = sosfilt(butter(2, [250, 6000], btype="band", fs=SR, output="sos"), w)
    return w / (np.max(np.abs(w)) or 1) * (np.max(np.abs(x)) or 1)


def generate(total_s, sections, bpm=98, key="A", seed=1):
    rng = np.random.default_rng(seed)
    n = int(SR * (total_s + 1))
    drums, bass, harm, lead, melody, kick_marks = (np.zeros(n) for _ in range(6))
    motifs = {}
    beat = 60.0 / bpm
    bar = beat * 4
    root = 45 + NOTE[key]  # A2-ish
    kick, clap = _kick(), _clap(rng)

    def energy_at(t):
        for s, e, en in sections:
            if s <= t < e:
                return en
        return sections[-1][2] if sections else "mid"

    t = 0.0
    bar_i = 0
    while t < total_s + bar:
        en = energy_at(t)
        prog = MAJOR_PROG if en == "happy" else MINOR_PROG
        deg, qual = prog[bar_i % 4]
        r = root + deg
        chord = [r + 12, r + 12 + (4 if qual == "M" else 3), r + 19, r + 12 + (11 if qual == "M" and en == "happy" else 10)]
        i0 = int(t * SR)
        _add(harm, _pad([_hz(m + 12) for m in chord], bar) * (.55 if en == "low" else .4), i0)
        # catchy lead: a 2-bar motif per section, notes from the chord / pentatonic, square-ish game tone
        if en != "low":
            mot = motifs.setdefault((en, bar_i // 2 % 2), _motif(rng))
            for k, (pos, deg_, ln_) in enumerate(mot[bar_i % 2]):
                pitch = chord[deg_ % 3] + 24 + (12 if deg_ >= 3 else 0)
                _add(melody, _lead(_hz(pitch), ln_ * beat) * (.5 if en == "mid" else .7), int((t + pos * beat) * SR))
        else:
            if bar_i % 2 == 0:
                _add(melody, _bell(_hz(chord[2] + 24), bar) * .35, int((t + beat) * SR))
        # pluck arpeggio, 8ths
        pattern = [0, 1, 2, 1, 2, 0, 1, 2] if en != "low" else [0, 2, 1, 2]
        step = bar / len(pattern)
        for k, p in enumerate(pattern):
            amp = .32 if en != "low" else .22
            _add(lead, _pluck(_hz(chord[p] + 12), step * 1.6) * amp, int((t + k * step) * SR))
        if en == "happy":
            for k in range(4):
                _add(lead, _pluck(_hz(chord[(k + bar_i) % 3] + 24), beat) * .14,
                     int((t + k * beat + beat / 2) * SR))
        if en != "low":
            _add(bass, _sub(_hz(r), bar * .48) * .7, i0)
            _add(bass, _sub(_hz(r), bar * .2) * .6, int((t + beat * 2.5) * SR))
            _add(bass, _sub(_hz(r + (7 if bar_i % 2 else 0)), bar * .2) * .5, int((t + beat * 3) * SR))
            kpat = [0, 2.5] if en == "mid" else [0, 1.5, 2.5]
            for kb in kpat:
                _add(drums, kick * (.75 if en == "mid" else .95), int((t + kb * beat) * SR))
                if int((t + kb * beat) * SR) < n:
                    kick_marks[int((t + kb * beat) * SR)] = 1
            if en in ("high", "happy"):
                for cb in (1, 3):
                    _add(drums, clap, int((t + cb * beat) * SR))
            for h in range(8):
                swing = beat / 2 * (0.08 if h % 2 else 0)
                _add(drums, _hat(rng, h == 7 and en != "mid") * (.9 if h % 2 == 0 else .55),
                     int((t + h * beat / 2 + swing) * SR))
        t += bar
        bar_i += 1

    # sidechain pump: pads and plucks breathe with the kick (modern, energetic)
    pump = np.ones(n)
    for i in np.flatnonzero(kick_marks):
        k = min(n - i, int(SR * .28))
        pump[i:i + k] = np.minimum(pump[i:i + k], 1 - .55 * np.exp(-np.arange(k) / SR * 14))
    wet = _verb(harm * .5 + lead * .5 + melody * .6)
    mix = drums * .9 + bass * .85 + (harm * .7 + lead * .6 + melody * .55) * pump + wet * .25
    mix = np.tanh(mix * 1.2)
    # gentle fade in/out
    fi, fo = int(SR * .3), int(SR * 1.5)
    mix[:fi] *= np.linspace(0, 1, fi)
    end = int(total_s * SR)
    mix[end - fo:end] *= np.linspace(1, 0, fo)
    mix[end:] = 0
    return (mix / (np.max(np.abs(mix)) or 1)).astype(np.float32)[:end]
