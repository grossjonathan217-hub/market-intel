"""Fotorealistisches Pro-Smartphone für Blender/Cycles (Maße 71,9 x 150 x 8,75 mm, 6,3"-Display 402x874 pt, ohne Herstellerlogo).
Einheit: 1 = 1 cm. Vorderseite zeigt nach -Y (zur Kamera), oben = +Z, rechts = +X.
  ph = baue('gold'|'silber'|'graphit', name) -> Empty; alles hängt daran. Bildschirm-Fläche: siehe SCHIRM (für das Compositing)."""
import bpy, bmesh, math
from mathutils import Vector

W, H, D, R = 7.19, 15.0, .875, 1.30            # Gehäuse
RAND = .265                                     # Gehäusekante bis Bildfläche (Metall + schwarzer Rand)
SW, SH, SR = W - 2 * RAND, H - 2 * RAND, 1.03   # Bildfläche
SCHIRM = dict(w=SW, h=SH, r=SR, y=-(D / 2 + .006))
K, NE = 2.55, 22                                # Eckenform (Superellipse, fließend), Punkte je Ecke

GLAS = dict(einzug=.125 + .012, r=1.30 - .137)     # Umriss des Deckglases (Einzug von der Gehäusekante, Eckenradius) – für die Spiegelung im Compositor
FARBEN = {  # Metall (linear), Rauheit, Rückglas
    "blau": ((.055, .115, .30), .28, (.05, .09, .20)),
    "gold": ((.70, .455, .235), .27, (.60, .42, .26)),
    "silber": ((.80, .80, .80), .25, (.74, .74, .73)),
    "graphit": ((.085, .087, .095), .33, (.035, .036, .040)),
}

def umriss(w, h, r):
    """Gegen den Uhrzeigersinn (x, z), Ecken als Superellipse -> durchgehend gekrümmt wie beim Original."""
    p = []
    for cx, cz, a0 in ((w/2-r, h/2-r, 0), (-w/2+r, h/2-r, 90), (-w/2+r, -h/2+r, 180), (w/2-r, -h/2+r, 270)):
        for i in range(NE + 1):
            a = math.radians(a0 + 90 * i / NE); c, s = math.cos(a), math.sin(a)
            p.append((cx + r * math.copysign(abs(c) ** (2 / K), c), cz + r * math.copysign(abs(s) ** (2 / K), s)))
    return p

def _obj(name, bm, mat, eltern=None, glatt=True):
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    if glatt: me.shade_smooth()
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    for m in (mat if isinstance(mat, (list, tuple)) else [mat]): me.materials.append(m)
    if eltern: o.parent = eltern
    return o

