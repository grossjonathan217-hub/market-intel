"""Schneller, rauschfreier Renderer für die 3D-Körper (Handy, Logo-Kachel): echtes Netz aus iphone.py, physikalisches Material (GGX) unter der Studio-Spiegelwelt aus set.py.
  R = Rendern(); (x, y, rgba) = R.koerper("handy", "gold", [(ort, drehung3x3, maßstab), …], ton)   # mehrere Posen = Bewegungsunschärfe; rgba linear, vormultipliziert, BGRA
Läuft ohne Grafikkarte (Mesa llvmpipe): ca. 0,3 s je Bild."""
import os, math, numpy as np
os.environ.setdefault("LP_NUM_THREADS", os.environ.get("FAEDEN", "4"))
import moderngl
D = os.path.dirname(os.path.abspath(__file__)); import set as SET
HINTEN = ("rueckglas", "linse", "linse_innen", "linsenring", "blitz", "schwarzglas")
METALL = {"gold": (.70, .455, .235), "silber": (.80, .80, .80), "graphit": (.085, .087, .095), "blau": (.075, .135, .33), "goldglanz": (1., .66, .26)}; RAU = {"goldglanz": .17, "gold": .27, "silber": .25, "graphit": .33, "blau": .27}
def material(teil, farbe):
    """Farbe, Metall, Rauheit, Klarlack, Lack-Rauheit, Art (0 normal, 1 Deckglas, 2 Icon)"""
    c = np.array(METALL.get(farbe, (.5,) * 3)); r = RAU.get(farbe, .3)
    return {"metall": (c, 1, r, 0, .05, 0), "saphir": (c * .55, .6, .09, 1, .05, 0), "antenne": (np.minimum(1, c * .62 + .02), 0, .45, 0, .05, 0), "fuge": ((.004,) * 3, 0, .7, 0, .05, 0), "spalt": ((.006,) * 3, 0, .6, 0, .05, 0), "buchse": ((.002,) * 3, 0, .9, 0, .05, 0),
            "schwarzglas": ((.0015, .0015, .002), 0, .02, 0, .05, 0), "front": ((0, 0, 0), 0, .03, 0, .05, 1), "rueckglas": (c * .9, .35, .42, .2, .3, 0), "linse": ((.004, .005, .010), 0, .02, 1, .02, 0), "linse_innen": ((.001,) * 3, 0, .02, 1, .02, 0), "linsenring": (c * .8, 1, .16, 0, .05, 0), "blitz": ((.93, .88, .74), 0, .25, 1, .05, 0),
            "kachel": ((.016, .038, .125), .35, .22, 1, .05, 0), "icon": ((0, 0, 0), 0, .03, 0, .05, 2), "ziffer": (c, 1, r, 0, .05, 0)}[teil]
