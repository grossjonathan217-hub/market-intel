"""Das feste Set (1 = 1 cm): Putzwand mit Rundbogen-Nische, Steinbank, Palmwedel vor dem Fenster, Sonne. Kamera schaut nach +Y.
Alle Maße an einer Stelle, damit Blender und Compositor (komp.py) dieselbe Geometrie benutzen."""
import math, random
KAM = dict(ort=(0., -52., 0.), brennweite=85., sensor=36.)      # senkrechter Sensor 36 mm, Blick exakt nach +Y
WAND_Y = 9.0                                                    # Vorderkante der Wand
NISCHE = dict(tiefe=3.2, halb=6.1, unten=-13.2, bogen=5.0)      # halbe Breite, Unterkante, Höhe des Bogen-Mittelpunkts
SONNE = dict(morgen=(-46., 40.), abend=(-53., 26.))             # (Azimut nach links, Höhe) in Grad

def sonnenrichtung(az, hoehe):
    """Richtung ZUR Sonne (Einheitsvektor): links vorn oben."""
    a, h = math.radians(az), math.radians(hoehe)
    return (math.sin(a) * math.cos(h), -math.cos(a) * math.cos(h), math.sin(h))

def wedel(laenge=60., paare=34, breite=2.1, hang=.55, seed=1):
    """Palmwedel als Liste von Vierecken [(4 Punkte)], Stiel entlang +X, Blätter in der XY-Ebene, hängt nach -Z."""
    r = random.Random(seed); q = []
    def rippe(s): return (laenge * s, 0., -hang * laenge * .5 * s * s)
    for i in range(paare):
        s = .10 + .88 * i / (paare - 1); x, y, z = rippe(s); l = laenge * (.10 + .34 * math.sin(math.pi * min(1, s * .86 + .10)) ** .8) * r.uniform(.9, 1.08)
        for seite in (-1, 1):
            w = math.radians(74 - 50 * s + r.uniform(-5, 5)); dx, dy = math.cos(w), seite * math.sin(w); n = 6; dr = r.uniform(.25, .6); vor = None
            for k in range(n + 1):
                u = k / n; b = breite * .5 * (math.sin(math.pi * min(1, u ** .55 * .97 + .03)) + .06) * (1 - .3 * u); px, py, pz = x + dx * l * u, y + dy * l * u, z - dr * l * .5 * u * u
                a = (px - dy * b, py + dx * b, pz - .25 * b), (px + dy * b, py - dx * b, pz - .25 * b)
                if vor: q.append((vor[0], a[0], a[1], vor[1]))
                vor = a
    for i in range(24):
        s0, s1 = i / 24, (i + 1) / 24; (x0, _, z0), (x1, _, z1) = rippe(s0), rippe(s1); d0, d1 = .42 * (1 - .8 * s0), .42 * (1 - .8 * s1)
        q.append(((x0, -d0, z0), (x1, -d1, z1), (x1, d1, z1), (x0, d0, z0)))
    return q

def studio(w=1536, h=768):
    """Spiegelwelt für Metall und Glas (h, w, 3) RGB linear, gleichwinklig wie in Blender: dunkler Raum, großes Fenster links vorn, Lichtband rechts, Oberlicht, hinten die Wand."""
    import numpy as np
    u = (np.arange(w) + .5) / w; v = (np.arange(h) + .5) / h; ph, t = np.meshgrid(-(u - .5) * 2 * np.pi, (v - .5) * np.pi); x, y, z = np.cos(t) * np.cos(ph), np.cos(t) * np.sin(ph), np.sin(t)
    az, el = np.degrees(np.arctan2(x, -y)), np.degrees(t); k = lambda q, a, b, r: np.clip((q - a) / r + .5, 0, 1) * np.clip((b - q) / r + .5, 0, 1); c = lambda *f: np.array(f)
    g = c(.055, .060, .075) * (1 + .5 * z[..., None]); g = g + (k(az, -80, -30, 8) * k(el, -10, 66, 8) * (1 - .7 * k(az, -56, -53, 3)) * (1 - .7 * k(el, 27, 30, 3)))[..., None] * c(3.7, 3.3, 2.75)
    g += (k(az, 58, 74, 6) * k(el, -55, 62, 14))[..., None] * c(2.0, 2.2, 2.6); g += (np.clip((el - 56) / 22, 0, 1) ** 1.5)[..., None] * c(1.5, 1.55, 1.7); g += np.clip((-el - 35) / 40, 0, 1)[..., None] * c(.30, .26, .22)
    s = sonnenrichtung(*SONNE["morgen"]); wi = np.degrees(np.arccos(np.clip(x * s[0] + y * s[1] + z * s[2], -1, 1))); g += np.clip(1.5 - wi / 5, 0, 1)[..., None] * c(16., 13., 9.)
    hinten = np.clip(y / .12, 0, 1)[..., None]; hell = np.clip(.62 + .38 * np.sin(x * 5 + z * 2.2) + .25 * z, .18, 1.)[..., None]; return (g * (1 - hinten) + hinten * c(.36, .42, .60) * (.30 + .95 * hell)).astype(np.float32)

