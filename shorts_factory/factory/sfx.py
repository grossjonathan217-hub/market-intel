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



# ---------------- game-style effects (all original, synthesized) ----------------
def _tone(f, dur, wave="sine", dec=6.0):
    t = _t(dur)
    ph = 2 * np.pi * f * t
    x = np.sin(ph) if wave == "sine" else (np.sign(np.sin(ph)) * .6 if wave == "square" else 2 * ((f * t) % 1) - 1)
    return x * np.exp(-t * dec)


def _seq(notes, step, wave="square", dec=7.0, tail=0.3):
    out = np.zeros(int(SR * (step * len(notes) + tail)))
    for k, f in enumerate(notes):
        x = _tone(f, step + tail, wave, dec)
        i = int(SR * step * k)
        out[i:i + len(x)] += x
    return _lp(out, 7000)


def coin():
    a, b = _tone(988, .07, "square", 2), _tone(1319, .45, "square", 7)
    return _norm(_lp(np.concatenate([a, b]), 8000) * _env(len(a) + len(b), .002, 1.5))


def level_up():
    return _norm(_seq([523, 659, 784, 1047, 1319, 1568], .07, "square", 5, .5))


def tada():
    t = _t(1.6)
    chord = sum(np.sin(2 * np.pi * f * t) + .3 * np.sin(4 * np.pi * f * t) for f in (523, 659, 784, 1047))
    hit = _seq([392, 523], .09, "saw", 8, .05)
    out = np.zeros(len(t) + len(hit))
    out[:len(hit)] += hit
    out[len(hit):] += chord * _env(len(t), .01, 1.3)
    return _norm(_lp(out, 6000))


def boing():
    t = _t(.6)
    f = 180 + 260 * np.exp(-t * 5) * (1 + .35 * np.sin(2 * np.pi * 14 * t))
    return _norm(np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), .003, 1.5))


def bass_drop():
    t = _t(1.6)
    f = 55 + 90 * np.exp(-t * 9)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), .002, 1.1)
    hit = _lp(_rng.standard_normal(len(t)), 900) * np.exp(-t * 30) * .6
    x = np.tanh((sub + hit) * 2.5)
    rev = np.zeros_like(x)
    for d, g in ((.05, .3), (.11, .2), (.19, .12)):
        k = int(SR * d); rev[k:] += x[:-k] * g
    return _norm(x + _lp(rev, 500))


def airhorn():
    t = _t(.9)
    x = sum((2 * ((f * t) % 1) - 1) for f in (466, 470, 698))
    x = _lp(x, 3000) * _env(len(t), .02, .6)
    x[:int(SR * .25)] *= np.r_[np.ones(int(SR * .2)), np.linspace(1, .4, int(SR * .05))]
    return _norm(np.tanh(x * 1.5))


def ka_ching():
    bell = _tone(2637, .9, "sine", 4) + .5 * _tone(3951, .9, "sine", 6) + .4 * _tone(5274, .9, "sine", 9)
    clack = _band(_rng.standard_normal(int(SR * .08)), 1500, 6000) * _env(int(SR * .08), .001, 3)
    out = np.zeros(int(SR * 1.05))
    out[:len(clack)] += clack * .8
    i = int(SR * .12); out[i:i + len(bell)] += bell
    return _norm(out)


def error_buzz():
    t = _t(.45)
    x = np.sign(np.sin(2 * np.pi * 110 * t)) * .5 + np.sign(np.sin(2 * np.pi * 116 * t)) * .5
    gate = (np.sin(2 * np.pi * 9 * t) > -.3).astype(float)
    return _norm(_lp(x * gate, 2500) * _env(len(t), .005, .5))


def notify():
    return _norm(_seq([880, 1320], .08, "sine", 9, .35))


def bubble():
    t = _t(.12)
    f = 400 + 1400 * (t / .12) ** .7
    return _norm(np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), .002, 2))


def slide_up():
    return _norm(_sweep(300, 1600, .5) * _env(int(SR * .5), .02, .4))


def slide_down():
    return _norm(_sweep(1500, 220, .6) * _env(int(SR * .6), .02, .5))


def pew():
    return _norm(_sweep(2200, 300, .22, "saw") * _env(int(SR * .22), .002, 1.5) * .6)


