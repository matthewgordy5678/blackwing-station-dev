# blender_lookalike_room.py - Blender (background) side of lookalike.py preview3d (12-01). LOCAL PREVIEWS ONLY.
# usage: blender -b --factory-startup -P blender_lookalike_room.py -- <scene.json>
# scene.json (written by lookalike.preview3d): bo3_obj, mat_tex {material: colour map}, mat_rgb, pieces [{name, obj|None,
# pos (BO7 world), yaw, scale, lo, hi, rgb, kind}], bounds [x0, y0, x1, y1, floor, ceiling] (BO7 world), res, out.
# Renders <out>_inside_bo3.png + <out>_bo3.png (cutaway 3/4) with the original room, then the same two cameras with the
# BO7 pieces: <out>_inside_bo7.png + <out>_bo7.png. Same camera, lights and ground for both.
import json
import math
import os
import sys

import bmesh
import bpy
import mathutils

argv = sys.argv[sys.argv.index("--") + 1:]
S = json.load(open(argv[0], encoding="utf-8"))
x0, y0, x1, y1, fz, cz = S["bounds"]
ctr = mathutils.Vector(((x0 + x1) / 2, (y0 + y1) / 2, fz))
W, D = x1 - x0, y1 - y0
CUT = fz + 230.0                       # cutaway: everything above this goes for the 3/4 view (roofs hide the room)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
eng = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
sc.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in eng else ("BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in eng else eng[0])
sc.render.resolution_x, sc.render.resolution_y = S.get("res", [960, 600])
sc.render.film_transparent = False
try:
    sc.view_settings.view_transform = "Standard"
except Exception:  # noqa: BLE001
    pass
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.55, 0.62, 0.72, 1); bg.inputs[1].default_value = 0.9
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3.0
sun.rotation_euler = (math.radians(45), math.radians(12), math.radians(35)); sc.collection.objects.link(sun)
lamp = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", "POINT"))
lamp.data.energy = 1.2e6; lamp.data.shadow_soft_size = 60
lamp.location = ctr + mathutils.Vector((0, 0, 170)); sc.collection.objects.link(lamp)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.clip_start = 2; cam.data.clip_end = max(W, D) * 30

# neutral ground (the host's own ground in BO7; under the BO3 room it only shows outside the room's own floor)
gm = bpy.data.meshes.new("ground")
gm.from_pydata([(x0 - 2000, y0 - 2000, fz - 2), (x1 + 2000, y0 - 2000, fz - 2), (x1 + 2000, y1 + 2000, fz - 2),
                (x0 - 2000, y1 + 2000, fz - 2)], [], [(0, 1, 2, 3)])
ground = bpy.data.objects.new("ground", gm); sc.collection.objects.link(ground)
gmat = bpy.data.materials.new("ground"); gmat.use_nodes = True
gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.30, 0.29, 0.27, 1)
gm.materials.append(gmat)


def look(frm, to, lens):
    cam.location = frm
    cam.rotation_euler = (to - frm).to_track_quat("-Z", "Z").to_euler()
    cam.data.lens = lens


def views():
    """[(suffix, from, to, lens)]: eye level inside along the long axis, then a cutaway 3/4 from the south-east"""
    eye = ctr.copy(); eye.z = fz + 64
    tgt = eye.copy()
    if W >= D:
        eye.x = x0 + W * 0.08; tgt.x = x1
    else:
        eye.y = y0 + D * 0.08; tgt.y = y1
    big = max(W, D)
    frm = ctr + mathutils.Vector((W * 0.45 + big * 0.1, -(D * 0.45 + big * 0.1), big * 0.55 + 250))
    return [("inside", eye, tgt, 16), ("", frm, ctr + mathutils.Vector((0, 0, 40)), 22)]


def cut(objs):
    for o in objs:
        if o.type != "MESH" or o.name == "ground":
            continue
        me = o.data
        if me.users > 1:
            o.data = me = me.copy()
        bm = bmesh.new(); bm.from_mesh(me)
        mw = o.matrix_world
        if any((mw @ v.co).z > CUT for v in bm.verts):      # slice at the cut height (walls stay, roofs go)
            inv = mw.inverted()
            co = inv @ mathutils.Vector((0, 0, CUT))
            no = (inv.to_3x3().transposed().inverted() @ mathutils.Vector((0, 0, 1))).normalized()
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=0.01, plane_co=co, plane_no=no,
                                   clear_outer=True)
            bm.to_mesh(me)
        bm.free()