def ringe(name, profil, mat, eltern, deckel=(True, True), w=W, h=H, r=R, scharf=30):
    """Drehkörper-artig: profil = [(einzug, y)] von vorn nach hinten; jeder Ring = Umriss, um 'einzug' nach innen versetzt."""
    bm = bmesh.new(); R_ = []
    for e, y in profil:
        R_.append([bm.verts.new((x, y, z)) for x, z in umriss(w - 2 * e, h - 2 * e, max(r - e, .02))])
    n = len(R_[0])
    for a, b in zip(R_, R_[1:]):
        for i in range(n): bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]))
    if deckel[0]: bm.faces.new(R_[0])
    if deckel[1]: bm.faces.new(list(reversed(R_[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = _obj(name, bm, mat, eltern); o.data.set_sharp_from_angle(angle=math.radians(scharf)); return o

def mat(name, farbe=(.8, .8, .8), metall=0., rau=.5, ior=1.5, coat=0., coat_rau=.05, emission=None, staerke=0., spec=.5, uebertrag=0., film=0.):
    m = bpy.data.materials.get(name)
    if m: return m
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]; I = b.inputs
    I["Base Color"].default_value = (*farbe, 1); I["Metallic"].default_value = metall; I["Roughness"].default_value = rau; I["IOR"].default_value = ior
    I["Coat Weight"].default_value = coat; I["Coat Roughness"].default_value = coat_rau; I["Specular IOR Level"].default_value = spec; I["Transmission Weight"].default_value = uebertrag
    if film: I["Thin Film Thickness"].default_value = film; I["Thin Film IOR"].default_value = 1.8
    if emission: I["Emission Color"].default_value = (*emission, 1); I["Emission Strength"].default_value = staerke
    return m

def metall(farbe):
    c, r, _ = FARBEN[farbe]; name = "metall_" + farbe
    if name in bpy.data.materials: return bpy.data.materials[name]
    m = mat(name, c, 1., r); nt = m.node_tree; b = nt.nodes["Principled BSDF"]
    # feine Satinierung: minimale Schwankung der Rauheit, sehr feines Korn
    tc = nt.nodes.new("ShaderNodeTexCoord"); no = nt.nodes.new("ShaderNodeTexNoise"); no.inputs["Scale"].default_value = 60; no.inputs["Detail"].default_value = 3
    mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs["To Min"].default_value = r - .035; mr.inputs["To Max"].default_value = r + .045
    nt.links.new(tc.outputs["Object"], no.inputs["Vector"]); nt.links.new(no.outputs["Fac"], mr.inputs["Value"]); nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    return m

def pille(name, l, b_, tiefe, mat_, eltern, ort, achse="x", rund=.05, seg=16):
    """Längliche Taste: Stadion-Form l (Z) x b_ (Y), Höhe tiefe entlang +X (achse 'x'), '-x' oder '-z'/'-y'."""
    bm = bmesh.new(); pts = []
    r = b_ / 2; g = l / 2 - r
    for cz, a0 in ((g, 0), (-g, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 180 * i / seg); pts.append((r * math.cos(a), cz + r * math.sin(a)))
    ringe_ = []
    for ein, x in ((0, -.03), (0, tiefe - rund), (rund * .3, tiefe - rund * .3), (rund, tiefe)):
        f = (r - ein) / r; fz = (l / 2 - ein) / (l / 2)
        ringe_.append([bm.verts.new((x, p[0] * f, p[1] * fz)) for p in pts])
    n = len(pts)
    for a, c in zip(ringe_, ringe_[1:]):
        for i in range(n): bm.faces.new((a[i], a[(i + 1) % n], c[(i + 1) % n], c[i]))
    bm.faces.new(ringe_[-1]); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = _obj(name, bm, mat_, eltern); o.data.set_sharp_from_angle(angle=math.radians(40)); o.location = ort
    o.rotation_euler = {"x": (0, 0, 0), "-x": (0, 0, math.pi), "-z": (0, math.pi / 2, 0), "y": (0, 0, math.pi / 2)}[achse]; return o

def zylinder(name, r, y0, y1, mat_, eltern, x, z, fase=.02, seg=72):
    """Runde Scheibe/Linse auf der Rückseite, Achse entlang Y (nach hinten = +Y)."""
    bm = bmesh.new(); P = [(r, y0), (r, y1 - fase), (r - fase * .3, y1 - fase * .3), (r - fase, y1)]; Rr = []
    for rr, y in P: Rr.append([bm.verts.new((x + rr * math.cos(2 * math.pi * i / seg), y, z + rr * math.sin(2 * math.pi * i / seg))) for i in range(seg)])
    for a, b in zip(Rr, Rr[1:]):
        for i in range(seg): bm.faces.new((a[i], a[(i + 1) % seg], b[(i + 1) % seg], b[i]))
    bm.faces.new(Rr[-1]); bm.faces.new(Rr[0]); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = _obj(name, bm, mat_, eltern); o.data.set_sharp_from_angle(angle=math.radians(35)); return o

def baue(farbe="gold", name=None, rueckseite=True, front=None):
    name = name or "iphone_" + farbe; _, _, rueck = FARBEN[farbe]
    e = bpy.data.objects.new(name, None); bpy.context.collection.objects.link(e); e.empty_display_size = .5
    me = metall(farbe); glas = mat("schwarzglas", (.0015, .0015, .002), 0, .015, 1.52); fuge = mat("fuge", (.004, .004, .004), 0, .7)
    h = D / 2; ev, eh = .125, .16                                        # Kantenradius vorn / hinten
    prof = [(ev + .004, -h + .02)] + [(ev * (1 - math.sin(math.radians(a))), -h + ev * (1 - math.cos(math.radians(a))) * 1.25) for a in range(0, 91, 10)]
    prof += [(0, h - eh)] + [(eh * (1 - math.cos(math.radians(a))), h - eh + eh * math.sin(math.radians(a))) for a in range(10, 91, 10)]
    ringe(name + "_rahmen", prof, me, e)
    # Deckglas: liegt mit hauchdünner Fuge im Rahmen, Kante leicht gerundet
    ringe(name + "_fuge", [(ev - .004, -h + .004), (ev + .02, -h + .003)], fuge, e, (True, False))
    ringe(name + "_glas", [(ev + .006, -h + .02), (ev + .006, -h - .000), (ev + .012, -h - .003), (ev + .024, -h - .005), (ev + .04, -h - .0055)], front or glas, e, (False, True))
    # Tasten (Mitte ab Oberkante in cm, Länge) – links: Aktion, Laut, Leise; rechts: Seitentaste, Kamerasteuerung
    dunkel = mat("spalt", (.006, .006, .006), 0, .6)
    def taste(n, von_oben, l, seite, b_=.27, hoch=.045, m_=me):
        x = (W / 2) * (1 if seite == "r" else -1); ach = "x" if seite == "r" else "-x"
        pille(f"{name}_{n}_spalt", l + .035, b_ + .035, .002, dunkel, e, (x, .02, H / 2 - von_oben), ach, .0008)
        pille(f"{name}_{n}", l, b_, hoch, m_, e, (x, .02, H / 2 - von_oben), ach, .022)
    taste("aktion", 3.22, .80, "l"); taste("laut", 4.62, 1.12, "l"); taste("leise", 6.07, 1.12, "l"); taste("seite", 5.02, 1.78, "r")
    taste("kamera", 9.75, 1.72, "r", .30, .004, mat("saphir_" + farbe, tuple(c * .55 for c in FARBEN[farbe][0]), .6, .08, coat=1))
    # Antennenstreifen
    band = mat("antenne_" + farbe, tuple(min(1, c * .62 + .02) for c in FARBEN[farbe][0]), 0, .45)
    for sx in (-1, 1):
        for z in (H / 2 - 1.72, -H / 2 + 1.72):
            bm = bmesh.new(); vs = [[bm.verts.new((sx * (W / 2 - ei + .0012), y, z + dz)) for ei, y in prof[1:]] for dz in (-.055, .055)]
            for i in range(len(vs[0]) - 1): bm.faces.new((vs[0][i], vs[0][i + 1], vs[1][i + 1], vs[1][i]))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _obj(name + "_band", bm, band, e)
    # Unterkante: USB-C, Schrauben, Lautsprecher
    pille(name + "_usb", .90, .33, .002, mat("buchse", (.002, .002, .002), 0, .9), e, (0, .01, -H / 2), "-z", .0008)
    for i in range(5):
        for sx in (-1, 1): pille(f"{name}_ls", .151, .15, .002, mat("buchse"), e, (sx * (1.12 + i * .235), .01, -H / 2), "-z", .0008)
    if rueckseite:
        rg = mat("rueckglas_" + farbe, rueck, .35, .42, coat=.2, coat_rau=.3)
        ringe(name + "_ruecken", [(eh + .0, h + .0005), (eh + .05, h + .004), (eh + .08, h + .005)], rg, e, (False, True))
        # Kameraplateau über die ganze Breite, drei Objektive, Blitz, LiDAR, Mikrofon
        pw, ph_, pr = W - .62, 4.15, 1.12; pz = H / 2 - .31 - ph_ / 2
        pl = ringe(name + "_plateau", [(0, 0), (0, .10), (.02, .135), (.055, .158), (.10, .165)], me, e, (False, True), pw, ph_, pr); pl.location = (0, h - .002, pz)
        lin = mat("linse", (.004, .005, .010), 0, .01, 1.6, coat=1, coat_rau=0, film=420); inn = mat("linse_innen", (.0008, .001, .002), 0, .02, 1.7, coat=1, coat_rau=0, film=300)
        kante = mat("linsenring_" + farbe, tuple(c * .8 for c in FARBEN[farbe][0]), 1, .16)
        for lx, lz in ((2.18, .92), (2.18, -.92), (.42, 0)):   # von hinten gesehen links
            zylinder(name + "_ring", .80, h + .10, h + .40, kante, e, lx, pz + lz, .035)
            zylinder(name + "_schwarz", .715, h + .30, h + .4045, mat("schwarzglas"), e, lx, pz + lz, .004)
            zylinder(name + "_glas", .60, h + .30, h + .409, lin, e, lx, pz + lz, .02)
            zylinder(name + "_pupille", .27, h + .30, h + .4115, inn, e, lx, pz + lz, .01)
        zylinder(name + "_blitz", .27, h + .10, h + .178, mat("blitz", (.93, .88, .74), 0, .25, coat=1), e, -2.35, pz + 1.0, .02)
        zylinder(name + "_lidar", .30, h + .10, h + .172, mat("schwarzglas"), e, -2.35, pz - 1.0, .01)
        zylinder(name + "_mikro", .045, h + .10, h + .1665, mat("buchse"), e, -2.35, pz, .002)
    return e
