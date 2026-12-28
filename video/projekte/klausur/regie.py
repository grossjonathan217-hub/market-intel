"""Spot „Klausur“: Die Themen krachen als Bücherstapel ins Regal. Der Assistent macht einen Plan, fragt ab – und mit jeder Einheit hebt ein Buch ab.
  python regie.py      schreibt build/zeiten.json für app_film.mjs und zeigt den Zeitplan"""
import os, sys
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, "..", "..", "tools", "film"))
from spot import *
W = Sprechzeit(HIER + "/stimme", [("p1", 1, 0), ("p1", 2, .15), ("p2", 1, .30), ("p2", 2, .55), ("p2", 3, .80), ("p2", 4, 1.35), ("p2", 5, 0), ("p9", 1, 1.0), ("p9", 2, .15)], start=.35)
_e = lambda z, w, n=1: W(z, w, n, ende=True)
T = dict(handy=W("p1", "angefangen?") - .15, tippen=W("p2", "Dann") - .10, senden=_e("p2", "Assistenten") + .06, plan=_e("p2", "Assistenten") + .46, quiz=W("p2", "und") - .42, richtig=_e("p2", "ab") - .05, lernen=W("p2", "Stück") - .62, home=W("p9", "Dein") - 1.25, logo=W("p9", "Dein") - .80)
HANDYS = {"A": "gold"}
_h = Spur((0, -7.5, -25.5, 10, 0, -12), (T["handy"], 1.7, (0, -10.6, -3.2, -3, .3, -4)), (T["plan"] - .1, 1.8, (0, -12.2, -2.7, -3, .3, 4), "weich"), (T["quiz"], 1.5, (0, -11.0, -2.6, -3, 0, -4), "weich"),
          (T["lernen"] - .05, 1.5, (0, -9.6, -9.7, -5, 0, 3), "weich"), (T["home"] - .35, 1.2, (0, -11.0, -1.0, -3, 0, 2), "weich"), (T["logo"] + .05, 1.6, (0, -1., -24, -16, 0, 4), "ab"))
def handy(k, t): return None if t < T["handy"] - .05 or t > T["logo"] + 1.4 else _h(t) + schweb(t, 1)
SCHIRM = {"A": [(0, "chat", T["handy"], None, 0), (T["quiz"], "quiz", T["quiz"], "push", .75), (T["lernen"], "lernen", T["lernen"] + .1, "push", .8), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)]}
STATUS = {"chat": "n", "quiz": "n", "lernen": "n", "home": "home", "home_leer": "home"}
LEBENDIG = ("eingabe1", "antwort1", "q_antwort1", "ringkarte"); GRUND = {}; OHNE_LOCH = ()
HEBEN = {
    "eingabe1": ("A", "chat", T["tippen"] - .15, T["senden"] - .02, 1.8, 1.22, (0, .35), (1, 0, 3)),
    "antwort1": ("A", "chat", T["plan"] + .55, T["quiz"] + .08, 1.7, 1.18, (.62, -.10), (1, 0, -3)),
    "q_antwort1": ("A", "quiz", T["richtig"] + .30, T["lernen"] + .05, 1.7, 1.24, (.75, 0), (1, 0, 3)),
    "ringkarte": ("A", "lernen", T["lernen"] + .95, T["home"] - .05, 1.7, 1.13, (0, .25), (1, 0, -3)),
}
# ---------- Bücher: Aufschlag und Abheben im Takt der Sprache (Bildnummern der bewegten Platten, tools/film/platten.py) ----------
AUF, AB = (.40, .85, 1.30, 1.75, 2.20), (3.00, 3.44, 3.88, 4.32, 4.76)      # Zeiten in den Platten (set.json)
SCHLAG = (.42, .86, 1.30, 1.76, W("p1", "Und") + .12); _s0 = W("p2", "Stück"); HOCH = tuple(_s0 + .10 + i * (T["home"] - .45 - _s0 - .10) / 5 for i in range(5))
def folge(t):                                                      # (Bildnummer, Anteil): vor dem Abheben und nach dem letzten Aufschlag weich vom und zum Standbild
    a, b = SCHLAG[-1] + .55, HOCH[0] - .16
    if t < a + .4: return 30 * float(np.interp(t, (SCHLAG[0] - .4, *SCHLAG, a), (0., *AUF, AUF[-1] + .55))), 1 - _s((t - a) / .4)
    if t < b - .4: return None
    return 30 * float(np.interp(t, (b, *HOCH, HOCH[-1] + .5), (AB[0] - .16, *AB, AB[-1] + .5))), _s((t - b + .4) / .4)
