"""Regie für test6 – rund eine Minute, eine durchgehende Einstellung, festes Set, keine Schnitte. Ruhiger als test5, erklärt die App Funktion für Funktion.
Der Sprecher gibt den Takt vor: W("p2", "Donnerstag") ist die Sekunde, in der dieses Wort fällt; Bild, App und Geräusche hängen an diesen Wörtern.
  python regie.py      schreibt build/zeiten.json (Zeitpunkte für app_film.mjs) und zeigt den Zeitplan
Wird vom Compositor (komp.py), der Bewegungsprüfung und der Tonspur benutzt."""
import os, sys, json, math
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, "..", "..", "tools", "film"))
from regie_basis import *
from regie_basis import _s
FPS = 30
VORRAT_VON = "../test5"                                            # gleiches Set, gleiche Kurzvideos

# ---------- Sprecher: (Zeile, Stück, Zusatzpause davor); Texte: stimme/zeilen.json ----------
W = Sprechzeit(os.path.join(HIER, "stimme"), [
    ("p1", 1, 0), ("p1", 2, .18), ("p1", 3, .42), ("p1", 4, .60), ("p1", 5, .64), ("p1", 6, .52), ("p1", 7, .50), ("p1", 8, .60),   # Guten Morgen! | Darf ich … | Das ist dein Assistent. | kostenlos, | als Pro, | und als Premium. | Und bei Premium … | Komm, ich zeig's dir mal.
    ("p2", 1, .82), ("p2", 2, .24), ("p2", 3, .28), ("p2", 4, 1.65),                                                     # hundert Sachen | Schreib sie ihm | Donnerstag … | Und, siehst du? Steht schon alles im Kalender.
    ("p3", 1, 2.70), ("p3", 2, .55), ("p3", 3, 1.15), ("p3", 4, .68),                                                    # Lernplan | Jeden Tag … einfach abhaken | Und morgens | Stundenplan, Hausaufgaben, Termine
    ("p4", 1, 1.35), ("p4", 2, .55), ("p4", 3, 1.00), ("p5", 1, 1.30), ("p5", 2, .85),                                   # bevor du was vergisst | Probe-Abo | Abos im Monat | mehr Zeit | Kopf frei
    ("p6", 1, 2.2), ("p6", 2, .60)], start=.60)                                                                          # Dein Assistent von YPA! | Jetzt im App Store!
_ende = lambda z, w, n=1: W(z, w, n, ende=True)

# ---------- Zeitplan (Sekunden) ----------
T = dict(entsperren=_ende("p1", "vorstellen") + .12, icon=W("p1", "dein") - .18, oeffnen=_ende("p1", "Assistent") + .22, frei=W("p1", "kostenlos") - .10, pro=W("p1", "Pro") - .72, premium=W("p1", "Premium") - .88, nah=W("p1", "bei") - .35,
         chat=W("p1", "Komm") + .20, gedanken=W("p2", "hundert") - .55, hinein=W("p2", "Schreib") + .15, tippen=W("p2", "Donnerstag"), senden=_ende("p2", "Geburtstag") + .30, kalender=W("p2", "alles") - .40,
         lernen=W("p3", "Für") - .45, heute=W("p3", "morgens") - .50, abend=_ende("p3", "Termine") + .55, erinnerung=W("p4", "Und") - .35, probe=W("p4", "Probe") - .55, abos=W("p4", "Dann") - .10,
         bericht=W("p5", "So") - .55, freunde=W("p5", "Menschen") - .45, ruhe=W("p5", "Und") - .75, home=W("p6", "Dein") - 1.35, logo=W("p6", "Dein") - .85)
DAUER = math.ceil((W.schluss + 2.7) * 10) / 10

