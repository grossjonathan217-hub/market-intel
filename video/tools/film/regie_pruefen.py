"""Rechnerische Prüfung der Bewegungen: findet Ruckler (plötzliche Geschwindigkeitssprünge), sichtbares Auftauchen/Verschwinden und stillstehende Stellen – ganz ohne zu rendern.
  python regie_pruefen.py <projekt>"""
import os, sys, json, importlib.util, numpy as np
P = os.path.abspath(sys.argv[1]); sp = importlib.util.spec_from_file_location("regie", os.path.join(P, "regie.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
EL = {}; BA = os.path.join(P, "build", "app")
for d in os.listdir(BA):
    m = os.path.join(BA, d, "meta.json")
    if os.path.exists(m): EL[d] = json.load(open(m)).get("el", {})
def ecken(o, R, w, h): return G.projiziere(np.array([np.array(o) + R @ np.array(v) for v in ((-w / 2, 0, h / 2), (w / 2, 0, h / 2), (w / 2, 0, -h / 2), (-w / 2, 0, -h / 2))]))[0]
def handy(k): return lambda t: (lambda p: None if p is None else ecken(p[:3], G.rot(*p[3:]), G.HB, G.HH))(G.handy(k, t))
def element(id):
    k, sz, a, e, hoch, gr, (dx, dz), dr = G.HEBEN[id]
    def f(t):
        q, p = G.heb(id, t), G.handy(k, t); r = EL.get(sz, {}).get(id)
        if t < a or q <= .001 or p is None or r is None: return None
        R = G.rot(*p[3:]); g = 1 + (gr - 1) * q; l = np.array([(r["x"] + r["w"] / 2 - 201) / 402 * G.SB + dx * q, -(G.HD / 2 + .012) - hoch * q, (437 - r["y"] - r["h"] / 2) / 874 * G.SH + dz * q]); return ecken(p[:3] + R @ l, R @ G.rot(*(np.array(dr) * q)), r["w"] / 402 * G.SB * g, r["h"] / 874 * G.SH * g)
    return f
def karte(n):
    k = G.KARTEN[n]
    def f(t):
        z = G.karte(n, t)
        if z is None: return None
        p, q, _ = z; w, h = k["gr"]
        if "aus" not in k: return ecken(p[:3], G.rot(*p[3:]), w, h)                # hängt oder steht frei im Raum
        hk, (px, py), pw = k["aus"]; hp = G.handy(hk, t)
        if hp is None: return ecken(p[:3], G.rot(*p[3:]), w, h)
        s0 = G.schirm_punkt(hp, px, py, .05); q1 = min(1., max(0., q)); g = (pw / 402 * G.SB / w) * (1 - q) + q; return ecken(s0 * (1 - q) + p[:3] * q, G.rot(*(np.array(hp[3:]) * (1 - q1) + np.array(p[3:]) * q1)), w * g, h * g)
    return f
def logo(t): z = G.logo(t); return None if z is None else ecken(z[0][:3], G.rot(*z[0][3:]), G.LOGO_GR * z[1], G.LOGO_GR * z[1])
if __name__ == "__main__":
    D = {**{"Handy " + k: handy(k) for k in G.HANDYS}, **{"Element " + i: element(i) for i in G.HEBEN}, **{"Karte " + n: karte(n) for n in G.KARTEN}, "Logo": logo}
    n = int(G.DAUER * G.FPS); fehler = 0; still = np.zeros(n)
    im_bild = lambda q: q is not None and q[:, 0].max() > 0 and q[:, 0].min() < 1080 and q[:, 1].max() > 0 and q[:, 1].min() < 1920
    for name, f in D.items():
        X = [f(i / G.FPS) for i in range(n)]; ruck = []
        for i in range(1, n):
            a, b = X[i - 1], X[i]
            if (a is None) != (b is None) and im_bild(a if b is None else b):
                fl = (b if a is None else a); g = float(np.hypot(*(fl[1] - fl[0])))
                if not (name.startswith(("Element", "Logo", "Karte"))): print(f"{name}: {'erscheint' if a is None else 'verschwindet'} sichtbar bei {i / G.FPS:.2f} s (Breite {g:.0f} px)"); fehler += 1
            if a is not None and b is not None and im_bild(b): still[i] = max(still[i], float(np.abs(b - a).max()))
        for i in range(3, n - 1):
            w = X[i - 3:i + 2]
            if any(z is None for z in w) or not any(im_bild(z) for z in w): continue
            v = np.diff(np.array(w), axis=0); acc = np.abs(np.diff(v, axis=0)).max((1, 2)); 
            if acc[1] > 6 and acc[1] > 3.2 * max(acc[0], acc[2], .8): ruck.append((round(i / G.FPS, 2), round(float(acc[1]), 1)))
        if ruck: print(f"{name}: Ruck bei {ruck[:6]}"); fehler += len(ruck)
        v = [float(np.abs(np.array(b) - np.array(a)).max()) for a, b in zip(X, X[1:]) if a is not None and b is not None and im_bild(b)]
        if v: print(f"  {name:22s} schnellste Bewegung {max(v):5.0f} px/Bild")
    for id, (k, sz, a, e, *_) in G.HEBEN.items():                     # was abgehoben ist, muss vor dem nächsten Seitenwechsel wieder auf dem Bildschirm liegen (sonst steht es still, während die Seite wegrutscht)
        for ab, neu, *_ in G.SCHIRM[k]:
            if neu != sz and ab > a and G.heb(id, ab + .05) > .25: print(f"Element {id}: beim Wechsel zu {neu} ({ab:.2f} s) noch zu {G.heb(id, ab + .05):.0%} abgehoben"); fehler += 1; break
    i = 0; s = []
    while i < n:
        j = i
        while j < n and still[j] < .12: j += 1
        if j - i > 8: s.append((round(i / G.FPS, 2), round(j / G.FPS, 2)))
        i = max(j, i + 1)
    print("Standbilder (>0,25 s ohne Bewegung):", s or "keine"); print("FEHLER: %d" % fehler if fehler else "Bewegungen ok"); sys.exit(1 if fehler else 0)
