"""Mitlaufender Sprechertext im Bild (wahlweise Fassung für stummes Ansehen): dunkles Milchglas wie auf dem iPhone, jedes Wort leuchtet auf, sobald es gesprochen wird.
Text und Zeiten kommen aus stimme/*.json und W = Sprechzeit(…) in regie.py – nichts von Hand einzutragen. Was SCHRIFT (Endkarte) schon zeigt, wird nicht doppelt gezeigt.
  python untertitel.py <projekt> liste                  Seiten mit Zeit, Zeilen und Höhe
  python untertitel.py <projekt> blatt [t1,t2…]         Kontaktbogen auf den fertigen Bildern -> build/film/untertitel.jpg
  python mach.py <projekt> schnitt text                 fertiges Video -> ausgabe/<name>_mit_text.mp4
  python untertitel.py <projekt> pruefen                beide fertigen Videos vergleichen: gleicher Ton, Bild außerhalb des Textes gleich, jede Seite zur richtigen Zeit da
Wahlweise in regie.py: UNTERTITEL = dict(y=1400, gr=60, farben={"Premium": (106, 201, 240)}, umbruch={"p3.2": "Jeden Tag / ein kleines Stück, // …"}, hoehe={"p3.2": 1120}, ersetzen={"Why P. A.": "YPA"})
  y = Mitte (TikTok und Instagram verdecken alles unter etwa 1550 und rechts ab etwa 950), farben BGR, umbruch: / = neue Zeile, // = neue Seite, hoehe = feste Mitte für diesen Satz, als Liste je Seite (die Fläche gleitet dann mit);
  halten={"p2.5": 0} = so viele Sekunden bleibt die Fläche nach dem letzten Wort stehen (normal 0,55), z. B. damit sie weg ist, bevor das Handy dahinter hochkommt"""
import os, sys, json, math, hashlib, subprocess, numpy as np, cv2
B, H, F = 1080, 1920, 3; FAM = "'Inter Display','Inter',system-ui,sans-serif"
JS = """const { chromium } = require('playwright'); (async () => { const a = JSON.parse(process.argv[1]); const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1400, height: 500 }, deviceScaleFactor: %d });
const stil = `<style>*{margin:0}body{background:transparent;padding:40px;font:600 ${a.gr}px/${a.zh}px %s;letter-spacing:-.012em;color:#fff;white-space:nowrap;-webkit-font-smoothing:antialiased;font-feature-settings:"kern","liga","calt"}#b{display:inline-block;text-align:center}</style>`;
if (a.worte) { await p.setContent(stil + '<div id=b></div>'); await p.evaluate(() => document.fonts.ready); console.log(JSON.stringify(await p.evaluate(w => Object.fromEntries(w.map(x => { const s = document.createElement('span'); s.textContent = x; s.style.whiteSpace = 'pre'; document.getElementById('b').replaceChildren(s); return [x, s.getBoundingClientRect().width]; })), a.worte))); }
else { const aus = []; for (const s of a.seiten) { await p.setContent(stil + '<div id=b></div>'); await p.evaluate(z => { const b = document.getElementById('b'); for (const l of z) { const d = document.createElement('div'); l.forEach((w, i) => { if (i) d.append(' '); const s = document.createElement('span'); s.textContent = w; d.append(s); }); b.append(d); } return document.fonts.ready; }, s.zeilen);
  const r = await p.evaluate(() => { const q = document.getElementById('b').getBoundingClientRect(); return { w: Math.ceil(q.width), h: Math.ceil(q.height), x: [...document.querySelectorAll('span')].map(e => { const z = e.getBoundingClientRect(); return [z.left - q.left, z.right - q.left, z.top - q.top]; }) }; });
  await p.screenshot({ path: s.aus, omitBackground: true, clip: { x: 40 - 12, y: 40 - 12, width: r.w + 24, height: r.h + 24 } }); aus.push(r); } console.log(JSON.stringify(aus)); }
await b.close(); })()""" % (F, FAM)
def node(a): return json.loads(subprocess.run(["node", "-e", JS, json.dumps(a)], check=True, capture_output=True, text=True).stdout)
def ss(x): x = np.clip(x, 0, 1); return x * x * x * (x * (6 * x - 15) + 10)
KLEBT = {"der", "die", "das", "den", "dem", "ein", "eine", "einen", "einem", "im", "in", "am", "zu", "für", "mit", "und", "oder", "so", "wie", "was", "als", "bei", "dein", "deine", "alle", "schon", "auch", "hat", "sogar", "mehr"}      # stehen ungern am Zeilen- oder Seitenende
HAENGT = {"ich", "du", "du’s", "er", "sie", "es", "wir", "ihr", "man", "mir", "dir", "dich", "mich", "ihm", "ihn", "sich", "uns", "euch"}      # stehen ungern am Zeilenanfang: "siehst du / sofort", nicht "siehst / du sofort"