def rimshot():
    out = np.zeros(int(SR * 1.0))
    for k, at in enumerate((0, .16)):
        sn = _band(_rng.standard_normal(int(SR * .18)), 1200, 7000) * _env(int(SR * .18), .001, 5)
        sn += _tone(200, .18, "sine", 25)
        i = int(SR * at); out[i:i + len(sn)] += sn * (.7 if k == 0 else 1)
    cy = _hp(_rng.standard_normal(int(SR * .7)), 5000) * _env(int(SR * .7), .002, 2) * .5
    i = int(SR * .3); out[i:i + len(cy)] += cy
    return _norm(out)


def drumroll(dur=1.4):
    out = np.zeros(int(SR * (dur + .4)))
    n = int(dur / .045)
    for k in range(n):
        sn = _band(_rng.standard_normal(int(SR * .08)), 1500, 6000) * _env(int(SR * .08), .001, 6)
        i = int(SR * .045 * k); out[i:i + len(sn)] += sn * (.3 + .7 * k / n)
    cr = _hp(_rng.standard_normal(int(SR * .4)), 4000) * _env(int(SR * .4), .001, 2)
    i = int(SR * dur); out[i:i + len(cr)] += cr
    return _norm(out)


def glitch():
    out = []
    for k in range(9):
        d = .02 + .03 * _rng.random()
        f = 200 + 2500 * _rng.random()
        out.append(np.sign(np.sin(2 * np.pi * f * _t(d))) * (.3 + .7 * _rng.random()))
    return _norm(_lp(np.concatenate(out), 6000))


def zap():
    t = _t(.35)
    f = 1200 * np.exp(-t * 9) + 80
    x = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) + .4 * _hp(_rng.standard_normal(len(t)), 3000)
    return _norm(_lp(x, 5000) * _env(len(t), .001, 2))


def rewind():
    t = _t(.8)
    f = 300 + 2500 * (t / .8) ** 2
    x = np.sin(2 * np.pi * np.cumsum(f * (1 + .2 * np.sin(2 * np.pi * 30 * t))) / SR)
    return _norm(x * np.linspace(.3, 1, len(t)) * _env(len(t), .01, .3) + .2 * _band(_rng.standard_normal(len(t)), 2000, 6000))


def click():
    return _norm(_band(_rng.standard_normal(int(SR * .02)), 2000, 8000) * _env(int(SR * .02), .0005, 6))


def suspense():
    t = _t(2.0)
    x = sum(np.sin(2 * np.pi * f * t) for f in (55, 58.3, 110)) * np.minimum(1, t / .3)
    hit = _tone(73, 2.0, "sine", 1.8) * 1.5
    return _norm(np.tanh((x * .5 + hit) * _env(len(t), .001, 1.2)))


def magic():
    out = np.zeros(int(SR * 1.3))
    for k in range(14):
        f = 1200 * 2 ** (k / 7)
        x = _tone(f, .5, "sine", 9)
        i = int(SR * .05 * k); out[i:i + len(x)] += x * (1 - k / 18)
    return _norm(out + .15 * _hp(_rng.standard_normal(len(out)), 6000) * np.linspace(1, 0, len(out)) ** 2)


def snore():
    t = _t(1.4)
    x = _band(_rng.standard_normal(len(t)), 80, 600) * (np.sin(np.pi * t / 1.4) ** 2) * (1 + .5 * np.sin(2 * np.pi * 28 * t))
    return _norm(x)


def gulp():
    return _norm(_sweep(500, 140, .16) * _env(int(SR * .16), .005, 2))


def footsteps(n=6, gap=.17):
    out = np.zeros(int(SR * (n * gap + .2)))
    for k in range(n):
        x = _lp(_rng.standard_normal(int(SR * .06)), 700) * _env(int(SR * .06), .001, 4) + .6 * _tone(90, .06, "sine", 40)
        i = int(SR * gap * k); out[i:i + len(x)] += x * (.8 + .2 * (k % 2))
    return _norm(out)


# ---------------- town-concept effects ----------------
def balloon_pop():
    n = int(SR * .35)
    x = _rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 75)
    x = _hp(x, 300) + .8 * _sweep(420, 90, .35) * np.exp(-np.arange(n) / SR * 30)
    tail = _band(_rng.standard_normal(n), 900, 5000) * np.exp(-np.arange(n) / SR * 16) * .12
    return _norm(np.tanh(3 * x) + tail)


def _metal(f0, dur, dec):
    t = _t(dur)
    x = sum(a * np.sin(2 * np.pi * f0 * r * t) * np.exp(-t * dec * k) for r, a, k in
            [(1, 1, 1), (2.76, .7, 1.4), (5.4, .45, 2), (8.93, .25, 3), (1.51, .5, 1.2)])
    n = int(SR * .012)
    x[:n] += _rng.standard_normal(n) * .8 * np.linspace(1, 0, n)
    return x


