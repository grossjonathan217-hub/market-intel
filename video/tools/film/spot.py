"""Baukasten für Kurzvideos (10–20 s): alles, was in jedem Spot gleich ist. Eine neue regie.py braucht nur noch Text, Handy-Fahrt, Bildschirme und Licht:
  from spot import *
  W = Sprechzeit(…); T = dict(…, home=…, logo=…); HANDYS, _hand = {"A": "blau"}, Spur(…); SCHIRM, HEBEN, …; licht = stimmung(…)
  globals().update(bau(globals()))            # ergänzt heb, karte, logo, SCHRIFT, DAUER, Geräusche … – was die regie.py selbst festlegt, bleibt
Zeiten: Bis zur Freigabe der Stimme kommen sie aus tools/sprechzeit_schaetzen.py (kostet nichts), danach aus der echten Aufnahme – an der regie.py ändert sich nichts.
Muster: projekte/nacht, preis, klausur, abos."""
import os, sys, json, math
import numpy as np
from regie_basis import *
from regie_basis import _s
FPS = 30
HELL, GLANZ, STAUB, GRUNDSCHAERFE = .92, .0032, 26, .35      # GRUNDSCHAERFE: kleinste Unschärfe des Sets (px), wenn fokus(t) auf der Wand liegt (etwa 8.5)
KANTEN = True                                                    # Umrisse scharfer Gegenstände säubern (komp.py)
LOGO_GR, ICON, LOGO_BILD = 5.6, (201, 394, 88), "../test6/bilder/komet_gross.png"
SEITE = {"icon": (.20, .09, .035)}; GRUND = {}; LEBENDIG = (); OHNE_LOCH = (); CLIPS = {}; KARTEN = {}; HEBEN = {}
LICHT = dict(sonne_morgen=(1, 1, 1), sonne_abend=(1, 1, 1), himmel_morgen=(1, 1, 1), himmel_abend=(1, 1, 1), ding_morgen=(1, 1, 1), ding_abend=(1, 1, 1))      # nur Platzhalter: Spots benutzen licht(t)
WEDEL = [(19, 17, .95, 1), (15, 15, .85, 2), (17, 16, .9, 3), (13, 14, .8, 4)]
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (-11, -1.5, 12, 46, 8), (10.5, -14.5, 128, 38, 9), (11, 9, 196, 52, -7)]
FENSTER = dict(u=(-5.6, 9.5), v=(-11.5, 12.5), sprosse_u=(2.2, 2.75), sprosse_v=(1.6, 2.2))
abend = ruhe = auftakt = lambda t: 0.

def stimmung(start, *stufen):
    """licht(t): Lichtstimmung über die Zeit. start = dict(stand=0…1 Sonnenstand, sonne, himmel, ding, lampe, glanz, papier: je (r, g, b)); stufen = (t0, dauer, dict(nur was sich ändert)[, kurve]).
    sonne/himmel: Faktoren auf die Set-Bilder; lampe: Lampe im Set; ding/glanz: Fenster- und Lampenlicht auf Handy und Metall; papier: Helligkeit von Karten."""
    g = dict(stand=0., sonne=(1, 1, 1), himmel=(1, 1, 1), ding=(1, 1, 1), lampe=(0, 0, 0), glanz=(0, 0, 0), papier=(1, 1, 1)); g.update(start)
    S = {k: Spur(v, *[(t0, d, z[k], *(rest or ("weich",))) for t0, d, z, *rest in stufen if k in z]) for k, v in g.items()}; return lambda t: {k: s(t) for k, s in S.items()}
def licht_aus(t, t0):
    """Glühlampe geht aus: 1 -> 0, glimmt kurz nach."""
    return 1. if t < t0 else math.exp(-((t - t0) / .085) ** 1.15)

def szenenzeiten(SCHIRM, DAUER):
    """Je App-Szene (Beginn, Länge): so lange, wie sie samt Übergang zu sehen ist."""
    t0, ende = {}, {}
    for L in SCHIRM.values():
        for i, x in enumerate(L):
            if not x[1].startswith("clip:"): t0[x[1]] = x[2]; ende[x[1]] = max(ende.get(x[1], 0), (L[i + 1][0] + L[i + 1][4] if i + 1 < len(L) else DAUER) - x[2] + .1)
    return t0, {k: round(max(.1, v), 2) for k, v in ende.items()}
def getippt(text, von, bis):
    """Wörter mit Tippzeiten für die Chat-Szene, gleichmäßig nach Länge verteilt."""
    w = text.split(); n = sum(len(x) + 1 for x in w); t = von; aus = []
    for x in w: d = (bis - von) * (len(x) + 1) / n; aus.append([x, round(t, 3), round(t + d * len(x) / (len(x) + 1), 3)]); t += d
    return aus
