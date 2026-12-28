"""Formt die 3D-Zahlen (0–9 , . € − %) in Blender und schreibt ihre Netze für den schnellen Renderer gl.py. Nur nötig, wenn Schrift oder Form anders werden sollen.
  <bpy-python> ziffern.py [schriftdatei]      -> tools/film/netze_ziffern.npz   (Schlüssel z0/ziffer … zeuro/ziffer; Höhe einer Ziffer = 1, Mitte = Ursprung, Vorderseite nach -Y)"""
import os, sys, math, numpy as np, bpy
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D); import iphone
font = bpy.data.fonts.load(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/opentype/inter/InterDisplay-ExtraBold.otf"); aus = {}; bpy.ops.wm.read_factory_settings(use_empty=True); font = bpy.data.fonts.load(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/opentype/inter/InterDisplay-ExtraBold.otf")
def netz(txt, name, mitte_z=None):
    c = bpy.data.curves.new(name, "FONT"); c.font = font; c.body = txt; c.size = 1 / .727; c.align_x = "LEFT"; c.resolution_u = 14; c.extrude = .095; c.bevel_depth = .030; c.bevel_resolution = 4; c.offset = -.012
    o = bpy.data.objects.new(name, c); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o)
    me.shade_smooth(); me.set_sharp_from_angle(angle=math.radians(34)); me.calc_loop_triangles(); v = np.array([tuple(q.co) for q in me.vertices]); n = np.array([tuple(q.vector) for q in me.corner_normals]); li = np.array([q.vertex_index for q in me.loops])
    v = np.stack([v[:, 0] - (v[:, 0].min() + v[:, 0].max()) / 2, -v[:, 2], v[:, 1] - .341], 1) / .707; n = np.stack([n[:, 0], -n[:, 2], n[:, 1]], 1)      # aufrecht stellen, Vorderseite zur Kamera
    t = np.array([list(t.loops) for t in me.loop_triangles]); aus[name + "/ziffer"] = np.hstack([v[li[t.ravel()]], n[t.ravel()], np.zeros((t.size, 2))]).astype(np.float32); print(name, len(t), "Dreiecke, Breite %.2f" % np.ptp(v[:, 0]), "Höhe %.2f bis %.2f" % (v[:, 2].min(), v[:, 2].max()))
for x in "0123456789": netz(x, "z" + x)
for x, n in ((",", "zkomma"), (".", "zpunkt"), ("€", "zeuro"), ("−", "zminus"), ("%", "zprozent")): netz(x, n)
np.savez_compressed(D + "/netze_ziffern.npz", **aus); print("ok", os.path.getsize(D + "/netze_ziffern.npz") // 1024, "kB")
