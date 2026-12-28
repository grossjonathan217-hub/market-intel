"""Schrift über dem fertigen Bild (Endkarte): gestochen scharf gesetzt mit Chromium, weich eingeblendet, mit zartem Leuchten.
In <projekt>/regie.py:  SCHRIFT = [dict(text="Dein Assistent.", y=1262, gr=96, dicke=600, von=26.9)]
  y = Mitte der Zeile, gr = Schriftgröße (beides px bei 1080 x 1920), dicke = Schriftstärke, von = Beginn (s); dazu wahlweise deck (0…1), spur (Laufweite in em), dauer (s), x, familie, farbe (r, g, b; dunkle Schrift auf hellem Grund bekommt einen hellen statt dunklen Hof)"""
import os, json, subprocess, hashlib, numpy as np, cv2
B, H, F = 1080, 1920, 3
JS = """const { chromium } = require('playwright'); (async () => { const z = JSON.parse(process.argv[1]); const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: %d, height: 400 }, deviceScaleFactor: %d });
for (const l of z) { await p.setContent(`<style>*{margin:0}body{background:transparent;height:400px;display:flex;align-items:center;justify-content:center;font-family:${l.familie};font-size:${l.gr}px;font-weight:${l.dicke};letter-spacing:${l.spur}em;color:#fff;white-space:nowrap;-webkit-font-smoothing:antialiased;font-feature-settings:"kern","liga","calt"}</style><span></span>`);
await p.evaluate(t => { document.querySelector('span').textContent = t; return document.fonts.ready }, l.text); await p.screenshot({ path: l.aus, omitBackground: true }) } await b.close() })()""" % (B, F)
def ss(x): x = np.clip(x, 0, 1); return x * x * x * (x * (6 * x - 15) + 10)

class Schrift:
    def __init__(s, zeilen, ordner):
        os.makedirs(ordner, exist_ok=True); s.z = []; neu = []
        for l in zeilen:
            l = dict(dict(gr=96, dicke=600, spur=-.02, deck=1., dauer=.75, x=B / 2, familie="'Inter Display','Inter',system-ui,sans-serif"), **l); k = hashlib.md5(json.dumps([l["text"], l["gr"], l["dicke"], l["spur"], l["familie"]]).encode()).hexdigest()[:10]; l["aus"] = f"{ordner}/{k}.png"; s.z.append(l)
            if not os.path.exists(l["aus"]): neu.append({x: l[x] for x in ("text", "gr", "dicke", "spur", "familie", "aus")})
        if neu: subprocess.run(["node", "-e", JS, json.dumps(neu)], check=True)
        for l in s.z: l["m"] = cv2.imread(l["aus"], cv2.IMREAD_UNCHANGED)[..., 3].astype(np.float32) / 255
        s.ab = min(l["von"] for l in s.z)
    def __call__(s, bild, t):
        """bild: BGR uint8 in voller Größe -> neues Bild mit allen Zeilen, die zur Zeit t zu sehen sind."""
        f = bild.astype(np.float32)
        for l in s.z:
            p = float(ss((t - l["von"]) / l["dauer"])); 
            if p <= 0: continue
            un = 7. * (1 - p) ** 1.5; dy = 20 * (1 - p); h = 400; y0 = int(round(l["y"] - h / 2)); m = l["m"]
            if un > .25: m = cv2.GaussianBlur(m, (0, 0), un * F)
            M = np.float32([[F, 0, (B / 2 - l["x"]) * F + (F - 1) / 2], [0, F, (y0 + h / 2 - l["y"] - dy) * F + (F - 1) / 2]])
            a = cv2.warpAffine(cv2.blur(m, (F, F)), M, (B, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=0); k = p * l["deck"]
            z = f[y0:y0 + h]; q = slice(max(0, -y0), h); sch = cv2.GaussianBlur(a, (0, 0), 16); gl = cv2.GaussianBlur(a, (0, 0), 9)
            c = l.get("farbe"); hell = c is None or sum(c) > 380
            if hell: z *= 1 - (.34 * k * np.clip(sch * 1.5, 0, 1))[..., None]; z += (gl * .10 * k)[..., None] * np.array((255, 236, 214), np.float32)
            else: z += (.16 * k * np.clip(sch * 1.5, 0, 1))[..., None] * (255 - z)
            z += (a * k)[..., None] * (np.array(c[::-1] if c else (255, 252, 249), np.float32) - z)
        return np.clip(f + .5, 0, 255).astype(np.uint8)
    def kontrast(s, bild, t):
        """Lesbarkeit: je Zeile das Verhältnis Schrift zu Hintergrund direkt um die Buchstaben, an der hellsten (bei dunkler Schrift dunkelsten) Stelle -> [(Text, Verhältnis)]; ab 3 gut lesbar."""
        f = s(bild, t).astype(np.float32) / 255; f = np.where(f <= .04045, f / 12.92, ((f + .055) / 1.055) ** 2.4); hell = f @ np.float32([.0722, .7152, .2126]); aus = []
        for l in s.z:
            a = cv2.resize(l["m"], (B, 400), interpolation=cv2.INTER_AREA); a = np.roll(a, int(round(l["x"] - B / 2)), 1); y0 = int(round(l["y"] - 200)); q = hell[max(0, y0):y0 + 400]; a = a[max(0, -y0):][:len(q)]
            ring = (cv2.dilate(a, np.ones((17, 17), np.uint8)) > .5) & (cv2.dilate(a, np.ones((5, 5), np.uint8)) < .1); x = np.flatnonzero(ring.any(0)); st = [float(np.mean(q[:, c][ring[:, c]])) for c in np.array_split(x, 12)]; v = float(np.mean(q[a > .9]))
            aus.append((l["text"], round(min((max(v, h) + .05) / (min(v, h) + .05) for h in st), 1)))
        return aus

if __name__ == "__main__":                                       # python schrift.py <projekt> <zeit> <aus.jpg>: Probe auf einem fertigen Bild
    import sys, importlib.util
    P = os.path.abspath(sys.argv[1]); sp = importlib.util.spec_from_file_location("regie", P + "/regie.py"); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG); t = float(sys.argv[2])
    b = cv2.imread(sys.argv[4] if len(sys.argv) > 4 else f"{P}/build/film/bilder/{round(t * RG.FPS):04d}.png"); cv2.imwrite(sys.argv[3], Schrift(RG.SCHRIFT, P + "/build/film/schrift")(b, t), [1, 95])
