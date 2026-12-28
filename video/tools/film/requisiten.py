"""Gegenstände für das feste Set, in Blender gebaut (1 = 1 cm). In <projekt>/set.json unter "dinge":
  {"art": "haengelampe", "ort": [0, 6.4, 8.2], "r": 2.1}                       Kugelleuchte am Kabel; ihr Licht kommt als eigene Ebene Z.exr und lässt sich im Film stufenlos schalten
  {"art": "podest", "ort": [0, 4.6, -.6], "r": 4.4, "hoch": 14, "farbe": [r,g,b]}   runder Sockel, ort = Mitte der Oberseite
  {"art": "kopfhoerer", "ort": [0, 4.6, -.6], "mass": .9, "dreh": -28}          Bügelkopfhörer (eigener Entwurf), steht auf ort
  {"art": "brett", "ort": [0, 4.8, -5.5], "gr": [15.6, 8, .7]}                 Regalbrett aus Eiche, ort = Mitte der Oberseite
  {"art": "buecher", "ort": [0, 4.4, -5.5], "folge": [[titel, breite, tiefe, dicke, [farbe], x, drehung, fällt_bei_s], …]}   Bücherstapel; mit "folge" in set.json fallen die Bücher einzeln (bewegte Platten)
Jede Funktion bekommt (d = Eintrag, putz = Material der Wand)."""
import math, random, bpy, bmesh, iphone
from mathutils import Vector, Euler
LAMPEN, BEWEGT, RUHE = [], [], 2.75                                          # Leucht-Materialien (Farbe, Stärke) und bewegte Dinge: (Objekt, f(t) -> (ort, drehung))
R = math.radians

def knoten(m, art, **e):
    n = m.node_tree.nodes.new(art)
    for k, v in e.items():
        if k in n.inputs: n.inputs[k].default_value = v
        else: setattr(n, k, v)
    return n
def verbinde(m, *paare):
    for a, b in paare: m.node_tree.links.new(a, b)
def struktur(m, sk=8., staerke=.25, abstand=.02, dehn=(1, 1, 1), detail=6., farbe=None):
    """Feine Oberfläche: Rauschen als Relief, wahlweise auch als leichte Farbschwankung (dunkel, hell)."""
    b = m.node_tree.nodes["Principled BSDF"]; tc = knoten(m, "ShaderNodeTexCoord"); mp = knoten(m, "ShaderNodeMapping", Scale=dehn); n = knoten(m, "ShaderNodeTexNoise", Scale=sk, Detail=detail, Roughness=.6); bu = knoten(m, "ShaderNodeBump", Strength=staerke, Distance=abstand)
    verbinde(m, (tc.outputs["Object"], mp.inputs["Vector"]), (mp.outputs["Vector"], n.inputs["Vector"]), (n.outputs["Fac"], bu.inputs["Height"]), (bu.outputs["Normal"], b.inputs["Normal"]))
    if farbe: r = knoten(m, "ShaderNodeValToRGB"); e = r.color_ramp.elements; e[0].position, e[1].position = .35, .68; e[0].color, e[1].color = (*farbe[0], 1), (*farbe[1], 1); verbinde(m, (n.outputs["Fac"], r.inputs["Fac"]), (r.outputs["Color"], b.inputs["Base Color"]))
    return m
def leinen(name, farbe, faden=.075):
    """Bucheinband: feines Gewebe als Relief, matt, kaum Schleier vom Himmel."""
    m = bpy.data.materials.get(name)
    if m: return m
    m = iphone.mat(name, farbe, 0, .72, 1.45, spec=.18); b = m.node_tree.nodes["Principled BSDF"]; tc = knoten(m, "ShaderNodeTexCoord"); k = 2 * math.pi / (20 * faden)
    wx, wz = (knoten(m, "ShaderNodeTexWave", bands_direction=r, Scale=k, Distortion=.6, Detail=1.) for r in ("X", "Z")); mal = knoten(m, "ShaderNodeMath", operation="MULTIPLY"); n = knoten(m, "ShaderNodeTexNoise", Scale=2.2, Detail=5., Roughness=.65); bu = knoten(m, "ShaderNodeBump", Strength=.32, Distance=.012)
    r = knoten(m, "ShaderNodeValToRGB"); e = r.color_ramp.elements; e[0].position, e[1].position = .30, .72; e[0].color, e[1].color = (*[c * .93 for c in farbe], 1), (*[min(1, c * 1.06) for c in farbe], 1)
    verbinde(m, *[(tc.outputs["Object"], x.inputs["Vector"]) for x in (wx, wz, n)], (wx.outputs["Fac"], mal.inputs[0]), (wz.outputs["Fac"], mal.inputs[1]), (mal.outputs[0], bu.inputs["Height"]), (bu.outputs["Normal"], b.inputs["Normal"]), (n.outputs["Fac"], r.inputs["Fac"]), (r.outputs["Color"], b.inputs["Base Color"])); return m
