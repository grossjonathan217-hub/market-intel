"""Procedural sound-effect library (no downloads, no licences).

Every effect is synthesized with numpy at SR Hz and returned as float32 mono,
peak-normalized to 1.0. The mixer decides how loud it ends up.
"""
import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100
_rng = np.random.default_rng(7)


def _t(dur):
    return np.arange(int(SR * dur)) / SR


def _norm(x):
    m = np.max(np.abs(x)) or 1.0
    return (x / m).astype(np.float32)


def _env(n, attack=0.005, release=None, curve=4.0):
    a = max(1, int(SR * attack))
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a)
    rel = np.linspace(1, 0, n - a) ** (curve if release is None else release)
    e[a:] = rel
    return e


def _band(x, lo, hi, order=2):
    sos = butter(order, [lo, hi], btype="band", fs=SR, output="sos")
    return sosfilt(sos, x)


def _lp(x, f, order=2):
    return sosfilt(butter(order, f, btype="low", fs=SR, output="sos"), x)


def _hp(x, f, order=2):
    return sosfilt(butter(order, f, btype="high", fs=SR, output="sos"), x)


def _sweep(f0, f1, dur, kind="sine"):
    t = _t(dur)
    f = np.geomspace(f0, f1, len(t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    if kind == "saw":
        return 2 * ((ph / (2 * np.pi)) % 1.0) - 1
    return np.sin(ph)


def whoosh(dur=0.45):
    n = int(SR * dur)
    noise = _rng.standard_normal(n)
    out = np.zeros(n)
    # time-varying band-pass done in small blocks
    blk = 512
    for i in range(0, n, blk):
        p = i / n
        c = 300 + 3500 * np.sin(np.pi * p) ** 2
        seg = noise[max(0, i - 2048): i + blk]
        out[i:i + blk] = _band(seg, c * 0.6, min(c * 1.6, SR / 2 - 100))[-len(out[i:i + blk]):]
    shape = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.5
    return _norm(out * shape)


def pop():
    s = _sweep(900, 250, 0.09) * _env(int(SR * 0.09), 0.002, 3)
    return _norm(s)


def ding():
    t = _t(1.2)
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d)
            for f, a, d in [(1318, 1, 3), (2637, .4, 5), (3950, .2, 7), (1975, .25, 4)])
    return _norm(x * _env(len(t), 0.002, 1))


def sparkle():
    out = np.zeros(int(SR * 0.9))
    for k, f in enumerate([1568, 2093, 2637, 3136, 4186, 3520]):
        t = _t(0.35)
        tone = np.sin(2 * np.pi * f * t) * np.exp(-t * 14)
        i = int(SR * 0.07 * k)
        out[i:i + len(tone)] += tone * (0.9 - k * 0.08)
    return _norm(out)


def boom(dur=1.1):
    s = _sweep(140, 38, dur) * _env(int(SR * dur), 0.003, 2.2)
    click = _hp(_rng.standard_normal(int(SR * 0.02)), 2000) * 0.3
    s[:len(click)] += click
    return _norm(np.tanh(s * 2.2))


def thud():
    s = _sweep(110, 45, 0.25) * _env(int(SR * 0.25), 0.002, 4)
    return _norm(s)


def bounce():
    out = np.zeros(int(SR * 1.2))
    for k, (gap, amp) in enumerate([(0, 1), (0.42, .7), (0.72, .45), (0.93, .3)]):
        h = thud() * amp
        i = int(SR * gap)
        out[i:i + len(h)] += h[: len(out) - i]
    return _norm(out)


def riser(dur=1.4):
    n = int(SR * dur)
    noise = _hp(_rng.standard_normal(n), 1500) * np.linspace(0, 1, n) ** 2
    tone = _sweep(200, 1400, dur) * np.linspace(0, 1, n) ** 2 * 0.5
    return _norm(noise * 0.6 + tone)


