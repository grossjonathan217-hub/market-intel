"""Spot „Gute Nacht“: zwei Worte an den Assistenten, ein Tipp – und im Bild geht wirklich das Licht aus. Mond, Zeitraffer, Sonnenaufgang, der neue Tag.
  python regie.py      schreibt build/zeiten.json für app_film.mjs und zeigt den Zeitplan"""
import os, sys
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, "..", "..", "tools", "film"))
from spot import *
W = Sprechzeit(HIER + "/stimme", [("p1", 1, 0), ("p1", 2, 0), ("p1", 3, 1.30), ("p1", 4, 0), ("p2", 1, .55), ("p2", 2, .20), ("p2", 3, .12), ("p9", 1, .95), ("p9", 2, .15)], start=.35)
_e = lambda z, w, n=1: W(z, w, n, ende=True)
T = dict(tippen=W("p1", "Gute") - .04, senden=_e("p1", "Nacht") + .10, aus=W("p1", "Tipp") + .06, sperre=W("p2", "Dein") - .35, morgen=W("p2", "Und") - .20, wach=W("p2", "aufwachst") + .12, heute=W("p2", "weißt") - .28, home=W("p9", "Dein") - 1.30, logo=W("p9", "Dein") - .85)
HANDYS = {"A": "silber"}
_h = Spur((0, -9.0, -3.5, -3, 0, -13), (-.3, 3.0, (0, -10.4, -3.25, -3, 0, -3)), (T["senden"], 1.5, (0, -11.6, -3.05, -3, .4, 5), "weich"), (T["aus"] + .15, 3.0, (0, -12.6, -2.75, -3, 0, -3), "weich"),
          (T["sperre"] - .05, 1.7, (0, -10.2, -2.6, -3, 0, 7), "weich"), (T["morgen"], 2.2, (0, -11.0, -2.3, -3, 0, -6), "weich"), (T["heute"] + .05, 1.7, (0, -15.4, -2.9, -4, .5, 5), "weich"), (T["heute"] + 1.6, 2.4, (0, -16.0, -3.3, -3, .2, -3), "weich"), (T["home"] - .25, 1.0, (0, -11.0, -1.0, -3, 0, 2), "weich"), (T["logo"] + .05, 1.6, (0, -1., -24, -16, 0, 4), "ab"))
def handy(k, t): return None if t > T["logo"] + 1.4 else _h(t) + schweb(t, 1) + np.array([.05 * math.sin(2 * math.pi * 21 * t) * math.exp(-((t - T["wach"] - .18) / .13) ** 2), 0, 0, 0, 0, .5 * math.sin(2 * math.pi * 21 * t + 1) * math.exp(-((t - T["wach"] - .18) / .13) ** 2)])      # kurzes Brummen beim Wecker
SCHIRM = {"A": [(0, "chat", 0., None, 0), (T["sperre"], "sperre", T["sperre"], "runter", .85), (T["heute"], "heute", T["heute"] + .1, "hoch", .75), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)]}
STATUS = {"chat": "n", "sperre": "leer", "heute": "m", "home": "home", "home_leer": "home"}
LEBENDIG = ("eingabe1", "frage1", "antwort1", "wecker", "kachel0", "kachel1", "kachel2", "naechstes"); GRUND = {}; OHNE_LOCH = ()
HEBEN = {
    "eingabe1": ("A", "chat", .12, T["senden"] - .02, 1.8, 1.24, (0, .35), (1, 0, 3)),
    "antwort1": ("A", "chat", T["senden"] + .95, T["sperre"] + .10, 1.5, 1.20, (.62, -.28), (1, 0, -3)),
    "wecker": ("A", "sperre", max(W("p2", "Wecker") - .22, T["sperre"] + .82), T["morgen"] + .55, 1.7, 1.45, (0, -.15), (2, 0, 4)),
    "kachel0": ("A", "heute", T["heute"] + .95, T["home"] - .22, 1.0, 1.07, (-.12, .10), (0, 0, -3)),
    "kachel1": ("A", "heute", T["heute"] + 1.10, T["home"] - .17, 1.5, 1.07, (0, .10), (0, 0, -3)),
    "kachel2": ("A", "heute", T["heute"] + 1.25, T["home"] - .12, 2.0, 1.07, (.12, .10), (0, 0, -3)),
    "naechstes": ("A", "heute", W("p2", "heute") - .25, T["home"] - .15, 1.8, 1.08, (0, -.05), (1, 0, 3)),
}
# ---------- Licht: Lampe an -> aus -> Mond -> Sonnenaufgang ----------
_l = stimmung(dict(stand=1., sonne=(0, 0, 0), himmel=(.02, .022, .03), ding=(.045, .045, .06)), (T["aus"] + .25, 2.4, dict(sonne=(.24, .36, .66), himmel=(.052, .082, .175), ding=(.15, .21, .37))),
              (T["morgen"], 1.1, dict(sonne=(.75, .34, .30), himmel=(.40, .33, .42), ding=(.62, .50, .56))), (T["morgen"] + .75, 1.5, dict(sonne=(1.45, .98, .60), himmel=(.80, .76, .80), ding=(1.06, .97, .86))), (T["morgen"] - .1, 2.9, dict(stand=0.)),
              (T["home"] + .1, 2.2, dict(sonne=(.58, .36, .25), himmel=(.53, .49, .57), ding=(.96, .88, .83))))      # Endkarte etwas ruhiger, damit die kleinen Zeilen gut lesbar sind
