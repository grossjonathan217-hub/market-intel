"""Compositor: setzt festes Set (Cycles-Platten), Sonnenlicht mit Blattschatten, 3D-Handys und Logo (gl.py), App-Bildschirme und Karten zusammen.
  python komp.py <projekt> t 3.4 [aus.jpg]            Einzelbild
  python komp.py <projekt> blatt [t1,t2,…]            Übersicht  -> build/film/blatt.jpg
  python komp.py <projekt> liste <ordner> <1,2,3>     Bilder (Bildnummern) als PNG, aufgerufen von mach.py
  KLEIN=0.5 davor: verkleinerte, schnelle Vorschau
Rechnet in linearem Licht. Liest: <projekt>/regie.py, build/film/platten, build/app, build/clips."""
import os, sys, json, math, importlib.util, functools
import numpy as np, cv2, OpenEXR
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import set as SET, gl
P = os.path.abspath(sys.argv[1]); BF = os.path.join(P, "build", "film"); BA = os.path.join(P, "build", "app"); BC = os.path.join(P, "build", "clips")
sp = importlib.util.spec_from_file_location("regie", os.path.join(P, "regie.py")); RG = importlib.util.module_from_spec(sp); sp.loader.exec_module(RG)
KL = float(os.environ.get("KLEIN", "1")); B, H = round(1080 * KL), round(1920 * KL); RG.projiziere.__defaults__ = (B, H); FPS = RG.FPS; cv2.setNumThreads(int(os.environ.get("FAEDEN", "4")))
smooth = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
_lin = np.array([(c / 255 / 12.92 if c / 255 <= .04045 else ((c / 255 + .055) / 1.055) ** 2.4) for c in range(256)], np.float32)
def linear(u8): return _lin[u8]
def srgb(x): x = np.clip(x, 0, 1); return np.where(x <= .0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 1e-8), 1 / 2.4) - .055)
def lies(p, alpha=False):
    im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if im is None: raise SystemExit("fehlt: " + p)
    return im if alpha or im.ndim == 2 or im.shape[2] == 3 else im[..., :3]
def exr(p):
    """EXR -> float32 in BGR(A)-Reihenfolge."""
    k = {n: c.pixels for n, c in OpenEXR.File(p).channels().items()}; a = next(iter(k.values())) if len(k) == 1 else np.dstack([k[n] for n in "RGBA" if n in k]); a = np.ascontiguousarray(a, np.float32)
    return a if a.ndim == 2 else a[..., [2, 1, 0, 3][:a.shape[2]]].copy()

