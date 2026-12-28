"""Geräusche zum Film: dezent, räumlich, alles hier erzeugt (lizenzfrei). Liest die Tonliste TON aus <projekt>/regie.py – dadurch immer bildgenau.
  python klang.py <projekt>      -> build/film/ton/{effekte,ambiente,stimme,mischung}.wav (48 kHz, 24 bit) – ohne Musik
TON = [(zeit, art, {optionen})]   Arten: luft (Bewegung), tick, tipp, pop, senden, klack, hinweis, glocke, schimmer, zaehler, brumm, logo.  Optionen: laut (dB), seite (-1…1)
AMB = [(zeit, {"wind": 0…1, "voegel": 0…1, "grillen": 0…1})]   Lautstärke-Verlauf der Umgebung
STIMME = [(zeit, "stimme/zeile.wav", {optionen})]   wahlweise: Sprachaufnahmen aus dem Projekt; zeit = erster Laut. Optionen: laut (dB, 0 = gut verständlich über Umgebung und Musik), druck (0 = Gespräch … 1 = Werbung)"""
import os, sys, json, math, importlib.util, numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, sosfiltfilt, fftconvolve, resample_poly, lfilter
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d
P = os.path.abspath(sys.argv[1]); sp = importlib.util.spec_from_file_location("regie", os.path.join(P, "regie.py")); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG)
SR = 48000; r = np.random.default_rng(11); N = int((RG.DAUER + 3) * SR); zeit = lambda d: np.arange(int(d * SR)) / SR; db = lambda x: 10 ** (x / 20)
def filt(x, art, f, o=2): return sosfilt(butter(o, f, art, fs=SR, output="sos"), x)
def rosa(n):
    f = np.fft.rfftfreq(n, 1 / SR); s = np.fft.rfft(r.standard_normal(n)); s /= np.maximum(f, 25) ** .5; x = np.fft.irfft(s, n); return x / x.std()
def wander(x, f, q=.9):
    """Zustandsvariables Bandpassfilter mit wandernder Mitte f(t) in Hz (überabgetastete Blöcke mit weichem Übergang, ohne Klicks)."""
    n, B = len(x), 512; aus = np.zeros(n); fen = np.hanning(2 * B + 1)[:-1]; x2 = np.concatenate([np.zeros(4096), x, np.zeros(2 * B)])
    for i in range(-B, n, B):
        m = min(max(i + B, 0), n - 1); c = float(np.clip(f[m], 60, 15000)); lo, hi = c * 2 ** (-q / 2), min(c * 2 ** (q / 2), 21000); s = x2[max(0, i + 4096 - 3000):i + 4096 + 2 * B]; y = sosfilt(butter(2, [lo, hi], "bandpass", fs=SR, output="sos"), s)[-2 * B:]; a, b = max(0, i), min(n, i + 2 * B)
        if b > a: aus[a:b] += (y * fen)[a - i:b - i]
    return aus
def norm(x): return x / max(1e-9, np.abs(x).max())
def pan(x, p):
    p = np.broadcast_to(np.asarray(p, float), x.shape); w = (p * .8 + 1) * math.pi / 4; return np.stack([x * np.cos(w), x * np.sin(w)], 1)

def luft(d=.9, von=.6, nach=-.4, f=(260, 1500), tief=.5, spitze=.42):
    """Weiches Vorbeigleiten: Lautstärke und Klangfarbe folgen der Geschwindigkeit."""
    t = zeit(d); x = t / d; v = np.where(x < spitze, np.sin(np.pi / 2 * x / spitze) ** 2, np.cos(np.pi / 2 * (x - spitze) / (1 - spitze)) ** 2); fr = f[0] * (f[1] / f[0]) ** v; y = wander(rosa(len(t)), fr, 1.5) * v ** 1.6; y += .30 * wander(rosa(len(t)), fr * 3.1, 1.1) * v ** 2.6; k = filt(rosa(len(t)), "lowpass", 170) * v ** 1.8 * tief * .35
    s = von + (nach - von) * (x ** 1.2); return pan(norm(y) * .8, s) + pan(k * .25, s * .3)