def worte(RG, z, k):
    """Wörter eines Satzes mit Zeiten im Video: [[Wort, von, bis], …]. SCHREIBWEISE = {"p1.5": "als Pro"} in regie.py: so steht der Satz geschrieben (gleich viele Wörter)."""
    W = RG.W; j = W.j[z]; g = j["grenzen"]; t0 = W.ort[(z, k)] - j["beginn"][k - 1]; w = [[x[0].replace("'", "’"), t0 + x[1], t0 + x[2]] for x in j["worte"] if g[k - 1] <= (x[1] + x[2]) / 2 < g[k]]
    n = getattr(RG, "SCHREIBWEISE", {}).get(f"{z}.{k}", "").split(); assert len(n) in (0, len(w)), (z, k, n)
    return [[a, *x[1:]] for a, x in zip(n, w)] if n else w

class Untertitel:
    def __init__(s, RG, P):
        o = dict(dict(y=1400, gr=60, breite=790, farben={}, umbruch={}, hoehe={}, halten={}, ersetzen={}), **getattr(RG, "UNTERTITEL", {})); s.o, s.RG, W = o, RG, RG.W; ordner = os.path.join(P, "build", "film", "untertitel"); os.makedirs(ordner, exist_ok=True); s.zh = round(o["gr"] * 1.24)
        ende = min([l["von"] for l in getattr(RG, "SCHRIFT", None) or []] or [1e9]) - .6; saetze = []
        for z, k, _ in W.plan:
            w = worte(RG, z, k)
            for alt, neu in o["ersetzen"].items():
                q = alt.split(); n = len(q); norm = lambda x: x.strip(",.:;!?").lower()
                for i in range(len(w) - n, -1, -1):
                    if [norm(x[0]) for x in w[i:i + n]] == [norm(x) for x in q]: ende_ = w[i + n - 1][0]; w[i:i + n] = [[neu + ende_[len(ende_.rstrip(",.:;!?")):], w[i][1], w[i + n - 1][2]]]
            if w and w[0][1] < ende: saetze.append((f"{z}.{k}", w))
        alle = sorted({x[0] for _, w in saetze for x in w} | {" "}); c = os.path.join(ordner, "breiten.json"); br = json.load(open(c)) if os.path.exists(c) else {}
        if br.get("gr") != o["gr"] or any(x not in br for x in alle): br = dict(node(dict(gr=o["gr"], zh=s.zh, worte=alle)), gr=o["gr"]); json.dump(br, open(c, "w"))
        s.seiten = [dict(satz=n, zeilen=z, von=z[0][0][1], bis=z[-1][-1][2]) for n, w in saetze for z in s.teile(n, w, br)]; neu = []
        for q in s.seiten:
            t = [[x[0] for x in l] for l in q["zeilen"]]; q["aus"] = f"{ordner}/{hashlib.md5(json.dumps([t, o['gr'], s.zh]).encode()).hexdigest()[:10]}.png"
            if not os.path.exists(q["aus"] + ".json"): neu.append(dict(zeilen=t, aus=q["aus"]))
        if neu: [json.dump(r, open(q["aus"] + ".json", "w")) for q, r in zip(neu, node(dict(gr=o["gr"], zh=s.zh, seiten=neu)))]
        for q in s.seiten:
            r = json.load(open(q["aus"] + ".json")); m = cv2.imread(q["aus"], cv2.IMREAD_UNCHANGED)[..., 3].astype(np.float32) / 255; q["m"] = cv2.resize(m, (m.shape[1] // F, m.shape[0] // F), interpolation=cv2.INTER_AREA); q["w"], q["h"], q["x"] = r["w"], r["h"], r["x"]
        s.laeufe(); s.setze(P)
    def teile(s, n, w, br):
        """Satz in Seiten zu höchstens zwei Zeilen: bricht am liebsten an Satzzeichen und Sprechpausen, nie so, dass ein Artikel allein hängt."""
        if n in s.o["umbruch"]:
            it = iter(w); aus = [[[next(it) for _ in l.split()] for l in p.split(" / ")] for p in s.o["umbruch"][n].split(" // ")]; return aus
        M, sp = s.o["breite"], br[" "]; L = lambda q: sum(br[x[0]] for x in q) + sp * (len(q) - 1); punkt = lambda x: x[0][-1] in ",.:;!?"
        def zeilen(q):                                              # beste Aufteilung in 1 oder 2 Zeilen, dazu Kosten
            g = L(q); b = (0. if g <= M else 1e6, [q])
            for i in range(1, len(q)):
                a, c = L(q[:i]), L(q[i:])
                if max(a, c) > M: continue
                k = .5 + 1.6 * abs(a - c) / g + (0 if punkt(q[i - 1]) else .5 + (.9 if q[i][0].lower().strip(",.:;!?") in HAENGT else 0)) - (.6 if q[i - 1][0][-1] in ".:!?" else 0) + (1.2 if q[i - 1][0].lower() in KLEBT else 0) + (.8 if min(i, len(q) - i) == 1 else 0)
                if g <= M * .80: k += 1.5
                if k < b[0]: b = (k, [q[:i], q[i:]])
            return b
        N = len(w); best = [(0., [])] + [None] * N
        for e in range(1, N + 1):
            for a in range(e):
                if best[a] is None: continue
                k, z = zeilen(w[a:e])
                if k >= 1e6: continue
                d = w[e - 1][2] - w[a][1]; k += 1.4 + (1.5 if d < .55 and e - a < N else 0) + .9 * max(0, d - 2.6)
                if e < N: k += (0 if punkt(w[e - 1]) else 3.) - 2. * min(.5, w[e][1] - w[e - 1][2]) + (1.5 if w[e - 1][0].lower() in KLEBT else 0)
                if best[e] is None or best[a][0] + k < best[e][0]: best[e] = (best[a][0] + k, best[a][1] + [z])
        return best[N][1]
    def laeufe(s):
        """Seiten, zwischen denen kaum Pause ist, teilen sich eine Glasfläche, die ihre Größe weich ändert."""
        s.lauf = []
        for q in s.seiten:
            if s.lauf and q["von"] - s.lauf[-1][-1]["bis"] < 1.: s.lauf[-1].append(q)
            else: s.lauf.append([q])
    def setze(s, P):
        """Höhe je Satz: normal y; liegt dort gerade etwas Hervorgehobenes (abgehobene Karte, Foto), weicht der ganze Satz dorthin aus, wo am wenigsten verdeckt wird."""
        alt, sys.argv = sys.argv, ["regie_pruefen", P]; import regie_pruefen as rp; sys.argv = alt; D = [rp.element(i) for i in s.RG.HEBEN] + [rp.karte(k) for k, v in s.RG.KARTEN.items() if "clip" in v]; y0 = s.o["y"]; s.hoch = {}
        for n in dict.fromkeys(q["satz"] for q in s.seiten):
            S = [q for q in s.seiten if q["satz"] == n]; b, h = max(q["w"] for q in S) + 88, max(q["h"] for q in S) + 48; R = []
            for t in np.arange(S[0]["von"] - .1, S[-1]["bis"] + .35, .1):
                for f in D:
                    e = f(float(t))
                    if e is not None: x, y = e[:, 0], e[:, 1]; R.append((max(0, min(x.max(), B / 2 + b / 2) - max(x.min(), B / 2 - b / 2)), y.min(), y.max()))
            nT = len(np.arange(S[0]["von"] - .1, S[-1]["bis"] + .35, .1)); deckt = lambda y, l=0: sum(bx * max(0, min(b_ + l, y + h / 2) - max(a_ - l, y - h / 2)) for bx, a_, b_ in R) / (b * h * nT)
            f = s.o["hoehe"].get(n); f = f if isinstance(f, (list, tuple)) else [f] * len(S); y = None if f[0] is None else f[0]; y = y or min(range(260, y0 + 51, 10), key=lambda y: max(0, deckt(y, 28) - .04) + (.16 if abs(y - y0) > 50 else 0) + .10 * abs(y0 - y) / 1000); s.hoch[n] = (y, deckt(y0), deckt(y))
            for i, q in enumerate(S): q["y"] = f[min(i, len(f) - 1)] or y
        neu = []
        for l in s.lauf:                                            # wenig andere Höhe: die Fläche gleitet hin; viel: neue Fläche
            for i, q in enumerate(l):
                if i and abs(q["y"] - neu[-1][-1]["y"]) <= 200: neu[-1].append(q)
                else: neu.append([q])
        s.lauf = neu
        for i, l in enumerate(s.lauf): h = s.o["halten"].get(l[-1]["satz"], .55); n = s.lauf[i + 1][0]["von"] - .42 if i + 1 < len(s.lauf) else 1e9; l[0]["auf"], l[-1]["zu"] = l[0]["von"] - .14, max(l[-1]["bis"] + min(.08, h), min(l[-1]["bis"] + h, n))
    def __call__(s, bild, t):
        for l in s.lauf:
            if l[0]["auf"] <= t <= l[-1]["zu"] + .3: return s.male(bild, l, t)
        return bild
    def male(s, bild, l, t):
        a = float(ss((t - l[0]["auf"]) / .26) * (1 - ss((t - l[-1]["zu"]) / .26)))
        if a <= .004: return bild
        w, h, y = l[0]["w"], l[0]["h"], l[0]["y"]
        for v, q in zip(l, l[1:]): y += (q["y"] - v["y"]) * float(ss((t - q["von"] + .25) / .60))
        for v, q in zip(l, l[1:]): kw, kh = (float(ss((t - q["von"] + (.16 if q[x] > v[x] else .05)) / .34)) for x in "wh"); w += (q["w"] - v["w"]) * kw; h += (q["h"] - v["h"]) * kh      # wächst, bevor der neue Text kommt, schrumpft erst, wenn der alte weg ist
        g = .94 + .06 * a; bw, bh = (w + 92) * g, (h + 46) * g; cx, cy = B / 2, y + 16 * (1 - a); ra = min(46., bh / 2) * 1.
        X0, X1, Y0, Y1 = int(cx - bw / 2) - 70, int(cx + bw / 2) + 70, int(cy - bh / 2) - 60, int(cy + bh / 2) + 80; X0, Y0, X1, Y1 = max(0, X0), max(0, Y0), min(B, X1), min(H, Y1); f = bild[Y0:Y1, X0:X1].astype(np.float32); yy, xx = np.mgrid[Y0:Y1, X0:X1].astype(np.float32); yy += .5 - cy; xx += .5 - cx
        def form(dy=0.): qx, qy = np.abs(xx) - (bw / 2 - ra), np.abs(yy - dy) - (bh / 2 - ra); return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - ra      # Abstand zum Rand (innen negativ)
        d = form(); m = np.clip(.5 - d, 0, 1)[..., None]; sh = np.clip(1 - np.maximum(form(12.), 0) / 58, 0, 1) ** 2.2; f *= 1 - (.34 * a * sh)[..., None] * (1 - m)
        k = cv2.resize(bild[Y0:Y1, X0:X1], None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA).astype(np.float32); k = cv2.GaussianBlur(k, (0, 0), 8, borderType=cv2.BORDER_REPLICATE); k = cv2.resize(k, (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_CUBIC); gr = k.mean(-1, keepdims=True); k = gr + (k - gr) * 1.35      # Milchglas
        v = np.clip(yy / bh + .5, 0, 1)[..., None]; glas = k * .34 + np.array((46, 24, 14), np.float32) * .66 + 9 * (1 - v); rand = np.clip(1.25 - np.abs(d + 1.1), 0, 1)[..., None]; glas = glas + (235 - glas) * rand * (.34 - .24 * v); f += (glas - f) * m * a
        innen = np.clip((-d - 12) / 26, 0, 1)
        for i, q in enumerate(l):
            ein = float(ss((t - q["von"] + .06) / .20)) if i else 1.; aus = float(ss((t - l[i + 1]["von"] + .13) / .14)) if i + 1 < len(l) else 0.; p = ein * (1 - aus) * a
            if p <= .004: continue
            mh, mw = q["m"].shape; hell = np.zeros((mh, mw), np.float32); farbe = np.full((mh, mw, 3), 255, np.float32); j = 0
            for z in q["zeilen"]:
                oben = int(round(q["x"][j][2])) + 12; oben = 0 if z is q["zeilen"][0] else oben; unten = mh if z is q["zeilen"][-1] else int(round(q["x"][j + len(z)][2])) + 12; weg = [(z[0][1] - .22, q["x"][j][0] - 50.)]
                for x, (x0, x1, _) in zip(z, q["x"][j:j + len(z)]):
                    weg += [(x[1] - .07, x0 - 14.), (x[2] - .05, x1 + 26.)]; c = s.o["farben"].get(x[0].strip(",.:;!?"))
                    if c: farbe[oben:unten, int(x0) + 10:int(x1) + 14] = c
                zeit = np.maximum.accumulate([u for u, _ in weg]); kopf = np.interp(t, zeit, [u for _, u in weg]); hell[oben:unten] = ss((kopf - (np.arange(mw) - 12) + 20) / 40); j += len(z)
            A = q["m"] * (.44 + .56 * hell) * p; dy = 12 * (1 - ein) - 10 * aus; M = np.float32([[g, 0, cx - g * mw / 2 - X0], [0, g, cy + dy - g * mh / 2 - Y0]]); gz = (X1 - X0, Y1 - Y0); A = (cv2.warpAffine(A, M, gz, flags=cv2.INTER_LINEAR) * innen)[..., None]; c = cv2.warpAffine(farbe, M, gz, flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255)) if s.o["farben"] else 255.
            f += (c - f) * A
        aus = bild.copy(); aus[Y0:Y1, X0:X1] = np.clip(f + .5, 0, 255).astype(np.uint8); return aus

if __name__ == "__main__":
    import importlib.util
    P = os.path.abspath(sys.argv[1]); sp = importlib.util.spec_from_file_location("regie", P + "/regie.py"); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG); U = Untertitel(RG, P)
    if sys.argv[2] == "liste":
        for q in U.seiten: y, a, b = U.hoch[q["satz"]]; print(f"{q['von']:6.2f}–{q['bis']:5.2f}  {q['satz']}  y {q['y']:4d}  " + " / ".join(" ".join(x[0] for x in z) for z in q["zeilen"]) + (f"      (weicht aus: normal {a:.0%} verdeckt, hier {b:.0%})" if y != U.o["y"] else f"      (verdeckt {a:.0%})" if a > .05 else ""))
    if sys.argv[2] == "blatt":
        zs = [float(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [round(q["bis"] - .05, 2) for q in U.seiten]; n = int(os.environ.get("SPALTEN", "8")); im = []
        for z in zs: b = U(cv2.imread(f"{P}/build/film/bilder/{round(z * RG.FPS):04d}.png"), z); b = cv2.resize(b, (360, 640), interpolation=cv2.INTER_AREA); cv2.putText(b, f"{z:g}", (8, 630), 0, .6, (0, 0, 0), 4, cv2.LINE_AA); cv2.putText(b, f"{z:g}", (8, 630), 0, .6, (255, 255, 255), 1, cv2.LINE_AA); im.append(b)
        im += [np.full((640, 360, 3), 255, np.uint8)] * (-len(im) % n); cv2.imwrite(P + "/build/film/untertitel.jpg", np.vstack([np.hstack(im[i:i + n]) for i in range(0, len(im), n)]), [1, 90]); print(P + "/build/film/untertitel.jpg")
    if sys.argv[2] == "pruefen":
        a = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ausgabe", os.path.basename(P))); v, u = a + ".mp4", a + "_mit_text.mp4"; b, h = 270, 480; m = b * h
        lies = lambda f: subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", f, "-vf", f"scale={b}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE); ton = [np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout, np.float32) for f in (v, u)]
        k = min(map(len, ton)); print("Ton:", *(f"{len(x) / 16000:.2f} s" for x in ton), "| Unterschied %.1f dB" % (20 * np.log10(max(1e-9, float(np.sqrt(np.mean((ton[0][:k] - ton[1][:k]) ** 2)))) / float(np.sqrt(np.mean(ton[0] ** 2))))), "(unter -40 = gleich)")
        p, q = lies(v), lies(u); n = 0; falsch, fehlt, zuviel = [], [], []
        while True:
            x, y = p.stdout.read(m), q.stdout.read(m)
            if len(x) < m or len(y) < m: gleich = len(x) == len(y); break
            d = np.abs(np.frombuffer(x, np.uint8).astype(np.int16) - np.frombuffer(y, np.uint8)).reshape(h, b).astype(np.float32); t = n / RG.FPS; n += 1; l = next((l for l in U.lauf if l[0]["auf"] - .05 <= t <= l[-1]["zu"] + .35), None)
            if l: ys = [q_["y"] for q_ in l]; o, w = max(0, (min(ys) - 190) // 4), (max(ys) + 240) // 4; innen = d[o:w, 30:240].mean(); d[o:w] = 0; l[0]["von"] <= t <= l[-1]["bis"] and innen < 1.2 and fehlt.append(round(t, 2))
            if d.mean() > 1.2 or np.percentile(d, 99.9) > 22: falsch.append(round(t, 2))
        print("Bilder:", n, "gleich viele" if gleich else "UNGLEICH VIELE", "| Text fehlt bei:", fehlt or "nirgends", "| Bild sonst anders bei:", falsch[:20] or "nirgends", "| Seiten:", len(U.seiten))