def render(tag):
    for suf, frm, to, lens in views():
        if suf == "":
            cut([o for o in sc.objects])
        look(frm, to, lens)
        sc.render.filepath = "%s_%s%s.png" % (S["out"], (suf + "_") if suf else "", tag)
        bpy.ops.render.render(write_still=True)
        print("wrote", sc.render.filepath)


def fix_materials(mats):
    for m in mats:
        m.use_backface_culling = False
        if not m.node_tree:
            continue
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf:
            continue
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.15
        bsdf.inputs["Roughness"].default_value = 0.85
        has = any(n.type == "TEX_IMAGE" and n.image for n in nt.nodes)
        base = m.name.split(".")[0]
        if not has and S.get("mat_tex", {}).get(base) and os.path.isfile(S["mat_tex"][base]):
            tx = nt.nodes.new("ShaderNodeTexImage"); tx.image = bpy.data.images.load(S["mat_tex"][base])
            nt.links.new(tx.outputs["Color"], bsdf.inputs["Base Color"])
        elif not has and S.get("mat_rgb", {}).get(base):
            r, g, b = S["mat_rgb"][base]
            bsdf.inputs["Base Color"].default_value = ((r / 255.0) ** 2.2, (g / 255.0) ** 2.2, (b / 255.0) ** 2.2, 1)


# ---- A: the original BO3 room
before = set(sc.objects)
if S.get("bo3_obj") and os.path.isfile(S["bo3_obj"]):
    bpy.ops.wm.obj_import(filepath=S["bo3_obj"], forward_axis="Y", up_axis="Z")
    fix_materials(bpy.data.materials)
render("bo3")
for o in list(sc.objects):
    if o not in before:
        bpy.data.objects.remove(o, do_unlink=True)
# the cut changed the ground? (no: the ground is skipped)

# ---- B: the BO7 look-alike pieces
tmpl, flat = {}, {}
for p in S["pieces"]:
    n = p["name"]
    if n in tmpl:
        continue
    if p.get("obj") and os.path.isfile(p["obj"]):
        pre = set(sc.objects)
        bpy.ops.wm.obj_import(filepath=p["obj"], forward_axis="Y", up_axis="Z")
        new = [o for o in sc.objects if o not in pre and o.type == "MESH"]
        if new:
            bpy.ops.object.select_all(action="DESELECT")
            for o in new:
                o.select_set(True)
            bpy.context.view_layer.objects.active = new[0]
            if len(new) > 1:
                bpy.ops.object.join()
            t = bpy.context.view_layer.objects.active
            t.location = (0, 0, -100000)
            tmpl[n] = t
            fix_materials(t.data.materials)
            continue
    lo, hi = p["lo"], p["hi"]
    me = bpy.data.meshes.new("box_" + n)
    vs = [(lo[0], lo[1], lo[2]), (hi[0], lo[1], lo[2]), (hi[0], hi[1], lo[2]), (lo[0], hi[1], lo[2]),
          (lo[0], lo[1], hi[2]), (hi[0], lo[1], hi[2]), (hi[0], hi[1], hi[2]), (lo[0], hi[1], hi[2])]
    me.from_pydata(vs, [], [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    mt = bpy.data.materials.new("flat_" + n); mt.use_nodes = True
    r, g, b = p["rgb"]
    mt.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = ((r / 255.0) ** 2.2, (g / 255.0) ** 2.2, (b / 255.0) ** 2.2, 1)
    me.materials.append(mt)
    t = bpy.data.objects.new("box_" + n, me); sc.collection.objects.link(t)
    t.location = (0, 0, -100000)
    tmpl[n] = t
for i, p in enumerate(S["pieces"]):
    t = tmpl[p["name"]]
    o = bpy.data.objects.new("%s_%d" % (p["name"], i), t.data)
    sc.collection.objects.link(o)
    o.location = p["pos"]
    o.rotation_euler = (0, 0, math.radians(p["yaw"]))
    s = float(p.get("scale", 1.0) or 1.0)
    o.scale = (s, s, s)
for t in tmpl.values():
    bpy.data.objects.remove(t, do_unlink=True)
render("bo7")
print("done")
