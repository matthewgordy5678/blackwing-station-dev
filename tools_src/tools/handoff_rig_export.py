"""handoff_rig_export.py - runs INSIDE background Blender (blender -b --python this -- <jobs.json>).

Called by tools/handoff_standard.py (rigs step). For every job {"key", "blend", "out_dir"} it opens the rigged
.blend (LEGO figure weighted on our 117-bone BO3 player rig, made by tools/lego_fit.py), exports it as glTF 2.0
(separate .gltf + .bin + textures) WITH the skeleton and skin, no animation, and writes <key>.rig.json beside it:
bone count + names, mesh vertex/triangle counts, vertex-group count, max bone influences per vertex, images, height.

Axis: exported with export_yup = False, so the vertex data stays in the source frame (inches, Z up, faces +X);
handoff_standard.py then wraps the scene in one "cod_to_gltf" node (scale 0.0254, Z-up -> Y-up) so viewers show it
the right way up. A loader that wants raw game units reads the mesh data and skips that one node.

Offline only: reads .blend files, writes files under the given out_dir. Never touches a game or Kronos.
"""
import json
import os
import sys
import traceback

import bpy

BO3_BONE_LIMIT = 384


def gltf_kwargs(**wanted):
    """keep only the options this Blender's glTF exporter knows (names change between versions)"""
    props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    return {k: v for k, v in wanted.items() if k in props}


def mesh_stats(obj, deps):
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        tris = len(me.loop_triangles)
        verts = len(me.vertices)
        infl = 0
        unweighted = 0
        for v in me.vertices:
            n = sum(1 for g in v.groups if g.weight > 1e-6)
            infl = max(infl, n)
            unweighted += n == 0
    finally:
        ev.to_mesh_clear()
    return verts, tris, infl, unweighted


def run_job(job):
    bpy.ops.wm.open_mainfile(filepath=job["blend"], load_ui=False)
    out_dir = job["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    key = job["key"]
    deps = bpy.context.evaluated_depsgraph_get()
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    skinned = [o for o in meshes if any(m.type == "ARMATURE" for m in o.modifiers)]
    rec = {"key": key, "blend": job["blend"], "armatures": [], "meshes": [], "images": [], "warnings": []}
    for a in arms:
        rec["armatures"].append({"name": a.name, "bones": len(a.data.bones),
                                 "bone_names": [b.name for b in a.data.bones],
                                 "root_bones": [b.name for b in a.data.bones if b.parent is None]})
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for o in meshes:
        verts, tris, infl, unweighted = mesh_stats(o, deps)
        for c in o.bound_box:
            w = o.matrix_world @ __import__("mathutils").Vector(c)
            for k in range(3):
                lo[k] = min(lo[k], w[k])
                hi[k] = max(hi[k], w[k])
        rec["meshes"].append({"name": o.name, "verts": verts, "tris": tris, "vertex_groups": len(o.vertex_groups),
                              "max_influences": infl, "unweighted_verts": unweighted,
                              "skinned": o in skinned, "parent": o.parent.name if o.parent else None,
                              "materials": [m.name for m in o.data.materials if m]})
    for im in bpy.data.images:
        if im.source == "FILE":
            rec["images"].append({"name": im.name, "file": bpy.path.abspath(im.filepath), "size": list(im.size)})
    rec["bounds"] = {"mins": [round(v, 3) for v in lo], "maxs": [round(v, 3) for v in hi]} if meshes else None
    rec["height"] = round(hi[2] - lo[2], 3) if meshes else None
    rec["bones"] = max((a["bones"] for a in rec["armatures"]), default=0)
    rec["bo3_bone_limit"] = BO3_BONE_LIMIT
    rec["within_bo3_bone_limit"] = rec["bones"] <= BO3_BONE_LIMIT
    if not arms:
        rec["warnings"].append("no armature in the .blend (static figure)")
    if not skinned:
        rec["warnings"].append("no mesh has an Armature modifier (no skin)")
    gltf = os.path.join(out_dir, key + ".gltf")
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(**gltf_kwargs(
        filepath=gltf, export_format="GLTF_SEPARATE", export_yup=False, use_selection=False,
        export_skins=True, export_animations=False, export_morph=False, export_apply=False,
        export_texcoords=True, export_normals=True, export_materials="EXPORT", export_image_format="AUTO",
        export_extras=True, export_def_bones=False, export_all_influences=False, export_cameras=False,
        export_lights=False))
    rec["gltf"] = os.path.basename(gltf)
    with open(os.path.join(out_dir, key + ".rig.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)
    return rec


def main():
    jobs_path = sys.argv[sys.argv.index("--") + 1]
    with open(jobs_path, encoding="utf-8") as f:
        jobs = json.load(f)
    done = []
    for job in jobs:
        try:
            r = run_job(job)
            done.append({"key": job["key"], "ok": True, "bones": r["bones"]})
            print("RIG OK %s bones=%d" % (job["key"], r["bones"]), flush=True)
        except Exception as exc:  # keep going: one broken .blend must not stop the batch
            done.append({"key": job["key"], "ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})
            print("RIG FAIL %s %s" % (job["key"], exc), flush=True)
            traceback.print_exc()
    with open(os.path.splitext(jobs_path)[0] + "_result.json", "w", encoding="utf-8") as f:
        json.dump(done, f, indent=1)


if __name__ == "__main__":
    main()