def haengt(name, bild, gr, punkt, laenge, ausschlag=16., rueck=None, dreh=None, takt=1.9, daempfung=1.6, auf=0., weg=99., loch=.415, **mehr):
    """Karte an einem Faden (Preisschild): pendelt aus und dreht sich wahlweise um die eigene Achse. punkt = Aufhängung (x, y, z) in cm, laenge = Faden, dreh(t) = Drehung in Grad, bild/rueck = Datei oder Funktion der Zeit."""
    def wink(t): return ausschlag * math.exp(-max(0., t) / daempfung) * math.cos(2 * math.pi * t / takt) + 1.3 * math.sin(2 * math.pi * .23 * t + 1)
    def lage(t):
        a = R(wink(t)); x, y_, z = punkt; l = laenge + gr[1] * loch; return np.array([x + l * math.sin(a), y_ - .02, z - l * math.cos(a), 0, -math.degrees(a), dreh(t) if dreh else 5 * math.sin(2 * math.pi * .19 * t)])
    def schnur(t): a = R(wink(t)); x, y_, z = punkt; return (x, y_, z), (x + laenge * math.sin(a), y_ - .02, z - laenge * math.cos(a))
    return {name: dict(bild=bild, **({"rueck": rueck} if rueck else {}), gr=gr, t=auf, ende=weg, lage=lage, faden=schnur, **mehr)}

def zahl(text, mitte, hoehe, eng=1.):
    """Plätze für eine 3D-Zahl aus ziffern.py: [(Zeichen, x), …], mittig um mitte."""
    br = {",": .40, ".": .36, " ": .30, "€": 1.02, "−": .86, "%": 1.3, "1": .72}; b = [br.get(c, .98) * hoehe * eng for c in text]; x = mitte - sum(b) / 2; aus = []
    for c, w in zip(text, b): c != " " and aus.append((c, x + w / 2)); x += w
    return aus
NETZ = {",": "zkomma", ".": "zpunkt", "€": "zeuro", "−": "zminus", "%": "zprozent", **{str(i): f"z{i}" for i in range(10)}}

# ------------------------------------------------ Geräusche, die sich aus dem Ablauf ergeben
wisch = lambda t, l=-12, r=1: (t - .06, "luft", dict(d=1.0, von=.6 * r, nach=-.5 * r, f=(220, 1300), tief=.7, laut=l))
plopp = lambda t, f=390, l=-18, s=0.: (t, "pop", dict(f=f, laut=l, seite=s))
def klaenge(SCHIRM, HEBEN, tippen=(), senden=(), bis=1e9):
    L = []; leiter = [1, 1.125, 1.25, 1.5, 1.25, 1.667]
    for s in SCHIRM.values():
        for ab, sz, _, art, d in s:
            if not art or ab > bis: continue
            if art in ("push", "zurueck"): L.append(wisch(ab, -12, 1 if art == "push" else -1))
            elif art == "hoch": L += [(ab - .04, "tick", dict(laut=-17)), (ab, "luft", dict(d=.8, von=0, nach=0, f=(300, 1900), tief=.2, laut=-15))]
            elif art == "runter": L.append((ab - .02, "luft", dict(d=.9, von=0, nach=0, f=(240, 1000), tief=.5, laut=-15)))
            else: L += [(ab, "tick", dict(laut=-17)), (ab + .02, "luft", dict(d=.8, von=0, nach=0, f=(240, 1500), tief=.5, laut=-14))]
    for i, (id, h) in enumerate(sorted(HEBEN.items(), key=lambda x: x[1][2])):
        if id != "icon" and h[2] < bis: L.append(plopp(h[2] + .03, 370 * leiter[i % 6], -19))
    L += [(t, "tipp", dict(laut=-24)) for t in tippen]; L += [(t + .02, "senden", dict(laut=-15)) for t in senden]; return L