def modal(t, teile): return sum(a * np.sin(2 * np.pi * f * t + ph) * np.exp(-t / d) for f, a, d, ph in teile)
def tick(f=3100, seite=0.): t = zeit(.09); y = modal(t, [(f, 1, .006, 0), (f * 1.83, .5, .004, 1), (f * .41, .8, .010, 0)]) + filt(r.standard_normal(len(t)), "highpass", 4000) * np.exp(-t / .0015) * .12; return pan(norm(y) * .5, seite)
def tipp(seite=0.):
    t = zeit(.11); f = r.uniform(170, 215); y = np.sin(2 * np.pi * (f * t + 26 * np.exp(-t / .006) * .006)) * np.exp(-t / .012) * .55 + filt(r.standard_normal(len(t)), "bandpass", (1900, 5600)) * np.exp(-t / .0030) * .42 + np.sin(2 * np.pi * 1450 * t) * np.exp(-t / .0045) * .25; return pan(norm(y) * r.uniform(.72, 1.), seite + r.uniform(-.15, .15))
def pop(f=430, seite=0.): t = zeit(.2); fr = f * (1 + .55 * (1 - np.exp(-t / .018))); y = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / .032) * (1 - np.exp(-t / .0016)); y += .10 * filt(r.standard_normal(len(t)), "bandpass", (900, 4200)) * np.exp(-t / .006); return pan(norm(y) * .8, seite)
def senden(seite=.2):
    a = luft(.42, .1, .5, (500, 2900), .1, .55) * .8; b = pop(520, .2) * .55; a[int(.03 * SR):int(.03 * SR) + len(b)] += b[:len(a) - int(.03 * SR)]; return a
def klack(seite=0.): t = zeit(.35); y = np.sin(2 * np.pi * np.cumsum(62 + 40 * np.exp(-t / .02)) / SR) * np.exp(-t / .075) + modal(t, [(1240, .10, .012, 0), (2710, .06, .007, 0)]); return pan(norm(y) * .9, seite)
def brumm(seite=0.): t = zeit(.24); y = np.sin(2 * np.pi * 158 * t + .7 * np.sin(2 * np.pi * 79 * t)) * np.sin(np.pi * np.clip(t / .22, 0, 1)) ** .7; return pan(filt(norm(y), "lowpass", 420) * .8, seite)
def holz(f, d=.42): t = zeit(1.6); return (modal(t, [(f, 1, d, 0), (f * 3.93, .22, d * .22, .4), (f * 9.1, .07, d * .07, 1)]) + filt(r.standard_normal(len(t)), "bandpass", (600, 2600)) * np.exp(-t / .006) * .05) * (1 - np.exp(-t / .0009))
def buch(f=88, seite=0.): t = zeit(.9); y = np.sin(2 * np.pi * np.cumsum(f * (1 + .9 * np.exp(-t / .018))) / SR) * np.exp(-t / .11) + modal(t, [(f * 2.15, .42, .15, 0), (f * 3.6, .26, .09, .7)]); y += .72 * norm(filt(r.standard_normal(len(t)), "bandpass", (180, 1500))) * np.exp(-t / .024) + .16 * norm(filt(r.standard_normal(len(t)), "bandpass", (1500, 5200))) * np.exp(-t / .007); return pan(norm(y) * .9, seite)      # schweres Buch schlägt auf ein Brett
def pappe(seite=0.): t = zeit(.3); y = filt(r.standard_normal(len(t)), "bandpass", (480, 3600)) * (np.exp(-t / .011) + .45 * np.exp(-((t - .055) / .012) ** 2)); return pan(norm(y) * .8, seite)      # Karton klappt um
def hinweis(seite=0.):
    y = np.zeros(int(2.1 * SR))
    for s, f, a in ((0, 783.99, .8), (.135, 1174.66, 1.)): z = holz(f) * a; i = int(s * SR); y[i:i + len(z)] += z[:len(y) - i]
    return pan(norm(y) * .8, seite)
def glocke(f=1318.5, seite=0., d=1.1): t = zeit(3.2); y = modal(t, [(f, 1, d, 0), (f * 2.003, .32, d * .55, .3), (f * 3.012, .15, d * .32, 1.1), (f * 4.21, .06, d * .2, .5), (f * .5, .25, d * .8, 0)]) * (1 - np.exp(-t / .004)); return pan(norm(y) * .7, seite)
def schimmer(d=1.4, seite=0.):
    y = np.zeros((int((d + .7) * SR), 2)); n = int(26 * d)
    for i in range(n): p = (i + r.uniform(0, 1)) / n; t = zeit(.5); f = r.choice((2093, 2637, 3136, 3951, 4186, 5274, 6272)) * r.uniform(.997, 1.003); g = np.sin(2 * np.pi * f * t) * np.exp(-t / r.uniform(.05, .13)) * (1 - np.exp(-t / .004)); a = math.sin(math.pi * min(1, p * .95 + .05)) ** 1.2 * r.uniform(.4, 1); j = int(p * d * SR); y[j:j + len(g)] += pan(g * a, seite + r.uniform(-.8, .8))[:len(y) - j]
    return norm(y) * .6