def fokus(t, nah): f = lambda a, b, c: a + (b - a) * _s(c); return f(f(f(8.5, nah, (t - T["handy"] - .1) / 1.1), 4.5, (t - T["lernen"]) / 1.), nah, (t - T["home"] + .2) / .8)      # Schärfe: Bücher -> Handy -> Bücher -> Logo
licht = stimmung(dict(stand=0., sonne=(1.12, .98, .84), himmel=(.92, .95, 1.04)), (T["lernen"], 2.6, dict(sonne=(1.24, .98, .74), himmel=(.98, .94, .96))), (T["home"] + .3, 2.0, dict(sonne=(.52, .34, .32), himmel=(.56, .53, .68), ding=(.94, .90, .92))))      # am Ende ruhiges Abendlicht (macht die Schrift gut lesbar); Sonnenstand bleibt: die Bücher-Platten gelten nur für ihn
WEDEL_LAGE = [(-13.5, 18.5, -34, 34, -10), (15.5, 14, 205, 52, -7)]; WEDEL = [(19, 17, .95, 1), (13, 14, .8, 4)]
LOGO_HOEHE = 4.55; LOGO_GR = 4.4; SCHLUSS_HOCH = 420; SCHLUSS_ZEILE = "p9"; NACHLAUF = 1.9
SPRECHERTEXT = dict(titel="Klausur")
UNTERTITEL = dict(hoehe={"p1.1": 420, "p1.2": 420, "p2.1": 320, "p2.2": 310, "p2.3": 310, "p2.4": 340, "p2.5": 340}, halten={"p2.5": 0})
def _szenen():
    t0, s = szenenzeiten(SCHIRM, globals().get("DAUER", 99)); r = lambda n, t: round(t - t0[n], 3)
    return dict(chat=dict(sek=s["chat"], runden=[dict(worte=[[w, round(a - T["handy"], 3), round(b - T["handy"], 3)] for w, a, b in getippt("Montag ist Mathe-Klausur. Machst du mir einen Lernplan?", T["tippen"], T["senden"] - .12)], tast=[r("chat", T["handy"]) - 1, r("chat", T["senden"]) + .06], senden=r("chat", T["senden"]), denkt=r("chat", T["senden"]) + .16, antwort=r("chat", T["plan"]))]),
                quiz=dict(sek=s["quiz"], davor=1, runden=[dict(worte=[["3x²", .62, r("quiz", T["richtig"]) - .34]], tast=[-1., r("quiz", T["richtig"]) - .22], senden=r("quiz", T["richtig"]) - .26, denkt=99, antwort=r("quiz", T["richtig"]) + .06)]),
                lernen=dict(sek=s["lernen"], ab=[r("lernen", x) for x in HOCH]))
globals().update(bau(globals())); Z = _szenen(); _tipp = [T["handy"] + a + (b - a) * (k + .5) / len(w) for w, a, b in Z["chat"]["runden"][0]["worte"] for k in range(0, len(w), 2)]
TON = klaenge(SCHIRM, HEBEN, _tipp, [T["senden"], T["quiz"] + Z["quiz"]["runden"][0]["senden"]], T["logo"]) + [x for i, t in enumerate(SCHLAG) for x in ((t - .10, "luft", dict(d=.16, von=0, nach=0, f=(300, 900), tief=.8, laut=-22)), (t - .012, "buch", dict(f=96 - 4 * i, laut=-12.5 + .5 * i, seite=(-.15, .15, -.1, .1, 0)[i])))] + [wisch(T["handy"] + .15, -16, 1), plopp(T["plan"] + .05, 330, -15, -.2), (T["richtig"] + .10, "glocke", dict(f=1046.5, laut=-20)), (T["richtig"] + .20, "glocke", dict(f=1318.5, laut=-20))] + [
    x for i, t in enumerate(HOCH) for x in ((t - .02, "luft", dict(d=.55, von=0, nach=0, f=(350, 1900), tief=.3, laut=-17)), (t + .03, "glocke", dict(f=(523.25, 587.33, 659.25, 783.99, 1046.5)[i], laut=-22)))]
AMB = [(0, dict(wind=.05, voegel=.25)), (T["lernen"], dict(wind=.05, voegel=.7)), (DAUER, dict(wind=.06, voegel=.7))]
if __name__ == "__main__": schreibe(globals())