# ---------- Handys ----------
HANDYS = {"A": "blau", "B": "silber", "C": "gold"}
_phi = Spur(0, (T["pro"], 1.45, 120), (T["premium"], 1.45, 240))                     # Karussell: 120° je Tarif
_rx = Spur(15.5, (T["oeffnen"] + .25, 1.6, 5.7), (T["nah"] - .05, 1.3, 15.5, "ab"))  # seitlicher Abstand der hinteren Handys (kommen herein / gleiten hinaus)
_front = Spur((-.6, -17.5, -.3, -9, 3, -60), (-.45, 2.6, (0, -9.2, 0, -3, 0, 4)), (1.1, 2.6, (0, -8.7, 0, -2, 0, 9), "weich"), (T["entsperren"] - .1, 1.7, (0, -10.6, -.35, -3, 0, -4)), (T["oeffnen"] + .15, 1.7, (0, -6.2, -.2, -3, 0, -3)))      # Auftakt: dreht sich mit Schwung nach vorn; nah ans Icon; Platz für alle drei
_c = Spur((0, -6.2, -.2, -3, 0, -3),
          (T["nah"] - .05, 1.7, (.25, -17.6, -1.9, -4, .8, -10), "weich"), (T["nah"] + 1.5, 2.6, (-.1, -18.2, -1.0, -3, .4, -4), "weich"),                               # Premium genauer: ganz nah, die Funktionen ziehen vorbei
          (T["chat"] - .15, 1.6, (0, -4.6, .15, -3, 0, 6), "weich"),                                                                                                  # weiter Blick: Platz für die Gedankenblasen
          (T["hinein"] + 1.35, 1.9, (.10, -17.4, 2.55, -5, .8, -9), "weich"), (T["tippen"] + .9, 3.2, (-.05, -17.9, 2.35, -4, .5, -4), "weich"),                         # nah an Eingabefeld und Tastatur
          (T["senden"] + .10, 1.6, (.05, -17.0, -2.3, -3, .5, -4), "weich"), (T["senden"] + 1.7, 2.0, (0, -17.3, -2.1, -3, .4, -1), "weich"),                            # das Gespräch
          (T["kalender"] - .1, 1.5, (-.55, -11.6, .35, -3, -1.0, 12), "weich"), (T["kalender"] + 1.5, 3.0, (-.62, -12.0, .45, -3, -.8, 7), "weich"),
          (T["lernen"] - .1, 1.6, (.12, -17.4, -3.3, -4, .8, -10), "weich"), (T["lernen"] + 1.6, 2.6, (0, -17.8, -2.7, -4, .5, -5), "weich"), (W("p3", "Jeden") + .1, 2.4, (-.12, -17.9, -.4, -3, 0, 3), "weich"),
          (T["heute"] - .1, 1.6, (.15, -13.2, -.6, -4, 1.0, -9), "weich"), (T["heute"] + 1.6, 3.0, (0, -17.2, -.3, -3, .4, -3), "weich"),
          (T["erinnerung"] - .35, 1.6, (0, -13.6, -2.1, -3, 0, 8), "weich"), (T["erinnerung"] + 1.4, 3.0, (0, -15.6, -1.7, -3, 0, 3), "weich"),
          (T["abos"] - .05, 1.6, (.1, -16.6, -2.5, -4, .6, -7), "weich"), (T["abos"] + 1.5, 2.2, (0, -17.0, -2.3, -3, .3, -3), "weich"),
          (T["bericht"] - .1, 1.6, (.15, -11.6, -1.3, -4, .8, -10), "weich"), (T["bericht"] + 1.5, 2.8, (.05, -11.9, -1.2, -4, .6, -4), "weich"),
          (T["ruhe"], 2.2, (0, -7.6, 0, -2, 0, -6), "weich"), (T["ruhe"] + 2.0, 3.4, (0, -8.6, 0, -2, 0, 5), "weich"),
          (T["logo"] + .05, 1.6, (0, -1., -24, -16, 0, 4), "ab"))

def handy(k, t):
    """Pose (x, y, z, rx, ry, rz) oder None, wenn nicht im Bild."""
    if k == "C" and t >= T["nah"] - .05: return None if t > T["logo"] + 1.4 else _c(t) + schweb(t, 3)
    if t > T["nah"] + 1.3: return None
    if k != "A" and t < T["oeffnen"] + .25: return None
    th = {"A": 0, "B": 120, "C": 240}[k] - _phi(t); f = _front(t); c, s = math.cos(R(th)), math.sin(R(th)); tief = 6.4
    return np.array([_rx(t) * s, f[1] + tief * (1 - c), f[2] + .35 * (1 - c), f[3], f[4], f[5] * max(0, c) - 17 * s]) + schweb(t, {"A": 1, "B": 2, "C": 3}[k])

def schattenkraft(k, t):
    """0…1: Schatten kommender und gehender Dinge blenden weich ein und aus (sonst springt das Licht an der Wand, sobald sie ins Set kommen)."""
    if k in KARTEN: z = KARTEN[k]; return _s((t - z["t"]) / .5) * (1 - _s((t - (z["ende"] - .55)) / .52))
    if k == "C": return _s((t - (T["oeffnen"] + .25)) / .65) * (1 - _s((t - (T["logo"] + .75)) / .62))
    return (1. if k == "A" else _s((t - (T["oeffnen"] + .25)) / .65)) * (1 - _s((t - (T["nah"] + .45)) / .8))