def goldfolie(gold):
    """Heißfolie: fast spiegelnd und ganz leicht wellig, damit das Licht über die Buchstaben läuft (dazu in set.json "glanz": 1)."""
    m = bpy.data.materials.get("goldfolie")
    if m: return m
    m = iphone.mat("goldfolie", gold, 1, .17); return struktur(m, .75, .55, .05, (1, 1, 1), 1.)
def leer(name, ort=(0, 0, 0), dreh=(0, 0, 0), mass=1.):
    e = bpy.data.objects.new(name, None); bpy.context.scene.collection.objects.link(e); e.location = ort; e.rotation_euler = [R(a) for a in dreh]; e.scale = (mass,) * 3; return e
def neu(name, bm, mat, eltern=None, scharf=32):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); o = iphone._obj(name, bm, mat, eltern); o.data.set_sharp_from_angle(angle=R(scharf)); return o
def drehkoerper(name, profil, mat, eltern=None, achse="x", seg=128, mal=(1, 1, 1), ort=(0, 0, 0)):
    """profil = [(lage auf der Achse, radius)]; achse x oder z."""
    bm = bmesh.new(); ringe = []
    for u, r in profil:
        p = [(r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg)) for i in range(seg)] if r > 1e-5 else [(0, 0)]; ringe.append([bm.verts.new(((u, a, b) if achse == "x" else (a, b, u))) for a, b in p])
    for a, b in zip(ringe, ringe[1:]):
        for i in range(seg):
            f = [a[i % len(a)], a[(i + 1) % len(a)], b[(i + 1) % len(b)], b[i % len(b)]]; f = list(dict.fromkeys(f)); len(f) > 2 and bm.faces.new(f)
    o = neu(name, bm, mat, eltern); o.scale = mal; o.location = ort; return o
def band(name, mitte, quer, mat, eltern=None, zu=False):
    """Zieht einen Querschnitt (Liste (seite, dicke)) an einer Linie entlang; mitte = [(punkt, seite, normale)]."""
    bm = bmesh.new(); ringe = [[bm.verts.new(Vector(p) + Vector(s) * a + Vector(n) * b) for a, b in quer] for p, s, n in mitte]; k = len(quer); paare = list(zip(ringe, ringe[1:])) + ([(ringe[-1], ringe[0])] if zu else [])
    for a, b in paare:
        for i in range(k): bm.faces.new((a[i], a[(i + 1) % k], b[(i + 1) % k], b[i]))
    if not zu: bm.faces.new(ringe[0]); bm.faces.new(ringe[-1])
    return neu(name, bm, mat, eltern, 40)
def rundprofil(b, h, r, n=5):
    """Rechteck b × h mit runden Ecken."""
    p = []
    for cx, cy, a0 in ((b / 2 - r, h / 2 - r, 0), (-b / 2 + r, h / 2 - r, 90), (-b / 2 + r, -h / 2 + r, 180), (b / 2 - r, -h / 2 + r, 270)): p += [(cx + r * math.cos(R(a0 + 90 * i / n)), cy + r * math.sin(R(a0 + 90 * i / n))) for i in range(n + 1)]
    return p
def quader(name, gr, r, mat, eltern=None, ort=(0, 0, 0), stufen=4):
    bpy.ops.mesh.primitive_cube_add(size=1); o = bpy.context.object; o.name = name; o.scale = gr; bpy.ops.object.transform_apply(location=False, rotation=False, scale=True); o.location = ort; o.data.materials.append(mat); b = o.modifiers.new("fase", "BEVEL"); b.width, b.segments = r, stufen; o.data.shade_smooth(); o.data.set_sharp_from_angle(angle=R(50)); o.parent = eltern; return o

