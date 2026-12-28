"""Spot „Preis“: Kopfhörer mit Preisschild. Der Assistent beobachtet den Preis, im Zeitraffer vergehen Tage, das Schild klappt um: 129 -> 119 -> 99 -> 79 €. Dann kommt die Nachricht.
  python regie.py      schreibt build/zeiten.json für app_film.mjs und zeigt den Zeitplan"""
import os, sys
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, "..", "..", "tools", "film"))
from spot import *
W = Sprechzeit(HIER + "/stimme", [("p1", 1, 0), ("p1", 2, .25), ("p2", 1, .45), ("p2", 2, .30), ("p3", 1, 2.65), ("p3", 2, .10), ("p9", 1, 1.65), ("p9", 2, .15)], start=.35)
_e = lambda z, w, n=1: W(z, w, n, ende=True)
T = dict(handy=W("p1", "Noch") + .10, tippen=W("p2", "Sag") - .02, senden=_e("p2", "dürfen") - .02, antwort=_e("p2", "dürfen") + .38, raffer=_e("p2", "Auge") - .05, passt=W("p3", "Sobald") - .12, melden=W("p3", "sagt") - .10, home=W("p9", "Dein") - 1.25, logo=W("p9", "Dein") - .80)
HANDYS = {"A": "blau"}
_h = Spur((0, -7.5, -25.5, 10, 0, -12), (T["handy"], 1.6, (0, -10.4, -3.2, -3, .3, -4)), (T["senden"], 1.8, (0, -12.0, -2.8, -3, .3, 4), "weich"), (T["raffer"] - .10, 1.35, (0, -8.0, -25.5, 8, 0, 12), "weich"),
          (T["passt"] + .45, 1.55, (0, -9.4, -7.7, -5, 0, -5)), (T["melden"] + .6, 2.0, (0, -10.0, -7.1, -4, 0, 3), "weich"), (T["home"] - .45, 1.25, (0, -11.0, -1.0, -3, 0, 2), "weich"), (T["logo"] + .05, 1.6, (0, -1., -24, -16, 0, 4), "ab"))
def handy(k, t): return None if t < T["handy"] - .05 or t > T["logo"] + 1.4 or T["raffer"] + 1.4 < t < T["passt"] + .40 else _h(t) + schweb(t, 1)
SCHIRM = {"A": [(0, "chat", T["handy"], None, 0), (T["raffer"] + 1.45, "sperre", T["passt"] + .40, None, 0), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)]}
STATUS = {"chat": "n", "sperre": "leer", "home": "home", "home_leer": "home"}
LEBENDIG = ("eingabe1", "antwort1", "banner"); GRUND = {}; OHNE_LOCH = ()
HEBEN = {
    "eingabe1": ("A", "chat", T["tippen"] - .20, T["senden"] - .02, 1.8, 1.22, (0, .35), (1, 0, 3)),
    "antwort1": ("A", "chat", T["antwort"] + .45, T["raffer"] + .10, 1.6, 1.20, (.62, -.10), (1, 0, -3)),
    "banner": ("A", "sperre", T["melden"] + .55, T["home"] + .02, 1.9, 1.16, (0, .10), (2, 0, 4)),
}
# ---------- Zeitraffer: drei Tage vergehen, bei jedem Tageswechsel klappt das Schild auf den nächsten Preis ----------
R0, R1 = T["raffer"] + .35, T["passt"] + .35
def tage(t):
    """Tag-Uhr: .22 (Vormittag) steht, läuft dann in R0…R1 bis 3.22 und bremst weich."""
    x = min(1., max(0., (t - R0) / (R1 - R0))); a = .22; v = 1 / (1 - a); q = v * x * x / (2 * a) if x < a else v * (x - a / 2) if x < 1 - a else 1 - v * (1 - x) ** 2 / (2 * a); return .22 + 3 * q
NACHT = [next(t / 100 for t in range(int(R0 * 100), int(R1 * 100) + 2) if tage(t / 100) >= i) for i in (1, 2, 3)]
PREISE = ("129", "119", "99", "79")
def dreh(t):
    z = 4 * math.sin(2 * math.pi * .19 * t)
    for n in NACHT: u = t - n + .20; z += 180 * _s(min(1., u / .46)) + (0 if u < .46 else 13 * math.exp(-(u - .46) * 4.2) * math.sin((u - .46) * 13)) if u > 0 else 0
    return z