# ---------- Bildschirm-Inhalte ----------
# (ab, szene, szenen-startzeit, übergang, dauer)  Übergänge: hoch = Entsperren, push/zurueck = iOS-Wischen, runter = Sperrbildschirm fällt, oeffnen:szene/element = wächst aus diesem Element (Icon, Mitteilung)
_probe0 = T["abos"] + .12
SCHIRM = {
    "A": [(0, "clip:smile+sperre_oben", 0, None, 0), (T["entsperren"], "home_morgen", T["entsperren"], "hoch", .80), (T["oeffnen"], "tarif_free", T["frei"] - .35, "oeffnen:home_morgen/icon", .62)],
    "B": [(0, "tarif_pro", T["pro"] + .45, None, 0)],
    "C": [(0, "tarif_premium", T["premium"] + .45, None, 0), (T["chat"], "chat", T["chat"] + .25, "push", .72), (T["kalender"], "kalender", T["kalender"] + .3, "push", .72),
          (T["lernen"], "lernen", T["lernen"] + .3, "push", .72), (T["heute"], "heute", T["heute"] + .2, "zurueck", .72), (T["erinnerung"] - .25, "erinnerung", T["erinnerung"], "runter", .70),
          (_probe0, "abos", T["abos"] + .3, "oeffnen:erinnerung/abowarnung", .66), (T["bericht"], "bericht", T["bericht"] + .3, "push", .72),
          (T["ruhe"] + .15, "clip:ruhe2+sperre_abend", T["ruhe"] + .15, "runter", 1.1), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)],
}
# Statusleiste je Szene (build/app/status_<id>.png) – bleibt bei allen Übergängen fest stehen
STATUS = {**{x: "m" for x in ("tarif_free", "tarif_pro", "tarif_premium", "chat", "kalender", "lernen", "heute")}, "home_morgen": "mh", "bericht": "n", "abos": "n", "home": "home", "home_leer": "home", **{x: "leer" for x in ("clip:smile+sperre_oben", "clip:ruhe2+sperre_abend", "erinnerung")}}

# ---------- Zeitpunkte für die App-Aufnahmen (Sekunden ab Szenenbeginn) ----------
def _szenen():
    t0 = {}; ende = {}
    for L in SCHIRM.values():
        for i, x in enumerate(L):
            if not x[1].startswith("clip:"): t0[x[1]] = x[2]; ende[x[1]] = (L[i + 1][0] + L[i + 1][4] if i + 1 < len(L) else DAUER) - x[2] + .1
    r = lambda s, t: round(t - t0[s], 3); sek = lambda s: round(max(.1, ende[s]), 2)
    gesprochen = [("Donnerstag", "Donnerstag"), ("Mathe-Prüfung,", "Mathe"), ("Freitag", "Freitag"), ("15 Uhr", None), ("Zahnarzt", "Zahnarzt"), ("und", "und"), ("Samstag", "Samstag"), ("hat", "hat"), ("Lena", "Lena"), ("Geburtstag", "Geburtstag")]
    w = [[txt, *(None, None)] if g is None else [txt, W("p2", g), _ende("p2", g)] for txt, g in gesprochen]
    w[3][1], w[3][2] = w[2][2] - .12, w[4][1] - .03; w[2][2] -= .15                   # „15 Uhr“ steht nur im Text
    m = T["erinnerung"]
    return dict(tarif_free=dict(sek=round(T["pro"] + 1.6 - t0["tarif_free"], 2)), tarif_pro=dict(sek=round(T["nah"] + 1.4 - t0["tarif_pro"], 2)), tarif_premium=dict(sek=round(T["chat"] + .9 - t0["tarif_premium"], 2), rollen=[r("tarif_premium", T["nah"] + 1.15), r("tarif_premium", T["chat"] - .15), 430]),
                chat=dict(sek=sek("chat"), worte=[[a, r("chat", b), r("chat", c)] for a, b, c in w], tast=[r("chat", T["hinein"] - .10), r("chat", T["senden"] + .06)], senden=r("chat", T["senden"]), denkt=r("chat", T["senden"] + .42), antwort=r("chat", T["senden"] + .98), schnuppe=r("chat", T["chat"] + 1.0)),
                kalender=dict(sek=sek("kalender")), lernen=dict(sek=sek("lernen"), tage=r("lernen", W("p3", "Jeden") - .05), haken=r("lernen", W("p3", "abhaken") + .12)),
                heute=dict(sek=sek("heute"), rollen=[r("heute", W("p3", "ansteht") + .15), r("heute", W("p3", "dein") - .02)]), erinnerung=dict(sek=sek("erinnerung"), eins=r("erinnerung", W("p4", "meldet") - .45), zwei=r("erinnerung", T["probe"]), einsweg=99),
                abos=dict(sek=sek("abos"), zaehl=[.10, r("abos", W("p4", "kosten") + .10)]), bericht=dict(sek=sek("bericht")))

