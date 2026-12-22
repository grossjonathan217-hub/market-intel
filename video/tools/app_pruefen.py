"""Prüft App-Aufnahmen auf Flackern und fehlende Kacheln: Bereiche, die in einem Bild anders sind als davor UND danach (kurz da / kurz weg).
  python app_pruefen.py <projekt> [szene …]      -> meldet Szene, Bildnummer, Bereich"""
import os, sys, json, numpy as np, cv2
B = os.path.join(sys.argv[1], "build", "app"); alle = [d for d in sorted(os.listdir(B)) if os.path.exists(f"{B}/{d}/0002.jpg") and (len(sys.argv) < 3 or d in sys.argv[2:])]; schlecht = 0
for d in alle:
    f = sorted(x for x in os.listdir(f"{B}/{d}") if x.endswith(".jpg")); G = [cv2.resize(cv2.imread(f"{B}/{d}/{x}", 0), (201, 437), interpolation=cv2.INTER_AREA).astype(np.int16) for x in f]; m = []
    for w in (1, 2, 3):
        for i in range(w, len(G) - w):
            q = (np.minimum(np.abs(G[i] - G[i - w]), np.abs(G[i] - G[i + w])) > 14) & (np.abs(G[i - w] - G[i + w]) < 6)
            if q.sum() > 450: y, x = np.where(q); m.append((i, int(q.sum()), int(x.min() * 2), int(y.min() * 2), int(x.max() * 2), int(y.max() * 2)))
    m = sorted({a[0]: a for a in m}.values()); schlecht += len(m); print(d, len(G), "Bilder", "ok" if not m else "prüfen (fehlende Kachel oder schnelle Bewegung): " + str(m[:8]))
sys.exit(1 if schlecht else 0)
