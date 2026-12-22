"""Schreibt die Dreiecksnetze (Handy, Logo-Kachel) aus Blender für den schnellen Renderer gl.py – nur nötig, wenn sich iphone.py ändert.
  <bpy-python> netz.py      -> tools/film/netze.npz"""
import os, sys, math, numpy as np, bpy
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D); import iphone
bpy.ops.wm.read_factory_settings(use_empty=True); aus = {}
def sammle(wurzel, name):
    bpy.context.view_layer.update(); teile = {}
    for o in [x for x in bpy.data.objects if x.type == "MESH" and x.parent is wurzel]:
        me = o.data; me.calc_loop_triangles(); M = np.array(o.matrix_world); R = np.linalg.inv(M[:3, :3]).T
        v = np.array([tuple(q.co) for q in me.vertices]) @ M[:3, :3].T + M[:3, 3]; n = np.array([tuple(q.vector) for q in me.corner_normals]) @ R.T; n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        uv = np.array([tuple(q.uv) for q in me.uv_layers.active.data]) if me.uv_layers.active else np.zeros((len(me.loops), 2)); li = np.array([q.vertex_index for q in me.loops])
        for t in me.loop_triangles: m = me.materials[t.material_index].name.replace("_gold", ""); teile.setdefault(m, []).append(np.hstack([v[li[list(t.loops)]], n[list(t.loops)], uv[list(t.loops)]]))
    for m, d in teile.items(): aus[f"{name}/{m}"] = np.concatenate(d).astype(np.float32); print(name, m, len(d), "Dreiecke")
front = iphone.mat("front", (0, 0, 0)); ph = iphone.baue("gold", "ph", front=front); sammle(ph, "handy")
g, tief = 5.6, .82; k = bpy.data.objects.new("logo", None); bpy.context.collection.objects.link(k); r = .2237 * g; seite = iphone.mat("kachel"); f = [(.13 * (1 - math.sin(math.radians(a))), .13 * (1 - math.cos(math.radians(a)))) for a in range(0, 91, 9)]
iphone.ringe("kachel", [(e, -tief / 2 + y) for e, y in f] + [(e, tief / 2 - y) for e, y in reversed(f)], seite, k, (False, True), g, g, r)
me = iphone.bmesh.new(); vs = [me.verts.new((x, -tief / 2, z)) for x, z in iphone.umriss(g - .26, g - .26, r - .13)]; fl = me.faces.new(vs); uv = me.loops.layers.uv.new("uv")
for l in fl.loops: l[uv].uv = (l.vert.co.x / g + .5, l.vert.co.z / g + .5)
o = iphone._obj("icon", me, iphone.mat("icon"), k, False)
if o.data.polygons[0].normal.y > 0: o.data.flip_normals()
sammle(k, "logo"); np.savez_compressed(D + "/netze.npz", **aus); print("ok", os.path.getsize(D + "/netze.npz") // 1024, "kB")