# ---------- Abhebende Bedienelemente der echten App ----------
# id: (handy, szene, element, start, ende, höhe cm, vergrößerung, versatz (x, z) cm, drehung (rx, ry, rz) relativ)
HEBEN = {
    "icon": ("A", "home_morgen", T["icon"], T["oeffnen"] + .03, 2.6, 1.75, (0, -.10), (-3, 0, 10)),
    "free": ("A", "tarif_free", T["frei"] + .02, T["pro"] + .45, 2.3, 1.22, (0, -.30), (2, 0, 4)),
    "pro": ("B", "tarif_pro", T["pro"] + .92, T["premium"] + .42, 2.3, 1.22, (0, -.24), (2, 0, 4)),
    "premium": ("C", "tarif_premium", T["premium"] + .92, T["nah"] + 1.05, 2.4, 1.20, (0, -.22), (2, 0, 4)),
    "eingabe": ("C", "chat", T["tippen"] - .45, T["senden"] - .05, 1.5, 1.16, (0, .30), (1, 0, 3)),
    "frage": ("C", "chat", T["senden"] + .75, T["senden"] + 1.9, .8, 1.05, (-.14, -.10), (0, 0, 3)),
    "antwort": ("C", "chat", T["senden"] + 1.50, T["kalender"] + .02, 1.3, 1.08, (.24, -.16), (1, 0, 4)),
    "termin0": ("C", "kalender", T["kalender"] + 1.25, T["lernen"] + .02, 1.1, 1.06, (.05, -.02), (1, 0, -4)),
    "termin1": ("C", "kalender", T["kalender"] + 1.45, T["lernen"] + .08, 1.5, 1.06, (.10, -.05), (1, 0, -4)),
    "termin2": ("C", "kalender", T["kalender"] + 1.65, T["lernen"] + .14, 1.9, 1.06, (.15, -.05), (1, 0, -4)),
    "klausur": ("C", "lernen", W("p3", "Lernplan") - .30, W("p3", "Jeden") + .35, 1.9, 1.10, (0, -.05), (2, 0, 4)),
    "einheit": ("C", "lernen", W("p3", "kleines") - .30, T["heute"] - .02, 1.7, 1.10, (.24, -.05), (1, 0, -3)),
    "kachel0": ("C", "heute", W("p3", "Und", 2) + 0.62, W("p3", "ansteht") + 0.00, 1.0, 1.06, (-.12, .1), (0, 0, 3)),
    "kachel1": ("C", "heute", W("p3", "Und", 2) + 0.72, W("p3", "ansteht") + 0.05, 1.4, 1.06, (0, .1), (0, 0, 3)),
    "kachel2": ("C", "heute", W("p3", "Und", 2) + 0.82, W("p3", "ansteht") + 0.10, 1.8, 1.06, (.12, .1), (0, 0, 3)),
    "zeile0": ("C", "heute", W("p3", "Stundenplan") - .22, W("p3", "Hausaufgaben") + .28, 1.6, 1.09, (0, .02), (1, 0, 3)),
    "zeile1": ("C", "heute", W("p3", "Hausaufgaben") - .22, W("p3", "Termine") + .22, 1.6, 1.09, (0, .02), (1, 0, 3)),
    "zeile2": ("C", "heute", W("p3", "Termine") - .24, T["erinnerung"] - .20, 1.6, 1.09, (0, .02), (1, 0, 3)),
    "banner": ("C", "erinnerung", W("p4", "meldet") + .22, W("p4", "Probe") - .05, 2.0, 1.12, (0, .02), (3, 0, -4)),
    "abowarnung": ("C", "erinnerung", T["probe"] + .68, T["abos"] + .10, 2.2, 1.12, (0, -.10), (3, 0, 4)),
    "probeabo": ("C", "abos", T["abos"] + 1.30, T["bericht"] + .02, 1.6, 1.09, (0, -.05), (1, 0, -3)),
    "bericht": ("C", "bericht", T["bericht"] + 1.75, T["ruhe"] + .25, 1.8, 1.12, (0, .15), (2, 0, 4)),
}
def heb(id, t):
    """0…1: wie weit das Element vom Bildschirm abgehoben ist (feder hinaus, weich zurück)."""
    _, _, a, e, *_ = HEBEN[id]; return abheben(t - a, .72, .86) * (1 - _s((t - e + .55) / .55))