def lampenwelt(w=1536, h=768, lampe=(0., .42, .91)):
    """Spiegelwelt am Abend: nur eine warme Hängelampe hinter und über den Dingen, der Raum davor ist dunkel. Wird je nach Lampenlicht (gl.py: ton2) zur Fensterwelt dazugerechnet."""
    import numpy as np
    u = (np.arange(w) + .5) / w; v = (np.arange(h) + .5) / h; ph, t = np.meshgrid(-(u - .5) * 2 * np.pi, (v - .5) * np.pi); x, y, z = np.cos(t) * np.cos(ph), np.cos(t) * np.sin(ph), np.sin(t); c = lambda *f: np.array(f)
    l = np.array(lampe) / np.linalg.norm(lampe); wi = np.degrees(np.arccos(np.clip(x * l[0] + y * l[1] + z * l[2], -1, 1))); hinten = np.clip(y / .5 + .5, 0, 1)[..., None]
    g = c(.030, .016, .009) * (1 + .6 * np.clip(z, -.5, 1))[..., None] + hinten * c(1., .47, .19) * (.10 + 1.05 * np.exp(-(wi / 42) ** 1.4))[..., None]; g += np.clip(1.5 - wi / 9, 0, 1)[..., None] * c(15., 8.6, 4.) + np.exp(-(wi / 24) ** 2)[..., None] * c(1.5, .75, .30); return g.astype(np.float32)

def softboxwelt(w=1536, h=768):
    """Spiegelwelt für goldene Zahlen: große Lichtwannen vor den Dingen, wie beim Schmuckfotografen – sonst spiegelt die Vorderseite nur den dunklen Raum hinter der Kamera."""
    import numpy as np
    u = (np.arange(w) + .5) / w; v = (np.arange(h) + .5) / h; ph, t = np.meshgrid(-(u - .5) * 2 * np.pi, (v - .5) * np.pi); x, y, z = np.cos(t) * np.cos(ph), np.cos(t) * np.sin(ph), np.sin(t); az = np.degrees(np.arctan2(x, -y)); el = np.degrees(np.arcsin(np.clip(z, -1, 1)))
    b = lambda a, m, s: np.exp(-((a - m) / s) ** 2); vorn = np.clip(-y * 2 + .3, 0, 1); g = .10 + vorn * (.95 * b(az + .55 * el, -21, 15) + .42 * b(az + .55 * el, 30, 9) + 1.25 * b(el, 46, 14) * np.clip(1.5 - np.abs(az) / 60, 0, 1) + .40 * b(el, -40, 12)); return (g[..., None] * np.array((1., .955, .88))).astype(np.float32)

# ------------------------------------------------ Blender-Teile (nur dort benutzt)
def kamera(sc):
    import bpy
    cam = bpy.data.cameras.new("k"); cam.lens = KAM["brennweite"]; cam.sensor_fit = "VERTICAL"; cam.sensor_height = KAM["sensor"]; co = bpy.data.objects.new("k", cam); sc.collection.objects.link(co)
    co.location = KAM["ort"]; co.rotation_euler = (math.pi / 2, 0, 0); sc.camera = co; return co

