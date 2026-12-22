"""Rechnet das feste Set einmal in hoher Qualität (Cycles), zerlegt in Licht-Ebenen für den Compositor:
  <bpy-python> platten.py <projekt> [samples] [breite]     -> build/film/platten/A.exr (Umgebungslicht), D0…Dn.exr (Sonne direkt), I0…In.exr (Sonne indirekt), P.exr (Weltposition)
Farbe der Wand und Zahl der Sonnenstände: <projekt>/set.json {"farbe": [r,g,b], "sonnen": 7}"""
import os, sys, json, math, time, bpy
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import set as S, iphone
P = os.path.abspath(sys.argv[1]); spp = int(sys.argv[2]) if len(sys.argv) > 2 else 192; bx = int(sys.argv[3]) if len(sys.argv) > 3 else 1080
J = json.load(open(os.path.join(P, "set.json"))); Z = os.path.join(P, "build", "film", "platten"); os.makedirs(Z, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; S.baue_set(J["farbe"])
cam = S.kamera(sc); sc.render.engine = "CYCLES"; c = sc.cycles; c.device = "CPU"; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"; c.caustics_reflective = c.caustics_refractive = False; c.adaptive_threshold = .01
sc.render.resolution_x, sc.render.resolution_y = bx, bx * 16 // 9; sc.render.use_persistent_data = True; sc.view_settings.view_transform = "Raw"; f = sc.render.image_settings; f.file_format = "OPEN_EXR"; f.color_depth = "16"; f.exr_codec = "ZIP"
w = bpy.data.worlds.new("w"); sc.world = w; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (*J.get("himmel", (.80, .88, 1.)), 1)
sun = bpy.data.lights.new("sonne", "SUN"); sun.angle = math.radians(.9); so = bpy.data.objects.new("sonne", sun); sc.collection.objects.link(so)
def rechne(name, n, himmel, sonne, spruenge, richtung=None):
    t = time.time(); bg.inputs[1].default_value = himmel; sun.energy = sonne; c.samples = n; c.max_bounces = spruenge; c.diffuse_bounces = spruenge
    if richtung: so.rotation_euler = Vector(richtung).to_track_quat("Z", "Y").to_euler()
    sc.render.filepath = os.path.join(Z, name + ".exr"); bpy.ops.render.render(write_still=True); print("%s %.0f s" % (name, time.time() - t), flush=True)
nur = sys.argv[4].split(",") if len(sys.argv) > 4 else None; an = lambda x: nur is None or x in nur
if an("A"): rechne("A", spp, J.get("himmel_staerke", .62), 0, 5)
n = J.get("sonnen", 7)
for i in range(n):
    e = i / max(1, n - 1); a, b = S.SONNE["morgen"], S.SONNE["abend"]; r = S.sonnenrichtung(a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e)
    if an("D"): rechne(f"D{i}", max(24, spp // 5), 0, J.get("sonne_staerke", 5.2), 0, r)
    if an("I") and i in (0, n - 1): rechne(f"I{i}", spp, 0, J.get("sonne_staerke", 5.2), 5, r)
if an("P"):      # Weltposition als Leuchtfarbe
    m = bpy.data.materials.new("pos"); nt = m.node_tree; nt.nodes.clear(); g = nt.nodes.new("ShaderNodeNewGeometry"); em = nt.nodes.new("ShaderNodeEmission"); o = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(g.outputs["Position"], em.inputs[0]); nt.links.new(em.outputs[0], o.inputs[0])
    bpy.context.view_layer.material_override = m; c.use_denoising = False; c.pixel_filter_type = "BOX"; c.filter_width = .01; rechne("P", 1, 0, 0, 0)