AN = .13                                                         # erstes Bild: dunkles Zimmer – klick, Lampe an
def licht(t):
    a = licht_aus(t, T["aus"]) * (0. if t < AN else 1 - math.exp(-(t - AN) / .055) + .22 * math.exp(-(t - AN) / .16) * (1 - math.exp(-(t - AN) / .03))); return {**_l(t), "lampe": (1.05 * a, 1.0 * a, .95 * a), "glanz": (a, a, a)}
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (10.5, -14.5, 128, 38, 9)]; WEDEL = [(19, 17, .95, 1), (17, 16, .9, 3)]
FENSTER = dict(u=(-3.6, 6.2), v=(-9.5, 7.5), sprosse_u=(1.0, 1.55), sprosse_v=(-1.6, -1.0))
LOGO_HOEHE, LOGO_GR = .92, 4.5; SCHLUSS_ZEILE = "p9"; NACHLAUF = 1.9; SCHLUSS_HOCH = 50; FUSSNOTE = "Licht schalten: mit smarten Lampen"
SPRECHERTEXT = dict(titel="Gute Nacht")
UNTERTITEL = dict(hoehe={"p1.1": 905, "p1.2": 905, "p1.3": 1566, "p1.4": 1566, "p2.1": 1330, "p2.2": 1330, "p2.3": 1306}, halten={"p2.3": .15})
def _szenen():
    t0, s = szenenzeiten(SCHIRM, globals().get("DAUER", 99)); r = lambda n, t: round(t - t0[n], 3)
    return dict(chat=dict(sek=s["chat"], runden=[dict(worte=getippt("Gute Nacht", T["tippen"], T["senden"] - .16), tast=[-1., T["senden"] + .06], senden=T["senden"], denkt=T["senden"] + .16, antwort=T["senden"] + .42)], tipp=T["aus"]),
                sperre=dict(sek=s["sperre"], uhr=[r("sperre", T["morgen"] - .12), r("sperre", T["wach"])], wecker=.4), heute=dict(sek=s["heute"]))
globals().update(bau(globals())); Z = _szenen(); _tipp = [a + (b - a) * (k + .5) / len(w) for w, a, b in Z["chat"]["runden"][0]["worte"] for k in range(len(w))]
TON = klaenge(SCHIRM, HEBEN, _tipp, [T["senden"]], T["logo"]) + [plopp(T["senden"] + .44, 330, -15, -.2), (AN - .01, "klack", dict(laut=-12)), (AN, "luft", dict(d=.5, von=0, nach=0, f=(120, 500), tief=.6, laut=-22)), (T["aus"] - .02, "tick", dict(laut=-14)), (T["aus"], "klack", dict(laut=-9)),
    (T["morgen"] - .05, "luft", dict(d=2.2, von=-.7, nach=.7, f=(150, 700), tief=1., laut=-12, spitze=.55)), (T["wach"] + .05, "brumm", dict(laut=-21)), (T["wach"] + .30, "brumm", dict(laut=-23)), (T["wach"] + .02, "glocke", dict(f=1046.5, laut=-21)), (T["wach"] + .20, "glocke", dict(f=1318.5, laut=-22))]
AMB = [(0, dict(wind=.05, voegel=0, grillen=.10)), (T["aus"] + .3, dict(wind=.05, voegel=0, grillen=.7)), (T["morgen"], dict(wind=.05, voegel=0, grillen=.7)), (T["wach"], dict(wind=.05, voegel=.9, grillen=0)), (DAUER, dict(wind=.06, voegel=.8, grillen=0))]
if __name__ == "__main__": schreibe(globals())
