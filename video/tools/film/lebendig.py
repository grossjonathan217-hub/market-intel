"""Überträgt die Bewegung eines erzeugten Clips auf das Originalfoto: Foto-Qualität (Schärfe, Haut, Farben) + echte Bewegung.
Wo sich nur etwas verschiebt, wird das Foto verformt; wo Neues sichtbar wird (Augenlider, Zähne), kommen farbangepasste Clip-Pixel dazu.
  python lebendig.py <projekt> <name> [von] [bis]     build/clips/<name>/ + Foto -> build/clips/<name>_foto/0000.png …
clips.json: "bezug": Nummer des Clip-Bilds, dessen Haltung dem Foto entspricht (Standard 4), "gross": Vergrößerung der Ausgabe (Standard 2),
  "neu": [[x, y, rx, ry], …] Ellipsen (0…1), nur dort sind neue Clip-Pixel erlaubt (z. B. Augen und Mund); ohne Angabe überall
  "nur_bewegung": 7  ausschließlich das Foto bewegen, keine Clip-Pixel (Zahl = Glättung der Bewegung in Pixeln); am schönsten, wenn sich im Clip nur wenig verändert
  "nur_farbe": 0…1  Clip-Bilder behalten, nur Farben/Kontrast so stark an das Foto angleichen
  "gesicht": [x, y, rx, ry] Ellipse: hier bleibt es immer beim Foto (außer Augen/Mund), Bewegung wird als Ganzes geglättet – keine erfundenen Fältchen"""
