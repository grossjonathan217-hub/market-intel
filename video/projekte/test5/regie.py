"""Regie für test5 – eine einzige durchgehende Einstellung, festes Set, keine Schnitte.
Wird vom Compositor (komp.py), der Bewegungsprüfung und der Tonspur benutzt. Einheiten: cm, Grad, Sekunden. +X rechts, +Y vom Betrachter weg, +Z oben."""
import math
import numpy as np

FPS, DAUER = 30, 30.0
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


# ---------- Zeitplan (Sekunden) ----------
T = dict(entsperren=2.35, frei=3.15, pro=4.05, premium=5.50, chat=7.30, kalender=12.40, geburtstag=13.65, heute=15.20, abend=17.00, erinnerung=17.60,
         bericht=19.30, freunde=20.80, ruhe=22.40, home=25.30, logo=25.80)

# ---------- Handys ----------
HANDYS = {"A": "blau", "B": "silber", "C": "gold"}
_phi = Spur(0, (T["pro"], 1.15, 120), (T["premium"], 1.15, 240))                     # Karussell: 120° je Tarif
_rx = Spur(15.5, (T["entsperren"] - .15, 1.25, 5.7), (T["chat"] - .1, 1.0, 15.5, "ab"))  # seitlicher Abstand der hinteren Handys (kommen herein / gleiten hinaus)
_front = Spur((-.6, -17.5, -.3, -9, 3, -60), (-.45, 2.35, (0, -8.7, 0, -3, 0, 3)), (.9, 2.2, (0, -8.3, 0, -2, 0, 7), "weich"), (T["entsperren"] - .1, 1.2, (0, -6.2, -.2, -3, 0, -3)))   # Auftakt: dreht sich mit Schwung nach vorn
_c = Spur((0, -6.2, -.2, -3, 0, -3),
          (T["chat"] - .15, 1.35, (.15, -16.0, 2.5, -6, 1.2, -13)), (T["chat"] + 1.45, 1.45, (-.1, -15.4, -2.45, -3, .8, -8), "weich"), (T["chat"] + 2.7, 2.6, (.1, -16.0, -2.15, -3, .5, -2), "weich"),   # nah heran: erst Eingabefeld, dann Gespräch
          (T["kalender"] - .1, 1.1, (-.62, -9.0, .55, -3, -1.3, 15)), (T["kalender"] + .9, 1.9, (-.70, -9.3, .6, -3, -1.0, 9), "weich"),
          (T["heute"] - .1, 1.1, (.35, -10.6, -.5, -4, 1.5, -13)), (T["heute"] + .9, 1.4, (.25, -10.8, -.4, -4, 1.2, -7), "weich"),
          (T["erinnerung"] - .35, 1.1, (0, -9.2, -.2, -3, 0, 9)), (T["erinnerung"] + .7, 1.2, (0, -9.5, -.2, -3, 0, 5), "weich"),
          (T["bericht"] - .1, 1.1, (.2, -10.9, -1.5, -5, 1., -12)), (T["bericht"] + .9, 2.2, (.1, -11.1, -1.4, -4, .8, -5), "weich"),
          (T["ruhe"], 1.9, (0, -7.4, 0, -2, 0, -6), "weich"), (T["ruhe"] + 1.3, 3.2, (0, -8.4, 0, -2, 0, 5), "weich"),
          (T["logo"] + .05, 1.55, (0, -1., -24, -16, 0, 4), "ab"))

def handy(k, t):
    """Pose (x, y, z, rx, ry, rz) oder None, wenn nicht im Bild."""
    if k == "C" and t >= T["chat"] - .15 or k == "C" and t > T["premium"] + 1.15 and t < T["chat"]:
        return None if t > T["logo"] + 1.35 else _c(t) + schweb(t, 3)
    if t > T["chat"] + .95: return None
    th = {"A": 0, "B": 120, "C": 240}[k] - _phi(t); f = _front(t)
    if k != "A" and t < T["entsperren"] - .15: return None
    c, s = math.cos(R(th)), math.sin(R(th)); tief = 6.4
    p = np.array([_rx(t) * s, f[1] + tief * (1 - c), f[2] + .35 * (1 - c), f[3], f[4], f[5] * max(0, c) - 17 * s])
    if t > T["chat"] - .15 and k != "C": p[1] += 0
    return p + schweb(t, {"A": 1, "B": 2, "C": 3}[k])


