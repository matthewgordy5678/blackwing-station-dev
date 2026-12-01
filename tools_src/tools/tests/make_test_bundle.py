"""make_test_bundle.py - generate a tiny valid bw_model bundle for testing.

Writes <out>/bw_models/ in exactly the format model_convert.py writes
(index.json, textures/, <room>/mesh.json, material.json, collision.json,
lod0.bin, lod1.bin), with 2 small models:

  bw_test_cube   (room "cube")   - 2 materials, LOD0 4 tris / 8 verts,
                                    LOD1 2 tris / 8 verts (tris dropped,
                                    verts kept - a real LOD simplification
                                    would drop unused verts too), 1 collision box
  bw_test_wedge  (room "wedge")  - 1 material,  LOD0 4 tris / 5 verts,
                                    LOD1 2 tris / 5 verts, 1 collision box

Textures are real 64x64 PNGs written with only zlib/struct (no Pillow),
so the bundle also passes model_bundle_check.py's texture checks.
No .cast files are written on purpose: model_bundle_check.py only
*warns* about missing .cast files, so a valid bundle may still carry
those warnings - the test asserts bad == 0, not warn == 0.

make_broken_bundle() copies a valid bundle and breaks it in two ways
a real broken bundle would break: it deletes a referenced texture and
it lies about a LOD triangle count in mesh.json. Both must be reported
as bad problems by model_viewer_core.py check (exit 1).

  py -3.12 make_test_bundle.py <new_out_dir> [--broken <new_broken_dir>]

Both folders must not contain bw_models yet: this script never deletes anything.
The checked-in copy lives in tests\test_bundle\bw_models (cube, wedge).
"""
import json
import os
import shutil
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))


def write_png(path, rgb, size=64):
    """A solid-colour PNG, no Pillow needed."""
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def _surface_buf(surfaces):
    """surfaces: [{material, pos, uv, nrm, tris}] -> (lod_row_surfaces, views, buf).

    Layout mirrors model_convert.py: per surface, views in the order
    position, normal, tangent, uv0, index, each padded to a 4-byte
    boundary before the view, never after the last one.
    """
    buf = bytearray()
    views, rows = [], []
    for si, s in enumerate(surfaces):
        pos, uv, nrm, idx = s["pos"], s["uv"], s["nrm"], s["tris"]
        verts, tris = len(pos), len(idx)
        tan = [(0.0, 0.0, 1.0, 1.0)] * verts
        flat_idx = [i for tri in idx for i in tri]
        for attr, arr, fmt, comp in (
                ("position", pos, "f", 3), ("normal", nrm, "f", 3),
                ("tangent", tan, "f", 4), ("uv0", uv, "f", 2),
                ("index", flat_idx, "H", 1)):
            while len(buf) % 4:
                buf.append(0)
            if fmt == "f":
                b = struct.pack("<%df" % (len(arr) * comp),
                                *[v for tup in arr for v in tup])
            else:
                b = struct.pack("<%dH" % len(arr), *arr)
            views.append({"surface": si, "attr": attr, "offset": len(buf),
                          "bytes": len(b), "type": "f32" if fmt == "f" else "u16",
                          "components": comp})
            buf += b
        rows.append({"material": s["material"], "verts": verts, "tris": tris,
                     "index_type": "u16",
                     "uv_check": {"non_finite": 0, "zero_area_tris": 0,
                                  "range": [0.0, 1.0], "outside_pm16": 0,
                                  "uv_flattened": 0, "ok": True}})
    return rows, views, bytes(buf)


def _write_model(out_root, tex_dir, model, room, surfaces_by_lod, boxes, lo, hi, pivot):
    mdir = os.path.join(out_root, room)
    os.makedirs(mdir, exist_ok=True)
    lod_rows = []
    for li, surfaces in enumerate(surfaces_by_lod):
        rows, views, buf = _surface_buf(surfaces)
        bn = "lod%d.bin" % li
        with open(os.path.join(mdir, bn), "wb") as f:
            f.write(buf)
        lod_rows.append({"lod": li, "ratio": [1.0, 0.5][li],
                         "tris": sum(r["tris"] for r in rows),
                         "verts": sum(r["verts"] for r in rows),
                         "surfaces": rows, "buffer": bn, "views": views,
                         "switch_distance": 0.0 if li == 0 else 32.0})
    import math
    radius = round(math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))) / 2.0, 2)
    mesh = {"format": "bw_model", "version": 1, "name": model, "room": room,
            "level": 0, "units": "inches (1 BO7 unit)", "up": "z",
            "handedness": "right", "uv": "v = 0 at the bottom (OBJ)",
            "pivot_world_bo7": [round(float(v), 3) for v in pivot],
            "placement": {"origin": [round(float(v), 3) for v in pivot],
                          "angles": [0, 0, 0], "scale": 1.0,
                          "note": "synthetic test model"},
            "bounds_model": {"lo": [round(float(v), 2) for v in lo],
                             "hi": [round(float(v), 2) for v in hi],
                             "radius": radius},
            "source_transform": None,
            "limits": {"max_surface_verts": 32000, "max_surface_tris": 32000},
            "lods": lod_rows}
    with open(os.path.join(mdir, "mesh.json"), "w", encoding="utf-8") as f:
        json.dump(mesh, f, indent=1)
    mats = []
    for name in sorted({s["material"] for surfaces in surfaces_by_lod for s in surfaces}):
        mats.append({"name": name,
                     "textures": {
                         "colour": {"png": "textures/%s_col.png" % name, "size": [64, 64],
                                    "srgb": True, "alpha": False, "semantic": "0x47 albedo"},
                         "nog": {"png": "textures/%s_nog.png" % name, "size": [64, 64],
                                 "srgb": False, "semantic": "0x48 normal/occlusion/gloss"}},
                     "notes": ["synthetic test material"], "alpha": "opaque",
                     "source": {"colour_map": "%s.png" % name, "normal_map": None}})
    with open(os.path.join(mdir, "material.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "bw_material", "version": 1, "model": model,
                   "materials": mats}, f, indent=1)
    with open(os.path.join(mdir, "collision.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "bw_collision", "version": 1, "model": model,
                   "space": "model (same as mesh.json)", "kind": "aabb_boxes",
                   "voxel": 32, "voxels": len(boxes), "boxes": len(boxes),
                   "box_layout": "x0 y0 z0 x1 y1 z1",
                   "data": [[round(float(v), 1) for v in b] for b in boxes]}, f, indent=1)
    return {"model": model, "room": room,
            "lods": [(r["tris"], r["verts"]) for r in lod_rows],
            "surfaces": len(lod_rows[0]["surfaces"]), "materials": len(mats),
            "collision_boxes": len(boxes), "uv_problems": 0}


