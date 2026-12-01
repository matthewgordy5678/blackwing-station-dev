"""make_test_bundles.py - generate synthetic bw_model bundles for testing.

Adapted from the Model Viewer's tests/make_test_bundle.py (same layout,
same writer rules as model_convert.py: per-surface views in the order
position, normal, tangent, uv0, index, each padded to a 4-byte boundary
before the view, never after the last one). Textures are real 64x64 PNGs
written with only zlib/struct (no Pillow), so the bundles also pass
model_bundle_check.py's texture checks.

Bundles built by make_body_bundles(<out>/):
  bw_models/
    index.json, textures/
    model_anakin    valid body for hero idx 10 (ANAKIN SKYWALKER,
                    bo3_id model_anakin): LOD0 4 tris / LOD1 2 tris,
                    2 materials, 1 collision box
    dempsey         valid body for hero idx 1, LOD0 ONLY (no LOD1-3):
                    still READY, the missing LODs are named
    model_nikolai   BROKEN: a referenced texture deleted
    model_richtofen BROKEN: mesh.json lies about the LOD0 tri count (999)
    no_collision    valid body, no collision.json: still READY
                    (folder name matches no hero; used via --registry)
    model_nomesh    folder with material.json but NO mesh.json: the
                    resolver reports not_a_model_folder for it
                    (folder name contains bo3_id "model_nomesh", a
                    synthetic hero's bo3_id - see make_synth_roster)
    model_ambiguous folder matching TWO synthetic heroes (same bo3_id):
                    the generator must report it, never guess
    orphan_body     a valid folder matching no hero at all

make_no_index_bundle(<out>/) builds a bw_models dir with one valid body
folder and NO index.json (inline checks only, no bundle_check row).

make_obj(path) writes a tiny valid OBJ (one quad, 2 tris).

  python3 make_test_bundles.py <out_dir>
"""
import json
import math
import os
import shutil
import struct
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


def _write_model(out_root, model, room, surfaces_by_lod, boxes, lo, hi, pivot,
                 with_collision=True, with_material=True):
    mdir = os.path.join(out_root, room)
    os.makedirs(mdir, exist_ok=True)
    lod_rows = []
    for li, surfaces in enumerate(surfaces_by_lod):
        rows, views, buf = _surface_buf(surfaces)
        bn = "lod%d.bin" % li
        with open(os.path.join(mdir, bn), "wb") as f:
            f.write(buf)
        lod_rows.append({"lod": li, "ratio": [1.0, 0.5, 0.25, 0.1][li],
                         "tris": sum(r["tris"] for r in rows),
                         "verts": sum(r["verts"] for r in rows),
                         "surfaces": rows, "buffer": bn, "views": views,
                         "switch_distance": 0.0 if li == 0 else 32.0})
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
    if with_material:
        with open(os.path.join(mdir, "material.json"), "w", encoding="utf-8") as f:
            json.dump({"format": "bw_material", "version": 1, "model": model,
                       "materials": mats}, f, indent=1)
    if with_collision:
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


def _body_lods(skin_mat="skin", cloth_mat="cloth"):
    lod0 = [_quad(skin_mat, [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]),
            _quad(cloth_mat, [(0, 0, 0), (10, 0, 0), (10, 0, 10), (0, 0, 10)])]
    lod1 = []
    for s in lod0:
        s1 = dict(s)
        s1["tris"] = [s["tris"][0]]
        lod1.append(s1)
    return lod0, lod1


def _write_index(root, rows, n_textures):
    size = sum(os.path.getsize(os.path.join(dp, fn))
               for dp, _d, fs in os.walk(root) for fn in fs)
    n_lods = max((len(r["lods"]) for r in rows), default=0)
    idx = {"format": "bw_model_index", "version": 1, "made": "test bundle",
           "bundle": "synthetic", "lod_ratios": [1.0, 0.5], "models": rows,
           "totals": {"models": len(rows),
                      "tris_per_lod": [sum(r["lods"][i][0] for r in rows
                                           if i < len(r["lods"]))
                                       for i in range(n_lods)],
                      "bytes": size, "textures": n_textures},
           "runtime": "offline data only - not loaded by BO7"}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)