VS = """#version 410                     // Tiefe: nah 8, fern 200 cm (muss linear in d sein, sonst sticht bei schrägem Handy das Gehäuse durchs Glas)
in vec3 p; in vec3 n; in vec2 uv; uniform mat3 R; uniform vec3 o; uniform float g; uniform vec4 bild; uniform vec2 zit; uniform vec4 feld; out vec3 N, X; out vec2 q;
void main(){ X = o + R * (p * g); N = R * n; q = uv; float d = X.y - bild.z; vec2 s = vec2(bild.x * .5 + X.x * bild.w / d, bild.y * .5 + X.z * bild.w / d) + zit; vec2 c = (s - feld.xy) / feld.zw * 2. - 1.; gl_Position = vec4(c * d, (d * 208. - 3200.) / 192., d); }"""
FS = """#version 410
#define PI 3.14159265
in vec3 N, X; in vec2 q; out vec4 aus; uniform sampler2D welt, welt2, icon; uniform vec3 farbe, ton, ton2, kam; uniform float metall, rau, lack, lackrau, glanz, hell, rand; uniform int art, kn; uniform vec2 gr, dreh;
vec3 blick(vec3 d, float l){ vec2 w = vec2(.5 - atan(d.y, d.x) / (2. * PI), asin(clamp(d.z, -1., 1.)) / PI + .5); vec3 c = textureLod(welt, w, l).rgb * ton; if (ton2.r > 0.) c += textureLod(welt2, w, l).rgb * ton2; return c; }      // Fensterlicht + Lampenlicht
float vdc(uint b){ b = (b << 16u) | (b >> 16u); b = ((b & 0x55555555u) << 1u) | ((b & 0xAAAAAAAAu) >> 1u); b = ((b & 0x33333333u) << 2u) | ((b & 0xCCCCCCCCu) >> 2u); b = ((b & 0x0F0F0F0Fu) << 4u) | ((b & 0xF0F0F0F0u) >> 4u); b = ((b & 0x00FF00FFu) << 8u) | ((b & 0xFF00FF00u) >> 8u); return float(b) * 2.3283064365386963e-10; }
vec3 spiegel(vec3 n, vec3 v, float r, vec3 F0, int k){                       // GGX, sichtbare Normalen (Heitz)
  float a = max(r * r, .0008); vec3 t = normalize(abs(n.z) < .95 ? cross(vec3(0, 0, 1), n) : cross(vec3(1, 0, 0), n)), b = cross(n, t); vec3 V = vec3(dot(v, t), dot(v, b), max(dot(v, n), .02)); vec3 Vh = normalize(vec3(a * V.xy, V.z)); float l2 = dot(Vh.xy, Vh.xy); vec3 T1 = l2 > 0. ? vec3(-Vh.y, Vh.x, 0) / sqrt(l2) : vec3(1, 0, 0), T2 = cross(Vh, T1); vec3 s = vec3(0);
  for (int i = 0; i < k; i++){ float u1 = fract((float(i) + .5) / float(k) + dreh.x / float(k)), u2 = fract(vdc(uint(i)) + dreh.y); float rr = sqrt(u1), ph = 2. * PI * u2, t1 = rr * cos(ph), t2 = rr * sin(ph), ss = .5 * (1. + Vh.z); t2 = (1. - ss) * sqrt(1. - t1 * t1) + ss * t2;
    vec3 Nh = t1 * T1 + t2 * T2 + sqrt(max(0., 1. - t1 * t1 - t2 * t2)) * Vh, H = normalize(vec3(a * Nh.xy, max(1e-6, Nh.z))); vec3 L = reflect(-V, H); if (L.z <= 0.) continue;
    float vh = clamp(dot(V, H), 1e-4, 1.), a2 = a * a, dd = H.z * H.z * (a2 - 1.) + 1., Dg = a2 / (PI * dd * dd), lv = sqrt(a2 + (1. - a2) * V.z * V.z), ll = sqrt(a2 + (1. - a2) * L.z * L.z), pdf = Dg / (2. * (V.z + lv)); float G2 = L.z * (V.z + lv) / (L.z * lv + V.z * ll);
    float lod = max(0., .5 * log2(gr.x * gr.y / (4. * PI) / (float(k) * pdf)) + .6); s += blick(t * L.x + b * L.y + n * L.z, lod) * (F0 + (1. - F0) * pow(1. - vh, 5.) * rand) * G2; }
  return s / float(k); }
void main(){ vec3 v = normalize(kam - X), n = normalize(N); if (dot(n, v) < 0.) n = normalize(n - 1.02 * dot(n, v) * v); float nv = clamp(dot(n, v), .001, 1.); vec3 c;
  if (art > 0){ float F = glanz + (1. - glanz) * pow(1. - nv, 5.); c = blick(reflect(-v, n), 3.2) * F; if (art == 2) c += texture(icon, q).rgb * hell; aus = vec4(min(c, vec3(1.7)), 1); return; }
  vec3 F0 = mix(vec3(.04), farbe, metall); c = spiegel(n, v, rau, F0, kn); c += farbe * (1. - metall) * blick(n, log2(gr.x) - 2.6) * .8; if (lack > 0.){ float F = .04 + .96 * pow(1. - nv, 5.); c = c * (1. - F * lack) + lack * spiegel(n, v, lackrau, vec3(.04), 6); } aus = vec4(min(c, vec3(1.7)), 1); }"""

