"""Rechnet das feste Set einmal in hoher Qualität (Cycles), zerlegt in Licht-Ebenen für den Compositor:
  <bpy-python> platten.py <projekt> [samples] [breite]     -> build/film/platten/A.exr (Umgebungslicht), D0…Dn.exr (Sonne direkt), I0…In.exr (Sonne indirekt), P.exr (Weltposition)
  mit einer Lampe im Set dazu Z.exr (nur das Lampenlicht); mit "folge": {"bis": s} in set.json bewegte Platten folge/A0000.exr, D0000.exr, P0000.exr … (30 je Sekunde; gleiche Bilder nur einmal, siehe folge.json)
  <bpy-python> platten.py <projekt> <samples> <breite> A,D,I,Z,P,folge       nur diese Ebenen
  <bpy-python> platten.py <projekt> <samples> <breite> probe [sekunde]       schnelles Vorschaubild mit allem Licht -> build/film/probe.png (Sekunde: Stand der bewegten Dinge)
Farbe der Wand, Form der Nische, Gegenstände, Zahl der Sonnenstände: <projekt>/set.json {"farbe": [r,g,b], "sonnen": 7, "nische": {…}, "dinge": […]}"""
import os, sys, json, math, time, bpy
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import set as S, iphone
P = os.path.abspath(sys.argv[1]); spp = int(sys.argv[2]) if len(sys.argv) > 2 else 192; bx = int(sys.argv[3]) if len(sys.argv) > 3 else 1080
J = json.load(open(os.path.join(P, "set.json"))); Z = os.path.join(P, "build", "film", "platten"); os.makedirs(Z, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; S.baue_set(J["farbe"], J); LA = __import__("requisiten").LAMPEN if J.get("dinge") else []
cam = S.kamera(sc); sc.render.engine = "CYCLES"; c = sc.cycles; c.device = "CPU"; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"; c.caustics_reflective = c.caustics_refractive = False; c.adaptive_threshold = .01
sc.render.resolution_x, sc.render.resolution_y = bx, bx * 16 // 9; sc.render.use_persistent_data = True; sc.view_settings.view_transform = "Raw"; f = sc.render.image_settings; f.file_format = "OPEN_EXR"; f.color_depth = "16"; f.exr_codec = "ZIP"
w = bpy.data.worlds.new("w"); sc.world = w; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (*J.get("himmel", (.80, .88, 1.)), 1)
if J.get("glanz"):                                                 # "glanz": 1 -> nur im Spiegelbild (Metall, Folie, Lack) stehen helle Lichtflächen im Raum; das übrige Licht bleibt gleichmäßig
    nt = w.node_tree; N = nt.nodes.new; tc, dr, tr, rp, lp, mx, mu = N("ShaderNodeTexCoord"), N("ShaderNodeMapping"), N("ShaderNodeSeparateXYZ"), N("ShaderNodeValToRGB"), N("ShaderNodeLightPath"), N("ShaderNodeMix"), N("ShaderNodeMath"); dr.vector_type = "VECTOR"; dr.inputs["Rotation"].default_value = (0, math.radians(24), 0); mu.operation = "ADD"; mu.inputs[1].default_value = .5; mx.data_type = "RGBA"
    L_ = nt.links.new; L_(tc.outputs["Generated"], dr.inputs["Vector"]); L_(dr.outputs["Vector"], tr.inputs[0]); L_(tr.outputs["X"], mu.inputs[0]); L_(mu.outputs[0], rp.inputs[0]); L_(lp.outputs["Is Glossy Ray"], mx.inputs["Factor"]); h = J.get("himmel", (.80, .88, 1.)); e = rp.color_ramp.elements
    st = ((0, .6), (.30, .6), (.38, 1.2), (.43, 3.2), (.50, 3.2), (.56, 1.2), (.63, .6), (.76, .6), (.83, 2.2), (.89, 2.2), (.95, .7), (1, .6)); [e.new(p) for p, _ in st[1:-1]]
    for q, (p, v) in zip(e, st): q.position = p; q.color = (*[v * J["glanz"] * c for c in h], 1)
    mx.inputs[6].default_value = (*h, 1); L_(rp.outputs["Color"], mx.inputs[7]); L_(mx.outputs[2], bg.inputs[0])
sun = bpy.data.lights.new("sonne", "SUN"); sun.angle = math.radians(.9); so = bpy.data.objects.new("sonne", sun); sc.collection.objects.link(so)
def rechne(name, n, himmel, sonne, spruenge, richtung=None, lampe=0.):
    t = time.time(); [setattr(q, "default_value", k * lampe) for q, k in LA]; bg.inputs[1].default_value = himmel; sun.energy = sonne; c.samples = n; c.max_bounces = spruenge; c.diffuse_bounces = spruenge
    if richtung: so.rotation_euler = Vector(richtung).to_track_quat("Z", "Y").to_euler()
    sc.render.filepath = os.path.join(Z, name + ".exr"); bpy.ops.render.render(write_still=True); print("%s %.0f s" % (name, time.time() - t), flush=True)
nur = sys.argv[4].split(",") if len(sys.argv) > 4 else None; len(sys.argv) > 5 and __import__("requisiten").stelle(float(sys.argv[5])); an = lambda x: nur is None or x in nur
if nur == ["probe"]:
    sc.view_settings.view_transform = "Standard"; f.file_format = "PNG"; f.color_depth = "8"; Z = os.path.dirname(Z); k = J.get("probe", {}); sc.view_settings.exposure = k.get("belichtung", 0.); sun.color = k.get("sonnenfarbe", (1, .80, .55)); rechne("probe", spp, k.get("himmel", J.get("himmel_staerke", .62)), k.get("sonne", J.get("sonne_staerke", 5.2)), 4, S.sonnenrichtung(*S.SONNE["morgen"]), k.get("lampe", 0.)); sys.exit()
if an("A"): rechne("A", spp, J.get("himmel_staerke", .62), 0, 5)
n = J.get("sonnen", 7)
for i in range(n):
    e = i / max(1, n - 1); a, b = S.SONNE["morgen"], S.SONNE["abend"]; r = S.sonnenrichtung(a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e)
    if an("D"): rechne(f"D{i}", max(24, spp // 5), 0, J.get("sonne_staerke", 5.2), 0, r)
    if an("I") and i in (0, n - 1): rechne(f"I{i}", spp, 0, J.get("sonne_staerke", 5.2), 5, r)
if LA and an("Z"): rechne("Z", spp, 0, 0, 6, None, 1.)
def ort_material():                                                # Weltposition als Leuchtfarbe
    m = bpy.data.materials.new("pos"); nt = m.node_tree; nt.nodes.clear(); g = nt.nodes.new("ShaderNodeNewGeometry"); em = nt.nodes.new("ShaderNodeEmission"); o = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(g.outputs["Position"], em.inputs[0]); nt.links.new(em.outputs[0], o.inputs[0])
    bpy.context.view_layer.material_override = m; c.use_denoising = False; c.pixel_filter_type = "BOX"; c.filter_width = .01
if J.get("folge") and an("folge"):                                 # fallende Bücher: jedes Bild einmal voll beleuchtet; gleicher Zufall in jedem Bild, damit die ruhenden Flächen nicht flimmern
    import requisiten as Q; zf = Z + "/folge"; os.makedirs(zf, exist_ok=True); n = round(J["folge"]["bis"] * 30) + 1; q = J["folge"].get("proben", 24); f.exr_codec = "DWAA"; r = S.sonnenrichtung(*S.SONNE["morgen"]); L = {}; da = {}; alt = lambda i: tuple(round(v, 3) for o, g in Q.BEWEGT for k in g(i / 30) for v in k)
    for i in range(n): L[i] = da.setdefault(alt(i), i)              # Bilder ohne Bewegung zeigen auf das erste gleiche
    ob = J["folge"].get("oben", 1.); ind = J["folge"].get("indirekt", 0); letztes = max(L.values()); nur_i = (lambda i: i == letztes) if ind == "letztes" else (lambda i: bool(ind)); json.dump(dict(bilder=n, oben=ob, nr=[L[i] for i in range(n)], **({"indirekt": letztes} if ind == "letztes" else {})), open(zf + "/folge.json", "w")); sc.render.use_border = sc.render.use_crop_to_border = ob < 1; sc.render.border_min_x, sc.render.border_max_x, sc.render.border_min_y, sc.render.border_max_y = 0, 1, 1 - ob, 1      # „oben“: nur dieser Teil des Bilds bewegt sich, darunter bleibt das Standbild
    sc.render.fps = 30; sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = .55; sc.frame_start, sc.frame_end = 0, n
    for i in range(-1, n + 1):
        Q.stelle(i / 30); [(o.keyframe_insert("location", frame=i), o.keyframe_insert("rotation_euler", frame=i)) for o, _ in Q.BEWEGT]
    nur_ = json.load(open(zf + "/nur.json")) if os.path.exists(zf + "/nur.json") else None      # mach.py <projekt> folge: nur die Bilder, die der Film zeigt
    offen = [i for i in sorted(set(L.values())) if (nur_ is None or i in nur_ or i == letztes) and not all(os.path.exists(f"{zf}/{k}{i:04d}.exr") for k in ("P", "I")[:1 + nur_i(i)])]; print("Folge:", n, "Bilder, davon verschieden", len(set(L.values())), "offen", len(offen), flush=True)
    vorher = c.denoising_prefilter, c.denoising_quality
    for k in ("I", "A", "D"):                                       # „indirekt“: auch das Streulicht der Sonne neu, sonst bleibt ein Gegenstand, der nicht mehr da ist, als Schimmer stehen: 1 = in jedem Bild, "letztes" = nur einmal ohne die bewegten Dinge (komp.py überträgt es auf die anderen Bilder)
        if k == "D": c.denoising_prefilter, c.denoising_quality = "FAST", "BALANCED"      # reines Sonnenlicht ist fast rauschfrei: hier kostet das Entrauschen sonst mehr als das Rechnen
        for i in offen:
            if (k != "I" or nur_i(i)) and not os.path.exists(f"{zf}/{k}{i:04d}.exr"): sc.frame_set(i); rechne(f"folge/{k}{i:04d}", dict(A=q, D=max(12, q // 4), I=max(q, 96))[k], J.get("himmel_staerke", .62) if k == "A" else 0, 0 if k == "A" else J.get("sonne_staerke", 5.2), dict(A=3, D=0, I=5)[k], r)
    c.denoising_prefilter, c.denoising_quality = vorher; ort_material(); sc.render.use_motion_blur = False; f.exr_codec = "ZIP"
    for i in offen: sc.frame_set(i); rechne(f"folge/P{i:04d}", 1, 0, 0, 0)
    [o.animation_data_clear() for o, _ in Q.BEWEGT]; Q.stelle(Q.RUHE); sc.render.use_border = sc.render.use_crop_to_border = False
if an("P"): bpy.context.view_layer.material_override or ort_material(); rechne("P", 1, 0, 0, 0)