# ------------------------------------------------ Lampe
def haengelampe(d, putz):
    x, y, z = d["ort"]; r = d.get("r", 2.1); e = leer("lampe", (x, y, z)); messing = iphone.mat("messing", (.72, .50, .22), 1, .24); kabel = struktur(iphone.mat("kabel", (.03, .028, .026), 0, .8), 30, .6, .01)
    m = iphone.mat("opal", (.90, .88, .84), 0, .30, 1.45, .8, .04, emission=tuple(d.get("licht", (1., .56, .23))), staerke=0.); b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Subsurface Weight"].default_value = .4; b.inputs["Subsurface Radius"].default_value = (.6, .5, .4)
    lw = knoten(m, "ShaderNodeLayerWeight", Blend=.35); ra = knoten(m, "ShaderNodeMapRange"); ra.inputs["To Min"].default_value = 1.; ra.inputs["To Max"].default_value = .45; mu = knoten(m, "ShaderNodeMath", operation="MULTIPLY"); mu.inputs[1].default_value = 0.; lp = knoten(m, "ShaderNodeLightPath"); se = knoten(m, "ShaderNodeMapRange"); se.inputs["To Min"].default_value = 1.; se.inputs["To Max"].default_value = d.get("sichtbar", .2); m2 = knoten(m, "ShaderNodeMath", operation="MULTIPLY")
    verbinde(m, (lw.outputs["Facing"], ra.inputs["Value"]), (ra.outputs["Result"], mu.inputs[0]), (lp.outputs["Is Camera Ray"], se.inputs["Value"]), (mu.outputs[0], m2.inputs[0]), (se.outputs["Result"], m2.inputs[1]), (m2.outputs[0], b.inputs["Emission Strength"])); LAMPEN.append((mu.inputs[1], d.get("kraft", 7.)))      # zum Rand hin etwas dunkler und für die Kamera gedämpft: wirkt wie eine echte Glaskugel statt wie ein weißes Loch
    drehkoerper("kugel", [(-r * math.cos(R(a)), r * math.sin(R(a))) for a in range(0, 169, 3)], m, e, "z", 128)
    drehkoerper("kappe", [(r * .955, r * .30), (r * .955, r * .33), (r * .99, r * .34), (r * 1.10, r * .335), (r * 1.13, r * .32), (r * 1.14, r * .26), (r * 1.15, r * .10), (r * 1.42, r * .085), (r * 1.44, r * .07), (r * 1.44, 0)], messing, e, "z", 96)
    drehkoerper("schnur", [(r * 1.4, .055), (30, .055)], kabel, e, "z", 20)

# ------------------------------------------------ Sockel, Brett
def podest(d, putz):
    import set as S
    x, y, z = d["ort"]; r, h, f = d.get("r", 4.4), d.get("hoch", 14.), .14; m = S.putz(tuple(d["farbe"]), "putz_podest") if d.get("farbe") else putz
    drehkoerper("podest", [(z - h, 0), (z - h, r), (z - f, r), (z - f * .62, r - f * .08), (z - f * .3, r - f * .3), (z - f * .08, r - f * .62), (z, r - f), (z, 0)], m, None, "z", 200, ort=(x, y, 0))