class Rendern:
    def __init__(s, kam_y=-52., f=1920 * 85 / 36., b=1080, h=1920, icon=None, hell=.92, glanz=.006, ziffern=False, lampe=""):
        s.c = moderngl.create_standalone_context(backend="egl"); s.p = s.c.program(vertex_shader=VS, fragment_shader=FS); s.b, s.h, s.kam_y, s.f = b, h, kam_y, f; z = dict(np.load(D + "/netze.npz")); ziffern and z.update(np.load(D + "/netze_ziffern.npz")); s.netz = {}; s.punkte = {}
        for k in z:                                                # Zahlen: Vorderseite glänzt, als wäre sie leicht gewölbt – das Licht wandert über die Fläche
            if k.endswith("/ziffer"): q = z[k] = z[k].copy(); v = np.abs(q[:, 4]) > .9; q[v, 3] += .62 * q[v, 0]; q[v, 5] += .80 * q[v, 2]; q[v, 3:6] /= np.linalg.norm(q[v, 3:6], axis=1, keepdims=True)
        for k in z: g, m = k.split("/"); s.netz.setdefault(g, []).append((m, s.c.vertex_array(s.p, [(s.c.buffer(z[k].tobytes()), "3f 3f 2f", "p", "n", "uv")]))) if True else 0; s.punkte[g] = np.vstack([s.punkte.get(g, np.zeros((0, 3))), [z[k][:, :3].min(0), z[k][:, :3].max(0)]])
        g = SET.studio(2048, 1024); s.welt = s.c.texture((g.shape[1], g.shape[0]), 3, g.astype("f4").tobytes(), dtype="f4"); s.welt.build_mipmaps(); s.welt.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); s.welt.repeat_y = False; s.setze("gr", (g.shape[1], g.shape[0]))
        s.welt2 = None
        if lampe: g = getattr(SET, lampe)(2048, 1024); s.welt2 = s.c.texture((g.shape[1], g.shape[0]), 3, g.astype("f4").tobytes(), dtype="f4"); s.welt2.build_mipmaps(); s.welt2.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); s.welt2.repeat_y = False
        s.icon = None
        if icon is not None: s.icon = s.c.texture((icon.shape[1], icon.shape[0]), 3, np.ascontiguousarray(icon[::-1], np.float32).tobytes(), dtype="f4"); s.icon.build_mipmaps(); s.icon.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); s.icon.anisotropy = 8; s.icon.repeat_x = s.icon.repeat_y = False
        s.setze("welt", 0); s.setze("icon", 1); s.setze("welt2", 2); s.setze("ton2", (0., 0., 0.)); s.setze("hell", hell); s.setze("glanz", glanz); s.setze("kam", (0, kam_y, 0)); s.setze("bild", (b, h, kam_y, f)); s.fbo = {}
    def setze(s, n, w):
        if n in s.p: s.p[n].value = w
    def ziel(s, w, h):
        if (w, h) not in s.fbo:
            for a in s.fbo.values(): [q.release() for q in a]
            a = s.c.renderbuffer((w, h), 4, samples=4, dtype="f2"); t = s.c.depth_renderbuffer((w, h), samples=4); r = s.c.renderbuffer((w, h), 4, dtype="f2"); s.fbo = {(w, h): (s.c.framebuffer([a], t), s.c.framebuffer([r]), a, t, r)}
        return s.fbo[(w, h)][:2]
    def koerper(s, was, farbe, posen, ton=(1, 1, 1), mind=4, ton2=(0, 0, 0)):
        """ton = Lichtfarbe des Fensters (RGB), ton2 = der Lampe. Rückgabe: x, y (oben links im Bild), BGRA float32."""
        lo, hi = s.punkte[was].min(0), s.punkte[was].max(0); e = np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]); alle = np.vstack([o + (e * g) @ np.asarray(M).T for o, M, g in posen]); d = alle[:, 1] - s.kam_y; px, py = s.b / 2 + alle[:, 0] * s.f / d, s.h / 2 + alle[:, 2] * s.f / d
        x0, x1 = max(0, math.floor(px.min() - 3)), min(s.b, math.ceil(px.max() + 3)); y0, y1 = max(0, math.floor(py.min() - 3)), min(s.h, math.ceil(py.max() + 3))
        if x1 - x0 < 2 or y1 - y0 < 2: return None
        w, h = (x1 - x0 + 63) // 64 * 64, (y1 - y0 + 63) // 64 * 64; f, r = s.ziel(w, h); s.setze("feld", (x0, y0, w, h)); s.setze("ton", tuple(float(v) for v in ton)); s.welt.use(0); s.setze("ton2", tuple(float(v) for v in ton2) if s.welt2 else (0., 0., 0.)); s.welt2 and s.welt2.use(2)
        if s.icon: s.icon.use(1)
        n = max(mind, len(posen)); sum_ = np.zeros((h, w, 4), np.float32); s.c.enable(moderngl.DEPTH_TEST | moderngl.CULL_FACE); s.setze("kn", 48 // n + 8)
        vorn = all(abs(math.degrees(math.atan2(np.asarray(M)[0][1], np.asarray(M)[1][1]))) < 70 for _, M, _ in posen); teile = sorted([q for q in s.netz[was] if not (vorn and q[0] in HINTEN)], key=lambda q: q[0] not in ("front", "icon"))        # Vorderseite zuerst: Verdecktes wird gar nicht erst berechnet
        for i in range(n):
            o, M, g = posen[min(len(posen) - 1, i * len(posen) // n)]; f.use(); f.clear(0, 0, 0, 0, depth=1.); s.setze("R", tuple(np.asarray(M, float).T.ravel())); s.setze("o", tuple(float(v) for v in o)); s.setze("g", float(g)); s.setze("zit", ((i * .618034) % 1 - .5, ((i + .5) / n) - .5)); s.setze("dreh", (((i * 7) % n + .5) / n, (i * .7548777) % 1))
            for m, va in teile:
                c, me, ra, la, lr, art = material(m, farbe); s.setze("farbe", tuple(float(v) for v in c)); s.setze("rand", .22 if farbe == "goldglanz" else 1.); s.setze("metall", float(me)); s.setze("rau", float(ra)); s.setze("lack", float(la)); s.setze("lackrau", float(lr)); s.setze("art", art); va.render()
            s.c.copy_framebuffer(r, f); sum_ += np.frombuffer(r.read(components=4, dtype="f2"), np.float16).reshape(h, w, 4)
        return x0, s.h - y0 - h, (sum_ / n)[::-1][..., [2, 1, 0, 3]].copy()