# ---------- Schwebende Karten: Kurzvideos und Gedankenblasen ----------
# name: clip (Kurzvideo), Größe cm (b, h), Start am Handy (Element-Mitte in pt, Breite pt), Startzeit, Ende, Spur der freien Pose; Gedankenblasen ploppen auf und werden bei „hinein“ in das Eingabefeld gesogen
KARTEN = {
    "geburtstag": dict(clip="geburtstag", gr=(4.7, 6.27), aus=("C", (307, 640), 46), t=T["kalender"] + 1.9, ende=T["lernen"] + 1.35, von=0.,
                       pose=Spur((1.45, -17.2, -3.9, -4, -2, -15), (T["kalender"] + 1.9, 3.6, (1.28, -17.8, -3.6, -3, -1.5, -6), "weich"), (T["lernen"] - .15, 1.7, (11.5, -13.5, -7.2, 0, -10, -44), "weich"))),
    "freunde": dict(clip="freunde", gr=(5.0, 6.67), aus=("C", (337, 292), 62), t=T["freunde"], ende=T["ruhe"] + 1.8, von=0.,
                    pose=Spur((-1.35, -16.6, -4.1, -4, 2, 16), (T["freunde"], 3.8, (-1.15, -17.2, -3.8, -3, 1.5, 6), "weich"), (T["ruhe"] - .15, 2.0, (-11.5, -12, -6.8, 0, 10, 42), "weich"))),
}
_GEDANKEN = [("mathe", -3.02, 6.5, -9.4, 5), ("zahnarzt", 2.98, 7.0, -8.4, -6), ("lena", -2.98, 2.70, -8.3, -5), ("referat", 3.06, 3.20, -9.6, 6), ("mama", 2.95, -.65, -8.2, -5), ("vertrag", -3.06, -1.12, -9.7, 6), ("einkauf", 3.02, -6.25, -9.2, 5), ("training", -2.95, -6.70, -8.3, -6)]      # Lücke über den unteren beiden: Eingabefeld bzw. Sprechertext
KARTEN.update(gedanken(_GEDANKEN, T["gedanken"], T["hinein"] + .30, sog=[0, 3, 1, 5, 2, 6, 4, 7]))
def karte(n, t):
    """(freie Pose, Anteil 0 = am Handy … 1 = frei, Eintrag) der Karte; Clips wachsen aus dem Handy heraus, Gedankenblasen werden hineingesogen."""
    k = KARTEN[n]
    if t < k["t"] or t > k["ende"]: return None
    if "blase" in k: return gedanke(k, t)
    q = wachsen((t - k["t"]) / 1.5)
    return k["pose"](t) + schweb(t, len(n), 1.), q, k

# ---------- Logo-Kachel ----------
LOGO = Spur((0, -14.5, .9, 7, 0, -46), (T["logo"] + .1, 2.8, (0, -11.6, 1.30, -2, 0, 14)), (T["logo"] + 1.9, 4.2, (0, -12.2, 1.36, -1, 0, -7), "weich"))
LOGO_GR, ICON = 5.6, (201, 394, 88)                               # Kantenlänge cm; Lage und Größe des Icons auf dem Home-Bildschirm (pt)
def logo(t):
    """(Pose, Maßstab): das Icon löst sich vom Home-Bildschirm und wird zur 3D-Kachel."""
    if t < T["logo"]: return None
    x = (t - T["logo"]) / 1.6; q = _s(min(1., x) ** .72); k0 = ICON[2] / 402 * SB / LOGO_GR; frei = LOGO(t) + schweb(t, 7, .8 * q); hp = handy("C", t)
    if hp is None or q >= 1: return frei, 1.
    p = np.concatenate([schirm_punkt(handy("C", T["logo"]), ICON[0], ICON[1], .42 * k0), handy("C", T["logo"])[3:]]); return p * (1 - q) + frei * q, k0 + (1 - k0) * q

# ---------- Licht: ein Tag vergeht ----------
abend = Spur(0, (T["abend"], 2.0, 1, "weich"))       # 0 = Morgen, 1 = goldener Abend
ruhe = Spur(0, (T["ruhe"], 2.5, 1, "weich"))         # alles wird langsamer
daemmerung = Spur(0, (T["logo"] - .1, 2.3, 1, "weich"))   # die Sonne geht, blaue Stunde: das Logo leuchtet, die Schrift ist gut lesbar
auftakt = Spur(1, (-.5, 2.8, 0))                    # 1 -> 0: die Sonne wandert herein

