"""Gemeinsame Bausteine für jede regie.py:  from regie_basis import *
  Bewegung:   Spur(start, (t0, dauer, ziel, kurve) …), KURVEN, abheben (Feder), wachsen, rot, schweb
  Kamera:     KAM_Y, F_PX, projiziere;  Handy-Maße HB HH HD SB SH SR, schirm_punkt
  Sprecher:   Sprechzeit(ordner, plan, start) – die Aufnahme gibt den Takt vor, das Bild folgt den gesprochenen Wörtern
Einheiten: cm, Grad, Sekunden. +X rechts, +Y vom Betrachter weg, +Z oben."""
import json, math, os, re
import numpy as np
R = math.radians


# ---------- Bewegung ----------
def _s(x): x = min(1., max(0., x)); return x * x * x * (x * (6 * x - 15) + 10)
KURVEN = {
    "weich": _s,                                   # ruhig, symmetrisch
    "schwung": lambda x: _s(max(0., min(1., x)) ** .62),   # schnell los, langes sanftes Auslaufen (ohne Ruck am Anfang)
    "ab": lambda x: _s(max(0., min(1., x)) ** 1.35),       # sanft los, zügig weg
}
def abheben(t, antwort=.62, daempfung=.80):         # echte gedämpfte Feder (wie die Animationen auf dem iPhone): weicher Start, ein Hauch Überschwingen
    if t <= 0: return 0.
    w = 2 * math.pi / antwort; d = w * math.sqrt(1 - daempfung ** 2); return 1 - math.exp(-daempfung * w * t) * (math.cos(d * t) + daempfung * w / d * math.sin(d * t))
def wachsen(x):                                    # Karten: schwebt weich heraus, kaum merkliches Überschwingen
    return 0. if x <= 0 else _s(min(1., x / .62)) * (1 - math.exp(-5.2 * x) * math.cos(5.6 * x))

class Spur:
    """Wert über die Zeit: Startwert + weiche Übergänge (t0, dauer, ziel, kurve). Überlappende Übergänge addieren sich ruckfrei."""
    def __init__(s, start, *wege): s.start, s.wege = np.atleast_1d(np.array(start, float)), wege
    def __call__(s, t):
        v, vor = s.start.copy(), s.start
        for t0, d, ziel, *k in s.wege:
            ziel = np.atleast_1d(np.array(ziel, float)); v = v + (ziel - vor) * KURVEN[k[0] if k else "schwung"]((t - t0) / d); vor = ziel
        return v if len(v) > 1 else float(v[0])

def rot(rx, ry, rz):
    """Wie Blenders XYZ-Euler: Rz · Ry · Rx (Grad)."""
    a, b, c = R(rx), R(ry), R(rz); X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]]); Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return Z @ Y @ X
def schweb(t, seed, a=1.):
    """Ganz leichtes Schweben, damit nie etwas eingefroren wirkt."""
    f = lambda p, q: math.sin(2 * math.pi * (p * t + q * seed))
    return a * np.array([.05 * f(.11, .37), .06 * f(.09, .71), .075 * f(.14, .13), .5 * f(.10, .53), .35 * f(.08, .91), .8 * f(.12, .29)])


# ---------- Kamera ----------
KAM_Y, F_PX = -52., 1920 * 85 / 36.
def projiziere(p, w=1080, h=1920):
    """Weltpunkte (…,3) -> Bildpunkte (…,2) und Abstand."""
    p = np.asarray(p, float); d = p[..., 1] - KAM_Y; s = h / 1920 * F_PX / d
    return np.stack([w / 2 + p[..., 0] * s, h / 2 - p[..., 2] * s], -1), d

# ---------- Handy-Maße (wie tools/film/iphone.py) ----------
HB, HH, HD, SB, SH, SR = 7.19, 15.0, .875, 6.66, 14.47, 1.03
def schirm_punkt(pose, x, y, hoehe=0.):
    """Punkt des Bildschirms (pt, 402 x 874) in Weltkoordinaten, um 'hoehe' cm abgehoben."""
    l = np.array([(x - 201) / 402 * SB, -(HD / 2 + .006) - hoehe, (437 - y) / 874 * SH]); return np.array(pose[:3]) + rot(*pose[3:]) @ l


# ---------- Sprecher ----------
_norm = lambda w: re.sub(r"[^a-zäöüß0-9]", "", w.lower())
class Sprechzeit:
    """Zeitplan aus den Aufnahmen. ordner/<zeile>.json (stimme.py): worte [[wort, von, bis] …], beginn/ende je Stück, grenzen.
    plan = [(zeile, stück, zusatzpause davor in s) …]; Stücke derselben Aufnahme behalten ihren natürlichen Abstand, die Zusatzpause kommt dazu."""
    def __init__(s, ordner, plan, start):
        s.j = {z: json.load(open(os.path.join(ordner, z + ".json"), encoding="utf-8")) for z in dict.fromkeys(z for z, *_ in plan)}; s.ort, s.plan, t, vor = {}, plan, start, None
        for z, k, extra in plan:
            a = s.j[z]["beginn"][k - 1]
            if vor: y, i = vor; b = s.j[y]["beginn"][i - 1]; t += (a - b if y == z else s.j[y]["ende"][i - 1] - b) + extra
            s.ort[(z, k)] = t; vor = (z, k)
        s.schluss = t + s.j[vor[0]]["ende"][vor[1] - 1] - s.j[vor[0]]["beginn"][vor[1] - 1]
    def __call__(s, zeile, wort, n=1, ende=False):
        """Sekunde im Video, in der das n-te Wort beginnt (ende=True: endet), das so heißt (oder so anfängt)."""
        j = s.j[zeile]; x = _norm(wort); w = [w for w in j["worte"] if _norm(w[0]) == x] or [w for w in j["worte"] if _norm(w[0]).startswith(x)]
        if len(w) < n: raise SystemExit(f"Wort „{wort}“ ({n}.) kommt in {zeile} nicht vor: " + " ".join(x[0] for x in j["worte"]))
        w = w[n - 1]; m = (w[1] + w[2]) / 2; k = next(i for i in range(len(j["beginn"])) if m < j["grenzen"][i + 1] or i == len(j["beginn"]) - 1); return round(s.ort[(zeile, k + 1)] + (w[2] if ende else w[1]) - j["beginn"][k], 3)
    def liste(s, **o):
        """Einträge für STIMME; o: laut, druck … für alle, oder je Zeile als dict(p1=dict(laut=…))."""
        gem = {k: v for k, v in o.items() if not isinstance(v, dict)}; return [(round(s.ort[(z, k)], 3), f"stimme/{z}.wav", dict(teil=k, **{**gem, **o.get(z, {})})) for z, k, _ in s.plan]