import os, sys, json, numpy as np, cv2
P = os.path.abspath(sys.argv[1]); n = sys.argv[2]; C = json.load(open(P + "/clips.json"))["clips"][n]; B = P + "/build/clips"; cv2.setNumThreads(int(os.environ.get("FAEDEN", "2")))
w, h, mx, my = C["w"], C["h"], *C.get("mitte", [.5, .5]); G_ = int(C.get("gross", 2)); f = sorted(x for x in os.listdir(f"{B}/{n}") if x.endswith(".png")); von = int(sys.argv[3]) if len(sys.argv) > 3 else 0; bis = int(sys.argv[4]) if len(sys.argv) > 4 else len(f); r = C.get("bezug", 4)
im = cv2.imread(os.path.join(P, C["foto"])); s = max(w * G_ / im.shape[1], h * G_ / im.shape[0]); im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA); x, y = round((im.shape[1] - w * G_) * mx), round((im.shape[0] - h * G_) * my); FOTO = im[y:y + h * G_, x:x + w * G_]; FK = cv2.resize(FOTO, (w, h), interpolation=cv2.INTER_AREA)
lies = lambda i: cv2.imread(f"{B}/{n}/{f[i]}")
grau = lambda a: cv2.createCLAHE(3., (6, 12)).apply(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY))                      # örtlich angeglichener Kontrast: Foto und Clip werden vergleichbar
def fluss(a, b, start=None): d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); d.setFinestScale(1); d.setVariationalRefinementIterations(8); d.setVariationalRefinementAlpha(28.); return d.calc(grau(a), grau(b), start)
yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
zieh = lambda a, F, m=cv2.INTER_LINEAR: cv2.remap(a, xx + F[..., 0], yy + F[..., 1], m, borderMode=cv2.BORDER_REPLICATE)
R = lies(r); FR = cv2.GaussianBlur(fluss(R, FK), (0, 0), 6)                                                # Bezugsbild -> Foto (kleine Lageunterschiede, stark geglättet)
# Farbangleich Clip -> Foto (Lab-Verteilung, ein fester Verlauf für alle Bilder, damit nichts flackert)
lab = lambda a: cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_BGR2LAB); u = np.linspace(0, 1, 129); z, q = lab(FK).reshape(-1, 3), lab(R).reshape(-1, 3); L = [(np.quantile(q[:, c], u), np.quantile(z[:, c], u)) for c in range(3)]
def farbe(a): y_ = lab(a); return np.clip(cv2.cvtColor(np.stack([np.interp(y_[..., c], *L[c]) for c in range(3)], -1).astype(np.float32), cv2.COLOR_LAB2BGR) * 255, 0, 255)
oval = lambda e, hart=4.: np.clip((1 - np.hypot((xx / w - e[0]) / e[2], (yy / h - e[1]) / e[3])) * hart, 0, 1).astype(np.float32)
GES = oval(C["gesicht"], 5.) if C.get("gesicht") else None
ERL = None
if C.get("neu"): ERL = cv2.GaussianBlur(np.max([np.clip((1 - np.hypot((xx / w - a) / c, (yy / h - b) / d)) * 4, 0, 1) for a, b, c, d in C["neu"]], 0).astype(np.float32), (0, 0), 4)
os.makedirs(f"{B}/{n}_foto", exist_ok=True); YY, XX = np.mgrid[0:h * G_, 0:w * G_].astype(np.float32); alt = None
for i in range(von, min(bis, len(f))):
    A = lies(i)
    if C.get("nur_farbe"): k = C["nur_farbe"]; cv2.imwrite(f"{B}/{n}_foto/{i:04d}.png", np.clip(A * (1 - k) + farbe(A) * k, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 1]); continue
    F = fluss(A, R, alt.copy() if alt is not None else None); alt = F; K = fluss(R, A); rueck = np.linalg.norm(F + zieh(K, F), axis=2)                 # Hin- und Rückweg müssen zusammenpassen
    if C.get("nur_bewegung"):
        g_ = C["nur_bewegung"]; v = np.exp(-(rueck / 1.4) ** 2)[..., None] + 1e-3; bw = cv2.GaussianBlur(F * v, (0, 0), g_) / cv2.GaussianBlur(v, (0, 0), g_)[..., None]; ges = bw + zieh(FR, bw)      # unsichere Stellen übernehmen die Bewegung der Umgebung
        gf = cv2.resize(ges, (w * G_, h * G_), interpolation=cv2.INTER_CUBIC) * G_; cv2.imwrite(f"{B}/{n}_foto/{i:04d}.png", cv2.remap(FOTO, XX + gf[..., 0], YY + gf[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), [cv2.IMWRITE_PNG_COMPRESSION, 1]); continue
    foto_f = cv2.GaussianBlur(F, (0, 0), 1.6)
    if GES is not None: g = zieh(GES, cv2.GaussianBlur(F, (0, 0), 12)); gw = cv2.GaussianBlur(g, (0, 0), 14)[..., None] + 1e-3; ruhig = cv2.GaussianBlur(F * g[..., None], (0, 0), 14) / gw; foto_f = foto_f * (1 - g[..., None]) + ruhig * g[..., None]
    ges = foto_f + zieh(FR, foto_f); W = zieh(R, foto_f)                 # Bild i -> Bezug -> Foto
    dl = np.abs(cv2.GaussianBlur(cv2.cvtColor(A, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 2) - cv2.GaussianBlur(cv2.cvtColor(W, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 2)); neu = np.clip((dl - 9) / 14, 0, 1); neu = cv2.GaussianBlur(cv2.dilate(neu, np.ones((13, 13), np.uint8)), (0, 0), 5)
    if ERL is not None:                                                                                        # Augen/Mund wandern mit dem Kopf mit; hat sich dort viel geändert, kommt die ganze Stelle aus dem Clip
        gl = cv2.GaussianBlur(ges, (0, 0), 12); neu = neu * zieh(ERL, gl)
        for e in C["neu"]: o = zieh(oval(e, 2.2), gl); neu = np.maximum(neu, o * np.clip((float((dl * o).sum() / (o.sum() + 1e-3)) - 5) / 6, 0, 1))
        neu = cv2.GaussianBlur(neu, (0, 0), 3)
    deck = np.clip((cv2.GaussianBlur(rueck, (0, 0), 1.5) - 3) / 5, 0, 1); deck = cv2.GaussianBlur(cv2.dilate(deck, np.ones((5, 5), np.uint8)), (0, 0), 3.5)       # verdeckt/aufgedeckt (z. B. Haare vor der Wange): überall erlaubt
    if GES is not None: deck = deck * (1 - g)
    neu = np.maximum(neu, deck)
    gf = cv2.resize(ges, (w * G_, h * G_), interpolation=cv2.INTER_CUBIC) * G_; foto = cv2.remap(FOTO, XX + gf[..., 0], YY + gf[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    c = cv2.resize(farbe(A), (w * G_, h * G_), interpolation=cv2.INTER_CUBIC); kl = lambda a: cv2.resize(a, (w // 2, h // 2), interpolation=cv2.INTER_AREA); aussen = np.clip(1 - 1.6 * kl(neu), 0, 1)[..., None] + 1e-4
    d = cv2.GaussianBlur((kl(foto) - kl(c)) * aussen, (0, 0), 11) / cv2.GaussianBlur(aussen, (0, 0), 11)[..., None]; c = c + cv2.resize(d.astype(np.float32), (w * G_, h * G_), interpolation=cv2.INTER_LINEAR)   # Clip-Pixel an die Farben der Umgebung anschmiegen (nur vom Rand her, sonst färbt das alte Lächeln durch)
    m = cv2.resize(neu, (w * G_, h * G_), interpolation=cv2.INTER_LINEAR)[..., None]; cv2.imwrite(f"{B}/{n}_foto/{i:04d}.png", np.clip(foto * (1 - m) + c * m, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if os.environ.get("PRUEF"): cv2.imwrite(f"{B}/{n}_foto/m{i:04d}.jpg", (neu * 255).astype(np.uint8))
print(n, "Foto lebendig:", von, "bis", min(bis, len(f)) - 1)