# ---------- Endkarte (liegt über dem fertigen Bild, siehe tools/film/schrift.py) ----------
SCHRIFT = [dict(text="Dein Assistent", y=1256, gr=104, dicke=600, spur=-.026, von=W("p6", "Dein") + .16), dict(text="von YPA", y=1372, gr=104, dicke=600, spur=-.02, von=W("p6", "von") + .02),      # jede Zeile erscheint, wenn sie gesagt wird
           dict(text="Jetzt im App Store", y=1510, gr=56, dicke=500, spur=-.012, deck=.88, von=W("p6", "Jetzt") + .05)]
SCHREIBWEISE = {"p1.5": "als Pro"}                                     # gesprochen mit Pause ("als Pro, und als Premium"), geschrieben ohne Komma
# Word-Dokument mit dem Sprechertext (sprechertext.py)
KAPITEL = {"p1.1": "Begrüßung", "p1.4": "Kostenlos, Pro und Premium", "p2.1": "Einfach alles aufschreiben", "p3.1": "Lernplan zum Abhaken", "p3.3": "Der Tag auf einen Blick", "p4.1": "Erinnerungen und Abos", "p5.1": "Mehr Zeit, Kopf frei", "p6.1": "Schluss"}
SPRECHERTEXT = dict(titel="Sprechertext", zeile=f"YPA-Werbevideo „Dein Assistent“, {round(DAUER)} Sekunden, mit Startzeit für jeden Abschnitt")
# Fassung mit mitlaufendem Sprechertext (mach.py … schnitt text): Text und Zeiten kommen aus der Aufnahme, hier nur Ausnahmen
UNTERTITEL = dict(farben={"Premium": (118, 208, 246)}, umbruch={"p2.4": "Und, siehst du? // Steht schon alles im Kalender.", "p3.2": "Jeden Tag ein kleines Stück, // und wenn du's geschafft hast: // einfach abhaken."},
                  hoehe={"p2.4": 1500, "p3.2": [1285, 1165, 1165]})     # 30 s: neue Termine bleiben frei; 38 s: gleitet mit dem Handy hoch, Klausur-Karte und "Erledigt" bleiben frei

# ---------- Aussehen ----------
HELL = .92                                                        # Leuchtkraft der Bildschirme (1 = reines Weiß)
GLANZ = .0032                                                     # Reflexion des entspiegelten Deckglases bei senkrechtem Blick
LICHT = dict(sonne_morgen=(3.15, 1.66, .46), sonne_abend=(3.5, 1.55, .28), himmel_morgen=(1., 1., 1.), himmel_abend=(.74, .64, .70),
             ding_morgen=(1.06, .99, .90), ding_abend=(1.24, .95, .70),   # Lichtfarbe auf Handy, Karten und Logo
             sonne_daemmerung=(.13, .10, .08), himmel_daemmerung=(.52, .64, .90), ding_daemmerung=(.52, .68, 1.05))   # Faktoren auf die Abendfarben
STAUB = 46                                                        # schwebende Staubteilchen im Sonnenlicht
LEBENDIG = ("eingabe", "frage", "antwort", "termin0", "termin1", "termin2", "klausur", "einheit", "kachel0", "kachel1", "kachel2", "zeile0", "zeile1", "zeile2", "probeabo", "bericht")   # aus dem laufenden Bild geschnitten: bewegt sich weiter wie in der App
GRUND = {"banner": (44, 34, 30), "abowarnung": (44, 34, 30)}      # BGR-Grundfarbe hinter halbdurchsichtigen Elementen
SEITE = {"premium": (.16, .36, .58), "pro": (.50, .48, .46), "free": (.05, .05, .05), "icon": (.20, .09, .035), "klausur": (.05, .16, .42)}   # Kantenfarbe (BGR, linear)
OHNE_LOCH = ("icon", "free", "pro", "premium", "banner", "abowarnung")   # hier blendet schon die App-Aufnahme das Element aus
CLIPS = {
    "smile": dict(foto="bilder/foto_einladend.jpg", ordner="smile_foto", von=4, bis=16, lauf=Spur(14.7, (-.1, 3.2, 4.1))),                # morgens: öffnet die Augen und lächelt (Clip rückwärts)
    "ruhe2": dict(foto="bilder/foto_einladend.jpg", ordner="smile_foto", von=4, bis=16, lauf=Spur(4.4, (.8, 3.2, 15.2, "weich"))),   # abends: schließt zufrieden die Augen
    "geburtstag": dict(foto="bilder/foto_geburtstag.jpg", tempo=.30, von=4, bis=32),
    "freunde": dict(foto="bilder/foto_freunde.jpg", tempo=.34, von=3),
}
BLATT = sorted({0., .5, 1.2, 2., *(round(v + d, 2) for v in T.values() for d in (0., .35, 1.0, 1.9) if v + d < DAUER), round(DAUER - .1, 2)})