def bau(G):
    """Ergänzt alles, was komp.py, mach.py und klang.py noch brauchen. G = globals() der regie.py."""
    T, W, neu = G["T"], G["W"], {}; hat = lambda n: n in G and G[n] is not globals().get(n)
    KA, HE, SC = G["KARTEN"], G["HEBEN"], G["SCHIRM"]; hk = G.get("LOGO_HANDY", "A")
    DAUER = neu["DAUER"] = G.get("DAUER") or math.ceil((W.schluss + G.get("NACHLAUF", 2.0)) * 10) / 10
    def heb(id, t): _, _, a, e, *_r = HE[id]; return abheben(t - a, .72, .86) * (1 - _s((t - e + .55) / .55))
    def karte(n, t):
        k = KA[n]
        if t < k["t"] or t > k["ende"]: return None
        if "blase" in k: return gedanke(k, t)
        if "lage" in k: return k["lage"](t), (_s((t - k["t"]) / k["an"]) if "an" in k else 1.) * (1 - _s((t - k["ende"] + k["ab"]) / k["ab"]) if "ab" in k else 1.), k
        return k["pose"](t) + schweb(t, len(n), 1.), wachsen((t - k["t"]) / 1.5), k
    neu["heb"], neu["karte"] = heb, karte
    # Schluss: das Icon löst sich vom Home-Bildschirm und wird zur 3D-Kachel; dazu die Schrift, jede Zeile mit ihrem Wort
    tl = T["logo"]; hoch = G.get("LOGO_HOEHE", 1.30); LO = neu["LOGO"] = Spur((0, -14.5, hoch - .4, 7, 0, -46), (tl + .1, 2.6, (0, -11.6, hoch, -2, 0, 14)), (tl + 1.8, 4.2, (0, -12.2, hoch + .06, -1, 0, -7), "weich")); gr = G["LOGO_GR"]; ic = G["ICON"]; handy = G["handy"]
    def logo(t):
        if t < tl: return None
        x = (t - tl) / 1.5; q = _s(min(1., x) ** .72); k0 = ic[2] / 402 * SB / gr; frei = LO(t) + schweb(t, 7, .8 * q)
        if handy(hk, t) is None or q >= 1: return frei, 1.
        h0 = handy(hk, tl); p = np.concatenate([schirm_punkt(h0, ic[0], ic[1], .42 * k0), h0[3:]]); return p * (1 - q) + frei * q, k0 + (1 - k0) * q
    neu["logo"] = logo; z = G.get("SCHLUSS_ZEILE", "p9"); ho = G.get("SCHLUSS_HOCH", 0); fa = dict(farbe=G["SCHLUSS_FARBE"]) if G.get("SCHLUSS_FARBE") else {}      # SCHLUSS_HOCH: Schrift so viele Pixel höher, SCHLUSS_FARBE: (r, g, b) statt Weiß
    neu["SCHRIFT"] = [dict(text="Dein Assistent", y=1256 - ho, gr=104, dicke=600, spur=-.026, von=W(z, "Dein") + .16, **fa), dict(text="von YPA", y=1372 - ho, gr=104, dicke=600, spur=-.02, von=W(z, "von") + .02, **fa), dict(text="Jetzt im App Store", y=1510 - ho, gr=56, dicke=540, spur=-.012, deck=.96, von=W(z, "Jetzt") + .05, **fa)]
    if G.get("FUSSNOTE"): neu["SCHRIFT"].append(dict(text=G["FUSSNOTE"], y=1612 - ho, gr=33, dicke=520, spur=0., deck=.88, von=W(z, "Jetzt") + .45, **fa))
    neu["schattenkraft"] = lambda k, t: _s((t - KA[k]["t"]) / .5 + (KA[k]["t"] <= 0)) * (1 - _s((t - (KA[k]["ende"] - .55)) / .52)) if k in KA else (_s((t - G["AUFTRITT"].get(k, -9)) / .7) if "AUFTRITT" in G else 1.) * (1 - _s((t - (tl + .70)) / .62))
    neu["BLATT"] = sorted({0., .5, 1.2, 2., *(round(v + d, 2) for v in T.values() for d in (0., .4, 1.0, 1.7) if 0 <= v + d < DAUER), round(DAUER - .1, 2)})
    echt = not any(j.get("geschaetzt") for j in W.j.values()); neu["STIMME"] = W.liste(**G.get("STIMMKLANG", dict(laut=3., druck=.3, farbe=0., zisch=7.))) if echt else []
    return {k: v for k, v in neu.items() if not hat(k)}
def schreibe(G):
    """python regie.py: Zeitpunkte für die App-Aufnahmen ablegen und den Ablauf zeigen."""
    os.makedirs(G["HIER"] + "/build", exist_ok=True); json.dump(G["Z"], open(G["HIER"] + "/build/zeiten.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Dauer", G["DAUER"], "s | " + "  ".join(f"{k} {v:.2f}" for k, v in G["T"].items())); print("Szenen:", "  ".join(f"{k} {v.get('sek')}" for k, v in G["Z"].items()))

__all__ = [k for k in globals() if not k.startswith("__")]      # auch _s (weicher Übergang 0…1)