def clonk():
    one = _metal(430, .5, 13)
    out = np.zeros(int(SR * .95))
    for at, g in ((0, 1), (.24, .9)):
        i = int(SR * at); out[i:i + len(one)] += one[:len(out) - i] * g
    return _norm(out)


def clonk_big():
    a = _metal(190, 1.3, 5) + 1.2 * np.pad(_sweep(120, 40, .4) * _env(int(SR * .4), .002, 3), (0, int(SR * 1.3) - int(SR * .4)))
    out = np.zeros(int(SR * 1.9))
    lead = _sweep(900, 300, .5) * np.linspace(.0, .25, int(SR * .5))   # falling whistle
    out[:len(lead)] += lead
    for at, g in ((.62, 1), (1.02, .35)):
        i = int(SR * at); k = min(len(a), len(out) - i); out[i:i + k] += a[:k] * g
    return _norm(np.tanh(out * 1.3))


def lava_rise():
    n = int(SR * 2.2)
    u = np.linspace(0, 1, n)
    x = _lp(_rng.standard_normal(n), 220) * 5 * np.sin(np.pi * u) ** .8
    for k in range(26):
        at = int(n * (.08 + .8 * _rng.random())); d = .05 + .09 * _rng.random()
        b = _sweep(120 + 160 * _rng.random(), 320 + 300 * _rng.random(), d) * _env(int(SR * d), .01, 2) * (.3 + .5 * _rng.random())
        m = min(len(b), n - at); x[at:at + m] += b[:m]
    x += _band(_rng.standard_normal(n), 3000, 9000) * .10 * np.sin(np.pi * u) ** 2
    return _norm(np.tanh(x))


def siren():
    t = _t(3.0)
    f = 420 + 330 * (1 - np.cos(2 * np.pi * t / 1.5)) / 2
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + .45 * np.sin(2 * ph) + .3 * np.sin(3 * ph)
    e = np.minimum(1, np.minimum(t / .2, (3.0 - t) / .6))
    out = _lp(x, 2600) * e
    echo = np.zeros_like(out); k = int(SR * .19); echo[k:] = out[:-k] * .35
    return _norm(out + echo)


def splash():
    n = int(SR * 1.1); u = np.arange(n) / SR
    x = _band(_rng.standard_normal(n), 350, 6500) * np.exp(-u * 6.5) * np.minimum(1, u / .012)
    x += .9 * np.pad(_sweep(170, 60, .3) * _env(int(SR * .3), .003, 3), (0, n - int(SR * .3)))
    for k in range(16):
        at = int(SR * (.12 + .7 * _rng.random())); d = .03 + .04 * _rng.random()
        b = _sweep(500 + 900 * _rng.random(), 1400 + 900 * _rng.random(), d) * _env(int(SR * d), .004, 2) * .22
        m = min(len(b), n - at); x[at:at + m] += b[:m]
    return _norm(x)


def slurp():
    n = int(SR * .9); u = np.linspace(0, 1, n)
    out = np.zeros(n)
    for k in range(4):
        i = int(n * k / 4); m = int(n * .2)
        v = np.linspace(0, 1, m)
        out[i:i + m] += _band(_rng.standard_normal(m), 700, 2600) * np.sin(np.pi * v) * (.6 + .4 * np.sin(2 * np.pi * 38 * v)) + .3 * _sweep(350, 900, m / SR)[:m] * np.sin(np.pi * v)
    return _norm(out)


LIBRARY = {
    "swish": swish,
    "balloon_pop": balloon_pop, "clonk": clonk, "clonk_big": clonk_big, "lava_rise": lava_rise, "siren": siren, "splash": splash, "slurp": slurp,
    "coin": coin, "level_up": level_up, "tada": tada, "boing": boing, "bass_drop": bass_drop,
    "airhorn": airhorn, "ka_ching": ka_ching, "error_buzz": error_buzz, "notify": notify, "bubble": bubble,
    "slide_up": slide_up, "slide_down": slide_down, "pew": pew, "rimshot": rimshot, "drumroll": drumroll,
    "glitch": glitch, "zap": zap, "rewind": rewind, "click": click, "suspense": suspense, "magic": magic,
    "snore": snore, "gulp": gulp, "footsteps": footsteps,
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
