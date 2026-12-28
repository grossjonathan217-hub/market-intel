"""Spot „Abos“: goldene 3D-Zahlen rasten ein – so viel kosten deine Abos im Jahr. Das Handy stößt sie an („Autsch“), der Assistent rechnet, warnt vor dem Ende des Probeabos, die Zahl fällt.
  python regie.py      schreibt build/zeiten.json für app_film.mjs und zeigt den Zeitplan"""
import os, sys, random
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, "..", "..", "tools", "film"))
from spot import *
W = Sprechzeit(HIER + "/stimme", [("p1", 1, 0), ("p1", 2, .25), ("p1", 3, .55), ("p2", 1, .45), ("p2", 2, .30), ("p2", 3, 0), ("p3", 1, .55), ("p9", 1, 1.85), ("p9", 2, .15)], start=.35)
_e = lambda z, w, n=1: W(z, w, n, ende=True)
T = dict(ein=W("p1", "Im"), stoss=W("p1", "Autsch") - .02, rechnet=W("p2", "rechnet's") - .15, sperre=W("p2", "Und") - .30, melden=W("p2", "Bescheid") - .10, weniger=W("p3", "So") - .55, home=W("p9", "Dein") - 1.25, logo=W("p9", "Dein") - .80)
HANDYS = {"A": "gold"}
_h = Spur((0, -8.6, -27.5, 6, 0, -8), (T["stoss"] - .55, 1.75, (0, -10.2, -5.3, -4, .3, -4)), (T["rechnet"], 2.0, (0, -11.0, -5.0, -3, .2, 4), "weich"), (T["sperre"], 1.6, (0, -10.4, -5.3, -4, 0, -4), "weich"),
          (T["weniger"], 1.6, (0, -9.8, -5.6, -4, 0, 4), "weich"), (T["home"] - .35, 1.2, (0, -11.0, -1.0, -3, 0, 2), "weich"), (T["logo"] + .05, 1.6, (0, -1., -24, -16, 0, 4), "ab"))