def putz(farbe, name="putz"):
    """Feiner, von Hand geglätteter Putz: große weiche Wolken, feines Korn, leichte Kellenspuren."""
    import iphone
    m = iphone.mat(name, farbe, 0, .92, spec=.25); nt = m.node_tree; b = nt.nodes["Principled BSDF"]; N = nt.nodes.new; tc = N("ShaderNodeTexCoord")
    def rausch(sk, det, rau, dehn=None):
        n = N("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = sk; n.inputs["Detail"].default_value = det; n.inputs["Roughness"].default_value = rau
        if dehn: mp = N("ShaderNodeMapping"); mp.inputs["Scale"].default_value = dehn; mp.inputs["Rotation"].default_value = (0, .5, 0); nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        else: nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
        return n.outputs["Fac"]
    def add(a, b_, f): x = N("ShaderNodeMath"); x.operation = "MULTIPLY_ADD"; nt.links.new(b_, x.inputs[0]); x.inputs[1].default_value = f; nt.links.new(a, x.inputs[2]); return x.outputs[0]
    h = add(add(rausch(.22, 5, .55), rausch(2.6, 6, .62), .16), rausch(1.1, 5, .6, (1, 1, .22)), .30)
    bu = N("ShaderNodeBump"); bu.inputs["Strength"].default_value = .8; bu.inputs["Distance"].default_value = .16; nt.links.new(h, bu.inputs["Height"]); nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    mix = N("ShaderNodeMix"); mix.data_type = "RGBA"; mix.inputs[6].default_value = (*[c * .90 for c in farbe], 1); mix.inputs[7].default_value = (*[min(1, c * 1.07) for c in farbe], 1); nt.links.new(rausch(.13, 6, .6), mix.inputs[0]); nt.links.new(mix.outputs[2], b.inputs["Base Color"]); return m

def baue_set(farbe, J=None):
    """Wand mit Nische, dazu die Gegenstände aus requisiten.py. J = Inhalt von set.json: "nische": {"form": "bogen" (Standard) | "kreis" (r, mitte) | "eckig" (halb, unten, oben, ecke) | "keine"}, "dinge": [...]"""
    import bpy
    J = J or {}; m = putz(farbe); N = {**NISCHE, **J.get("nische", {})}; form = N.get("form", "bogen"); col = bpy.context.scene.collection; halb, u, bo = N["halb"], N["unten"], N["bogen"]
    if form == "kreis": bogen = [(N["r"] * math.cos(math.radians(a)), N["mitte"] + N["r"] * math.sin(math.radians(a))) for a in range(0, 360, 2)]
    elif form == "eckig": e = N.get("ecke", .8); bogen = [(cx + e * math.cos(math.radians(a0 + 90 * i / 12)), cz + e * math.sin(math.radians(a0 + 90 * i / 12))) for cx, cz, a0 in ((halb - e, N["oben"] - e, 0), (-halb + e, N["oben"] - e, 90), (-halb + e, u + e, 180), (halb - e, u + e, 270)) for i in range(13)]
    else: bogen = [(-halb, u), (halb, u)] + [(halb * math.cos(math.radians(a)), bo + halb * math.sin(math.radians(a))) for a in range(0, 181, 2)]
    if form == "keine": bpy.ops.mesh.primitive_plane_add(size=300, location=(0, WAND_Y, 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(m)
    else:
        cu = bpy.data.curves.new("wand", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"; cu.extrude = N["tiefe"] / 2; cu.bevel_depth = .16; cu.bevel_resolution = 5
        for pts in ([(-150, -150), (150, -150), (150, 150), (-150, 150)], bogen):
            sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1); sp.use_cyclic_u = True
            for p, (x, z) in zip(sp.points, pts): p.co = (x, z, 0, 1)
        o = bpy.data.objects.new("wand", cu); col.objects.link(o); o.rotation_euler = (math.pi / 2, 0, 0); o.location = (0, WAND_Y + N["tiefe"] / 2 + .16, 0); cu.materials.append(m)
        bpy.ops.mesh.primitive_plane_add(size=300, location=(0, WAND_Y + N["tiefe"], 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(m)
    if J.get("dinge"): import requisiten; requisiten.baue(J["dinge"], m)

if __name__ == "__main__":      # Ausprobieren: python set.py <variante> <samples> <breite> <ausgabe.png>
    import sys, os, time, bpy, bmesh
    from mathutils import Vector
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import iphone
    var, spp, bx, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
    FARBE = {"creme": (.80, .69, .56), "blau": (.42, .50, .72), "terra": (.72, .42, .29), "salbei": (.50, .56, .44), "rosa": (.80, .58, .50)}[var.split("-")[0]]
    putz = iphone.mat("putz", FARBE, 0, .92, spec=.25); nt = putz.node_tree; b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord"); bump = nt.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = .55; bump.inputs["Distance"].default_value = .05
    n1, n2 = nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeTexNoise"); n1.inputs["Scale"].default_value = .55; n1.inputs["Detail"].default_value = 9; n1.inputs["Roughness"].default_value = .62; n2.inputs["Scale"].default_value = .16; n2.inputs["Detail"].default_value = 4
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.inputs[6].default_value = (*[c * .93 for c in FARBE], 1); mix.inputs[7].default_value = (*[min(1, c * 1.05) for c in FARBE], 1)
    for a, c in ((tc.outputs["Object"], n1.inputs["Vector"]), (tc.outputs["Object"], n2.inputs["Vector"]), (n1.outputs["Fac"], bump.inputs["Height"]), (bump.outputs["Normal"], b.inputs["Normal"]), (n2.outputs["Fac"], mix.inputs[0]), (mix.outputs[2], b.inputs["Base Color"])): nt.links.new(a, c)
    # Wand mit Bogen-Öffnung: Umriss als Kurve mit Loch
    if "flach" in var:
        bpy.ops.mesh.primitive_plane_add(size=300, location=(0, WAND_Y, 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(putz)
    else:
        N = NISCHE; bogen = [(-N["halb"], N["unten"]), (N["halb"], N["unten"])] + [(N["halb"] * math.cos(math.radians(a)), N["bogen"] + N["halb"] * math.sin(math.radians(a))) for a in range(0, 181, 3)]
        cu = bpy.data.curves.new("wand", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"; cu.extrude = N["tiefe"] / 2; cu.bevel_depth = .12; cu.bevel_resolution = 4
        for pts in ([(-150, -150), (150, -150), (150, 150), (-150, 150)], bogen):
            sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1); sp.use_cyclic_u = True
            for p, (x, z) in zip(sp.points, pts): p.co = (x, z, 0, 1)
        o = bpy.data.objects.new("wand", cu); sc.collection.objects.link(o); o.rotation_euler = (math.pi / 2, 0, 0); o.location = (0, WAND_Y + N["tiefe"] / 2 + .12, 0); cu.materials.append(putz)
        bpy.ops.mesh.primitive_plane_add(size=300, location=(0, WAND_Y + N["tiefe"], 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(putz)
    # Palmwedel (werfen die Schatten, außerhalb des Bildes)
    blatt = iphone.mat("blatt", (.10, .22, .06), 0, .45)
    def frond(seed, ort, rot, laenge=62):
        bm = bmesh.new()
        for v in wedel(laenge, seed=seed): bm.faces.new([bm.verts.new(p) for p in v])
        o = iphone._obj("wedel", bm, blatt); o.location = ort; o.rotation_euler = [math.radians(a) for a in rot]; return o
    s = Vector(sonnenrichtung(*SONNE["morgen"])); basis = Vector((0, WAND_Y, 0)) + s * 62
    frond(1, basis + Vector((-34, 0, 20)), (62, 10, 18)); frond(2, basis + Vector((-30, 8, 34)), (70, 34, 8), 56); frond(3, basis + Vector((34, 4, 30)), (64, 24, 168), 50)
    # Fenster: Rahmen mit Sprossen weiter weg
    f = Vector((0, WAND_Y, 0)) + s * 150; rahmen = iphone.mat("rahmen", (.8, .8, .8), 0, .5)
    def balken(x, z, w, h):
        bpy.ops.mesh.primitive_cube_add(size=1); o = bpy.context.object; o.scale = (w, 1.5, h); o.data.materials.append(rahmen)
        ex = Vector((0, 0, 1)).cross(s).normalized(); ez = s.cross(ex).normalized(); o.location = f + ex * x + ez * z; o.rotation_euler = s.to_track_quat("Y", "Z").to_euler()
    if "fenster" in var:
        for x, z, w, h in ((-60, 0, 90, 300), (56, 0, 90, 300), (0, 78, 300, 100), (0, -80, 300, 100), (-1, 0, 2.6, 160), (0, 4, 160, 2.6)): balken(x, z, w, h)
    for i, (fa, x, y, rot) in enumerate((("gold", 0, -2, -17),)):
        p = iphone.baue(fa); p.location = (x, y, 0); p.rotation_euler = (math.radians(-4), math.radians(2), math.radians(rot))
    sun = bpy.data.lights.new("sonne", "SUN"); sun.energy = 5.2; sun.angle = math.radians(.9); sun.color = (1, .83, .63); so = bpy.data.objects.new("sonne", sun); sc.collection.objects.link(so); so.rotation_euler = s.to_track_quat("Z", "Y").to_euler()
    w = bpy.data.worlds.new("w"); sc.world = w; bg = w.node_tree.nodes["Background"] if w.node_tree else None
    if bg: bg.inputs[0].default_value = (.60, .72, 1, 1); bg.inputs[1].default_value = .62
    cam = bpy.data.cameras.new("k"); cam.lens = KAM["brennweite"]; cam.sensor_fit = "VERTICAL"; cam.sensor_height = KAM["sensor"]; co = bpy.data.objects.new("k", cam); sc.collection.objects.link(co); co.location = KAM["ort"]; co.rotation_euler = (math.pi / 2, 0, 0); sc.camera = co
    sc.render.engine = "CYCLES"; c = sc.cycles; c.samples = spp; c.adaptive_threshold = .03; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"; c.max_bounces = 5; c.diffuse_bounces = 3; c.caustics_reflective = c.caustics_refractive = False
    sc.render.resolution_x, sc.render.resolution_y = bx, bx * 16 // 9; sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"; sc.view_settings.exposure = .1
    sc.render.image_settings.file_format = "PNG"; sc.render.filepath = out; bpy.ops.render.render(write_still=True); print("ZEIT %s %.1f s" % (var, time.time() - t0), flush=True)
