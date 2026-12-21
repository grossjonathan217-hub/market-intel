"""Soundeffekte, hier erzeugt (lizenzfrei): wisch, bumm, plopp, tipp, ding, glitzer.
python video/tools/sfx.py <sfx.json> <sekunden> <ausgabe.wav>"""
import json, sys
import numpy as np, soundfile as sf
SR = 44100; rng = np.random.default_rng(3)
def t(n): return np.arange(int(n * SR)) / SR
def wisch():
    x = t(.45); n = rng.standard_normal(len(x)); env = np.sin(np.pi * x / x[-1]) ** 2
    y = np.zeros_like(n); s = 0
    for i in range(len(n)): k = .02 + .5 * (i / len(n)); s += k * (n[i] - s); y[i] = s
    return y * env * .9
def bumm():
    x = t(.7); f = 40 + 90 * np.exp(-x * 18); y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x * 5)
    return y + rng.standard_normal(len(x)) * np.exp(-x * 40) * .25
def plopp():
    x = t(.15); f = 900 * np.exp(-x * 25) + 300; return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x * 30) * .6
def tipp():
    x = t(.03); return rng.standard_normal(len(x)) * np.exp(-x * 300) * .35
def ding():
    x = t(1.0); return sum(np.sin(2 * np.pi * f * x) * np.exp(-x * d) * a for f, d, a in ((1318, 4, .3), (1976, 6, .15), (2637, 8, .08)))
def glitzer():
    out = np.zeros(int(1.2 * SR))
    for k in range(14):
        p = int(rng.random() * .9 * SR); x = t(.25); f = 2000 + rng.random() * 3000
        out[p:p + len(x)] += np.sin(2 * np.pi * f * x) * np.exp(-x * 25) * .12
    return out
FX = {"wisch": wisch(), "bumm": bumm(), "plopp": plopp(), "tipp": tipp(), "ding": ding(), "glitzer": glitzer()}
cues, dauer, out = json.load(open(sys.argv[1])), float(sys.argv[2]), sys.argv[3]
mix = np.zeros(int(dauer * SR) + SR)
for c in cues:
    fx = FX[c["typ"]] * c.get("vol", 1); p = int(max(0, c["t"]) * SR); mix[p:p + len(fx)] += fx[:len(mix) - p]
mix = mix[:int(dauer * SR)]; m = np.abs(mix).max()
if m > .95: mix *= .95 / m
sf.write(out, mix, SR); print(out, len(cues), "Effekte")