def zaehler(d=1.15, n=20):
    y = np.zeros((int((d + .2) * SR), 2))
    for i in range(n): p = i / (n - 1); s = d * (1 - (1 - p) ** (1 / 2.6)) if p < 1 else d; g = tick(2300 + 900 * p, -.2 + .4 * p) * (.55 + .45 * p); j = int(s * SR); y[j:j + len(g)] += g[:len(y) - j]
    return y
def logo():
    """Warmer, leiser Schlussklang: tiefer Impuls und ein offener Akkord, der ausschwingt."""
    t = zeit(4.6); y = np.zeros((len(t), 2)); huell = (1 - np.exp(-t / .05)) * np.exp(-t / 1.5)
    for f, a, s, v in ((146.83, .55, 0, 0), (220., .42, -.25, .02), (293.66, .34, .25, .05), (440., .20, -.4, .09), (659.26, .13, .4, .13), (880., .07, 0, .17)):
        i = int(v * SR); z = sum(np.sin(2 * np.pi * f * (1 + dt) * t + 1.3 * k) for k, dt in enumerate((-.0011, 0, .0013))) / 3 * huell * a; y[i:] += pan(z[:len(z) - i], s)
    k = klack(); y[:len(k)] += k * .5; return norm(y) * .9
ARTEN = {k: v for k, v in globals().items() if callable(v) and k in ("luft", "tick", "tipp", "pop", "senden", "klack", "hinweis", "glocke", "schimmer", "zaehler", "brumm", "logo", "buch", "pappe")}; ARTEN["holz"] = lambda f=112., seite=0.: pan(norm(holz(f)) * .8, seite)

def raum():
    """Heller, mittelgroßer Raum (ca. 1,1 s), links/rechts unabhängig, Höhen klingen schneller aus."""
    d = 1.7; t = zeit(d); L = []
    for k in (0, 1):
        n = r.standard_normal(len(t)); y = filt(n, "bandpass", (180, 900)) * np.exp(-t * 6.9 / 1.25) + filt(n, "bandpass", (900, 3500)) * np.exp(-t * 6.9 / 1.0) * .8 + filt(n, "highpass", 3500) * np.exp(-t * 6.9 / .55) * .45; y *= 1 - np.exp(-np.maximum(0, t - .012) / .02)
        for j in range(9): y[int(r.uniform(.007, .06) * SR)] += r.choice((-1, 1)) * r.uniform(1.5, 4.)
        L.append(y / np.sqrt((y ** 2).sum()))
    return np.stack(L, 1)
def verlauf(name):
    a = sorted(RG.AMB, key=lambda z: z[0]); return np.interp(np.arange(N) / SR, [z[0] for z in a], [z[1].get(name, 0) for z in a])