def _quad(material, corners, uv_corners=None):
    """One quad (2 tris) as a surface dict. corners: 4 (x,y,z) tuples."""
    uv = uv_corners or [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    return {"material": material, "pos": list(corners), "uv": list(uv),
            "nrm": [(0.0, 0.0, 1.0)] * 4, "tris": [(0, 1, 2), (0, 2, 3)]}


def make_bundle(out_dir):
    """Create <out_dir>/bw_models/ and return its path."""
    root = os.path.join(out_dir, "bw_models")
    if os.path.exists(root):          # never delete anything: the caller gives a new (temp) folder
        raise FileExistsError("already exists, pick a new folder: %s" % root)
    tex_dir = os.path.join(root, "textures")
    os.makedirs(tex_dir, exist_ok=True)
    for name, rgb in (("iron", (150, 150, 160)), ("wood", (150, 110, 70))):
        write_png(os.path.join(tex_dir, "%s_col.png" % name), rgb)
        write_png(os.path.join(tex_dir, "%s_nog.png" % name), (64, 128, 255))

    cube_lod0 = [
        _quad("iron", [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]),
        _quad("wood", [(0, 0, 0), (10, 0, 0), (10, 0, 10), (0, 0, 10)],
              uv_corners=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]),
    ]
    cube_lod1 = []
    for s in cube_lod0:
        s1 = dict(s)
        s1["tris"] = [s["tris"][0]]
        cube_lod1.append(s1)
    wedge_lod0 = [{"material": "iron",
                   "pos": [(0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0), (10, 10, 15)],
                   "uv": [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.5, 0.5)],
                   "nrm": [(0.0, 0.0, 1.0)] * 5,
                   "tris": [(0, 1, 2), (0, 2, 3), (0, 1, 4), (1, 2, 4)]}]
    wedge_lod1 = [dict(wedge_lod0[0], tris=[(0, 1, 2), (0, 2, 3)])]

    rows = [
        _write_model(root, tex_dir, "bw_test_cube", "cube", [cube_lod0, cube_lod1],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, tex_dir, "bw_test_wedge", "wedge", [wedge_lod0, wedge_lod1],
                     [[0, 0, 0, 20, 20, 15]], (0, 0, 0), (20, 20, 15), (10, 10, 0)),
    ]
    size = sum(os.path.getsize(os.path.join(dp, fn))
               for dp, _d, fs in os.walk(root) for fn in fs)
    idx = {"format": "bw_model_index", "version": 1, "made": "test bundle",
           "bundle": "synthetic", "lod_ratios": [1.0, 0.5], "models": rows,
           "totals": {"models": len(rows),
                      "tris_per_lod": [sum(r["lods"][i][0] for r in rows) for i in range(2)],
                      "bytes": size, "textures": 4},
           "runtime": "offline data only - not loaded by BO7"}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
    return root


def make_broken_bundle(src_root, dst_dir):
    """Copy a valid bundle and break it: delete a referenced texture and
    lie about a LOD triangle count in mesh.json."""
    root = os.path.join(dst_dir, "bw_models")
    if os.path.exists(root):          # never delete anything: the caller gives a new (temp) folder
        raise FileExistsError("already exists, pick a new folder: %s" % root)
    shutil.copytree(src_root, root)
    os.remove(os.path.join(root, "textures", "iron_col.png"))
    mesh_path = os.path.join(root, "cube", "mesh.json")
    with open(mesh_path, encoding="utf-8") as f:
        mesh = json.load(f)
    mesh["lods"][0]["tris"] = 999
    mesh["lods"][0]["surfaces"][0]["tris"] = 999
    with open(mesh_path, "w", encoding="utf-8") as f:
        json.dump(mesh, f, indent=1)
    return root


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--broken", default=None)
    a = ap.parse_args()
    root = make_bundle(a.out)
    print("wrote %s" % root)
    if a.broken:
        print("wrote broken %s" % make_broken_bundle(root, a.broken))