# ------------------------------------------------ Set und Licht
class Licht:
    """Wand = Umgebungslicht + Sonne × Sichtbarkeit(Fenster, Palmwedel, Gegenstände). Schatten exakt aus der Geometrie, Halbschatten nach Abstand."""
    K, UB, VB = 20, 40, 52                                       # Pixel je cm, Größe der Schatten-Ebene in cm
    def __init__(s):
        d = os.environ.get("PLATTEN", os.path.join(BF, "platten")); s.da = os.path.exists(d + "/P.exr")
        if s.da:
            gross = lambda a, f=cv2.INTER_CUBIC: a if a.shape[:2] == (H, B) else cv2.resize(a, (B, H), interpolation=f)
            s.A = gross(exr(d + "/A.exr")[..., :3]); s.P = gross(exr(d + "/P.exr")[..., 2::-1].copy(), cv2.INTER_LINEAR); n = len([f for f in os.listdir(d) if f.startswith("D")]); s.D = [gross(exr(f"{d}/D{i}.exr")[..., :3]) for i in range(n)]; i0, i1 = gross(exr(f"{d}/I0.exr")[..., :3]), gross(exr(f"{d}/I{n - 1}.exr")[..., :3])
            s.Z = gross(exr(d + "/Z.exr")[..., :3]) if os.path.exists(d + "/Z.exr") else None; s.fo = json.load(open(d + "/folge/folge.json")) if os.path.exists(d + "/folge/folge.json") and hasattr(RG, "folge") else None; s.d = d; s.fo_da = {}
            if s.fo is None and hasattr(RG, "folge") and "folge" in json.load(open(P + "/set.json")): raise SystemExit("bewegte Platten fehlen: <bpy-python> tools/film/platten.py <projekt> 16 810 folge")
            s.I = [np.maximum(0, (i0 * (1 - i / max(1, n - 1)) + i1 * i / max(1, n - 1)) - s.D[i]) if i in (0, n - 1) else None for i in range(n)]; s.I = [x if x is not None else s.I[0] * (1 - i / (n - 1)) + s.I[-1] * i / (n - 1) for i, x in enumerate(s.I)]       # nur der indirekte Anteil
        else:                                                   # Platzhalter: glatte Wand
            yy, xx = np.mgrid[0:H, 0:B].astype(np.float32); dd = SET.WAND_Y - RG.KAM_Y; k = dd / RG.F_PX / KL
            s.P = np.dstack([(xx - B / 2) * k, np.full_like(xx, SET.WAND_Y), (H / 2 - yy) * k]).astype(np.float32); f = np.array((.62, .47, .36), np.float32); s.A = np.ones((H, B, 3), np.float32) * f * .33; s.D = [np.ones((H, B, 3), np.float32) * f * np.array((.62, .85, 1.05), np.float32)] * 2; s.I = [s.A * .15] * 2; s.Z = s.fo = None
        s.Ph = cv2.resize(s.P, (B // 2, H // 2), interpolation=cv2.INTER_NEAREST)
        s.blatt = [[np.array([(p[0], p[1] * .82 + p[2] * .25) for p in q], np.float32) for q in SET.wedel(l, paare=n_, breite=br, hang=.5, seed=sd)] for l, n_, br, sd in RG.WEDEL]
    def bewegt(s, t):
        """Platten dieses Augenblicks (A, D oder None, Ph, I oder None, Anteil): regie.folge(t) = Bildnummer der bewegten Platten (z. B. fallende Bücher), None = alles in Ruhe."""
        n = RG.folge(t) if s.fo else None
        if n is None: return s.A, None, s.Ph, None, 0.
        if isinstance(n, tuple):                                    # (Bildnummer, Anteil): weich zwischen Standbild und bewegter Platte überblenden
            n, w = n; w = float(w)
            if w <= .001: return s.A, None, s.Ph, None, 0.
            if w < .999: a, d, ph, i = s.platten_nr(n); return s.A * (1 - w) + a * w, d, ph if w > .5 else s.Ph, i, w
        return *s.platten_nr(n), 1.
    def platten_nr(s, n):
        n = s.fo["nr"][min(len(s.fo["nr"]) - 1, max(0, int(round(n))))]
        if n not in s.fo_da:
            if len(s.fo_da) > 1: s.fo_da.pop(next(iter(s.fo_da)))
            ob = s.fo.get("oben", 1.); g = lambda k: exr(f"{s.d}/folge/{k}{n:04d}.exr"); w = np.clip((ob * H - np.arange(H)) / 60., 0, 1)[:, None, None].astype(np.float32) if ob < 1 else 1.      # unterhalb von „oben“ (weich über 60 Zeilen) bleibt das Standbild
            def r(a, bb, hh, f, rest, gw):
                a = cv2.resize(a, (bb, round(hh * ob)), interpolation=f)
                if ob >= 1: return a
                z = rest.copy(); z[:a.shape[0]] = a * gw[:a.shape[0]] + rest[:a.shape[0]] * (1 - gw[:a.shape[0]]); return z
            a_, d_, ph_ = r(g("A")[..., :3], B, H, cv2.INTER_CUBIC, s.A, w), r(g("D")[..., :3], B, H, cv2.INTER_CUBIC, s.D[0], w), r(g("P")[..., 2::-1].copy(), B // 2, H // 2, cv2.INTER_NEAREST, s.Ph, (w[::2] > .5).astype(np.float32) if ob < 1 else 1.)
            i_ = np.maximum(0, r(g("I")[..., :3], B, H, cv2.INTER_CUBIC, s.I[0] + s.D[0], w) - d_) if os.path.exists(f"{s.d}/folge/I{n:04d}.exr") else None
            if i_ is None and "indirekt" in s.fo:                   # Streulicht: feste Flächen (Wand, Brett) gleiten mit der Zahl der liegenden Dinge vom leeren zum vollen Set, Gelandetes nimmt es aus dem Standbild, Fliegendes weich vom leeren Set. So bleibt kein Umriss von Dingen stehen, die noch nicht da sind
                gleich = lambda a, b: 1 - smooth((np.linalg.norm(a - b, axis=2) - .10) / .8).astype(np.float32); auf = lambda m: cv2.GaussianBlur(cv2.resize(m, (B, H), interpolation=cv2.INTER_LINEAR), (0, 0), 1.2)[..., None]
                if s.__dict__.get("rho") is None:
                    s.rho = 0; q = s.platten_nr(s.fo["nr"].index(s.fo["indirekt"])); s.leer = q[2]; s.rho = q[3] / (q[0] + .004); s.voll = s.I[0] / (s.A + .004); s.rho_w = cv2.GaussianBlur(s.rho, (0, 0), 30)
                    m = gleich(s.Ph, s.leer); s.neu = max(1., float((1 - m).sum())); m = cv2.erode(m, np.ones((5, 5), np.uint8)); k = max(1, H // 480); g = lambda a: cv2.resize(a, (B // k, H // k), interpolation=cv2.INTER_AREA)
                    m1 = cv2.resize(m, (B // k, H // k), interpolation=cv2.INTER_AREA); m1 = (m1 > .99).astype(np.float32); q1 = np.clip(g(s.voll) / (g(s.rho) + 1e-3), .2, 5.); fu = np.ones_like(q1)      # Verhältnis voll zu leer, hinter den Dingen glatt weitergeführt
                    for sg in (120, 60, 30, 15, 7, 3): w1 = cv2.GaussianBlur(m1, (0, 0), sg)[..., None]; fu += (cv2.GaussianBlur(q1 * m1[..., None], (0, 0), sg) / np.maximum(w1, 1e-4) - fu) * smooth(w1 / .25)
                    m = auf(m); s.voll_w = s.voll * m + s.rho * cv2.resize(fu, (B, H), interpolation=cv2.INTER_LINEAR) * (1 - m)
                r0, r1 = gleich(ph_, s.leer), gleich(ph_, s.Ph); r1 = r1 * (1 - r0); u = min(1., float(r1.sum()) / s.neu); r0, r1 = auf(r0), auf(r1)
                i_ = (a_ + .004) * (r0 * (s.rho * (1 - u) + s.voll_w * u) + r1 * s.voll + np.maximum(0, 1 - r0 - r1) * s.rho_w)
            s.fo_da[n] = a_, d_, ph_, i_
        return s.fo_da[n]
    def umrisse(s, dinge, ex, ez, n, m0):
        """Schatten der freien 3D-Dinge (Zahlen) an der Wand: ihr Umriss in der Ebene quer zur Sonne, je nach Abstand weich. Dafür zählt nur 30 % ihrer Dicke: so bleiben die Löcher offen und der Schatten ist als Zahl zu lesen."""
        K, w, h = s.K, s.UB * s.K, s.VB * s.K; aus = np.ones((h, w), np.float32)
        for was, _, q, *st in dinge:
            st = st[0] if st else 1.
            if st < .01: continue
            X = (np.array(q[:3]) + (netz_umriss(was) * np.float32((1, .3, 1)) * q[6]) @ RG.rot(*q[3:6]).T).astype(np.float32) - m0; tief = max(.5, (SET.WAND_Y - q[1]) / max(.2, abs(float(n[1])))); m = np.zeros((h, w), np.uint8); z = np.stack([(X @ ex + s.UB / 2) * K, (s.VB / 2 - X @ ez) * K], 1).reshape(-1, 3, 2) * 16
            for d in z.astype(np.int32): cv2.fillConvexPoly(m, d, 255, cv2.LINE_AA, 4)
            aus *= 1 - st * .94 * cv2.GaussianBlur(m, (0, 0), max(.6, tief * .0157 * K * .42)).astype(np.float32) / 255
        return aus
    def richtung(s, e):
        a, b = SET.SONNE["morgen"], SET.SONNE["abend"]; return np.array(SET.sonnenrichtung(a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e), np.float32)
    def ebene(s, n):
        ex = np.cross((0, 0, 1), n); ex /= np.linalg.norm(ex); ex = -ex if ex[0] < 0 else ex; ez = np.cross(ex, n); ez = -ez if ez[2] < 0 else ez; return ex.astype(np.float32), ez.astype(np.float32)
    def gobo(s, t, e, ru):
        """Durchlässigkeit 0…1 in der Ebene senkrecht zur Sonne (u nach rechts, v nach oben, cm, Mitte = Bildmitte auf der Wand)."""
        K, w, h = s.K, s.UB * s.K, s.VB * s.K; aus = np.ones((h, w), np.float32); wind = lambda f, p: math.sin(2 * math.pi * (f * t + p))
        tempo = 1 - .35 * ru; zug = (9. * math.sin(math.pi * e) if 0 < e < 1 else 0.) - 7. * RG.auftakt(t)                      # im Zeitraffer wandern die Schatten
        for i, (u, v, w0, tief, dw) in enumerate(RG.WEDEL_LAGE):
            a = math.radians(w0 + 3.4 * tempo * (.62 * wind(.13, i * .31) + .38 * wind(.29, i * .57)) + e * dw); c, q = math.cos(a), math.sin(a); m = np.zeros((h, w), np.uint8)
            M = np.array([[c, -q], [q, c]], np.float32); off = np.array((u + zug + .18 * wind(.17, i * .2), v - e * 1.5 + .2 * wind(.11, i * .4)), np.float32)
            for j, p in enumerate(s.blatt[i]):
                f = 1 + .02 * tempo * math.sin(2 * math.pi * (.7 * t + (j // 6) * .137)); z = (p * np.array((1, f), np.float32)) @ M.T + off
                cv2.fillConvexPoly(m, np.stack([(z[:, 0] + s.UB / 2) * K, (s.VB / 2 - z[:, 1]) * K], 1).astype(np.float32).__mul__(16).astype(np.int32), 255, cv2.LINE_AA, 4)
            r = tief * .0157 * K; m = cv2.GaussianBlur(m, (0, 0), r * .42).astype(np.float32) / 255; aus *= 1 - .93 * m
        uu = (np.arange(w, dtype=np.float32) + .5) / K - s.UB / 2 - zug * .6; vv = s.VB / 2 - (np.arange(h, dtype=np.float32) + .5) / K; kante = lambda x, a, b_, r: smooth((x - a) / r + .5) * smooth((b_ - x) / r + .5); F = RG.FENSTER
        fenster = np.outer(kante(vv, *F["v"], 1.5), kante(uu, *F["u"], 1.5)); sprosse = (1 - .88 * kante(uu, *F["sprosse_u"], 1.1))[None, :] * (1 - .88 * kante(vv, *F["sprosse_v"], 1.1))[:, None]
        return aus * (fenster * sprosse).astype(np.float32)
    def lese(s, g, X, ex, ez, m0):
        """Gobo an Weltpunkten X (h, w, 3) ablesen."""
        Q = X - m0; return cv2.remap(g, ((Q @ ex + s.UB / 2) * s.K).astype(np.float32), ((s.VB / 2 - Q @ ez) * s.K).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    @staticmethod
    def schatten(X, n, o, Rm, w, h, r, dicke=0., weich=1.):
        """Anteil 0…1 der Sonne, den eine abgerundete Platte (Ort o, Drehung Rm) von den Punkten X verdeckt."""
        ny = Rm[:, 1]; nen = float(n @ ny); aus = None
        if abs(nen) < .06: return np.zeros(X.shape[:2], np.float32)
        for dy in ((-dicke / 2, 0., dicke / 2) if dicke else (0.,)):
            oo = (o + Rm[:, 1] * dy).astype(np.float32); D = oo - X; l = (D @ ny.astype(np.float32)) / nen; lx = (-D @ Rm[:, 0].astype(np.float32)) + l * float(n @ Rm[:, 0]); lz = (-D @ Rm[:, 2].astype(np.float32)) + l * float(n @ Rm[:, 2])
            qx, qz = np.abs(lx) - (w / 2 - r), np.abs(lz) - (h / 2 - r); d = np.hypot(np.maximum(qx, 0), np.maximum(qz, 0)) + np.minimum(np.maximum(qx, qz), 0) - r
            pw = np.maximum(.06, l * .0125 * weich); m = np.where(l > 0, smooth(.5 - d / (2 * pw)), 0); aus = m if aus is None else np.maximum(aus, m)
        return aus.astype(np.float32)
    def wand(s, t, koerper, unschaerfe, dinge=()):
        frei = RG.licht(t) if hasattr(RG, "licht") else None; A, Df, Ph, If, wf = s.bewegt(t); e, ru = (frei["stand"] if frei else RG.abend(t)), RG.ruhe(t); n = s.richtung(e); ex, ez = s.ebene(n); m0 = np.array((0, SET.WAND_Y, 0), np.float32); g = s.gobo(t, e, ru); V = s.lese(g, Ph, ex, ez, m0)
        if dinge: V = V * (1 - (1 - s.lese(s.umrisse(dinge, ex, ez, n, m0), Ph, ex, ez, m0)) * smooth((Ph[..., 1] - min(q[1] for _, _, q, *_ in dinge) + .1) / .3))      # Schatten nur auf Flächen, die hinter den Zahlen liegen
        ao = np.ones_like(V)
        for (o, Rm, w, h, r, dicke, *st) in koerper:
            st = st[0] if st else 1.
            if st < .003: continue
            V *= 1 - st * s.schatten(Ph, n, o, Rm, w, h, r, dicke); ab = np.maximum(Ph[..., 1] - o[1], .2); dx, dz = np.abs(Ph[..., 0] - o[0]) - w * abs(Rm[0, 0]) / 2, np.abs(Ph[..., 2] - o[2]) - h * abs(Rm[2, 2]) / 2; br = 1.2 + .75 * ab
            ao *= 1 - .50 * st * np.exp(-ab / 9.) * smooth(.5 - dx / br) * smooth(.5 - dz / br)
        V, ao = (cv2.resize(x, (B, H), interpolation=cv2.INTER_LINEAR)[..., None] for x in (V, ao)); k = e * (len(s.D) - 1); i = min(int(k), len(s.D) - 2) if len(s.D) > 1 else 0; f = k - i; D, I = (s.D[i], s.I[i]) if f == 0 else (s.D[i] * (1 - f) + s.D[i + 1] * f, s.I[i] * (1 - f) + s.I[i + 1] * f)
        if Df is not None: D = Df if wf == 1 else D * (1 - wf) + Df * wf; I = I * ((A + .004) / (s.A + .004)) if If is None else I * (1 - wf) + If * wf      # indirektes Sonnenlicht der bewegten Platten: aus dem Standbild übertragen, wenn es nicht eigens gerechnet ist („indirekt“ in set.json)
        s.sonne, s.himmel = farben(e); s.ding = farben(e, "ding")[0]; s.n, s.g, s.ex, s.ez, s.m0 = n, g, ex, ez, m0; s.lampe = np.zeros(3, np.float32); s.papier = np.ones(3, np.float32)
        if frei: s.sonne, s.himmel, s.ding, s.lampe, s.papier = (np.array(frei.get(k, w), np.float32)[::-1] for k, w in (("sonne", 0), ("himmel", 0), ("ding", 0), ("glanz", (0, 0, 0)), ("papier", (1, 1, 1))))      # BGR
        u = float(RG.daemmerung(t)) if hasattr(RG, "daemmerung") and not frei else 0.
        if u > 0: s.sonne, s.himmel, s.ding = [a * (1 + (np.array(b[::-1], np.float32) - 1) * u) for a, b in ((s.sonne, RG.LICHT["sonne_daemmerung"]), (s.himmel, RG.LICHT["himmel_daemmerung"]), (s.ding, RG.LICHT["ding_daemmerung"]))]      # die Sonne geht, blaue Stunde
        L = A * s.himmel * ao + I * s.sonne * (.35 + .65 * float(V.mean() * 1.6)) * ao + D * s.sonne * V
        if frei and s.Z is not None and max(frei["lampe"]) > .0005: L += s.Z * np.array(frei["lampe"], np.float32)[::-1] * (.4 + .6 * ao)
        if getattr(RG, "KANTEN", False): L = s.kanten(L.astype(np.float32), Ph)
        return cv2.GaussianBlur(L, (0, 0), unschaerfe * KL) if unschaerfe * KL > .3 else L
    def kanten(s, L, Ph):
        """Saubere Umrisse scharfer Gegenstände: Wo ein Gegenstand vor der Wand endet, mischt ein Bildpunkt beide; Licht und Schatten passen dort nicht zusammen (helle, zackige Säume). Nur dort: Median, danach ein Hauch Weichheit."""
        if Ph is not s.__dict__.get("ka_von"):
            y = Ph[..., 1]; k = np.ones((3, 3), np.uint8); e = ((cv2.dilate(y, k) - cv2.erode(y, k)) > .22).astype(np.float32); e = np.minimum(1, cv2.GaussianBlur(cv2.resize(e, (B, H), interpolation=cv2.INTER_LINEAR), (0, 0), .8) * 1.3); z = np.where(e.max(1) > .02)[0]; s.ka_von, s.ka = Ph, (e[..., None], (max(0, z[0] - 3), min(H, z[-1] + 4)) if len(z) else None)
        e, z = s.ka
        if z is None: return L
        a, b = z; T = L[a:b]; w = e[a:b]; m = cv2.GaussianBlur(cv2.medianBlur(T, 5), (0, 0), .65); L = L.copy(); L[a:b] = T * (1 - w) + m * w; return L
    def auf(s, o, Rm, w, h, koerper=(), nz=24):
        """Licht auf einer Karte (nz x nz Raster, BGR-Faktor relativ zu vollem Sonnenlicht)."""
        a = (np.arange(nz, dtype=np.float32) + .5) / nz - .5; X = o[None, None] + np.outer(-a, np.ones(nz))[..., None] * h * Rm[:, 2] + np.outer(np.ones(nz), a)[..., None] * w * Rm[:, 0]; X = X.astype(np.float32); V = s.lese(s.g, X, s.ex, s.ez, s.m0)
        for k in koerper: V *= 1 - s.schatten(X, s.n, *k)
        return V

    def staub(s, t, fokus):
        """Feine Teilchen, die nur dort aufleuchten, wo die Sonne sie trifft."""
        n = getattr(RG, "STAUB", 0); L = np.zeros((H, B, 3), np.float32)
        if not n: return L
        r = np.random.default_rng(5); p0 = r.uniform((-9, -4, -14), (9, 8, 14), (n, 3)); v = r.normal(0, 1, (n, 3)) * (.22, .16, .16) + (.16, 0, -.10); ph = r.uniform(0, 6.28, (n, 3)); X = p0 + v * t + .35 * np.sin(ph + t * r.uniform(.4, 1.1, (n, 3))); X[:, 0] = (X[:, 0] + 9) % 18 - 9; X[:, 2] = (X[:, 2] + 14) % 28 - 14; gr = r.uniform(.4, 1, n)
        V = s.lese(s.g, X[None].astype(np.float32), s.ex, s.ez, s.m0)[0]; q, d = RG.projiziere(X); un = 26 * np.abs(1 - fokus / d) + 1.1
        for i in range(n):
            if V[i] < .04 or not (0 <= q[i, 0] < B and 0 <= q[i, 1] < H): continue
            a = float(V[i] * gr[i] * .34 / (1 + .16 * un[i] ** 1.5)); cv2.circle(L, (int(q[i, 0] * 16), int(q[i, 1] * 16)), int(max(.8, un[i] * KL) * 16), tuple(float(c) * a for c in s.ding), -1, cv2.LINE_AA, 4)
        return cv2.GaussianBlur(L, (0, 0), max(.5, .9 * KL))

def farben(e, a="sonne", b="himmel"):
    """Sonnen- und Himmelsfarbe (BGR-Faktoren auf die neutral gerechneten Platten), Morgen -> goldener Abend."""
    mix = lambda a, b: np.array(a, np.float32) * (1 - e) + np.array(b, np.float32) * e
    return [mix(RG.LICHT[n + "_morgen"], RG.LICHT[n + "_abend"])[::-1] for n in (a, b)]

# ------------------------------------------------ Bildschirm-Inhalte
SW, SHO = 1206, 2622
@functools.lru_cache(maxsize=48)
def app_bild(szene, i):
    while KL < 1 and i > 0 and not os.path.exists(os.path.join(BA, szene, f"{i:04d}.jpg")): i -= 1                              # Vorschau mit App-Aufnahmen aus --probe (nur jedes 15. Bild)
    return lies(os.path.join(BA, szene, f"{i:04d}.jpg"))
@functools.lru_cache(maxsize=16)
def meta(szene): return json.load(open(os.path.join(BA, szene, "meta.json")))
@functools.lru_cache(maxsize=8)
def overlay(n):
    im = lies(os.path.join(BA, n, "0000.png"), True).astype(np.float32) / 255; return im[..., :3] * im[..., 3:], im[..., 3:]
@functools.lru_cache(maxsize=8)
def clip_info(d): return sorted(int(f[:4]) for f in os.listdir(os.path.join(BC, d)) if f.endswith(".png"))
@functools.lru_cache(maxsize=12)
def clip_roh(d, i): return lies(os.path.join(BC, d, f"{i:04d}.png"))
_fluss = {}
def clip_bild(n, t):
    """Clip-Bild zur Zeit t (Sekunden ab Start) mit Zwischenbildern (optischer Fluss). regie.CLIPS: ordner (sonst <name>_foto oder <name>), tempo/von/bis oder lauf(t) -> Bildnummer."""
    c = RG.CLIPS.get(n, {}); d = c.get("ordner") or (n + "_foto" if os.path.isdir(os.path.join(BC, n + "_foto")) else n)
    if not os.path.isdir(os.path.join(BC, d)): return lies(os.path.join(P, c["foto"]))
    fs = clip_info(d); a, z = max(c.get("von", 0), fs[0]), min(c.get("bis", fs[-1]), fs[-1]); x = float(np.clip(c["lauf"](t), a, z - 1e-4)) if "lauf" in c else min(z - 1e-4, a + max(0, t) * 24 * c.get("tempo", 1)); i = int(x); f = x - i
    if f < .02 or i + 1 > z: return clip_roh(d, i)
    p, q = clip_roh(d, i), clip_roh(d, i + 1); h, w = p.shape[:2]; g = 2 if w > 900 else 1
    if (d, i) not in _fluss:
        if len(_fluss) > 3: _fluss.clear()
        dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); kl = lambda a: cv2.cvtColor(cv2.resize(a, (w // g, h // g), interpolation=cv2.INTER_AREA) if g > 1 else a, cv2.COLOR_BGR2GRAY); u, v = kl(p), kl(q); gr = lambda F: cv2.resize(F, (w, h), interpolation=cv2.INTER_LINEAR) * g if g > 1 else F; _fluss[(d, i)] = gr(dis.calc(u, v, None)), gr(dis.calc(v, u, None))
    F, G = _fluss[(d, i)]; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    A = cv2.remap(p, xx - F[..., 0] * f, yy - F[..., 1] * f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); Z = cv2.remap(q, xx - G[..., 0] * (1 - f), yy - G[..., 1] * (1 - f), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return cv2.addWeighted(A, 1 - f, Z, f, 0)
def fuellen(im, w, h, zoom=1., mx=.5, my=.5):
    s = max(w / im.shape[1], h / im.shape[0]) * zoom; M = np.array([[s, 0, (w - im.shape[1] * s) * mx], [0, s, (h - im.shape[0] * s) * my]], np.float32); return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
def inhalt(sz, t0, t):
    if sz.startswith("clip:"):
        n, ov = sz[5:].split("+"); c = RG.CLIPS.get(n, {}); im = fuellen(clip_bild(n, t - t0), SW, SHO, 1.0 + .03 * min(1, max(0, (t - t0) / 3)), *c.get("mitte", (.5, .5)))
        if ov != "-": f, a = overlay(ov); im = np.clip(im * (1 - a) + f * 255, 0, 255).astype(np.uint8)
        return im
    m = meta(sz); nr = int(min(m["bilder"] - 1, max(0, round((t - t0) * m["fps"])))); im = app_bild(sz, nr)
    for id, r in m["el"].items():                                         # in der Aufnahme ausgeblendetes Element, das gerade nicht schwebt: liegt an seinem Platz auf dem Bildschirm
        if "weg" in r and id in RG.HEBEN and r["weg"][0] - .5 / m["fps"] <= nr / m["fps"] < r["weg"][1] and RG.heb(id, t) <= .001:
            x, y, w, h = [int(round(r[k] * SW / 402)) for k in "xywh"]; e = lies(os.path.join(BA, f"el_{id}.png"), True); e = cv2.resize(e, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); a = e[..., 3:] / 255 if e.shape[2] == 4 else 1.; im = im.copy(); im[y:y + h, x:x + w] = np.clip(im[y:y + h, x:x + w] * (1 - a) + e[..., :3] * a + .5, 0, 255).astype(np.uint8)
    return im
def versetzt(im, dx, dy, s=1.): return cv2.warpAffine(im, np.array([[s, 0, dx + SW * (1 - s) / 2], [0, s, dy + SHO * (1 - s) / 2]], np.float32), (SW, SHO), flags=cv2.INTER_LINEAR)
def runde_maske(w, h, r, ss=4):
    m = np.zeros((h, w), np.uint8); q = lambda v: int(round(v * 16)); r = min(r, w / 2, h / 2); cv2.rectangle(m, (q(r), 0), (q(w - 1 - r), q(h - 1)), 255, -1, cv2.LINE_AA, 4); cv2.rectangle(m, (0, q(r)), (q(w - 1), q(h - 1 - r)), 255, -1, cv2.LINE_AA, 4)
    for x in (r, w - 1 - r):
        for y in (r, h - 1 - r): cv2.circle(m, (q(x), q(y)), q(r), 255, -1, cv2.LINE_AA, 4)
    return m
def linse(im):
    """Frontkamera in der Dynamic Island: kaum sichtbar, wie beim echten Gerät."""
    x, y = 2 * 370, 97; f = im[y - 24:y + 25, x - 24:x + 25]; yy, xx = np.mgrid[-24:25, -24:25].astype(np.float32); d = np.hypot(xx, yy); g = np.array((34, 22, 15), np.float32) * smooth((17.5 - d) / 1.6 + .5)[..., None] - np.array((22, 15, 10), np.float32) * smooth((13 - d) / 3)[..., None] + np.array((62, 36, 26), np.float32) * np.exp(-((xx + 4) ** 2 + (yy + 5) ** 2) / 14.)[..., None]; im = im.copy(); im[y - 24:y + 25, x - 24:x + 25] = np.clip(np.maximum(f, g), 0, 255).astype(np.uint8); return im
@functools.lru_cache(maxsize=8)
def status_bild(id): im = lies(os.path.join(BA, f"status_{id}.png"), True).astype(np.float32) / 255; return im[..., :3] * im[..., 3:], im[..., 3:]
def schirm(k, t):
    """Fertiges Bildschirmbild (sRGB, uint8) von Handy k: Seiten mit iOS-Übergängen, darüber fest die Statusleiste, Dynamic Island und Home-Balken."""
    im = schirm_roh(k, t); L = RG.SCHIRM[k]; i = max([j for j, x in enumerate(L) if t >= x[0]] or [0]); st = lambda sz: getattr(RG, "STATUS", {}).get(sz); neu = st(L[i][1])
    if neu is None: return linse(im)
    f, a = status_bild(neu)
    if L[i][3] and L[i][4] > 0 and t < L[i][0] + L[i][4] and st(L[i - 1][1]) not in (None, neu): q = float(smooth(((t - L[i][0]) / L[i][4] - .25) / .5)); f0, a0 = status_bild(st(L[i - 1][1])); f, a = f0 * (1 - q) + f * q, a0 * (1 - q) + a * q
    im = im.copy()
    for o, u in ((0, 190), (SHO - 60, SHO)): im[o:u] = np.clip(im[o:u] * (1 - a[o:u]) + f[o:u] * 255 + .5, 0, 255).astype(np.uint8)
    return linse(im)
def kante(im, x, b=70):
    """Weicher Schatten der darüber gleitenden Seite (iOS)."""
    a = max(0, x - b)
    if x > a: im[:, a:x] = (im[:, a:x] * (1 - .42 * np.exp(-(x - np.arange(a, x, dtype=np.float32)) / 22))[None, :, None]).astype(np.uint8)
    return im
def schirm_roh(k, t):
    L = RG.SCHIRM[k]; i = max(j for j, x in enumerate(L) if t >= x[0]) if t >= L[0][0] else 0; ab, sz, t0, art, d = L[i]; neu = inhalt(sz, t0, t)
    p = 1. if not art or d <= 0 else (t - ab) / d
    if p >= 1: return neu
    alt = inhalt(L[i - 1][1], L[i - 1][2], t); q_ = lambda x: RG.KURVEN["schwung"](min(1., max(0., p + x / d))); n = int(min(30, max(1, math.ceil(abs(q_(.28 / FPS) - q_(-.28 / FPS)) * (SW if art in ("push", "zurueck") else SHO) / SW * 460 * KL / 1.1))))
    if n == 1: return uebergang(art, alt, neu, p, q_(0))
    s = np.zeros((SHO, SW, 3), np.float32)                                                   # weicher Verschluss, gemittelt in (fast) linearem Licht
    for x in verschluss(n): cv2.accumulateSquare(uebergang(art, alt, neu, min(1., max(0., p + x / d)), q_(x)), s)
    return cv2.convertScaleAbs(cv2.sqrt(s / n))
def uebergang(art, alt, neu, p, q):
    """Ein Zwischenstand des iOS-Übergangs: p = Zeit 0…1, q = Weg 0…1."""
    if art == "hoch":
        un = cv2.convertScaleAbs(versetzt(neu, 0, 0, 1.12 - .12 * q), alpha=.45 + .55 * q); y = int(round(q * SHO * 1.03)); aus = un
        if y < SHO: m = runde_maske(SW, SHO, 150 * min(1, q * 6)).astype(np.float32)[y:, :, None] / 255; aus = un.copy(); aus[:SHO - y] = (alt[y:] * m + un[:SHO - y] * (1 - m)).astype(np.uint8)
        return aus
    if art == "push": x = int(round((1 - q) * SW)); aus = cv2.convertScaleAbs(versetzt(alt, -.30 * SW * q, 0), alpha=1 - .35 * q); aus = kante(aus, x); aus[:, x:] = neu[:, :SW - x]; return aus
    if art == "zurueck": x = int(round(q * SW)); aus = cv2.convertScaleAbs(versetzt(neu, -.30 * SW * (1 - q), 0), alpha=.65 + .35 * q); aus = kante(aus, x); aus[:, x:] = alt[:, :SW - x]; return aus
    if art == "runter": y = int(round((1 - q) * SHO)); aus = cv2.convertScaleAbs(alt, alpha=1 - .5 * q); aus[:SHO - y] = neu[y:]; return aus
    if art.startswith("oeffnen"):                                       # oeffnen:szene/element – die Seite wächst aus dem Icon oder der Mitteilung heraus (ohne Angabe: Mitteilung der Erinnerung)
        sz, id = (art.split(":")[1] if ":" in art else "erinnerung/banner").split("/"); r = meta(sz)["el"][id]; f = 3.; a = [r["x"] * f, r["y"] * f, (r["x"] + r["w"]) * f, (r["y"] + r["h"]) * f]; z = [0, 0, SW, SHO]; x0, y0, x1, y1 = [int(round(u + (v - u) * q)) for u, v in zip(a, z)]; w, h = x1 - x0, y1 - y0
        inn = cv2.resize(neu[:min(SHO, int(SW * h / w))], (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); u = 1 - float(smooth(q / .42))
        if u > .003: e = lies(os.path.join(BA, f"el_{id}.png"), True); al = e[..., 3:].astype(np.float32) / 255 if e.shape[2] == 4 else 1.; e = e[..., :3] * al + np.array(RG.GRUND.get(id, (60, 24, 10)), np.float32) * (1 - al); inn = inn * (1 - u) + (fuellen(e, w, h) if r["w"] < 1.6 * r["h"] else cv2.resize(e, (w, h), interpolation=cv2.INTER_AREA)) * u      # das Icon füllt die wachsende Fläche und blendet in die App über
        m = runde_maske(w, h, r["r"] * f * (1 - q) + 186 * q).astype(np.float32)[..., None] / 255; aus = cv2.convertScaleAbs(alt, alpha=1 - .5 * q); aus[y0:y1, x0:x1] = (inn * m + aus[y0:y1, x0:x1] * (1 - m)).astype(np.uint8); return aus
    return neu

# ------------------------------------------------ Ebenen
class Ebene:
    """Vormultipliziertes RGBA (linear, float32) mit Position im Bild."""
    def __init__(s, x, y, w, h): s.x, s.y = x, y; s.a = np.zeros((h, w, 4), np.float32)
    def ueber(s, rgba): s.a[...] = rgba + s.a * (1 - rgba[..., 3:])
def lege(ziel, e, deck=1.):
    x0, y0, x1, y1 = max(0, e.x), max(0, e.y), min(B, e.x + e.a.shape[1]), min(H, e.y + e.a.shape[0])
    if x1 <= x0 or y1 <= y0: return
    a = e.a[y0 - e.y:y1 - e.y, x0 - e.x:x1 - e.x] * deck; z = ziel[y0:y1, x0:x1]; z *= 1 - a[..., 3:]; z += a[..., :3]
def ecken(o, Rm, w, h, y=0.): return RG.projiziere(np.array([o + Rm @ np.array(v) for v in ((-w / 2, y, h / 2), (w / 2, y, h / 2), (w / 2, y, -h / 2), (-w / 2, y, -h / 2))]))[0].astype(np.float32)
def kasten(p, rand=6):
    a, b = np.floor(p.min(0) - rand).astype(int), np.ceil(p.max(0) + rand).astype(int); a = np.maximum(a, (-40, -40)); b = np.minimum(b, (B + 40, H + 40)); return int(a[0]), int(a[1]), int(max(1, b[0] - a[0])), int(max(1, b[1] - a[1]))
def einpassen(tex, eck, kas, ss=2):
    """Textur (float32, beliebige Kanäle) perspektivisch auf 4 Ecken; doppelt aufgelöst gerechnet und sauber verkleinert."""
    x, y, w, h = kas; th, tw = tex.shape[:2]; br = max(np.linalg.norm(eck[1] - eck[0]), np.linalg.norm(eck[2] - eck[3])) * ss
    if tw > br * 1.35: f = max(br * 1.1, 8) / tw; tex = cv2.resize(tex, (max(2, round(tw * f)), max(2, round(th * f))), interpolation=cv2.INTER_AREA); th, tw = tex.shape[:2]
    M = cv2.getPerspectiveTransform(np.array([(-.5, -.5), (tw - .5, -.5), (tw - .5, th - .5), (-.5, th - .5)], np.float32), ((eck - (x, y)) * ss - .5 + 0).astype(np.float32)); z = cv2.warpPerspective(tex, M, (w * ss, h * ss), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); return cv2.resize(z, (w, h), interpolation=cv2.INTER_AREA) if ss > 1 else z
def vieleck(p, kas):
    x, y, w, h = kas; m = np.zeros((h, w), np.uint8); cv2.fillConvexPoly(m, np.round((cv2.convexHull(p.astype(np.float32))[:, 0] - (x, y)) * 16 - 8).astype(np.int32), 255, cv2.LINE_AA, 4); return m.astype(np.float32) / 255
def umriss(w, h, r, n=9, k=2.4):
    p = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1): a = math.radians(a0 + 90 * i / n); c, s = math.cos(a), math.sin(a); p.append((cx + r * math.copysign(abs(c) ** (2 / k), c), cz + r * math.copysign(abs(s) ** (2 / k), s)))
    return np.array(p)
_vx = np.linspace(-1, 1, 513); _vk = .5 * (1 + _vx + np.sin(math.pi * _vx) / math.pi)
def verschluss(n, h=.56):
    """Zeitversätze (Sekunden) für n gleich gewichtete Unterbilder: Belichtung blendet weich ein und aus (Kosinus-Fenster ±h Bilder) – dadurch keine Doppelkonturen."""
    return [0.] if n < 2 else [float(np.interp((i + .5) / n, _vk, _vx)) * h / FPS for i in range(n)]
def zeiten(f, t, n_max=28, px=1.3):
    """Unterbilder für Bewegungsunschärfe: so viele, wie die schnellste Ecke Pixel zurücklegt."""
    a, b = f(t - .28 / FPS), f(t + .28 / FPS); w = float(np.abs(a - b).max()) if a is not None and b is not None else 0; return [t + d for d in verschluss(int(min(n_max, max(1, math.ceil(w / px)))))]
def belichtung(f, t, n_max=44, px=1.7, h=.56):
    """Wie zeiten(), aber gleichmäßig verteilt und nach außen leichter gewichtet: ([Zeit …], [Gewicht …]). Damit läuft auch Weiß vor dem dunklen Display stufenlos aus."""
    a, b = f(t - h / FPS), f(t + h / FPS); n = int(min(n_max, max(1, math.ceil(float(np.abs(a - b).max()) / px)))) if a is not None and b is not None else 1
    if n < 2: return [t], [1.]
    x = (np.arange(n) + .5) / n * 2 - 1; return [t + float(q) * h / FPS for q in x], list(.5 + .5 * np.cos(np.pi * x))

RGL = GLR = None
@functools.lru_cache(maxsize=24)
def netz_umriss(was): z = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "netze_ziffern.npz"))[was + "/ziffer"][:, :3]; q = z.reshape(-1, 3, 3); return q[np.ptp(q, 1).max(1) > .02].reshape(-1, 3)      # ohne die winzigen Dreiecke der Fasen
def koerper_ebene(was, farbe, posen):
    """3D-Körper (Metall, Glas, Spiegelungen) mit Bewegungsunschärfe über die Posen; posen = [(x, y, z, rx, ry, rz[, maßstab])]."""
    global GLR
    if GLR is None: GLR = gl.Rendern(RG.KAM_Y, RG.F_PX * KL, B, H, linear(lies(os.path.join(P, getattr(RG, "LOGO_BILD", "bilder/komet_gross.png")))[..., ::-1]), RG.HELL, RG.GLANZ, ziffern=hasattr(RG, "dinge"), lampe=getattr(RG, "WELT2", "lampenwelt" if hasattr(RG, "licht") and RGL.Z is not None else ""))
    z = GLR.koerper(was, farbe, [(p[:3], RG.rot(*p[3:6]), p[6] if len(p) > 6 else 1.) for p in posen], RGL.ding[::-1], ton2=RG.ZAHLENLICHT(posen) if was[0] == "z" and hasattr(RG, "ZAHLENLICHT") else RGL.lampe[::-1])
    if z is None: return None
    e = Ebene(z[0], z[1], z[2].shape[1], z[2].shape[0]); e.a[...] = z[2]; return e

@functools.lru_cache(maxsize=2)
def schirm_maske(): return runde_maske(SW, SHO, RG.SR / RG.SB * SW).astype(np.float32) / 255
def bildnr(id, t):
    """Nummer des laufenden App-Bilds für bewegliche Elemente, sonst None."""
    if id not in getattr(RG, "LEBENDIG", ()): return None
    k, sz = RG.HEBEN[id][:2]; t0 = next(x[2] for x in RG.SCHIRM[k] if x[1] == sz); l = meta(sz)["el"][id]["live"]; return min(max(map(int, l)), max(min(map(int, l)), round((t - t0) * meta(sz)["fps"])))
def lage(id, szene, bn=None):
    r = meta(szene)["el"][id]; return r if bn is None else dict(zip("xywhr", r["live"][str(bn)]))
@functools.lru_cache(maxsize=16)
def element(id, szene, bn=None):
    """Freigestelltes Bedienelement auf deckender Grundfarbe, vormultipliziert, mit feiner Lichtkante (bn: aus dem laufenden App-Bild geschnitten)."""
    r = lage(id, szene, bn)
    if bn is not None: x, y, w, h = [int(round(r[k] * 3)) for k in "xywh"]; im = app_bild(szene, bn)[y:y + h, x:x + w]; m = runde_maske(w, h, r["r"] * 3).astype(np.float32) / 255; f = linear(im); inn = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=2); f = f + np.clip(m - inn, 0, 1)[..., None] * (.05 + .28 * np.linspace(1, 0, h, dtype=np.float32)[:, None, None]); return np.dstack([f * m[..., None], m]).astype(np.float32), r
    im = lies(os.path.join(BA, f"el_{id}.png"), True); im = im if im.shape[2] == 4 else np.dstack([im, np.full(im.shape[:2], 255, np.uint8)]); h, w = im.shape[:2]; a = im[..., 3:].astype(np.float32) / 255; grund = linear(np.uint8([[RG.GRUND.get(id, (52, 24, 12))]])); f = linear(im[..., :3]) * a + grund * (1 - a)
    m = runde_maske(w, h, r["r"] * w / r["w"]).astype(np.float32) / 255; inn = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=2); rand = np.clip(m - inn, 0, 1); yy = np.linspace(1, 0, h, dtype=np.float32)[:, None]; f = f + rand[..., None] * (.05 + .28 * yy[..., None]); return np.dstack([f * m[..., None], m]).astype(np.float32), r

def am_platz(id, szene, bn, nr, bs, groesse):
    """Was gerade an der Stelle des Elements auf dem Bildschirm steht (linear, in der Größe seiner Textur): daraus löst es sich nahtlos, ohne Doppelbild oder Farbsprung."""
    r = lage(id, szene, bn); h, w = groesse; f = SW / 402; a, b = r["w"] * f / w, r["h"] * f / h; M = np.array([[a, 0, r["x"] * f + .5 * a - .5], [0, b, r["y"] * f + .5 * b - .5]], np.float32)
    c = cv2.warpAffine(bs, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    if "weg" in r and r["weg"][0] - .5 / meta(szene)["fps"] <= nr / meta(szene)["fps"] < r["weg"][1]: e = lies(os.path.join(BA, f"el_{id}.png"), True); e = cv2.resize(e, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); al = e[..., 3:] / 255 if e.shape[2] == 4 else 1.; c = np.clip(c * (1 - al) + e[..., :3] * al + .5, 0, 255).astype(np.uint8)
    return linear(c)

def element_pose(id, t, bn=None):
    k, sz, a, e, hoch, gr, (dx, dz), dr = RG.HEBEN[id]; q = RG.heb(id, t)
    if t < a or q <= .001: return None
    r = lage(id, sz, bildnr(id, t) if bn is None else bn); p = RG.handy(k, t)
    if p is None: return None
    Rm = RG.rot(*p[3:]); l = np.array([(r["x"] + r["w"] / 2 - 201) / 402 * RG.SB + dx * q, -(RG.HD / 2 + .012) - hoch * q, (437 - r["y"] - r["h"] / 2) / 874 * RG.SH + dz * q]); g = 1 + (gr - 1) * q; dy = q * .8 if q < 1 else .8
    return p[:3] + Rm @ l, Rm @ RG.rot(*(np.array(dr) * q)), r["w"] / 402 * RG.SB * g, r["h"] / 874 * RG.SH * g, r["r"] / 402 * RG.SB * g, q

def platte(tex, o, Rm, w, h, r, dicke, seite, licht=None, glanz=0.):
    """Schwebende Karte: Vorderseite + Kante."""
    v = ecken(o, Rm, w, h, 0); u = umriss(w, h, r); pr = lambda y: RG.projiziere(np.array([o + Rm @ np.array((x, y, z)) for x, z in u]))[0]; vo, hi = pr(0), pr(dicke); kas = kasten(np.vstack([vo, hi])); e = Ebene(*kas)
    if kas[2] <= 1 or kas[3] <= 1: return e
    m = np.zeros(e.a.shape[:2], np.float32)
    for y in np.linspace(0, 1, 5): m = np.maximum(m, vieleck(vo * (1 - y) + hi * y, kas))
    s = np.array(seite, np.float32); e.ueber(np.dstack([m[..., None] * s, m]))
    if float(Rm[:, 1] @ (o - np.array((0, RG.KAM_Y, 0)))) > 0:                          # Vorderseite sichtbar
        z = einpassen(tex, v, kas)
        if licht is not None: q = einpassen(np.dstack([cv2.resize(licht, (tex.shape[1] // 8 + 2, tex.shape[0] // 8 + 2), interpolation=cv2.INTER_CUBIC)]).astype(np.float32), v, kas, 1); q = q if q.ndim == 3 else q[..., None]; z[..., :3] *= q
        e.ueber(z)
    return e

@functools.lru_cache(maxsize=16)
def zettel_tex(p): im = linear(cv2.resize(lies(os.path.join(P, p)), (480, 480), interpolation=cv2.INTER_AREA)); return np.dstack([im, np.ones(im.shape[:2], np.float32)])
@functools.lru_cache(maxsize=32)
def blase_tex(p, br=760):
    """Gedankenblase: fertig beleuchtetes Bild mit Alpha, auf den sichtbaren Teil beschnitten."""
    im = lies(os.path.join(P, p), True); a = im[..., 3] > 3; ys, xs = np.where(a.any(1))[0], np.where(a.any(0))[0]; im = im[max(0, ys[0] - 2):ys[-1] + 3, max(0, xs[0] - 2):xs[-1] + 3]; a = im[..., 3:].astype(np.float32) / 255; z = np.dstack([linear(im[..., :3]) * a, a]).astype(np.float32); return cv2.resize(z, (br, round(z.shape[0] * br / z.shape[1])), interpolation=cv2.INTER_AREA) if z.shape[1] > br else z
def flach(tex, o, Rm, w, h): v = ecken(o, Rm, w, h); kas = kasten(v); e = Ebene(*kas); e.ueber(einpassen(tex, v, kas)) if kas[2] > 1 and kas[3] > 1 else None; return e
def papier(tex, o, Rm, w, h, bieg, n=8):
    """Haftzettel: oben glatt (Klebestreifen), nach unten zum Betrachter gewölbt; aus schmalen, überlappenden Streifen mit eigener Helligkeit."""
    th = tex.shape[0]; v = np.linspace(0, 1, n + 1); a = bieg * np.clip((v - .15) / .85, 0, 1) ** 1.5; m = (a[:-1] + a[1:]) / 2; y = -np.concatenate([[0], np.cumsum(np.sin(m))]) / n * h; z = h / 2 - np.concatenate([[0], np.cumsum(np.cos(m))]) / n * h
    L, Q = (RG.projiziere(np.array([o + Rm @ np.array((x, b, c)) for b, c in zip(y, z)]))[0] for x in (-w / 2, w / 2)); kas = kasten(np.vstack([L, Q])); e = Ebene(*kas)
    if kas[2] <= 1 or kas[3] <= 1: return e
    for i in range(n):
        u0, u1 = (.0 if i == 0 else .22), (.0 if i == n - 1 else .06); f = lambda A, k: A[i] + (A[i + 1] - A[i]) * k; eck = np.array([f(L, -u0), f(Q, -u0), f(Q, 1 + u1), f(L, 1 + u1)], np.float32); st = tex[max(0, round((i - u0) / n * th)):min(th, round((i + 1 + u1) / n * th))].copy(); st[..., :3] *= .92 + .24 * math.sin(m[i]); e.ueber(einpassen(st, eck, kas))
    return e

@functools.lru_cache(maxsize=32)
def bild_tex(p, br=900):
    """Bild einer Karte (PNG mit Alpha), vormultipliziert und linear."""
    im = lies(os.path.join(P, p), True); im = im if im.shape[2] == 4 else np.dstack([im, np.full(im.shape[:2], 255, np.uint8)]); a = im[..., 3:].astype(np.float32) / 255; z = np.dstack([linear(im[..., :3]) * a, a]).astype(np.float32); return cv2.resize(z, (br, round(z.shape[0] * br / z.shape[1])), interpolation=cv2.INTER_AREA) if z.shape[1] > br else z
def pappe(vorn, hinten, o, Rm, w, h, licht, dicke=.05):
    """Karte aus Pappe mit zwei Seiten: zeigt je nach Drehung Vorder- oder Rückseite; Umriss kommt aus dem Alpha des Bilds."""
    vs = float(Rm[:, 1] @ (o - np.array((0, RG.KAM_Y, 0)))) > 0; tx = vorn if vs else hinten; e = None
    for y in ((dicke, dicke / 2, 0.) if vs else (0., dicke / 2, dicke)):
        v = ecken(o, Rm, w, h, y); v = v if vs else v[[1, 0, 3, 2]]
        if e is None: kas = kasten(np.vstack([ecken(o, Rm, w, h, q) for q in (0., dicke)])); e = Ebene(*kas)
        if kas[2] <= 1 or kas[3] <= 1: return e
        z = einpassen(tx, v, kas); z[..., :3] = z[..., :3] * licht if y == (0. if vs else dicke) else z[..., 3:] * np.array((.52, .60, .66), np.float32) * licht; e.ueber(z)
    return e
def faden(p, q, dicke, farbe):
    """Schnur zwischen zwei Weltpunkten."""
    (a, b), d = RG.projiziere(np.array([p, q])); br = dicke * RG.F_PX * KL / float(d.mean()); kas = kasten(np.array([a, b], np.float32), 8); e = Ebene(*kas); m = np.zeros((kas[3], kas[2]), np.uint8); n = np.array((b[1] - a[1], a[0] - b[0])); n = n / max(1e-6, np.linalg.norm(n)) * br / 2; cv2.fillConvexPoly(m, np.round((np.array([a + n, b + n, b - n, a - n]) - kas[:2]) * 16).astype(np.int32), 255, cv2.LINE_AA, 4)
    m = (m.astype(np.float32) / 255)[..., None]; e.a[...] = np.dstack([m * np.array(farbe, np.float32), m]); return e

def mittel(ebenen, gew=None):
    if len(ebenen) == 1: return ebenen[0]
    g = [1 / len(ebenen)] * len(ebenen) if gew is None else [k / sum(gew) for k in gew]
    x0, y0 = min(e.x for e in ebenen), min(e.y for e in ebenen); x1, y1 = max(e.x + e.a.shape[1] for e in ebenen), max(e.y + e.a.shape[0] for e in ebenen); z = Ebene(x0, y0, x1 - x0, y1 - y0)
    for e, k in zip(ebenen, g): z.a[e.y - y0:e.y - y0 + e.a.shape[0], e.x - x0:e.x - x0 + e.a.shape[1]] += e.a * k
    return z

# ------------------------------------------------ Ein Bild
def bild(i):
    t = i / FPS; global RGL
    if RGL is None: RGL = Licht()
    kraft = lambda k: float(RG.schattenkraft(k, t)) if hasattr(RG, "schattenkraft") else 1.
    handys = [(k, RG.handy(k, t)) for k in RG.HANDYS]; handys = sorted([(k, p) for k, p in handys if p is not None], key=lambda z: -z[1][1]); koerper = [(np.array(p[:3], np.float32), RG.rot(*p[3:]).astype(np.float32), RG.HB, RG.HH, 1.3, RG.HD, kraft(k)) for k, p in handys]
    heben = [(id, element_pose(id, t)) for id in RG.HEBEN]; heben = [(id, z) for id, z in heben if z is not None]; koerper += [(np.array(z[0], np.float32), z[1].astype(np.float32), z[2], z[3], z[4], .1, float(smooth(z[5] / .6))) for id, z in heben]
    def karten_pose(n, tt):
        z = RG.karte(n, tt)
        if z is None: return None
        p, q, k = z; w, h = k["gr"]
        if "aus" not in k: return np.array(p[:3], float), RG.rot(*p[3:]), w * q, h * q, .1, q
        hk, (px, py), pw = k["aus"]; hp = RG.handy(hk, tt)
        if hp is None: g = 1.; o, Rm = p[:3], RG.rot(*p[3:])
        else:
            s0 = RG.schirm_punkt(hp, px, py, .05); q1 = min(1., max(0., q)); o = s0 * (1 - q) + p[:3] * q; a = np.array(hp[3:]) * (1 - q1) + np.array(p[3:]) * q1; Rm = RG.rot(*a); g = (pw / 402 * RG.SB / w) * (1 - q) + q
        return np.array(o), Rm, w * g, h * g, (.42 if "clip" in k else .46 * min(w, h) if "blase" in k else .06) * g, q
    karten = [(n, karten_pose(n, t)) for n in RG.KARTEN]; karten = [(n, z) for n, z in karten if z is not None]; koerper += [(np.array(z[0], np.float32), z[1].astype(np.float32), z[2], z[3], z[4], .1, kraft(n)) for n, z in karten]
    lo = RG.logo(t)
    if lo is not None: lp, lx = lo; koerper.append((np.array(lp[:3], np.float32), RG.rot(*lp[3:]).astype(np.float32), RG.LOGO_GR * lx, RG.LOGO_GR * lx, 1.25 * lx, .9)) if lx > .2 else None
    nah = (min(p[1] for _, p in handys) if handys else -11.5) if lo is None else (lambda q: (1 - q) * (min([p[1] for _, p in handys if p[2] > -9] + [-8.4])) + q * -11.5)(min(1., max(0., (lo[1] - .25) / .5))); fokus = nah - RG.KAM_Y - .5
    if hasattr(RG, "fokus"): nah = RG.fokus(t, nah); fokus = nah - RG.KAM_Y - .5
    dg = RG.dinge(t) if hasattr(RG, "dinge") else {}
    can = RGL.wand(t, koerper, getattr(RG, "GRUNDSCHAERFE", 1.2) + 9. * abs(1 - fokus / (SET.WAND_Y - RG.KAM_Y)), list(dg.values()))
    can += RGL.staub(t, fokus)
    def ding(id):                                                          # freies 3D-Ding (Zahl): dinge(t) = {id: (netz, farbe, (x, y, z, rx, ry, rz, größe)[, schattenkraft])}
        was, farbe, p = dg[id][:3]; f = lambda tt: (lambda q: None if q is None or q[0] != was else ecken(np.array(q[2][:3]), RG.rot(*q[2][3:6]), q[2][6] * .8, q[2][6]))(RG.dinge(tt).get(id)); e = koerper_ebene(was, farbe, [q[2] for q in (RG.dinge(z).get(id) for z in zeiten(f, t)) if q is not None and q[0] == was] or [p])
        if e is not None: lege(can, e)
    def bildkarte(n, z):
        c = RG.KARTEN[n]; f = lambda tt: (lambda q: None if q is None else ecken(q[0], q[1], q[2], q[3]))(karten_pose(n, tt)); X = [(q, k) for q, k in ((karten_pose(n, y), k) for y, k in zip(*belichtung(f, t, 30, 1.6))) if q is not None]; l = RGL.auf(np.array(z[0], np.float32), z[1].astype(np.float32), z[2], z[3]).mean(); lf = (.72 + float(l) * np.array((.24, .33, .42), np.float32)) * RGL.papier; vb, hb = bild_tex(c["bild"] if isinstance(c["bild"], str) else c["bild"](t)), bild_tex(c.get("rueck") if isinstance(c.get("rueck"), str) else c["rueck"](t) if "rueck" in c else c["bild"] if isinstance(c["bild"], str) else c["bild"](t))
        if "faden" in c: lege(can, mittel([faden(*c["faden"](y), .055, np.array((.20, .30, .42)) * lf) for y in zeiten(f, t)][:12]))
        lege(can, mittel([pappe(vb, hb, *q[:4], lf) for q, _ in X], [k for _, k in X]), min(1., z[5] * 7))
    hinten = max([p[1] for _, p in handys]) if handys else 99.
    for id in sorted([i for i in dg if dg[i][2][1] >= hinten or not handys], key=lambda i: -dg[i][2][1]): ding(id)      # hinter dem Handy
    for n, z in sorted([(n, z) for n, z in karten if "bild" in RG.KARTEN[n] and z[0][1] >= hinten], key=lambda q: -q[1][0][1]): bildkarte(n, z)
    for k, p in handys:
        eck_t = lambda tt: (lambda pp: None if pp is None else ecken(pp[:3] + RG.rot(*pp[3:]) @ np.array((0, -(RG.HD / 2 + .006), 0)), RG.rot(*pp[3:]), RG.SB, RG.SH))(RG.handy(k, tt)); zs = [z for z in zeiten(eck_t, t) if RG.handy(k, z) is not None] or [t]
        e = koerper_ebene("handy", RG.HANDYS[k], [RG.handy(k, z) for z in zs])
        if e is None: continue
        bs = schirm(k, t); tex = linear(bs)
        for id, z in heben:                                                                     # Loch + weicher Schatten unter abgehobenen Elementen
            if RG.HEBEN[id][0] != k: continue
            r = lage(id, RG.HEBEN[id][1], bildnr(id, t)); q, ho = z[5], RG.HEBEN[id][4] * z[5]; f = SW / 402; x0, y0, w, h = [int(round(v * f)) for v in (r["x"], r["y"], r["w"], r["h"])]
            if id not in RG.OHNE_LOCH: x0, y0, w, h = max(0, x0 - 5), y0 - 5, w + 10, h + 10; w = min(w, SW - x0); m = runde_maske(w, h, r["r"] * f + 5).astype(np.float32) / 255 * min(1, q * 8); m[5:-5, 5:-5] = np.maximum(m[5:-5, 5:-5], runde_maske(w - 10, h - 10, r["r"] * f).astype(np.float32) / 255); m = m[..., None]; g = tex[max(0, y0 - 14):max(1, y0 - 6), x0 + w // 3:x0 + 2 * w // 3].reshape(-1, 3).mean(0) * .8; tex[y0:y0 + h, x0:x0 + w] = tex[y0:y0 + h, x0:x0 + w] * (1 - m) + g * m
            gr = 1 + (RG.HEBEN[id][5] - 1) * q; px = SW / RG.SB; cx, cy = x0 + w / 2 + (.34 * ho + RG.HEBEN[id][6][0] * q) * px, y0 + h / 2 + (.40 * ho - RG.HEBEN[id][6][1] * q) * px; kl = 6; sm = np.zeros((SHO // kl, SW // kl), np.float32); a = [int(round(v / kl)) for v in (cx - w * gr / 2, cy - h * gr / 2, cx + w * gr / 2, cy + h * gr / 2)]; cv2.rectangle(sm, (a[0] + 6, a[1] + 6), (a[2] - 6, a[3] - 6), 1., -1); sm = cv2.GaussianBlur(sm, (0, 0), max(1., (.10 + .26 * ho) * px / kl)); tex = tex * (1 - .74 * min(1, q * 2) * cv2.resize(sm, (SW, SHO), interpolation=cv2.INTER_LINEAR)[..., None])
        for n, z in karten:
            if RG.KARTEN[n].get("aus", " ")[0] == k and z[5] < 1.02:                                      # Schatten der herauswachsenden Karte
                q = min(1., z[5]); px, py = RG.KARTEN[n]["aus"][1]; f = SW / 402 / 6; sm = np.zeros((SHO // 6, SW // 6), np.float32); w, h = z[2] * SW / RG.SB / 6, z[3] * SW / RG.SB / 6; l = RG.rot(*p[3:]).T @ (z[0] - p[:3]); cx, cy = (l[0] / RG.SB + .5) * SW / 6 + 14 * q, (.5 - l[2] / RG.SH) * SHO / 6 + 18 * q; (cv2.ellipse(sm, (int(cx), int(cy)), (max(1, int(w * .47)), max(1, int(h * .47))), 0, 0, 360, 1., -1) if "blase" in RG.KARTEN[n] else cv2.rectangle(sm, (int(cx - w / 2), int(cy - h / 2)), (int(cx + w / 2), int(cy + h / 2)), 1., -1)); tex = tex * (1 - .7 * min(1, q * 3) * cv2.resize(cv2.GaussianBlur(sm, (0, 0), 2 + 16 * q), (SW, SHO))[..., None])
        a = schirm_maske()[..., None]; tex = np.dstack([tex * a * RG.HELL, a]).astype(np.float32)
        S = sum(einpassen(tex, eck_t(z), (e.x, e.y, e.a.shape[1], e.a.shape[0])) for z in zs) / len(zs); e.a[..., :3] += S[..., :3] * np.clip(e.a[..., 3:], 0, 1)          # Glasspiegelung + leuchtender Bildschirm
        fern = p[1] - RG.KAM_Y; un = 40 * KL * max(0., 1 - fokus / fern - .02)
        if un > .5: q = int(un * 3) + 2; g = Ebene(e.x - q, e.y - q, e.a.shape[1] + 2 * q, e.a.shape[0] + 2 * q); g.a[q:-q, q:-q] = e.a; g.a = cv2.GaussianBlur(g.a, (0, 0), un * .5); e = g
        lege(can, e)
        for id, z in sorted([h for h in heben if RG.HEBEN[h[0]][0] == k], key=lambda h: h[1][5] * RG.HEBEN[h[0]][4]):
            sz = RG.HEBEN[id][1]; bn = bildnr(id, t); tx, r = element(id, sz, bn); u = float(smooth(z[5] / .30)); l = RGL.auf(np.array(z[0], np.float32), z[1].astype(np.float32), z[2], z[3]); lf = 1 + ((.93 + .12 * l[..., None]) * np.ones(3, np.float32) - 1) * u
            if u < 1: nr = int(round((t - next(x[2] for x in RG.SCHIRM[k] if x[1] == sz)) * meta(sz)["fps"])); tx = np.dstack([tx[..., :3] * u + am_platz(id, sz, bn, nr, bs, tx.shape[:2]) * tx[..., 3:] * (1 - u), tx[..., 3:]]).astype(np.float32)
            f = lambda tt: (lambda q: None if q is None else ecken(q[0], q[1], q[2], q[3]))(element_pose(id, tt, bn)); zs = zeiten(f, t)
            lege(can, mittel([platte(tx * RG.HELL, *q[:5], .10 * min(1, q[5] * 4), RG.SEITE.get(id, (.16, .07, .035)), lf) for q in (element_pose(id, y, bn) for y in zs) if q is not None]))
    for n, z in sorted(karten, key=lambda q: -q[1][0][1]):
        c = RG.KARTEN[n]
        if "bild" in c: z[0][1] < hinten and bildkarte(n, z); continue
        f = lambda tt: (lambda q: None if q is None else ecken(q[0], q[1], q[2], q[3]))(karten_pose(n, tt)); zs = zeiten(f, t, *(() if "clip" in c else (24, 1.8))); l = RGL.auf(np.array(z[0], np.float32), z[1].astype(np.float32), z[2], z[3])[..., None]; lf = .80 + l * np.array((.20, .27, .34), np.float32)
        if "zettel" in c: tx = zettel_tex(c["zettel"]); tx = np.dstack([tx[..., :3] * cv2.resize(lf, tx.shape[1::-1], interpolation=cv2.INTER_CUBIC) * 1.07, tx[..., 3:]]).astype(np.float32); lege(can, mittel([papier(tx, *q[:4], c.get("biegung", .5)) for q in (karten_pose(n, y) for y in zs) if q is not None]), min(1., z[5] * 7)); continue
        if "blase" in c: tx = blase_tex(c["blase"]); tx = np.dstack([tx[..., :3] * (.55 + .62 * cv2.resize(lf, tx.shape[1::-1], interpolation=cv2.INTER_CUBIC)), tx[..., 3:]]).astype(np.float32); X = [(q, k) for q, k in ((karten_pose(n, y), k) for y, k in zip(*belichtung(f, t))) if q is not None]; lege(can, mittel([flach(tx, *q[:4]) for q, _ in X], [k for _, k in X]), min(1., z[5] * 7)); continue
        im = fuellen(clip_bild(c["clip"], t - c["t"] + c["von"]), 940, 1254, 1.04); m = runde_maske(940, 1254, 940 * .42 / c["gr"][0]).astype(np.float32)[..., None] / 255; tx = np.dstack([linear(im) * m, m]).astype(np.float32)
        lege(can, mittel([platte(tx * RG.HELL, *q[:5], .13, (.62, .66, .70), lf) for q in (karten_pose(n, y) for y in zs) if q is not None]), min(1., z[5] * 9))
    for id in sorted([i for i in dg if handys and dg[i][2][1] < hinten], key=lambda i: -dg[i][2][1]): ding(id)                    # vor dem Handy
    if lo is not None:
        f = lambda tt: (lambda q: None if q is None else ecken(q[0][:3], RG.rot(*q[0][3:]), RG.LOGO_GR * q[1], RG.LOGO_GR * q[1]))(RG.logo(tt)); e = koerper_ebene("logo", "", [(*q[0], q[1] * RG.LOGO_GR / 5.6) for q in (RG.logo(z) for z in zeiten(f, t)) if q is not None])
        if e is not None: lege(can, e)
    return fertig(can, i)

_vig = None
def fertig(L, i):
    """Objektiv und Film: Überstrahlen, Vignette, sanfte Schulter, feines Korn."""
    global _vig; L = np.maximum(L, 0)                             # scharfes Vergrößern schwingt neben dunklen Kanten leicht unter null; ohne das würden daraus weiße Punkte
    if _vig is None: yy, xx = np.mgrid[0:H, 0:B].astype(np.float32); _vig = (1 - .17 * smooth((np.hypot((xx - B / 2) / B, (yy - H / 2) / H * 1.1) - .30) / .62))[..., None]
    k = cv2.resize(np.maximum(L - .82, 0), (B // 6, H // 6), interpolation=cv2.INTER_AREA); L = L + .16 * cv2.resize(cv2.GaussianBlur(k, (0, 0), 9 * KL) + .6 * cv2.GaussianBlur(k, (0, 0), 28 * KL), (B, H), interpolation=cv2.INTER_LINEAR); L = L * _vig
    p = L.max(-1, keepdims=True); s, d = .78, .22; q = np.where(p > s, 1 - d * d / np.maximum(p + d - s, 1e-3), p); L = L * (q / np.maximum(p, 1e-6)); g = 1 - 1 / (.18 * np.maximum(p - q, 0) + 1); L = L * (1 - g) + q * g          # farbtreue Schulter (wie Khronos Neutral)
    r = np.random.default_rng(i); n = r.normal(0, 1, (H, B, 1)).astype(np.float32); n = cv2.GaussianBlur(n, (0, 0), .7)[..., None] * 1.6; x = srgb(L); x = x + (n * .0075 * (1 - .55 * x)); return np.clip(x * 255 + r.random((H, B, 1), np.float32) - .5 + .5, 0, 255).astype(np.uint8)

if __name__ == "__main__":
    m = sys.argv[2]; os.makedirs(BF, exist_ok=True)
    if m == "t": aus = sys.argv[4] if len(sys.argv) > 4 else BF + "/bild.jpg"; cv2.imwrite(aus, bild(round(float(sys.argv[3]) * FPS)), [1, 95])
    elif m == "wand":                                                     # nur Set und Licht, ohne Gegenstände
        R_ = Licht(); W = [cv2.resize(fertig(R_.wand(float(z), [], 1.6), 0), (405, 720), interpolation=cv2.INTER_AREA) for z in sys.argv[3].split(",")]; g = cv2.resize((R_.g * 255).astype(np.uint8), None, fx=720 / R_.g.shape[0], fy=720 / R_.g.shape[0]); cv2.imwrite(BF + "/wand.jpg", np.hstack(W + [cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)]), [1, 92])
    elif m == "blatt":                                                    # in mehreren Prozessen, verkleinert
        import subprocess, shutil
        zs = [float(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else RG.BLATT; w, h, sp_ = 270, 480, int(os.environ.get("SPALTEN", "8")); T_ = BF + "/blatt"; shutil.rmtree(T_, ignore_errors=True); os.makedirs(T_); n = int(os.environ.get("PROZESSE", "3"))
        pr = [subprocess.Popen([sys.executable, __file__, P, "teil", T_, ",".join(f"{j}:{z}" for j, z in enumerate(zs) if j % n == q)], env={"KLEIN": ".34", **os.environ, "FAEDEN": "2"}) for q in range(n)]; [p.wait() for p in pr]
        W = np.full(((len(zs) + sp_ - 1) // sp_ * (h + 6), sp_ * (w + 6), 3), 255, np.uint8)
        for j, z in enumerate(zs):
            y, x = (j // sp_) * (h + 6), (j % sp_) * (w + 6); W[y:y + h, x:x + w] = cv2.resize(cv2.imread(f"{T_}/{j}.png"), (w, h), interpolation=cv2.INTER_AREA); cv2.putText(W, f"{z:g}", (x + 8, y + h - 10), 0, .6, (0, 0, 0), 4, cv2.LINE_AA); cv2.putText(W, f"{z:g}", (x + 8, y + h - 10), 0, .6, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.imwrite(BF + "/blatt.jpg", W, [1, 90]); print(BF + "/blatt.jpg")
    elif m == "teil":
        for q in sys.argv[4].split(","): j, z = q.split(":"); cv2.imwrite(f"{sys.argv[3]}/{j}.png", bild(round(float(z) * FPS)))
    elif m == "liste":                                                    # Bildnummern als PNG (für mach.py)
        for i in map(int, sys.argv[4].split(",")):
            f = f"{sys.argv[3]}/{i:04d}.png"; b = cv2.imencode(".png", bild(i), [cv2.IMWRITE_PNG_COMPRESSION, 1])[1]; open(f + ".neu", "wb").write(b.tobytes()); os.replace(f + ".neu", f)