def holz(name, hell, dunkel, rau=.42):
    """Geölte Eiche: lange Fasern entlang X, feine Poren."""
    m = iphone.mat(name, hell, 0, rau, 1.45, .12, .3); b = m.node_tree.nodes["Principled BSDF"]; tc = knoten(m, "ShaderNodeTexCoord"); mp = knoten(m, "ShaderNodeMapping", Scale=(.055, .75, .75)); w = knoten(m, "ShaderNodeTexNoise", Scale=1.6, Detail=7., Roughness=.62, Distortion=1.1); mp2 = knoten(m, "ShaderNodeMapping", Scale=(.12, 7., 7.)); p = knoten(m, "ShaderNodeTexNoise", Scale=3.2, Detail=3.)
    r = knoten(m, "ShaderNodeValToRGB"); e = r.color_ramp.elements; e[0].position, e[1].position = .30, .72; e[0].color, e[1].color = (*dunkel, 1), (*hell, 1); mi = knoten(m, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY"); mi.inputs[0].default_value = .35; bu = knoten(m, "ShaderNodeBump", Strength=.25, Distance=.01)
    verbinde(m, (tc.outputs["Object"], mp.inputs["Vector"]), (mp.outputs["Vector"], w.inputs["Vector"]), (tc.outputs["Object"], mp2.inputs["Vector"]), (mp2.outputs["Vector"], p.inputs["Vector"]), (w.outputs["Fac"], r.inputs["Fac"]), (r.outputs["Color"], mi.inputs[6]), (p.outputs["Fac"], mi.inputs[7]), (mi.outputs[2], b.inputs["Base Color"]), (p.outputs["Fac"], bu.inputs["Height"]), (bu.outputs["Normal"], b.inputs["Normal"])); return m
def brett(d, putz):
    x, y, z = d["ort"]; g = d.get("gr", (15.6, 8., .7)); quader("brett", g, .06, holz("eiche", *[tuple(c) for c in d.get("farben", ((.62, .40, .21), (.36, .20, .09)))]), ort=(x, y, z - g[2] / 2))

# ------------------------------------------------ Kopfhörer (eigener Entwurf)
def kopfhoerer(d, putz):
    s = d.get("mass", .9); x, y, z = d["ort"]; e = leer("kopfhoerer", (x, y, z + 2.33 * s), (d.get("kipp", 0), 0, d.get("dreh", -28)), s); d.get("weg") and BEWEGT.append((e, lambda t, o=(x, y, z + 2.33 * s): ((*o[:2], o[2] + (300 if t < 1 else 0)), (d.get("kipp", 0), 0, d.get("dreh", -28))))); hell, leder = tuple(d.get("farbe", (.86, .80, .70))), tuple(d.get("leder", (.42, .20, .095)))
    schale = struktur(iphone.mat("schale", hell, 0, .34, 1.5, .35, .16), 90, .05, .004); polster = struktur(iphone.mat("polster", leder, 0, .46, 1.5, .12, .35), 11, .32, .02); metall = iphone.mat("kh_metall", tuple(d.get("metall", (.78, .62, .42))), 1, .20); stoff = struktur(iphone.mat("stoff", (.05, .045, .042), 0, .9), 60, .9, .02); naht = iphone.mat("naht", tuple(min(1, c * 1.7) for c in leder), 0, .7)
    for v in (-1, 1):
        c = leer("muschel%d" % v, (v * 3.1, 0, 0), (0, v * -3, 0)); c.parent = e; oval = (v, 1., 1.12)
        drehkoerper("schale", [(0, 1.7), (0, 1.94), (.03, 2.01), (.08, 2.05), (.68, 2.05), (.86, 2.025), (1.02, 1.95), (1.14, 1.82), (1.20, 1.66), (1.215, 1.50), (1.20, 1.38), (1.165, 1.33), (1.165, 1.25), (1.20, 1.20), (1.235, 1.05), (1.26, .7), (1.27, .3), (1.27, 0)], schale, c, "x", 160, oval)
        drehkoerper("ring", [(1.17, 1.25), (1.20, 1.255), (1.215, 1.27), (1.215, 1.31), (1.20, 1.325), (1.17, 1.33)], metall, c, "x", 160, oval)
        drehkoerper("fuge", [(-.02, 1.70), (-.02, 1.93), (.02, 1.93)], iphone.mat("kh_fuge", (.01, .01, .01), 0, .8), c, "x", 120, oval)
        n = 40; drehkoerper("polster", [(-.50 - .52 * math.cos(2 * math.pi * i / n) * (1 if math.cos(2 * math.pi * i / n) > 0 else .92), 1.42 + .60 * math.sin(2 * math.pi * i / n)) for i in range(n + 1)], polster, c, "x", 160, oval)
        drehkoerper("naht", [(-.10 + .03 * math.cos(2 * math.pi * i / 10), 1.965 + .03 * math.sin(2 * math.pi * i / 10)) for i in range(11)], naht, c, "x", 160, oval); drehkoerper("stoff", [(-.32, 1.0), (-.36, .6), (-.37, 0)], stoff, c, "x", 96, oval)
        # Gabel: flacher Metallbügel über die Muschel, mit Gelenken
        r0 = 2.26; bogen = [((v * .44, r0 * math.cos(R(a)), 1.12 * r0 * math.sin(R(a))), (1, 0, 0), (0, math.cos(R(a)), math.sin(R(a)))) for a in range(-4, 185, 4)]; band("gabel", bogen, rundprofil(.40, .13, .05), metall, c)
        for q in (-1, 1): drehkoerper("gelenk", [(-.12, 0), (-.12, .24), (.05, .25), (.09, .22), (.09, 0)], metall, c, "x", 48, ort=(v * .44, q * 2.18, -.1)).rotation_euler = (0, 0, R(90 * q))
        quader("schiene", (.13, .46, 1.75), .05, metall, c, (v * .40, 0, 2.56 + .78)).rotation_euler = (0, R(-v * 3), 0)
    a, b, z0 = 3.42, 2.95, 3.55; punkt = lambda w: ((a * math.cos(R(w)), 0, z0 + b * math.sin(R(w))), (0, 1, 0), Vector((math.cos(R(w)) / a, 0, math.sin(R(w)) / b)).normalized())
    band("buegel", [punkt(w) for w in range(-9, 190, 3)], rundprofil(1.32, .30, .13), schale, e)
    innen = [((p[0] - n[0] * .30, 0, p[2] - n[2] * .30), s_, n) for p, s_, n in (punkt(w) for w in range(24, 157, 3))]; band("kissen", innen, rundprofil(1.16, .46, .20), polster, e)
    for q in (-1, 1): band("saum", [((p[0] + n[0] * .10, q * .50, p[2] + n[2] * .10), s_, n) for p, s_, n in (punkt(w) for w in range(-6, 187, 3))], rundprofil(.05, .12, .02, 2), naht, e)

# ------------------------------------------------ Bücher
def buch(name, w, t, h, farbe, titel, gold=(1., .71, .29)):
    """Liegendes Buch, Rücken zur Kamera. Mitte unten = Ursprung."""
    e = leer(name); stoff = leinen("leinen_" + name, farbe); dk, rr = .10, min(.34, h * .30); n = 8
    aussen = [(t / 2, h)] + [(-t / 2 + rr - rr * math.sin(R(a)), h - rr + rr * math.cos(R(a))) for a in [90 * i / n for i in range(n + 1)]] + [(-t / 2 + rr - rr * math.cos(R(a)), rr - rr * math.sin(R(a))) for a in [90 * i / n for i in range(n + 1)]] + [(t / 2, 0)]
    r2 = max(.05, rr - dk); innen = [(t / 2, dk)] + [(-t / 2 + dk + r2 - r2 * math.sin(R(90 - a)), dk + r2 - r2 * math.cos(R(90 - a))) for a in [90 * i / n for i in range(n + 1)]] + [(-t / 2 + dk + r2 - r2 * math.cos(R(a)), h - dk - r2 + r2 * math.sin(R(a))) for a in [90 * i / n for i in range(n + 1)]] + [(t / 2, h - dk)]
    p = aussen + innen; bm = bmesh.new(); L, Q = ([bm.verts.new((x, y, z)) for y, z in p] for x in (-w / 2, w / 2)); m = len(p); [bm.faces.new((L[i], L[(i + 1) % m], Q[(i + 1) % m], Q[i])) for i in range(m)]
    k = len(aussen); innen_i = list(range(m - 1, k - 1, -1))
    for S_ in (L, Q):
        for i in range(k - 1): bm.faces.new((S_[i], S_[i + 1], S_[innen_i[i + 1]], S_[innen_i[i]]))
    o = neu("decke", bm, stoff, e, 38); b = o.modifiers.new("f", "BEVEL"); b.width, b.segments, b.limit_method, b.angle_limit = .018, 2, "ANGLE", R(60)
    pm = iphone.mat("papier", (.86, .80, .67), 0, .85, 1.4)
    if not pm.get("ok"): struktur(pm, 5, .9, .012, (.35, .35, 26), 5, ((.70, .62, .48), (.93, .88, .77))); pm["ok"] = 1
    quader("seiten", (w - .30, t - .34, h - 2 * dk + .01), .03, pm, e, (0, .02, h / 2), 2)
    g = goldfolie(gold)
    for x in (-w / 2 + .62, -w / 2 + .80, w / 2 - .62, w / 2 - .80): quader("strich", (.05, .012, max(.12, h - 2 * rr)), .004, g, e, (x, -t / 2 - .001, h / 2), 1)
    if titel:
        c = bpy.data.curves.new("titel", "FONT"); c.body = titel; c.size = min(.98, h * .68); c.align_x, c.align_y = "CENTER", "CENTER"; c.extrude = .006; c.space_character = 1.06
        try: c.font = bpy.data.fonts.load("/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf", check_existing=True)
        except Exception: pass
        q = bpy.data.objects.new("titel", c); bpy.context.scene.collection.objects.link(q); q.rotation_euler = (R(90), 0, 0); q.location = (0, -t / 2 - .008, h / 2); c.materials.append(g if .3 * farbe[0] + .6 * farbe[1] + .1 * farbe[2] < .28 else iphone.mat("praegung", (.018, .016, .028), 0, .6, spec=.15)); q.parent = e
    return e
def buecher(d, putz):
    """Stapel; jedes Buch schlägt zur Zeit t0 von oben auf (alles darunter gibt kurz nach) und hebt zur Zeit t1 wieder ab."""
    X, Y, Z = d["ort"]; z = Z; L = []; V, G, A = 78., 130., 230.      # Aufprall cm/s, Fallbeschleunigung, Abheben: etwas ruhiger als in echt, damit man es sieht
    for i, (titel, w, t, h, farbe, dx, dreh, t0, *r) in enumerate(d["folge"]): L.append(dict(o=buch(f"buch{i}", w, t, h, tuple(farbe), titel), x=X + dx, y=Y + (r[0] if r else 0), z=z, h=h, dreh=dreh, t0=t0, t1=r[1] if len(r) > 1 else 1e9, seite=(-1) ** i)); z += h
    def lage(b):
        def f(t):
            u, w = t - b["t0"], t - b["t1"]; dz = rx = ry = rz = 0.
            if u < 0: v = min(-u, .28); dz = V * v - .5 * G * v * v; k = min(1., v / .12); rx, ry = 5. * k, b["seite"] * 6. * k; rz = b["seite"] * 40. * v      # kommt schräg und leicht gedreht an
            elif u < .5: dz = .30 * math.exp(-u * 10) * abs(math.sin(u * 19)); ry = b["seite"] * 1.3 * math.exp(-u * 11) * math.cos(u * 30)
            for c in L:                                         # jeder spätere Aufprall drückt die unteren Bücher kurz zusammen, jedes Abheben lässt sie kurz nachfedern
                v = t - c["t0"]; q = t - c["t1"]
                if c["z"] > b["z"] and 0 <= v < .5: dz -= .045 * (b["z"] - Z + .3) / 4 * math.exp(-v * 13) * math.sin(min(1., v * 9) * math.pi); ry += .45 * c["seite"] * math.exp(-v * 12) * math.sin(v * 38)
                if c["z"] > b["z"] and 0 <= q < .5: ry += .30 * c["seite"] * math.exp(-q * 9) * math.sin(q * 30)
            if w > -.16: dz -= .05 * math.sin(math.pi * min(1., max(0., (w + .16) / .16)))                                       # holt kurz Schwung
            if w > 0: v = min(w, .55); dz += .5 * A * v * v; ry += b["seite"] * 34. * v * v * 3; rx -= 26. * v * v * 3; rz += b["seite"] * 60. * v * v
            return (b["x"], b["y"], b["z"] + dz), (rx, ry, b["dreh"] + rz)
        return f
    for b in L: BEWEGT.append((b["o"], lage(b)))
    stelle(RUHE)
def stelle(t):
    """Alle bewegten Dinge an ihren Platz zur Zeit t."""
    for o, f in BEWEGT: p, w = f(t); o.location = p; o.rotation_euler = [R(a) for a in w]

def baue(liste, putz):
    for d in liste: globals()[d["art"]](d, putz)
