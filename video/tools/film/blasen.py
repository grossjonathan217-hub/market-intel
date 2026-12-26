"""Formt die 3D-Gedankenblasen (weiche Wolken und die kleinen Kugeln darunter) in Blender, im Licht des Sets. Nur nötig, wenn die Form anders werden soll – fertige Formen liegen in tools/blasen/.
  <bpy-python> blasen.py [proben] [breite_px] [nur …]        -> tools/blasen/form0.png … form7.png, kugel.png   (ohne Schrift; die setzt tools/blasen.mjs darauf)"""
import os, sys, math, random, time, bpy
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import set as S
spp = int(sys.argv[1]) if len(sys.argv) > 1 else 72; px = int(sys.argv[2]) if len(sys.argv) > 2 else 900; nur = sys.argv[3:]; Z = os.environ.get("ZIEL") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blasen"); os.makedirs(Z, exist_ok=True)
FORMEN = [(3.6, 2.5, 1), (3.6, 2.5, 2), (3.6, 2.5, 3), (3.6, 2.5, 5), (3.6, 2.5, 8), (3.6, 2.5, 13), (3.6, 2.5, 21), (3.6, 2.5, 34)]      # Breite, Höhe (cm), Zufallszahl; Bildrand rundum .3 cm
RAND = .3
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; sc.render.engine = "CYCLES"; c = sc.cycles; c.device = "CPU"; c.samples = spp; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"; c.max_bounces = 6; c.adaptive_threshold = .02
sc.render.film_transparent = True; sc.view_settings.view_transform = "Standard"; f = sc.render.image_settings; f.file_format = "PNG"; f.color_mode = "RGBA"; f.color_depth = "8"; f.compression = 90
w = bpy.data.worlds.new("w"); sc.world = w; nt = w.node_tree; bg = nt.nodes["Background"]                        # Himmel oben, heller Boden unten, blaue Wand dahinter
tc = nt.nodes.new("ShaderNodeTexCoord"); sx = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Generated"], sx.inputs[0])
def rampe(aus, punkte): r = nt.nodes.new("ShaderNodeValToRGB"); m = nt.nodes.new("ShaderNodeMapRange"); m.inputs[1].default_value, m.inputs[2].default_value = -1, 1; nt.links.new(aus, m.inputs[0]); nt.links.new(m.outputs[0], r.inputs[0]); e = r.color_ramp.elements; e[0].position, e[0].color = punkte[0]; e[1].position, e[1].color = punkte[-1]; [setattr(e.new(p), "color", q) for p, q in punkte[1:-1]]; return r
hoch = rampe(sx.outputs[2], [(.0, (.62, .56, .52, 1)), (.45, (.60, .66, .82, 1)), (1., (.86, .93, 1.06, 1))]); tiefe = rampe(sx.outputs[1], [(.35, (1, 1, 1, 1)), (.8, (.30, .44, .86, 1))]); mi = nt.nodes.new("ShaderNodeMix"); mi.data_type = "RGBA"; mi.blend_type = "MULTIPLY"; mi.inputs[0].default_value = .8; nt.links.new(hoch.outputs[0], mi.inputs[6]); nt.links.new(tiefe.outputs[0], mi.inputs[7]); nt.links.new(mi.outputs[2], bg.inputs[0]); bg.inputs[1].default_value = .74
def licht(name, richtung, kraft, farbe, winkel): l = bpy.data.lights.new(name, "SUN"); l.energy, l.color, l.angle = kraft, farbe, math.radians(winkel); o = bpy.data.objects.new(name, l); sc.collection.objects.link(o); o.rotation_euler = Vector(richtung).to_track_quat("Z", "Y").to_euler()
r0 = S.sonnenrichtung(*S.SONNE["morgen"]); licht("sonne", r0, 1.75, (1., .93, .82), 26); licht("kante", (-r0[0] * .8, .75, .35), .55, (.55, .70, 1.), 30); print("Sonne", [round(x, 2) for x in r0])
m = bpy.data.materials.new("wolke"); b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (.93, .94, .965, 1); b.inputs["Roughness"].default_value = .42; b.inputs["Subsurface Weight"].default_value = .35; b.inputs["Subsurface Radius"].default_value = (.32, .34, .40); b.inputs["Subsurface Scale"].default_value = .6; b.inputs["Coat Weight"].default_value = .18; b.inputs["Coat Roughness"].default_value = .22
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam; cam.data.type = "ORTHO"; cam.location = (0, -20, 0); cam.rotation_euler = (math.pi / 2, 0, 0)
def ball(o, r, maler=(1, 1, 1)): bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1, location=o); q = bpy.context.object; q.scale = [r * v for v in maler]; return q
def rechne(name, teile, br, ho, glatt):
    t = time.time(); [o.select_set(o in teile) for o in sc.objects]; bpy.context.view_layer.objects.active = teile[0]; bpy.ops.object.join() if len(teile) > 1 else None; o = bpy.context.object; bpy.ops.object.transform_apply(location=True, rotation=True, scale=True); o.data.materials.clear(); o.data.materials.append(m)
    if glatt: k = o.modifiers.new("r", "REMESH"); k.mode = "VOXEL"; k.voxel_size = .032; k.use_smooth_shade = True; g = o.modifiers.new("g", "SMOOTH"); g.factor, g.iterations = .5, glatt
    else: [setattr(p, "use_smooth", True) for p in o.data.polygons]; k = o.modifiers.new("s", "SUBSURF"); k.render_levels = 2
    cam.data.ortho_scale = max(br, ho) + 2 * RAND; sc.render.resolution_x = round(px * (br + 2 * RAND) / (3.6 + 2 * RAND)); sc.render.resolution_y = round(px * (ho + 2 * RAND) / (3.6 + 2 * RAND)); sc.render.filepath = os.path.join(Z, name + ".png"); bpy.ops.render.render(write_still=True); bpy.data.objects.remove(o); print("%s %.0f s" % (name, time.time() - t), flush=True)
for i, (br, ho, zahl) in enumerate(FORMEN):
    if nur and str(i) not in nur: continue
    z = random.Random(zahl); n = z.choice((10, 11)); w0 = z.random() * 6.28; teile = [ball((0, .12, 0), 1, (br * .425, .98, ho * .41))]      # glatter Bauch für die Schrift, ringsum kleine Wölbungen
    for j in range(n):
        a = w0 + 6.283 * (j + z.uniform(-.18, .18)) / n; r = z.uniform(.42, .60) * (1.08 if abs(math.sin(a)) > .6 else .96); teile.append(ball((math.cos(a) * (br / 2 - r), z.uniform(.02, .16), math.sin(a) * (ho / 2 - r)), r))
    rechne(f"form{i}", teile, br, ho, 16)
if not nur or "kugel" in nur: rechne("kugel", [ball((0, 0, 0), .5)], 1., 1., 0)
