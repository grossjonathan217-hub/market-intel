"""Soundeffekte, hier erzeugt (lizenzfrei), dezent und in Stereo mit Raumhall.
Typen: wisch, bumm, plopp, tipp, ding, glitzer, riser (endet bei t, Länge 'dauer'),
       atmo (Klangteppich von t bis 'bis', stimmung 'dunkel' | 'hell').
python video/tools/sfx.py <sfx.json> <sekunden> <ausgabe.wav>"""
import json, sys
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve

SR = 48000; rng = np.random.default_rng(3)
def t(n): return np.arange(int(n * SR)) / SR
def bp(x, lo, hi, o=2): return sosfilt(butter(o, [lo, hi], "bandpass", fs=SR, output="sos"), x)
def lp(x, f, o=2): return sosfilt(butter(o, f, "lowpass", fs=SR, output="sos"), x)
def hp(x, f, o=2): return sosfilt(butter(o, f, "highpass", fs=SR, output="sos"), x)
def norm(x, a): m = np.abs(x).max(); return x / m * a if m > 0 else x

def sweep_noise(dauer, f0, f1, q=.35):
    """Rauschen durch ein wanderndes Bandpassfilter (blockweise) -> weiches 'Whoosh'."""
    n = rng.standard_normal(int(dauer * SR)); out = np.zeros_like(n); B = 1024
    for i in range(0, len(n), B):
        k = i / len(n); f = f0 * (f1 / f0) ** k; out[i:i + B] = bp(n[max(0, i - 4096):i + B], f * (1 - q), f * (1 + q))[-len(n[i:i + B]):]
    return out

def wisch():
    d = .55; x = t(d); env = np.sin(np.pi * np.clip(x / d, 0, 1)) ** 3
    return norm(sweep_noise(d, 500, 4500) * env, .5)

def riser(d=1.6):
    x = t(d); env = (x / d) ** 2.5
    y = sweep_noise(d, 300, 7000, .5) * env + np.sin(2 * np.pi * np.cumsum(180 * (1 + 2 * x / d)) / SR) * env * .15
    return norm(y, .45)

def bumm():  # weicher, tiefer Impuls statt Knall
    x = t(1.2); f = 48 + 40 * np.exp(-x * 25)
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x * 4.5)
    y += lp(rng.standard_normal(len(x)), 900) * np.exp(-x * 30) * .15
    return norm(y, .7)

def plopp():  # weicher UI-Tropfen
    x = t(.18); f = 700 * np.exp(-x * 30) + 420
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * (1 - np.exp(-x * 2000)) * np.exp(-x * 28)
    return norm(y, .4)

def tipp():  # leises Tastatur-Tippen
    x = t(.04); y = hp(rng.standard_normal(len(x)), 2500) * np.exp(-x * 220) + np.sin(2 * np.pi * 1800 * x) * np.exp(-x * 300) * .3
    return norm(y, .2)

def ding():  # angenehmer Benachrichtigungston (zwei Glockentöne, FM)
    out = np.zeros(int(1.6 * SR))
    for start, f in ((0, 1046.5), (.11, 1568)):
        x = t(1.4); mod = np.sin(2 * np.pi * f * 1.4 * x) * 1.2 * np.exp(-x * 6)
        y = np.sin(2 * np.pi * f * x + mod) * np.exp(-x * 3.5) * (1 - np.exp(-x * 800))
        p = int(start * SR); out[p:p + len(y)] += y
    return norm(out, .35)

def glitzer():
    out = np.zeros(int(1.6 * SR))
    for k in range(18):
        p = int(rng.random() * 1.1 * SR); x = t(.4); f = 2600 + rng.random() * 3400
        out[p:p + len(x)] += np.sin(2 * np.pi * f * x) * np.exp(-x * 14) * (1 - np.exp(-x * 400)) * (.6 + .4 * rng.random())
    return norm(out * np.linspace(1, .5, len(out)), .25)

def atmo(dauer, stimmung):
    """Leiser Klangteppich: Luft + weicher Akkord, langsam atmend."""
    x = t(dauer); luft = lp(hp(rng.standard_normal(len(x)), 150), 2500) * .25
    noten = (55, 82.4, 110, 130.8, 164.8) if stimmung == "dunkel" else (130.8, 196, 261.6, 329.6, 392)
    pad = sum(np.sin(2 * np.pi * f * x + np.sin(2 * np.pi * .13 * (i + 1) * x) * .6) * (.8 if i < 2 else .45) for i, f in enumerate(noten))
    pad = lp(pad, 1400 if stimmung == "dunkel" else 2600) * (.75 + .25 * np.sin(2 * np.pi * .18 * x))
    y = norm(luft + pad * .7, 1); fade = min(.8, dauer / 3)
    env = np.minimum(1, np.minimum(x / fade, (dauer - x) / fade)); return y * env * .14

FX = {"wisch": wisch, "bumm": bumm, "plopp": plopp, "tipp": tipp, "ding": ding, "glitzer": glitzer}
PAN = {"wisch": .35, "glitzer": .25, "tipp": .1}

def hall(n=2.2):  # synthetischer Raumhall (exponentiell abklingendes, gefiltertes Rauschen)
    x = t(n); return [lp(rng.standard_normal(len(x)), 6000) * np.exp(-x * 3.2) * .02 for _ in range(2)]

if __name__ == "__main__":
    cues, dauer, out = json.load(open(sys.argv[1])), float(sys.argv[2]), sys.argv[3]
    L = int(dauer * SR) + 2 * SR; mix = np.zeros((2, L)); trocken = np.zeros((2, L)); cache = {}
    for i, c in enumerate(cues):
        typ = c["typ"]; vol = c.get("vol", 1)
        if typ == "atmo":
            y = atmo(c["bis"] - c["t"], c.get("stimmung", "dunkel")); p = int(max(0, c["t"]) * SR)
            y = y[:L - p]; trocken[0, p:p + len(y)] += y * vol; trocken[1, p:p + len(np.roll(y, 300))] += np.roll(y, 300) * vol; continue
        if typ == "riser":
            d = c.get("dauer", 1.6); y = riser(d) * vol; p = int(max(0, c["t"] - d) * SR)
        else:
            if typ not in cache: cache[typ] = FX[typ]()
            y = cache[typ] * vol; p = int(max(0, c["t"]) * SR)
        y = y[:L - p]; pan = PAN.get(typ, 0) * (1 if i % 2 else -1)
        mix[0, p:p + len(y)] += y * np.sqrt((1 - pan) / 2) * 1.41; mix[1, p:p + len(y)] += y * np.sqrt((1 + pan) / 2) * 1.41
    ir = hall()
    nass = np.stack([fftconvolve(mix[k], ir[k])[:L] for k in range(2)])
    ges = (mix + nass * .9 + trocken)[:, :int(dauer * SR)]
    m = np.abs(ges).max()
    if m > .95: ges *= .95 / m
    sf.write(out, ges.T, SR); print(out, len(cues), "Effekte")