def handy(k, t): return None if t < T["stoss"] - .60 or t > T["logo"] + 1.4 else _h(t) + schweb(t, 1)
SCHIRM = {"A": [(0, "abos", T["stoss"] - .60, None, 0), (T["sperre"], "sperre", T["sperre"], "runter", .8), (T["weniger"], "weniger", T["weniger"] - .1, "hoch", .75), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)]}
STATUS = {"abos": "n", "sperre": "leer", "weniger": "n", "home": "home", "home_leer": "home"}
LEBENDIG = ("summe", "summe2", "banner"); GRUND = {}; OHNE_LOCH = ()
HEBEN = {
    "summe": ("A", "abos", T["rechnet"] + .05, T["sperre"] + .05, 1.7, 1.14, (0, .10), (1, 0, -3)),
    "banner": ("A", "sperre", T["melden"] + .80, T["weniger"] + .10, 1.9, 1.16, (0, .10), (2, 0, 4)),
    "summe2": ("A", "weniger", T["weniger"] + .95, T["home"] - .05, 1.7, 1.14, (0, .10), (1, 0, 3)),
}
# ---------- 3D-Zahl: drehen, einrasten, springen, neu rechnen, davonfliegen ----------
_z = random.Random(5); ZIEL, NEU = "491", "371"; RAST = (T["ein"] + .05, T["ein"] + .30, T["ein"] + .60); W0, W1, BR = 1050., 300., .9      # Drehtempo anfangs / beim Einrasten (Grad/s), Bremsweg (s)
def _folge(n, ziel): L = [ziel]; [L.append(_z.choice([c for c in "0123456789" if c != L[-1]])) for _ in range(n)]; return L[::-1]
_rest = lambda u: W1 * u + (W0 - W1) * min(u, BR) ** 2 / (2 * BR) + (W0 - W1) * max(0., u - BR)
_N = [int(_rest(RAST[k] + .2) // 180) + 2 for k in range(3)]; _ROLL = [_folge(_N[k], ZIEL[k]) for k in range(3)]
N0 = T["weniger"] + .75; NEUT = (N0 + .10, N0 + .34); _ROLL2 = [_folge(5, NEU[k])[1:] for k in range(2)]
def ziffer(k, t):
    """(Zeichen, Winkel) der Ziffer k: bei jeder halben Drehung – genau von der Seite gesehen – wird die nächste Zahl eingesetzt."""
    def lauf(u, folge, n): p = 180 * n - _rest(u) if u > 0 else 180 * n + W1 / 13 * math.exp(4.6 * u) * math.sin(-13 * u); i = math.floor((p + 90) / 180); return folge[min(len(folge) - 1, max(0, i))], (p + 90) % 180 - 90
    if k < 2 and t > NEUT[k] - .5:                                  # neue Summe: noch einmal losdrehen
        u = NEUT[k] + .45 - t; n = 4; a = (t - NEUT[k] + .5) / .95
        if u > 0: p = 180 * n * _s(a) ** 1.; i = math.floor((p + 90) / 180); return ([ZIEL[k]] + _ROLL2[k])[min(4, i)] if i < 4 else NEU[k], (p + 90) % 180 - 90
        return NEU[k], 10 * math.exp(5 * u) * math.sin(-15 * u)
    return lauf(RAST[k] - t, _ROLL[k], _N[k])
PLATZ = zahl("491 €", 0, 1.); TIEF = 9.5      # die Zahl schwebt in der Öffnung der Nische: ihr Schatten fällt direkt dahinter auf die Rückwand
def dinge(t):
    if t > T["home"] + .75: return {}
    j = t - T["stoss"]; auf = 0. if j < 0 else 1 - math.exp(-4.6 * j) * (math.cos(8.2 * j) + .35 * math.sin(8.2 * j)); g = 2.98 + (2.02 - 2.98) * _s(j / .8); y = TIEF + (-7.2 - TIEF) * _s(j / .8); aus = {}
    for i, (c, x) in enumerate(PLATZ):
        z = 1.7 + 5.0 * auf + .10 * math.sin(2 * math.pi * .27 * t + i * 1.3); d = max(0., t - T["home"] + .14 - .06 * i); z += 26 * d * d - .9 * math.exp(-5. * t) * math.cos(9 * t + .5 * i)
        st = (-1) ** i * (9 - i) * math.exp(-2.4 * j) * math.sin(8.5 * j) if j > 0 else 0.; kipp = -16 * math.exp(-2.2 * j) * math.sin(6.5 * j) if j > 0 else 0.
        w, a = (ziffer(i, t) if c != "€" else ("€", 0.)); a += 7 * math.sin(2 * math.pi * .16 * t + .5 * i) + (0 if c != "€" else 30 * math.exp(-2.5 * max(0., t)) * math.cos(5 * t) + (24 * math.exp(-2.2 * j) * math.sin(7 * j) if j > 0 else 0)); sp = .35 * math.exp(-3 * j) * math.sin(8 * j) * (i - 1.5) if j > 0 else 0.
        aus[f"d{i}"] = (NETZ[w], "goldglanz", (x * g + sp, y, z, kipp, st, a, g), 1.)
    return aus
WELT2 = "softboxwelt"; ZAHLENLICHT = lambda posen: (1.15, 1.12, 1.05)
def fokus(t, nah): return TIEF + (nah + 1.2 - TIEF) * _s((t - T["stoss"] + .1) / .8)
licht = stimmung(dict(stand=.05, sonne=(1.25, 1.08, .84), himmel=(1.05, 1.06, 1.05)), (T["home"], 2.5, dict(stand=.25)))
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (11, 9, 196, 52, -7)]; WEDEL = [(19, 17, .95, 1), (13, 14, .8, 4)]
LOGO_HOEHE = 1.9; SCHLUSS_HOCH = 62; SCHLUSS_ZEILE = "p9"; NACHLAUF = 1.9; FUSSNOTE = "Abos & Fristen: in Pro und Premium"
SPRECHERTEXT = dict(titel="Abos")
UNTERTITEL = dict(hoehe={"p1.1": 1352, "p1.2": 1352, "p1.3": 1352, "p2.1": 566, "p2.2": 566, "p2.3": 566, "p3.1": 566}, halten={"p3.1": .25})      # ab p2 in der Lücke zwischen Zahl und Handy: verdeckt nichts
def _szenen():
    t0, s = szenenzeiten(SCHIRM, globals().get("DAUER", 99)); r = lambda n, t: round(t - t0[n], 3)
    return dict(abos=dict(sek=s["abos"], zaehl=[r("abos", T["rechnet"]) - .35, r("abos", T["rechnet"]) + .55]), sperre=dict(sek=s["sperre"], uhr=[0, .01], banner=r("sperre", T["melden"])), weniger=dict(sek=s["weniger"], weg=[r("weniger", N0) - .10, r("weniger", N0) + .55]))
globals().update(bau(globals())); Z = _szenen()
_ticks = sorted(t / 60 for k in range(3) for t in range(6, int(RAST[k] * 60)) if ziffer(k, t / 60)[0] != ziffer(k, (t - 1) / 60)[0])
TON = klaenge(SCHIRM, HEBEN, (), (), T["logo"]) + [(t, "tick", dict(laut=-27)) for t in _ticks[::2]] + [x for i, t in enumerate(RAST) for x in ((t, "klack", dict(laut=-13)), (t + .01, "glocke", dict(f=(392., 493.88, 587.33)[i], laut=-20)))] + [
    (T["stoss"] - .30, "luft", dict(d=.6, von=0, nach=0, f=(200, 1100), tief=.8, laut=-15)), (T["stoss"], "holz", dict(f=112, laut=-14)), (T["stoss"] + .01, "glocke", dict(f=233.08, laut=-20)), (T["rechnet"] - .3, "zaehler", dict(d=.85, laut=-25)), (T["melden"] + .02, "hinweis", dict(laut=-12)), (T["melden"] + .03, "brumm", dict(laut=-24)),
    (N0 - .1, "luft", dict(d=.6, von=.2, nach=-.6, f=(300, 1500), tief=.4, laut=-15)), (NEUT[0] + .42, "klack", dict(laut=-16)), (NEUT[1] + .42, "klack", dict(laut=-16)), (NEUT[1] + .44, "glocke", dict(f=783.99, laut=-18)), (NEUT[1] + .54, "glocke", dict(f=1174.66, laut=-19)), (T["home"] - .14, "luft", dict(d=.7, von=0, nach=0, f=(300, 1900), tief=.3, laut=-17))]
AMB = [(0, dict(wind=.05, voegel=.2)), (T["weniger"], dict(wind=.05, voegel=.6)), (DAUER, dict(wind=.06, voegel=.6))]
if __name__ == "__main__": schreibe(globals())