def ambiente():
    t = np.arange(N) / SR; aus = np.zeros((N, 2)); lang = lambda f, s: sosfiltfilt(butter(1, f, "lowpass", fs=100, output="sos"), np.random.default_rng(s).standard_normal(N * 100 // SR + 200))
    for k in (0, 1):                                                                     # Brise in Blättern: tiefes Rauschen und feines Rascheln, langsam an- und abschwellend
        b = lang(.28, 3 + k); b = np.interp(t, np.arange(len(b)) / 100, .5 + .5 * b / np.abs(b).max()); aus[:, k] += (filt(rosa(N), "bandpass", (110, 620)) * .24 * (.45 + .55 * b) + filt(rosa(N), "bandpass", (2200, 7800)) * .16 * b ** 2.4) * verlauf("wind")
    v = verlauf("voegel"); z = .35; q = np.random.default_rng(21)
    while z < RG.DAUER:                                                                   # ferne Vögel: kurze, modulierte Rufe aus verschiedenen Richtungen
        typ, sei, fern = q.integers(0, 3), q.uniform(-.9, .9), q.uniform(.35, 1.); s = z
        for j in range(q.integers(2, 6)):
            d = q.uniform(.05, .14) if typ < 2 else q.uniform(.14, .26); x = zeit(d); f0 = {0: q.uniform(4200, 5200), 1: q.uniform(3300, 4100), 2: q.uniform(2500, 3000)}[int(typ)]; f = f0 * (1 + {0: -.22, 1: .16, 2: -.06}[int(typ)] * x / d + .035 * np.sin(2 * np.pi * q.uniform(24, 46) * x)); g = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * x / d) ** 1.5; i = int(s * SR)
            if i + len(g) < N: aus[i:i + len(g)] += pan(g * .05 * fern * v[i], sei)
            s += d + q.uniform(.03, .10)
        z = s + q.uniform(.5, 2.1)
    g = np.zeros((N, 2)); q = np.random.default_rng(8)                                      # Grillen am Abend
    for f, sei, tk, a in ((4350, -.7, .52, 1.), (4720, .6, .61, .7), (4010, .1, .83, .45)):
        z = q.uniform(0, .4)
        while z < RG.DAUER + 2:
            for j in range(3): x = zeit(.021); i = int((z + j * .036) * SR); w = np.sin(2 * np.pi * f * x) * np.sin(np.pi * x / .021) ** 2; g[i:i + len(w)] += pan(w * a * .055, sei)[:max(0, N - i)]
            z += tk * q.uniform(.96, 1.05)
    return aus + g * verlauf("grillen")[:, None]

def glocke_eq(x, f, g, q=.9, art="mitte"):
    """Ein Band eines Klangreglers (nach R. Bristow-Johnson): mitte = Glocke, tief/hoch = Kuhschwanz."""
    A, w = 10 ** (g / 40), 2 * math.pi * f / SR; c, al = math.cos(w), math.sin(w) / (2 * q); k = 2 * math.sqrt(A) * al
    b, a = {"mitte": ((1 + al * A, -2 * c, 1 - al * A), (1 + al / A, -2 * c, 1 - al / A)),
            "tief": ((A * (A + 1 - (A - 1) * c + k), 2 * A * (A - 1 - (A + 1) * c), A * (A + 1 - (A - 1) * c - k)), (A + 1 + (A - 1) * c + k, -2 * (A - 1 + (A + 1) * c), A + 1 + (A - 1) * c - k)),
            "hoch": ((A * (A + 1 + (A - 1) * c + k), -2 * A * (A - 1 + (A + 1) * c), A * (A + 1 + (A - 1) * c - k)), (A + 1 - (A - 1) * c + k, 2 * (A - 1 - (A + 1) * c), A + 1 - (A - 1) * c - k))}[art]
    return lfilter(np.array(b) / a[0], np.array(a) / a[0], x)
def huelle(x, an, ab):
    """Pegelverlauf mit schnellem Anstieg und ruhigem Abfall (ms)."""
    e = np.sqrt(np.convolve(x ** 2, np.ones(240) / 240, "same") + 1e-12)[::16]; ka, kb = math.exp(-16 / (an * SR / 1000)), math.exp(-16 / (ab * SR / 1000)); y = np.empty_like(e); v = 0.
    for i, z in enumerate(e): v = z + (v - z) * (ka if z > v else kb); y[i] = v
    return np.interp(np.arange(len(x)), np.arange(len(y)) * 16, y)
def glatt(y, ms):
    """Glockenförmig glätten (Breite in ms) – auf jedem 16. Wert gerechnet, damit es auch bei langen Spuren schnell geht."""
    n = -(-len(y) // 16); z = np.pad(y, (0, n * 16 - len(y)), "edge").reshape(n, 16).mean(1); return np.interp(np.arange(len(y)), np.arange(n) * 16 + 7.5, gaussian_filter1d(z, ms * SR / 16000))
def rms(x, ms): return np.sqrt(np.maximum(glatt(x ** 2, ms * .4), 1e-14))                                                  # Pegel über ganze Silben: regelt nie innerhalb einer Schwingung, darum ohne Rauheit
def pegel(x, ziel): h = rms(x, 60); akt = h > h.max() * .12; return x / (np.sqrt((x[akt] ** 2).mean()) + 1e-9) * db(ziel)
def presse(x, schwelle, mal, ms, knie=8.): u = 20 * np.log10(rms(x, ms)) - schwelle; u = np.where(u < -knie / 2, 0, np.where(u > knie / 2, u, (u + knie / 2) ** 2 / (2 * knie))); return x * db(glatt(-u * (1 - 1 / mal), ms / 3))
def zischen(x, schwelle, mal=2.5): s = sosfiltfilt(butter(2, (5200, 11500), "bandpass", fs=SR, output="sos"), x); g = -np.maximum(0, 20 * np.log10(rms(s, 8)) - schwelle) * (1 - 1 / mal); return x - s * (1 - db(glatt(g, 3)))
def grenze(x, d=-1.5): n = int(.006 * SR) | 1; return x * gaussian_filter1d(minimum_filter1d(np.minimum(1, db(d) / np.maximum(maximum_filter1d(np.abs(x), 2 * n + 1), 1e-9)), n), n / 3)
FARBE = {100: -9, 160: -9.5, 250: -10, 400: -11.5, 630: -10, 1000: -12.5, 1600: -15.5, 2500: -18.5, 4000: -22.5, 6300: -20, 10000: -21, 14000: -27}      # Klangfarbe, die dem Nutzer gefällt (Stimme „mann“): dB je Terz, bezogen auf 100–1000 Hz
def faerben(x, kraft=.65, hub=5.):
    """Zieht die Klangfarbe jeder Aufnahme sanft zu FARBE: begeisterte Stellen klingen sonst spitz (1,6–2,5 kHz), leise dumpf – und alle Zeilen passen zusammen."""
    n = 4096; fr = np.fft.rfftfreq(n, 1 / SR); F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(x, n), n)[::n // 4] * np.hanning(n))) ** 2; e = F.sum(1); m = F[e > e.max() * .003].mean(0); g = 100 * 2 ** (np.arange(0, 22) / 3); g = g[g < 15000]
    ist = np.array([10 * np.log10(m[(fr >= b * .891) & (fr < b * 1.122)].sum() / m[(fr >= 100) & (fr < 1000)].sum() + 1e-9) for b in g]); d = np.interp(np.log(g), np.log(list(FARBE)), list(FARBE.values())) - ist; d = np.convolve(np.pad(d, 1, "edge"), (.25, .5, .25), "valid"); d = np.clip(d, -hub, np.where(g < 200, 1.5, hub * .8)) * kraft
    h = np.fft.fftshift(np.fft.irfft(db(np.interp(np.log(np.maximum(fr, 20)), np.log(g), d)))) * np.hanning(n); return fftconvolve(x, h, "same")
def sprecher(x, sr, druck=.5, farbe=.65, zisch=0.):
    """Sauberer Sprecher-Klang: Trittschall weg, Klangfarbe angeglichen, etwas Wärme, Nähe und Luft, Zischlaute gezähmt, zweistufig sanft verdichtet, fester Pegel. druck 0 = wie im Gespräch, 1 = dicht und nah; farbe 0 = eigener Klang bleibt, 1 = ganz an FARBE angeglichen (künstliche Stimmen .65, echte Menschen als Vorlage um .2, gekaufte Studio-Stimmen 0); zisch = scharfe S-Laute zusätzlich zähmen (dB, 0…10; darüber lispelt es)."""
    x = x.mean(1) if x.ndim > 1 else x; g = math.gcd(sr, SR); x = filt(resample_poly(x, SR // g, sr // g), "highpass", 70)
    x = faerben(x, farbe) if farbe else x
    for f, a, b, q, art in ((150, .5, 1.0, .7, "mitte"), (420, -.5, -1.5, .9, "mitte"), (3200, .3, 1.6, .6, "mitte"), (11000, .5, 1.5, .7, "hoch")): x = glocke_eq(x, f, a + (b - a) * druck, q, art)
    x = presse(zischen(pegel(x, -20), -31 - zisch), -23, 1.35 + .5 * druck, 70); x = presse(pegel(x, -20), -20, 1.2 + .6 * druck, 28); return grenze(pegel(x, -19.5 + 3.5 * druck))
SPR = getattr(RG, os.environ.get("SPRECHER", "STIMME"), None)                # welche Sprecher-Liste aus regie.py
def stimme(R):
    """Alle Sprachaufnahmen an ihrem Platz, trocken und nah wie im Tonstudio (Hall macht sie messbar schlechter verständlich; RAUM in regie.py > 0 gibt etwas davon dazu).
    Eintrag: (Sekunde, Datei, dict(laut=dB, druck=0…1, farbe=0…1, zisch=0…10, teil=1…)); teil = nur dieses Stück der Datei (Grenzen aus <datei>.json, siehe stimme.py).
    Hand am Regler: Stücke, die lauter oder leiser als die Mitte sind, werden um AUSGLEICH (Standard .6) angenähert, höchstens 3 dB – jeder Satz bleibt auch über Musik verständlich, die Betonung bleibt."""
    aus = np.zeros((N, 2)); fertig = {}; raum_ = getattr(RG, "RAUM", 0.); L = []
    for z, datei, o in SPR:
        k = (datei, o.get("druck", .5), o.get("farbe", .65), o.get("zisch", 0.))
        if k not in fertig: x, sr = sf.read(os.path.join(P, datei)); fertig[k] = sprecher(x, sr, *k[1:])
        a, e = json.load(open(os.path.join(P, datei[:-4] + ".json"), encoding="utf-8"))["grenzen"][o["teil"] - 1:o["teil"] + 1] if "teil" in o else (0, 1e4); y = fertig[k][int(a * SR):int(e * SR)].copy(); b = 480; y[:b] *= np.linspace(0, 1, b); y[-b:] *= np.linspace(1, 0, b)
        q = rms(y, 60); L.append((z, y, 10 * math.log10((y[q > q.max() * .12] ** 2).mean() + 1e-12), o.get("laut", 0)))
    mitte = np.median([p for _, _, p, _ in L]) if L else 0
    for z, y, p, laut in L:
        y = y * db(laut + float(np.clip((mitte - p) * getattr(RG, "AUSGLEICH", .6), -3, 3)))
        h = huelle(y, 3, 40); i = int(z * SR) - int(np.flatnonzero(h > h.max() * .05)[0]); a, e = max(0, i), min(N, i + len(y)); aus[a:e] += y[a - i:e - i, None] * .7071
    aus = np.repeat(grenze(aus[:, 0], -2.4)[:, None], 2, 1) if L else aus      # einzelne laute Silben weich abfangen, damit die ganze Stimme lauter sein darf
    return aus + (np.stack([fftconvolve(aus[:, k], R[:, k])[:N] for k in (0, 1)], 1) * .045 * raum_ if raum_ else 0.)

if __name__ == "__main__":
    Z = os.path.join(P, "build", "film", "ton"); os.makedirs(Z, exist_ok=True); tr = np.zeros((N, 2))
    for z, art, o in RG.TON:
        o = dict(o); g = db(o.pop("laut", 0)); y = ARTEN[art](**o) * g; i = max(0, int(z * SR)); y = y[max(0, int(-z * SR)):]; j = min(N, i + len(y)); tr[i:j] += y[:j - i]
    R = raum(); amb = ambiente(); hall = lambda x: np.stack([fftconvolve(x[:, k], R[:, k])[:N] for k in (0, 1)], 1); fx = tr + hall(tr) * .30; amb = amb * .55 + hall(amb) * .5; m = int(RG.DAUER * SR); aus = 1 - np.clip((np.arange(N) / SR - (RG.DAUER - .9)) / .85, 0, 1) ** 2
    fx, amb = [filt(x.T, "highpass", 35).T * aus[:, None] for x in (fx, amb)]; mi = fx + amb; sp_ = np.abs(mi).max(); f = min(db(getattr(RG, "TON_PEGEL", 7.5)), .80 / sp_)
    st = stimme(R) * aus[:, None] if SPR else np.zeros((N, 2))
    if st.any(): v = rms(st.mean(1), 120); d = db(-getattr(RG, "PLATZ", 4.) * glatt(np.clip(v / (v.max() * .15), 0, 1), 100))[:, None]; fx, amb, mi = fx * d, amb * d, mi * d          # während gesprochen wird, treten Geräusche und Raum sanft zurück
    ganz = mi * f + st; ganz *= min(1., .84 / np.abs(ganz[:m]).max())
    for n, x in (("effekte", fx * f), ("ambiente", amb * f), ("stimme", st), ("mischung", ganz)): sf.write(f"{Z}/{n}.wav", x[:m].astype(np.float32), SR, subtype="PCM_24")
    print("Ton fertig: %.1f s, Spitze %.1f dB" % (m / SR, 20 * math.log10(np.abs(ganz[:m]).max())))