def schattenkraft(k, t):
    """0…1: Schatten kommender und gehender Dinge blenden weich ein und aus (sonst springt das Licht an der Wand, sobald sie ins Set kommen)."""
    if k in KARTEN: return 1 - _s((t - (KARTEN[k]["ende"] - .55)) / .52)
    if k == "C": return _s((t - (T["entsperren"] - .15)) / .65) * (1 - _s((t - (T["logo"] + .70)) / .62))
    return (1. if k == "A" else _s((t - (T["entsperren"] - .15)) / .65)) * (1 - _s((t - (T["chat"] + .20)) / .72))


# ---------- Bildschirm-Inhalte ----------
# (ab, szene, szenen-startzeit, übergang, dauer)  Übergänge: hoch = Entsperren, push/zurueck = iOS-Wischen, runter = Sperrbildschirm fällt, oeffnen = aus Banner öffnen
SCHIRM = {
    "A": [(0, "clip:smile+sperre_oben", 0, None, 0), (T["entsperren"], "tarif_free", T["frei"] - .35, "hoch", .75)],
    "B": [(0, "tarif_pro", T["pro"] + .45, None, 0)],
    "C": [(0, "tarif_premium", T["premium"] + .45, None, 0), (T["chat"], "chat", T["chat"] + .25, "push", .62), (T["kalender"], "kalender", T["kalender"] + .3, "push", .62),
          (T["heute"], "heute", T["heute"] + .2, "zurueck", .62), (T["erinnerung"] - .25, "erinnerung", T["erinnerung"], "runter", .60),
          (T["bericht"], "bericht", T["bericht"] + .3, "oeffnen", .62), (T["ruhe"] + .15, "clip:ruhe2+sperre_abend", T["ruhe"] + .15, "runter", 1.0), (T["home"], "home", T["home"], "hoch", .5), (T["logo"], "home_leer", T["logo"], None, 0)],
}

# Statusleiste je Szene (build/app/status_<id>.png) – bleibt bei allen Übergängen fest stehen
STATUS = {**{x: "m" for x in ("tarif_free", "tarif_pro", "tarif_premium", "chat", "kalender", "heute")}, "bericht": "n", "home": "home", "home_leer": "home", **{x: "leer" for x in ("clip:smile+sperre_oben", "clip:ruhe2+sperre_abend", "erinnerung")}}

# ---------- Abhebende Bedienelemente der echten App ----------
# id: (handy, szene, element, start, ende, höhe cm, vergrößerung, versatz (x, z) cm, drehung (rx, ry, rz) relativ)
HEBEN = {
    "free": ("A", "tarif_free", T["frei"] - .05, T["pro"] + .35, 2.3, 1.22, (0, -.30), (2, 0, 4)),
    "pro": ("B", "tarif_pro", T["pro"] + .72, T["premium"] + .35, 2.3, 1.22, (0, -.24), (2, 0, 4)),
    "premium": ("C", "tarif_premium", T["premium"] + .72, T["chat"] - .03, 2.6, 1.24, (0, -.26), (2, 0, 4)),
    "eingabe": ("C", "chat", T["chat"] + .50, T["chat"] + 1.60, 1.9, 1.30, (0, .75), (1, 0, 4)),
    "frage": ("C", "chat", T["chat"] + 2.02, T["chat"] + 2.75, 1.0, 1.07, (-.25, -.17), (0, 0, 3)),
    "antwort": ("C", "chat", T["chat"] + 3.35, T["chat"] + 4.40, 1.5, 1.13, (.45, -.30), (1, 0, 5)),
    "termin1": ("C", "kalender", T["kalender"] + 1.0, T["heute"] - .10, 1.5, 1.07, (.10, -.08), (1, 0, -4)),
    "termin2": ("C", "kalender", T["kalender"] + 1.14, T["heute"] - .02, 2.1, 1.07, (.18, -.05), (1, 0, -4)),
    "kachel0": ("C", "heute", T["heute"] + .95, T["heute"] + 1.62, 1.0, 1.06, (-.12, .1), (0, 0, 3)),
    "kachel1": ("C", "heute", T["heute"] + 1.03, T["heute"] + 1.66, 1.5, 1.06, (0, .1), (0, 0, 3)),
    "kachel2": ("C", "heute", T["heute"] + 1.11, T["heute"] + 1.70, 2.0, 1.06, (.12, .1), (0, 0, 3)),
    "banner": ("C", "erinnerung", T["erinnerung"] + .62, T["bericht"] + .02, 2.4, 1.20, (-.22, -.02), (3, 0, -5)),
    "bericht": ("C", "bericht", T["bericht"] + 1.65, T["ruhe"] + .30, 2.0, 1.16, (0, .25), (2, 0, 4)),
}