def make_body_bundles(out_dir):
    """Create <out_dir>/bw_models/ with the body bundles above and
    return its path."""
    root = os.path.join(out_dir, "bw_models")
    if os.path.isdir(root):
        shutil.rmtree(root)
    tex_dir = os.path.join(root, "textures")
    os.makedirs(tex_dir, exist_ok=True)
    # Each bundle gets its own material/texture names, so breaking one
    # bundle (deleting its texture) cannot break the others.
    mats = {"a": ("skin_a", "cloth_a", (200, 170, 140), (80, 90, 140)),
            "d": ("skin_d", "cloth_d", (190, 160, 130), (70, 80, 130)),
            "n": ("skin_n", "cloth_n", (180, 150, 120), (60, 70, 120)),
            "r": ("skin_r", "cloth_r", (170, 140, 110), (50, 60, 110)),
            "c": ("skin_c", "cloth_c", (160, 130, 100), (40, 50, 100)),
            "o": ("skin_o", "cloth_o", (150, 120, 90), (30, 40, 90)),
            "m": ("skin_m", "cloth_m", (140, 110, 80), (20, 30, 80))}
    for skin, cloth, srgb, crgb in mats.values():
        write_png(os.path.join(tex_dir, "%s_col.png" % skin), srgb)
        write_png(os.path.join(tex_dir, "%s_nog.png" % skin), (64, 128, 255))
        write_png(os.path.join(tex_dir, "%s_col.png" % cloth), crgb)
        write_png(os.path.join(tex_dir, "%s_nog.png" % cloth), (64, 128, 255))
    lod0_a, lod1_a = _body_lods("skin_a", "cloth_a")
    lod0_d, _ = _body_lods("skin_d", "cloth_d")
    lod0_n, lod1_n = _body_lods("skin_n", "cloth_n")
    lod0_r, lod1_r = _body_lods("skin_r", "cloth_r")
    lod0_c, lod1_c = _body_lods("skin_c", "cloth_c")
    lod0_o, lod1_o = _body_lods("skin_o", "cloth_o")
    lod0_m, lod1_m = _body_lods("skin_m", "cloth_m")
    rows = [
        _write_model(root, "bw_body_model_anakin", "model_anakin", [lod0_a, lod1_a],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, "bw_body_dempsey", "dempsey", [lod0_d],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, "bw_body_model_nikolai", "model_nikolai", [lod0_n, lod1_n],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, "bw_body_model_richtofen", "model_richtofen", [lod0_r, lod1_r],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, "bw_body_no_collision", "no_collision", [lod0_c, lod1_c],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0),
                     with_collision=False),
        _write_model(root, "bw_body_orphan", "orphan_body", [lod0_o, lod1_o],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
        _write_model(root, "bw_body_model_ambiguous", "model_ambiguous", [lod0_m, lod1_m],
                     [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0)),
    ]
    # model_nikolai: BROKEN - delete a referenced texture (only its own).
    os.remove(os.path.join(tex_dir, "skin_n_col.png"))
    # model_richtofen: BROKEN - mesh.json lies about the LOD0 tri count.
    mesh_path = os.path.join(root, "model_richtofen", "mesh.json")
    mesh = json.load(open(mesh_path, encoding="utf-8"))
    mesh["lods"][0]["tris"] = 999
    mesh["lods"][0]["surfaces"][0]["tris"] = 999
    with open(mesh_path, "w", encoding="utf-8") as f:
        json.dump(mesh, f, indent=1)
    # model_nomesh: material.json but NO mesh.json (resolver: not_a_model_folder).
    nomesh = os.path.join(root, "model_nomesh")
    os.makedirs(nomesh, exist_ok=True)
    with open(os.path.join(nomesh, "material.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "bw_material", "version": 1, "model": "bw_body_nomesh",
                   "materials": [{"name": "skin_a",
                                  "textures": {"colour": {"png": "textures/skin_a_col.png",
                                                          "size": [64, 64]},
                                               "nog": {"png": "textures/skin_a_nog.png",
                                                       "size": [64, 64]}}}]}, f, indent=1)
    _write_index(root, rows, 27)  # 7 bundles x 4 textures, minus skin_n_col.png
    return root


def make_no_index_bundle(out_dir):
    """A bw_models dir with one valid body folder and NO index.json."""
    root = os.path.join(out_dir, "bw_models")
    if os.path.isdir(root):
        shutil.rmtree(root)
    tex_dir = os.path.join(root, "textures")
    os.makedirs(tex_dir, exist_ok=True)
    for name, rgb in (("skin", (200, 170, 140)), ("cloth", (80, 90, 140))):
        write_png(os.path.join(tex_dir, "%s_col.png" % name), rgb)
        write_png(os.path.join(tex_dir, "%s_nog.png" % name), (64, 128, 255))
    lod0, lod1 = _body_lods()
    _write_model(root, "bw_body_model_anakin", "model_anakin", [lod0, lod1],
                 [[0, 0, 0, 10, 10, 10]], (0, 0, 0), (10, 10, 10), (5, 5, 0))
    return root


def make_obj(path):
    """A tiny valid OBJ: one quad, 2 triangles, 4 verts."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("o bw_body_obj\n")
        for v in ((0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)):
            f.write("v %s %s %s\n" % v)
        for v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            f.write("vt %s %s\n" % v)
        f.write("f 1/1 2/2 3/3\nf 1/1 3/3 4/4\n")
    return path


def make_synth_roster():
    """A small synthetic characters.json dict for generator tests.

    idx 0 is the RANDOM row (skipped by the loader). The twins share
    one bo3_id, so the model_ambiguous folder matches both and the
    generator must report it, never guess. The bo3_body hero exercises
    the by_bo3_body registry section.
    """
    return {"about": "synthetic",
            "heroes": [
                {"idx": 0, "row": {"idx": 0, "name": "RANDOM"},
                 "body": None, "body_score": "", "bo3_id": None},
                {"idx": 1, "row": {"idx": 1, "name": "TWIN ONE"},
                 "body": "c_x", "body_score": "80", "bo3_id": "model_ambiguous"},
                {"idx": 2, "row": {"idx": 2, "name": "TWIN TWO"},
                 "body": "c_x", "body_score": "80", "bo3_id": "model_ambiguous"},
                {"idx": 3, "row": {"idx": 3, "name": "BODY HERO"},
                 "body": "c_x", "body_score": "80", "bo3_id": "model_bodyhero",
                 "bo3_body": "bodyhero_body_model"},
                {"idx": 4, "row": {"idx": 4, "name": "NOMESH HERO"},
                 "body": "c_x", "body_score": "80", "bo3_id": "model_nomesh"},
                {"idx": 5, "row": {"idx": 5, "name": "ORPHAN HERO"},
                 "body": "c_x", "body_score": "80", "bo3_id": "orphan_body"},
                {"idx": 6, "row": {"idx": 6, "name": "NO COLLISION HERO"},
                 "body": "c_x", "body_score": "80", "bo3_id": "model_nocoll",
                 "bo3_body": "bw_body_no_collision"},
            ]}


if __name__ == "__main__":
    import sys
    root = make_body_bundles(sys.argv[1])
    print("wrote %s" % root)
