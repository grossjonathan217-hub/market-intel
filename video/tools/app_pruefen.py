"""Prüft App-Aufnahmen auf fehlende Kacheln: Flächen, die in einem Bild kurz anders aussehen, obwohl das Bild davor und danach dort gleich ist. In bewegten Flächen (Rollen, Einfliegen) geht das nicht; dort sichert „app_film.mjs --sicher“ ab, das jedes Bild aufnimmt, bis zwei gleich sind.
  python app_pruefen.py <projekt> [szene …]      -> meldet Szene, Bildnummer, Fläche und Bereich (pt); Ende 1, wenn etwas auffällt.   Selbsttest: python app_pruefen.py <projekt> --test"""
import os, sys, numpy as np, cv2; from concurrent.futures import ProcessPoolExecutor
A = [a for a in sys.argv[2:] if not a.startswith("--")]; B = os.path.join(sys.argv[1], "build", "app"); alle = [d for d in sorted(os.listdir(B)) if os.path.exists(f"{B}/{d}/0002.jpg") and (not A or d in A)]
def pruefe(d, loch=None):
    cv2.setNumThreads(1); f = sorted(x for x in os.listdir(f"{B}/{d}") if x.endswith(".jpg")); G = []; m = {}
    for i, x in enumerate(f):
        g = cv2.resize(cv2.imread(f"{B}/{d}/{x}", 0), (201, 437), interpolation=cv2.INTER_AREA)
        if loch and i == loch[0]: g[loch[2]:loch[2] + 42, loch[1]:loch[1] + 42] = 6      # Selbsttest: eine Kachel (84 x 84 pt) fehlt
        G.append(g.astype(np.int16))
    for w in (1, 2, 3):                                             # Fehler, die 1 bis 3 Bilder lang stehen
        for i in range(w, len(G) - w):
            a, b, c = G[i - w], G[i], G[i + w]; dicht = lambda z: cv2.blur(z.astype(np.float32), (31, 31)); q = (dicht(np.minimum(np.abs(b - a), np.abs(b - c)) > 10) > .07) & (dicht(np.abs(a - c) > 6) < .006)
            if q.sum() > 2000: y, x = np.where(q); m.setdefault(i, (i, int(q.sum()) * 4, int(x.min() * 2), int(y.min() * 2), int(x.max() * 2), int(y.max() * 2)))
    return d, len(G), sorted(m.values())
if __name__ == "__main__":
    test = "--test" in sys.argv; schlecht = 0
    with ProcessPoolExecutor(os.cpu_count()) as ex:
        L = [ex.submit(pruefe, d, (len(os.listdir(f"{B}/{d}")) // 2, 70, 160) if test else None) for d in alle]
        for a in L: d, n, m = a.result(); schlecht += len(m); print(d, n, "Bilder", "ok" if not m else "prüfen (fehlende Kachel?): " + str(m[:8]) + (f" … {len(m)} Bilder" if len(m) > 8 else ""))
    sys.exit(1 if schlecht and not test else 0)