# ---------- Licht durchs Fenster: Palmwedel und Sprossen (cm in der Ebene quer zur Sonne; Bildausschnitt etwa u -5…5, v -13…13) ----------
WEDEL = [(19, 17, .95, 1), (15, 15, .85, 2), (17, 16, .9, 3), (13, 14, .8, 4)]             # Länge, Blattpaare, Blattbreite, Variante
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (-11, -1.5, 12, 46, 8), (10.5, -14.5, 128, 38, 9), (11, 9, 196, 52, -7)]   # u, v, Winkel, Abstand zur Wand (Weichheit), Drehung bis zum Abend
FENSTER = dict(u=(-5.6, 9.5), v=(-11.5, 12.5), sprosse_u=(2.2, 2.75), sprosse_v=(1.6, 2.2))

# ---------- Geräusche (bildgenau zu den Bewegungen oben; Lautstärke in dB) ----------
Z = _szenen(); _t0 = {x[1]: x[2] for L in SCHIRM.values() for x in L}; _tipp = [_t0["chat"] + a + (b - a) * (k + .5) / len(w) for w, a, b in Z["chat"]["worte"] for k in range(0, len(w), 2)]
_wisch = lambda t, l=-12, r=1: (t - .06, "luft", dict(d=1.0, von=.6 * r, nach=-.5 * r, f=(220, 1300), tief=.7, laut=l))
_plopp = lambda t, f=390, l=-18, s=0.: (t, "pop", dict(f=f, laut=l, seite=s))
_LEITER = [1, 1.25, 1.125, 1.5, 1.25, 1.667, 1.5, 2]                 # Tonstufen für die Gedankenblasen: harmonisch, leicht ansteigend
TON = [
    (-.25, "luft", dict(d=1.9, von=.7, nach=-.1, f=(180, 900), tief=1., laut=-9, spitze=.30)), (1.0, "schimmer", dict(d=1.0, laut=-32)),
    (T["entsperren"] - .04, "tick", dict(laut=-16)), (T["entsperren"], "luft", dict(d=.8, von=0, nach=0, f=(300, 1900), tief=.2, laut=-15)),
    _plopp(T["icon"] + .02, 330, -17), (T["icon"] + .05, "schimmer", dict(d=1.1, laut=-27)), (T["oeffnen"], "tick", dict(laut=-17)), (T["oeffnen"] + .02, "luft", dict(d=.8, von=0, nach=0, f=(240, 1500), tief=.5, laut=-14)),
    (T["oeffnen"] + .25, "luft", dict(d=1.3, von=-.8, nach=.5, f=(170, 700), tief=.8, laut=-14)), _plopp(T["frei"] + .04, 360, -17),
    (T["pro"] - .03, "luft", dict(d=1.3, von=.8, nach=-.7, f=(200, 1050), tief=.8, laut=-12)), _plopp(T["pro"] + .94, 410, -17),
    (T["premium"] - .03, "luft", dict(d=1.3, von=.8, nach=-.7, f=(200, 1100), tief=.8, laut=-11.5)), _plopp(T["premium"] + .94, 470, -16), (T["premium"] + .92, "schimmer", dict(d=1.2, laut=-25)),
    (T["nah"] - .05, "luft", dict(d=1.6, von=-.2, nach=.2, f=(160, 800), tief=.9, laut=-13)), *[(T["nah"] + 1.5 + i * .33, "tick", dict(f=2400 + 90 * i, laut=-31, seite=.2)) for i in range(5)],
    _wisch(T["chat"]), *[_plopp(KARTEN[n]["t"] + d, f * _LEITER[i], l, .55 * (1 if x > 0 else -1)) for i, (n, x, *_) in enumerate(_GEDANKEN) for d, f, l in ((-.17, 660, -33), (.03, 300, -20))],
    *[_plopp(KARTEN[n]["rein"] + .66, 560 * _LEITER[i], -25, .2 * (1 if x > 0 else -1)) for i, (n, x, *_) in enumerate(_GEDANKEN)], (T["hinein"] - .1, "luft", dict(d=.5, von=0, nach=0, f=(260, 1100), tief=.3, laut=-20)), (T["hinein"] + .35, "luft", dict(d=1.7, von=-.3, nach=.2, f=(240, 1500), tief=.5, laut=-16)),
    *[(t, "tipp", dict(laut=-24)) for t in _tipp], (T["senden"] + .02, "senden", dict(laut=-15)), _plopp(T["senden"] + 1.0, 330, -15, -.2),
    _wisch(T["kalender"]), *[_plopp(T["kalender"] + .62 + i * .26, 380 + 50 * i, -20, -.2) for i in range(3)], (T["kalender"] + 1.88, "luft", dict(d=.8, von=.1, nach=.6, f=(260, 1200), tief=.4, laut=-16)),
    _wisch(T["lernen"]), _plopp(HEBEN["klausur"][2] + .02, 350, -18), *[(_t0["lernen"] + Z["lernen"]["tage"] + .2 + i * .09, "tick", dict(f=2300 + 120 * i, laut=-28, seite=-.3 + .1 * i)) for i in range(7)], _plopp(HEBEN["einheit"][2] + .02, 400, -19),
    (_t0["lernen"] + Z["lernen"]["haken"], "tick", dict(laut=-15)), (_t0["lernen"] + Z["lernen"]["haken"] + .14, "glocke", dict(f=1174.66, laut=-22)),
    _wisch(T["heute"], -12, -1), *[_plopp(T["heute"] + .45 + i * .13, 420 + 60 * i, -22, -.3 + .3 * i) for i in range(3)], *[_plopp(HEBEN[f"zeile{i}"][2] + .03, 370 + 45 * i, -19) for i in range(3)],
    (T["abend"] - .1, "luft", dict(d=2.2, von=-.7, nach=.7, f=(150, 620), tief=1., laut=-13, spitze=.5)), (T["erinnerung"] - .27, "luft", dict(d=.8, von=0, nach=0, f=(260, 1100), tief=.4, laut=-16)),
    (_t0["erinnerung"] + Z["erinnerung"]["eins"] + .04, "hinweis", dict(laut=-15)), (_t0["erinnerung"] + Z["erinnerung"]["eins"] + .06, "brumm", dict(laut=-22)), (T["probe"] + .02, "luft", dict(d=.6, von=0, nach=.1, f=(300, 1200), tief=.2, laut=-19)), _plopp(T["probe"] + .70, 380, -18),
    (T["abos"] + .08, "tick", dict(laut=-17)), (T["abos"] + .10, "luft", dict(d=.8, von=0, nach=0, f=(240, 1500), tief=.5, laut=-14)), (_t0["abos"] + Z["abos"]["zaehl"][0] + .30, "zaehler", dict(d=round(Z["abos"]["zaehl"][1] - Z["abos"]["zaehl"][0] - .5, 2), n=24, laut=-27)), _plopp(T["abos"] + 1.37, 400, -19),
    _wisch(T["bericht"]), (_t0["bericht"] + .12, "zaehler", dict(laut=-25)), _plopp(T["bericht"] + 1.77, 390, -19),
    (T["freunde"] - .02, "luft", dict(d=.8, von=-.1, nach=-.6, f=(260, 1200), tief=.4, laut=-16)), (T["ruhe"] - .02, "luft", dict(d=1.9, von=.3, nach=-.2, f=(150, 640), tief=.9, laut=-14, spitze=.45)),
]                                                                 # ab dem Logo bewusst kein Geräusch mehr (Wunsch): nur leise Abendluft und die Stimme
STIMME = W.liste(laut=3., druck=.3, farbe=0., zisch=7., p6=dict(laut=3.5, druck=.45))      # farbe 0: Katjas eigener Klang bleibt, wie sie ausgesucht wurde; zisch: ihre scharfen S-Laute etwas weicher
SCHLUSS = [x for x in STIMME if "/p6" in x[1]]
AMB = [(0, dict(wind=.05, voegel=.6)), (1.5, dict(wind=.07, voegel=1.)), (T["entsperren"] + 1, dict(wind=.05, voegel=.45)), (T["abend"], dict(wind=.05, voegel=.4)), (T["abend"] + 1.8, dict(wind=.07, voegel=0, grillen=.5)), (T["bericht"], dict(wind=.05, voegel=0, grillen=.35)), (T["ruhe"] + 1, dict(wind=.08, voegel=0, grillen=.9)), (DAUER, dict(wind=.07, voegel=0, grillen=.8))]

if __name__ == "__main__":
    os.makedirs(HIER + "/build", exist_ok=True); json.dump(Z, open(HIER + "/build/zeiten.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Dauer", DAUER, "s | " + "  ".join(f"{k} {v:.2f}" for k, v in T.items())); print("Szenen:", "  ".join(f"{k} {v['sek']}" for k, v in Z.items()))