def schild(t): return f"bilder/schild_{PREISE[sum(dreh(t) > 90 + 180 * i for i in range(3))]}.png"
_wink = haengt("schild", schild, (4.6, 6.4), (0, -1.9, 6.30), 6.35, ausschlag=21., rueck=schild, dreh=dreh, takt=1.55, daempfung=1.5, weg=T["home"] + .74, ab=.05)
KARTEN = {k: {**v, "ab": .05} for k, v in _wink.items()}
_g = stimmung(dict(stand=.22, sonne=(1.08, .97, .84), himmel=(.94, .96, 1.02)), (T["home"] - .2, 1.6, dict(stand=0., sonne=(.86, .66, .50), himmel=(.66, .62, .72), ding=(.92, .86, .84), papier=(.8, .8, .8))))
def licht(t):
    L = _g(t); c = tage(t); f = c - math.floor(c)
    if t < R0 or c >= 3.2199: return L
    s = _s(f / .40) * (1 - _s((f - .60) / .40)); rot = 1 - _s(min(f, 1 - f) / .46); nacht = lambda n, tag: np.array(n) * (1 - s) + np.array(tag) * s; w = _s((c - .22) / .20) * (1 - _s((c - 3.03) / .19))      # w: am Anfang und Ende weich vom und zum normalen Vormittagslicht
    neu = dict(sonne=np.array((1.08, .97, .84)) * s * (1.05, 1 - .28 * rot, 1 - .52 * rot), himmel=nacht((.25, .32, .58), (.94, .96, 1.02)), ding=nacht((.30, .36, .58), (1, 1, 1)), papier=nacht((.40, .47, .70), (1, 1, 1)))
    for k, x in neu.items(): L[k] = tuple(np.array(L.get(k, (1, 1, 1))) * (1 - w) + x * w)
    L["stand"] = f; return L
def folge(t): return (0, _s((t - T["home"] - .43) / .28))      # nur solange das Handy ihn ganz verdeckt (home+.40 bis +.98), verschwindet der Kopfhörer samt Schild: am Schluss schwebt das Logo über dem leeren Podest
def fokus(t, nah): f = lambda a, b, c: a + (b - a) * _s(c); return f(f(f(f(8.5, nah, (t - T["handy"]) / .9), 8.5, (t - T["raffer"]) / .9), 1., (t - T["passt"] - .5) / .9), nah, (t - T["home"] + .4) / .9)      # Schärfe: Kopfhörer -> Handy -> Kopfhörer -> beides -> Logo
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (10.5, -14.5, 128, 38, 9)]; WEDEL = [(19, 17, .95, 1), (17, 16, .9, 3)]
LOGO_HOEHE = 2.55; SCHLUSS_HOCH = 76; SCHLUSS_ZEILE = "p9"; NACHLAUF = 1.9; FUSSNOTE = "Preise beobachten: in Pro und Premium"
SPRECHERTEXT = dict(titel="Preis gefallen")
UNTERTITEL = dict(hoehe={"p1.1": 262, "p1.2": 262, "p2.1": 1110, "p2.2": 1502, "p3.1": 262, "p3.2": 262})      # über dem Kopfhörer ist Platz; beim Tippen über dem Eingabefeld, das auf drei Zeilen wächst
def _szenen():
    t0, s = szenenzeiten(SCHIRM, globals().get("DAUER", 99)); s["chat"] = round(T["raffer"] + 1.5 - T["handy"], 2); r = lambda n, t: round(t - t0[n], 3); w = getippt("Sag Bescheid, wenn die unter 80 € kosten:", T["tippen"], T["senden"] - .42)
    return dict(chat=dict(sek=s["chat"], runden=[dict(worte=[[a, r("chat", b), r("chat", c)] for a, b, c in w] + [["shop.example/kopfhoerer", r("chat", T["senden"]) - .34, r("chat", T["senden"]) - .33]], tast=[r("chat", T["handy"]) - 1, r("chat", T["senden"]) + .06], senden=r("chat", T["senden"]), denkt=r("chat", T["senden"]) + .16, antwort=r("chat", T["antwort"]))]),
                sperre=dict(sek=s["sperre"], uhr=[0, .01], banner=r("sperre", T["melden"])))
globals().update(bau(globals())); Z = _szenen(); _tipp = [T["handy"] + a + (b - a) * (k + .5) / len(w) for w, a, b in Z["chat"]["runden"][0]["worte"][:-1] for k in range(0, len(w), 2)]
TON = klaenge(SCHIRM, HEBEN, _tipp, [T["senden"]], T["logo"]) + [wisch(T["handy"] + .1, -16, 1), plopp(T["antwort"] + .02, 330, -15, -.2), wisch(T["raffer"] + .15, -15, -1), wisch(T["passt"] + .6, -16, 1), (T["melden"] + .02, "hinweis", dict(laut=-12)), (T["melden"] + .03, "brumm", dict(laut=-24)), (.02, "luft", dict(d=.9, von=.5, nach=-.4, f=(260, 1200), tief=.4, laut=-19))] + [
    x for i, n in enumerate(NACHT) for x in ((n - .22, "luft", dict(d=.5, von=.4, nach=-.4, f=(300, 1500), tief=.5, laut=-14)), (n + .02, "pappe", dict(laut=-15)), (n + .06, "glocke", dict(f=(523.25, 659.25, 1046.5)[i], laut=(-22, -21, -16)[i])))]
AMB = [(0, dict(wind=.05, voegel=.3)), (R0, dict(wind=.10, voegel=.45)), (R1, dict(wind=.05, voegel=.6)), (DAUER, dict(wind=.06, voegel=.6))]
if __name__ == "__main__": schreibe(globals()); print("Nächte", NACHT)