def heb(id, t):
    """0…1: wie weit das Element vom Bildschirm abgehoben ist (feder hinaus, weich zurück)."""
    _, _, a, e, *_ = HEBEN[id]; return abheben(t - a) * (1 - _s((t - e + .50) / .50))


# ---------- Schwebende Karten mit Kurzvideos ----------
# name: Clip, Größe cm (b, h), Start am Handy (Element-Mitte in pt), Startzeit, Ende, Spur der freien Pose
KARTEN = {
    "geburtstag": dict(clip="geburtstag", gr=(4.7, 6.27), aus=("C", (307, 640), 46), t=T["geburtstag"], ende=T["heute"] + 1.25, von=0.,
                       pose=Spur((1.55, -14.6, -4.1, -4, -2, -16), (T["geburtstag"], 3.0, (1.38, -15.2, -3.8, -3, -1.5, -7), "weich"), (T["heute"] - .2, 1.55, (11.5, -11.5, -7.4, 0, -10, -44), "weich"))),
    "freunde": dict(clip="freunde", gr=(5.0, 6.67), aus=("C", (337, 292), 62), t=T["freunde"], ende=T["ruhe"] + 1.7, von=0.,
                    pose=Spur((-1.45, -14.6, -4.2, -4, 2, 16), (T["freunde"], 3.2, (-1.28, -15.2, -3.9, -3, 1.5, 6), "weich"), (T["ruhe"] - .15, 1.9, (-11.5, -11, -6.8, 0, 10, 42), "weich"))),
}
def karte(n, t):
    """(ort, drehung 3x3, maßstab, deckkraft) der Karte; wächst aus dem Handy heraus."""
    k = KARTEN[n]
    if t < k["t"] or t > k["ende"]: return None
    return k["pose"](t) + schweb(t, len(n)), wachsen((t - k["t"]) / 1.35), k

# ---------- Logo-Kachel ----------
LOGO = Spur((0, -14.5, .9, 7, 0, -46), (T["logo"] + .1, 2.6, (0, -11.6, 1.30, -2, 0, 14)), (T["logo"] + 1.7, 3.6, (0, -12.2, 1.36, -1, 0, -7), "weich"))
LOGO_GR, ICON = 5.6, (201, 394, 88)                               # Kantenlänge cm; Lage und Größe des Icons auf dem Home-Bildschirm (pt)
def logo(t):
    """(Pose, Maßstab): das Icon löst sich vom Home-Bildschirm und wird zur 3D-Kachel."""
    if t < T["logo"]: return None
    x = (t - T["logo"]) / 1.5; q = _s(min(1., x) ** .72); k0 = ICON[2] / 402 * SB / LOGO_GR; frei = LOGO(t) + schweb(t, 7, .8 * q); hp = handy("C", t)
    if hp is None or q >= 1: return frei, 1.
    p = np.concatenate([schirm_punkt(handy("C", T["logo"]), ICON[0], ICON[1], .42 * k0), handy("C", T["logo"])[3:]]); return p * (1 - q) + frei * q, k0 + (1 - k0) * q