def scratch():
    t = _t(0.55)
    f = 600 + 500 * np.sin(2 * np.pi * 7 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sign(np.sin(ph)) * 0.4 + _band(_rng.standard_normal(len(t)), 800, 4000) * 0.6
    return _norm(x * _env(len(t), 0.01, 1.2))


def sad_trombone():
    notes = [(392, .35), (370, .35), (349, .35), (330, 1.0)]
    out = []
    for f, d in notes:
        t = _t(d)
        vib = 1 + (0.012 * np.sin(2 * np.pi * 5.5 * t) if d > .5 else 0)
        ph = 2 * np.pi * np.cumsum(f * vib) / SR
        saw = 2 * ((ph / (2 * np.pi)) % 1.0) - 1
        out.append(_lp(saw, 1400) * _env(len(t), 0.02, 0.6))
    return _norm(np.concatenate(out))


def cheer(dur=2.6):
    n = int(SR * dur)
    base = _band(_rng.standard_normal(n), 300, 3500)
    # many "voices": AM-modulated formant bands
    for _ in range(14):
        f = _rng.uniform(500, 2500)
        rate = _rng.uniform(3, 9)
        am = 0.5 + 0.5 * np.sin(2 * np.pi * rate * _t(dur) + _rng.uniform(0, 6))
        base += _band(_rng.standard_normal(n), f * .85, f * 1.15) * am * 0.8
    shape = np.minimum(1, np.linspace(0, 3, n)) * np.linspace(1, 0.2, n) ** 0.7
    return _norm(base * shape)


def clap():
    out = np.zeros(int(SR * 0.3))
    for k in range(3):
        b = _band(_rng.standard_normal(int(SR * 0.12)), 900, 5000) * _env(int(SR * 0.12), 0.001, 6)
        i = int(SR * 0.011 * k)
        out[i:i + len(b)] += b
    return _norm(out)


def power_down():
    t = _t(1.3)
    s = _sweep(700, 40, 1.3, "saw") * 0.4 + np.sin(2 * np.pi * 50 * t) * 0.3
    return _norm(_lp(s, 2500) * _env(len(t), 0.01, 0.8))


def power_up():
    t = _t(1.1)
    s = _sweep(60, 900, 1.1, "saw") * 0.4 + np.sin(2 * np.pi * 100 * t) * 0.2
    return _norm(_lp(s, 3000) * np.linspace(0.2, 1, len(t)) * _env(len(t), 0.01, 0.3))


def honk():
    out = []
    for d in (0.22, 0.32):
        t = _t(d)
        f = 330 * (1 + 0.06 * np.sin(2 * np.pi * 9 * t))
        ph = 2 * np.pi * np.cumsum(f) / SR
        saw = 2 * ((ph / (2 * np.pi)) % 1.0) - 1
        nasal = _band(saw, 700, 2600, 2) + 0.3 * saw
        out += [nasal * _env(len(t), 0.01, 0.5), np.zeros(int(SR * 0.06))]
    return _norm(np.tanh(np.concatenate(out) * 3))


def bark():
    out = []
    for _ in range(2):
        t = _t(0.16)
        f = np.linspace(520, 380, len(t))
        ph = 2 * np.pi * np.cumsum(f) / SR
        x = _band(np.sign(np.sin(ph)) + _rng.standard_normal(len(t)) * .6, 400, 3000)
        out += [x * _env(len(t), 0.004, 2), np.zeros(int(SR * 0.12))]
    return _norm(np.concatenate(out))


def bell():
    t = _t(0.9)
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d)
            for f, a, d in [(2200, 1, 6), (5400, .3, 9), (3300, .4, 8)])
    x2 = np.concatenate([np.zeros(int(SR * .18)), x])[: len(x)]
    return _norm(x + x2 * 0.7)


def tick():
    out = np.zeros(int(SR * 1.0))
    for k in range(4):
        c = _hp(_rng.standard_normal(int(SR * .012)), 3000) * _env(int(SR * .012), .0005, 3)
        i = int(SR * 0.25 * k)
        out[i:i + len(c)] += c
    return _norm(out)


def snow_chime():
    out = np.zeros(int(SR * 1.6))
    for k in range(9):
        f = _rng.choice([2093, 2349, 2637, 3136, 3520])
        t = _t(.6)
        tone = np.sin(2 * np.pi * f * t) * np.exp(-t * 7)
        i = int(SR * _rng.uniform(0, 1.0))
        out[i:i + len(tone)] += tone * _rng.uniform(.4, 1)
    return _norm(out)


def swish():
    n = int(SR * 0.16)
    x = _hp(_rng.standard_normal(n), 2500) * np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    return _norm(x)


LIBRARY = {
    "swish": swish,
    "whoosh": whoosh, "pop": pop, "ding": ding, "sparkle": sparkle, "boom": boom,
    "thud": thud, "bounce": bounce, "riser": riser, "scratch": scratch,
    "sad_trombone": sad_trombone, "cheer": cheer, "clap": clap,
    "power_down": power_down, "power_up": power_up, "honk": honk, "bark": bark,
    "bell": bell, "tick": tick, "snow_chime": snow_chime,
}

_cache = {}


def get(name):
    if name not in _cache:
        _cache[name] = LIBRARY[name]()
    return _cache[name]