# ---------- Licht: ein Tag vergeht ----------
abend = Spur(0, (T["abend"], 1.75, 1, "weich"))      # 0 = Morgen, 1 = goldener Abend
ruhe = Spur(0, (T["ruhe"], 2.5, 1, "weich"))         # alles wird langsamer
daemmerung = Spur(0, (T["logo"] - .1, 2.1, 1, "weich"))   # die Sonne geht, blaue Stunde: das Logo leuchtet, die Schrift ist gut lesbar


auftakt = Spur(1, (-.5, 2.6, 0))                    # 1 -> 0: die Sonne wandert herein

# ---------- Endkarte (liegt über dem fertigen Bild, siehe tools/film/schrift.py) ----------
SCHRIFT = [dict(text="Dein Assistent.", y=1268, gr=104, dicke=600, spur=-.026, von=T["logo"] + 1.10), dict(text="Jetzt im App Store", y=1378, gr=60, dicke=500, spur=-.014, deck=.9, von=T["logo"] + 1.85)]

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

# ---------- Aussehen ----------
HELL = .92                                                        # Leuchtkraft der Bildschirme (1 = reines Weiß)
GLANZ = .0032                                                     # Reflexion des entspiegelten Deckglases bei senkrechtem Blick
LICHT = dict(sonne_morgen=(3.15, 1.66, .46), sonne_abend=(3.5, 1.55, .28), himmel_morgen=(1., 1., 1.), himmel_abend=(.74, .64, .70),
             ding_morgen=(1.06, .99, .90), ding_abend=(1.24, .95, .70),   # Lichtfarbe auf Handy, Karten und Logo
             sonne_daemmerung=(.13, .10, .08), himmel_daemmerung=(.52, .64, .90), ding_daemmerung=(.52, .68, 1.05))   # Faktoren auf die Abendfarben
STAUB = 46                                                        # schwebende Staubteilchen im Sonnenlicht
LEBENDIG = ("eingabe", "frage", "antwort", "termin1", "termin2", "kachel0", "kachel1", "kachel2", "bericht")   # aus dem laufenden Bild geschnitten: bewegt sich weiter wie in der App
GRUND = {"banner": (44, 34, 30)}                                  # BGR-Grundfarbe hinter halbdurchsichtigen Elementen
SEITE = {"premium": (.16, .36, .58), "pro": (.50, .48, .46), "free": (.05, .05, .05)}   # Kantenfarbe (BGR, linear)
OHNE_LOCH = ("free", "pro", "premium", "banner")                  # hier blendet schon die App-Aufnahme das Element aus
CLIPS = {
    "smile": dict(foto="bilder/foto_einladend.jpg", ordner="smile_foto", von=4, bis=16, lauf=Spur(14.7, (-.1, 2.9, 4.1))),                # morgens: öffnet die Augen und lächelt (Clip rückwärts)
    "ruhe2": dict(foto="bilder/foto_einladend.jpg", ordner="smile_foto", von=4, bis=16, lauf=Spur(4.4, (.6, 2.9, 15.2, "weich"))),   # abends: schließt zufrieden die Augen
    "geburtstag": dict(foto="bilder/foto_geburtstag.jpg", tempo=.36, von=4, bis=32),
    "freunde": dict(foto="bilder/foto_freunde.jpg", tempo=.45, von=3),
}
BLATT = [0, .3, .7, 1.2, 2., 2.6, 2.9, 3.4, 4., 4.5, 4.9, 5.3, 5.8, 6.4, 7.1, 7.5, 7.9, 8.6, 9.2, 10., 10.8, 11.8, 12.3, 12.8, 13.6, 14.2, 14.8, 15.2, 16., 16.8, 17.1, 17.6, 18.4, 19.2, 19.7, 20.4, 21., 21.8, 22.5, 23.4, 24.6, 25.6, 26., 26.4, 26.9, 27.5, 28.5, 29.9]

# ---------- Licht durchs Fenster: Palmwedel und Sprossen (cm in der Ebene quer zur Sonne; Bildausschnitt etwa u -5…5, v -13…13) ----------
WEDEL = [(19, 17, .95, 1), (15, 15, .85, 2), (17, 16, .9, 3), (13, 14, .8, 4)]             # Länge, Blattpaare, Blattbreite, Variante
WEDEL_LAGE = [(-11.5, 15.5, -42, 34, -10), (-11, -1.5, 12, 46, 8), (10.5, -14.5, 128, 38, 9), (11, 9, 196, 52, -7)]   # u, v, Winkel, Abstand zur Wand (Weichheit), Drehung bis zum Abend
FENSTER = dict(u=(-5.6, 9.5), v=(-11.5, 12.5), sprosse_u=(2.2, 2.75), sprosse_v=(1.6, 2.2))

# ---------- Geräusche (bildgenau zu den Bewegungen oben; Lautstärke in dB) ----------
_c0 = T["chat"] + .25; _r0 = T["bericht"] + .3
TON = [
    (-.25, "luft", dict(d=1.7, von=.7, nach=-.1, f=(180, 900), tief=1., laut=-9, spitze=.30)), (.95, "schimmer", dict(d=1.0, laut=-31)),
    (T["entsperren"] - .04, "tick", dict(laut=-16)), (T["entsperren"], "luft", dict(d=.75, von=0, nach=0, f=(300, 1900), tief=.2, laut=-15)),
    (T["entsperren"] - .05, "luft", dict(d=1.15, von=-.8, nach=.5, f=(170, 700), tief=.8, laut=-13)), (T["frei"] - .02, "pop", dict(f=360, laut=-17)),
    *[(T["frei"] + .20 + i * .11, "tick", dict(f=2500 + 130 * i, laut=-27, seite=.3)) for i in range(5)],
    (T["pro"] - .03, "luft", dict(d=1.05, von=.8, nach=-.7, f=(200, 1050), tief=.8, laut=-11)), (T["pro"] + .74, "pop", dict(f=410, laut=-17)), *[(T["pro"] + 1.0 + i * .11, "tick", dict(f=2600 + 130 * i, laut=-28, seite=.3)) for i in range(3)],
    (T["premium"] - .03, "luft", dict(d=1.05, von=.8, nach=-.7, f=(200, 1100), tief=.8, laut=-10.5)), (T["premium"] + .74, "pop", dict(f=470, laut=-16)), (T["premium"] + .72, "schimmer", dict(d=1.2, laut=-24)), *[(T["premium"] + 1.0 + i * .11, "tick", dict(f=2700 + 130 * i, laut=-27, seite=.3)) for i in range(5)],
    (T["chat"] - .08, "luft", dict(d=.95, von=.7, nach=-.3, f=(220, 1300), tief=.7, laut=-11.5)),
    (_c0 + .10, "schimmer", dict(d=1.7, laut=-33)),                                                 # Sternschnuppe
    *[(_c0 + .12 + (i + .55) / 15 * 1.08, "tipp", dict(laut=-20)) for i in range(15)], (_c0 + 1.34, "senden", dict(laut=-14)), (_c0 + 2.25, "pop", dict(f=330, laut=-14, seite=-.2)), (_c0 + 4.1, "pop", dict(f=480, laut=-16, seite=.3)),
    (T["kalender"] - .06, "luft", dict(d=.95, von=.6, nach=-.5, f=(220, 1350), tief=.7, laut=-12)), *[(T["kalender"] + .52 + i * .2, "pop", dict(f=380 + 50 * i, laut=-19, seite=-.2)) for i in range(3)], *[(T["kalender"] + 1.2 + i * .18, "tick", dict(f=2500 + 250 * i, laut=-25, seite=.1)) for i in range(3)],
    (T["geburtstag"] - .02, "luft", dict(d=.8, von=.1, nach=.6, f=(260, 1200), tief=.4, laut=-15)),
    (T["heute"] - .12, "luft", dict(d=1.0, von=-.6, nach=.7, f=(210, 1250), tief=.7, laut=-11.5)), *[(T["heute"] + .36 + i * .1, "pop", dict(f=420 + 60 * i, laut=-21, seite=-.3 + .3 * i)) for i in range(3)],
    (T["abend"] - .1, "luft", dict(d=2.0, von=-.7, nach=.7, f=(150, 620), tief=1., laut=-12, spitze=.5)), (T["erinnerung"] - .27, "luft", dict(d=.75, von=0, nach=0, f=(260, 1100), tief=.4, laut=-16)),
    (T["erinnerung"] + .24, "hinweis", dict(laut=-14)), (T["erinnerung"] + .26, "brumm", dict(laut=-21)), (T["erinnerung"] + .64, "luft", dict(d=.6, von=0, nach=.1, f=(300, 1200), tief=.2, laut=-20)),
    (T["bericht"] - .06, "luft", dict(d=.9, von=-.3, nach=.4, f=(220, 1300), tief=.7, laut=-12)), (_r0 + .12, "zaehler", dict(laut=-23)), (_r0 + 1.27, "glocke", dict(f=1174.66, laut=-22)), (T["bericht"] + 1.67, "pop", dict(f=390, laut=-18)),
    (T["freunde"] - .02, "luft", dict(d=.8, von=-.1, nach=-.6, f=(260, 1200), tief=.4, laut=-15)), (T["ruhe"] - .02, "luft", dict(d=1.7, von=.3, nach=-.2, f=(150, 640), tief=.9, laut=-13, spitze=.45)),
]                                                                 # ab dem Logo bewusst kein Geräusch mehr (Wunsch): nur leise Abendluft und die Stimme
# Sprecher: Anfang freundlich und einladend, Mitte locker erklärend, Abend warm, Schluss begeistert. Jedes Stück (teil) sitzt auf seinem Bild; Texte und Stimmung: stimme/zeilen.json
_st = lambda zeile, *zeiten, **o: [(z, f"stimme/{zeile}.wav", dict(teil=i + 1, **o)) for i, z in enumerate(zeiten)]
SPRECHER = [*_st("anfang", .40, 1.62, T["frei"] + .03, T["pro"] + .85, laut=.8, druck=.35),                                    # Guten Morgen! | Dein Assistent ist da: | kostenlos, | als Pro, oder als Premium.
            (T["chat"] + .05, "stimme/kopf.wav", dict(laut=.8, druck=.35)),                                                    # Hundert Sachen im Kopf?
            *_st("mitte", T["chat"] + 1.52, T["chat"] + 3.30, T["kalender"] + .62, T["heute"] + .45, laut=1.),                 # Schreib einfach, was ansteht. | Dein Assistent trägt alles ein! | Prüfung, Zahnarzt, Lenas Geburtstag: | alles drin.
            *_st("abend", T["erinnerung"] + .65, T["freunde"] - .10, T["ruhe"] + .95, laut=.6, druck=.35)]            # Er erinnert dich, bevor du es vergisst. | So hast du mehr Zeit für deine Leute. | Und endlich den Kopf frei.
SCHLUSS = _st("ende", T["logo"] + .85, T["logo"] + 2.02, laut=1.8, druck=.7)                                                   # Dein Assistent! | Jetzt im App Store!
STIMME = SPRECHER + SCHLUSS
AMB = [(0, dict(wind=.05, voegel=.6)), (1.5, dict(wind=.07, voegel=1.)), (T["entsperren"] + 1, dict(wind=.05, voegel=.45)), (T["abend"], dict(wind=.05, voegel=.4)), (T["abend"] + 1.6, dict(wind=.07, voegel=0, grillen=.5)), (T["bericht"], dict(wind=.05, voegel=0, grillen=.35)), (T["ruhe"] + 1, dict(wind=.08, voegel=0, grillen=.9)), (DAUER, dict(wind=.07, voegel=0, grillen=.8))]
