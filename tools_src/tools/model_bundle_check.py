r"""model_bundle_check.py - OFFLINE model package check for bw_model bundles.

Reads a model_convert.py output (<bundle>\bw_models\index.json + one folder per
model with mesh.json, material.json, collision.json, lod<N>.bin, *.cast) and
reports problems without touching the game, Kronos or any fastfile.

Checks:
  * index.json format/version and per-model rows
  * per model: mesh.json / material.json / collision.json presence + format
  * lod<N>.bin (+ .cast) files exist for every declared lod
  * bin sizes match the declared verts/tris per surface (f32x3 pos + f32x3 nrm
    + f32x4 tan + f32x2 uv0 + u16 index)
  * serialized LOD buffers decode cleanly and contain no collapsed UV triangles or non-finite UV vertices
  * material texture references (colour + nog) point at existing files
  * collision.json boxes count / layout matches index.json
  * placement / pivot / bounds sanity (finite numbers, non-degenerate bounds)
  * index.json totals (models / tris per lod / boxes) equal the per-model sums

Exit 0 = all OK (warnings tolerated). Exit 1 = at least one bad problem.

  model_bundle_check.py check <bw_models_dir_or_index.json> [--rooms r1,r2] [--quiet]
"""
import argparse
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# per-vertex byte layout written by model_convert.convert_room
VERTEX_ATTRS = (
    ("position", 3),   # f32
    ("normal", 3),     # f32
    ("tangent", 4),    # f32
    ("uv0", 2),        # f32
)
VERTEX_BYTES = sum(c * 4 for _, c in VERTEX_ATTRS)   # 48
INDEX_U16 = 2
INDEX_U32 = 4

MAX_SURF_VERTS = 32000
MAX_SURF_TRIS = 32000


def fatal(msg):
    print("FATAL: %s" % msg)
    sys.exit(2)


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s %s: %s" % (what, path, e)


def audit_serialized_uv(model_name, lod_index, mdir, lod, report):
    """Decode positions, UVs and indices from the written LOD buffer; don't trust uv_check metadata alone."""
    buffer_file = lod.get("buffer") or "lod%d.bin" % lod_index
    path = os.path.join(mdir, buffer_file)
    with open(path, "rb") as fh:
        data = fh.read()
    views = {}
    for view in lod.get("views") or []:
        if not isinstance(view, dict):
            continue
        key = (view.get("surface"), view.get("attr"))
        if key in views:
            raise ValueError("duplicate buffer view %r" % (key,))
        views[key] = view

    audit = report.setdefault("uv_audit", {"surfaces": 0, "triangles": 0, "collapsed_uv_triangles": 0,
                                              "nonfinite_uv_vertices": 0, "invalid_indices": 0, "incomplete": 0})
    for surface_index, surface in enumerate(lod.get("surfaces") or []):
        verts = int(surface.get("verts") or 0)
        tris = int(surface.get("tris") or 0)

        def read_view(attr, components, code, count):
            view = views.get((surface_index, attr))
            if view is None:
                raise ValueError("missing %s view" % attr)
            item_size = struct.calcsize("<" + code)
            expected = count * components * item_size
            if view.get("components") != components or view.get("bytes") != expected:
                raise ValueError("%s view size/components mismatch" % attr)
            offset = view.get("offset")
            if not isinstance(offset, int) or offset < 0 or offset + expected > len(data):
                raise ValueError("%s view runs outside buffer" % attr)
            fmt = "<" + code * components
            return list(struct.iter_unpack(fmt, data[offset:offset + expected]))

        try:
            positions = read_view("position", 3, "f", verts)
            uvs = read_view("uv0", 2, "f", verts)
            index_code = {"u16": "H", "u32": "I"}.get(surface.get("index_type"))
            if not index_code:
                raise ValueError("unknown index type %r" % surface.get("index_type"))
            indices = read_view("index", 1, index_code, tris * 3)
        except (ValueError, struct.error) as exc:
            audit["incomplete"] += 1
            report["warn"].append("model %s: LOD%d surface %d serialized UV audit incomplete: %s" % (
                model_name, lod_index, surface_index, exc))
            continue

        uv_bad = sum(1 for uv in uvs if not all(math.isfinite(v) for v in uv))
        pos_bad = sum(1 for pos in positions if not all(math.isfinite(v) for v in pos))
        invalid_indices = sum(1 for (idx,) in indices if idx >= verts)
        if pos_bad or invalid_indices:
            report["warn"].append("model %s: LOD%d surface %d has %d non-finite positions and %d out-of-range indices" % (
                model_name, lod_index, surface_index, pos_bad, invalid_indices))

        collapsed = 0
        for i in range(0, len(indices), 3):
            tri = [indices[i][0], indices[i + 1][0], indices[i + 2][0]]
            if any(idx >= verts for idx in tri):
                continue
            p0, p1, p2 = (positions[idx] for idx in tri)
            u0, u1, u2 = (uvs[idx] for idx in tri)
            if not all(math.isfinite(v) for p in (p0, p1, p2) for v in p):
                continue
            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
            cross = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2],
                     e1[0] * e2[1] - e1[1] * e2[0])
            area3 = math.sqrt(sum(v * v for v in cross)) * 0.5
            if not all(math.isfinite(v) for uv in (u0, u1, u2) for v in uv):
                continue
            a = (u1[0] - u0[0], u1[1] - u0[1])
            b = (u2[0] - u0[0], u2[1] - u0[1])
            area2 = abs(a[0] * b[1] - a[1] * b[0]) * 0.5
            if area3 > 1e-6 and area2 < 1e-10:
                collapsed += 1

        audit["surfaces"] += 1
        audit["triangles"] += tris
        audit["collapsed_uv_triangles"] += collapsed
        audit["nonfinite_uv_vertices"] += uv_bad
        audit["invalid_indices"] += invalid_indices
        if collapsed or uv_bad:
            report["warn"].append("model %s: LOD%d surface %d serialized data has %d collapsed UV triangles and %d non-finite UV vertices" % (
                model_name, lod_index, surface_index, collapsed, uv_bad))


def check_index(bw_models_dir, index_path, rooms, report):
    data, err = load_json(index_path, "index")
    if err:
        report["bad"].append("index: " + err)
        return
    if not isinstance(data, dict):
        report["bad"].append("index: not a JSON object")
        return
    fmt = data.get("format")
    ver = data.get("version")
    if fmt != "bw_model_index":
        report["bad"].append("index: format is %r, expected 'bw_model_index'" % fmt)
    if ver != 1:
        report["bad"].append("index: version is %r, expected 1" % ver)

    models = data.get("models")
    if not isinstance(models, list):
        report["bad"].append("index: 'models' is not a list")
        return

    totals_tris = [0] * len(data.get("lod_ratios") or [])
    totals_boxes = 0
    n_total = 0
    n_ok = 0
    n_bad = 0

    for row in models:
        if not isinstance(row, dict):
            report["bad"].append("index: model row is not an object")
            n_bad += 1
            continue
        room = row.get("room")
        if rooms and room not in rooms:
            continue
        model_name = row.get("model") or room or "?"
        mdir = os.path.join(bw_models_dir, room)
        if not os.path.isdir(mdir):
            report["bad"].append("model %s (%s): folder missing (%s)" % (model_name, room, mdir))
            n_bad += 1
            continue

        n_total += 1
        if check_model(model_name, room, mdir, bw_models_dir, row, report) == 0:
            n_ok += 1
        else:
            n_bad += 1

        for li, (tris, _verts) in enumerate(row.get("lods") or []):
            if li < len(totals_tris):
                totals_tris[li] += int(tris)
        totals_boxes += int(row.get("collision_boxes") or 0)

    # cross-check index totals
    idx_totals = data.get("totals") or {}
    exp_models = len([r for r in models if (not rooms or r.get("room") in rooms) and isinstance(r, dict)])
    if idx_totals.get("models") not in (None, exp_models):
        report["warn"].append("index totals.models is %s, per-model count %d" % (idx_totals.get("models"), exp_models))
    idx_tris = idx_totals.get("tris_per_lod") or []
    for li, got in enumerate(totals_tris):
        want = idx_tris[li] if li < len(idx_tris) else None
        if want is not None and int(want) != got:
            report["warn"].append("index totals.tris_per_lod[%d] is %s, per-model sum %d" % (li, want, got))
    if idx_totals.get("boxes") not in (None, totals_boxes):
        report["warn"].append("index totals.boxes is %s, per-model sum %d" % (idx_totals.get("boxes"), totals_boxes))

    report["summary"] = {"models_total": n_total, "models_ok": n_ok, "models_bad": n_bad,
                         "totals_tris": totals_tris, "totals_boxes": totals_boxes}


def check_model(model_name, room, mdir, bw_models_dir, row, report):
    problems = 0

    # --- mesh.json ---
    mesh_path = os.path.join(mdir, "mesh.json")
    mesh, err = load_json(mesh_path, "mesh")
    if err:
        report["bad"].append("model %s (%s): %s" % (model_name, room, err))
        return 1
    if mesh is None:
        report["bad"].append("model %s (%s): mesh.json missing or unreadable" % (model_name, room))
        return 1
    if mesh.get("format") != "bw_model":
        report["bad"].append("model %s: mesh.json format %r" % (model_name, mesh.get("format")))
        problems += 1
    if mesh.get("version") != 1:
        report["bad"].append("model %s: mesh.json version %r" % (model_name, mesh.get("version")))
        problems += 1
    if mesh.get("name") != model_name:
        report["warn"].append("model %s: mesh name %r != row model %r" % (model_name, mesh.get("name"), model_name))
    if mesh.get("room") != room:
        report["warn"].append("model %s: mesh room %r != row room %r" % (model_name, mesh.get("room"), room))

    pivot = mesh.get("pivot_world_bo7")
    placement = mesh.get("placement") or {}
    origin = placement.get("origin")
    if isinstance(pivot, list) and isinstance(origin, list) and len(pivot) == 3 and len(origin) == 3:
        if not all(math.isfinite(float(v)) for v in pivot + origin):
            report["bad"].append("model %s: pivot/origin contains non-finite values" % model_name)
            problems += 1
        elif max(abs(float(pivot[i]) - float(origin[i])) for i in range(3)) > 0.01:
            report["warn"].append("model %s: pivot_world_bo7 != placement.origin" % model_name)
    else:
        report["bad"].append("model %s: pivot_world_bo7 or placement.origin missing/invalid" % model_name)
        problems += 1

    angles = placement.get("angles")
    scale = placement.get("scale")
    if angles is not None and (not isinstance(angles, list) or len(angles) != 3 or not all(math.isfinite(float(v)) for v in angles)):
        report["bad"].append("model %s: placement.angles invalid" % model_name)
        problems += 1
    if scale is not None and (not isinstance(scale, (int, float)) or not math.isfinite(float(scale)) or float(scale) <= 0):
        report["bad"].append("model %s: placement.scale invalid (%r)" % (model_name, scale))
        problems += 1

    bounds = mesh.get("bounds_model") or {}
    lo = bounds.get("lo"); hi = bounds.get("hi"); radius = bounds.get("radius")
    if isinstance(lo, list) and isinstance(hi, list) and len(lo) == 3 and len(hi) == 3:
        if not all(math.isfinite(float(v)) for v in lo + hi):
            report["bad"].append("model %s: bounds_model contains non-finite values" % model_name)
            problems += 1
        elif any(float(hi[i]) < float(lo[i]) for i in range(3)):
            report["bad"].append("model %s: bounds_model hi < lo on an axis" % model_name)
            problems += 1
    else:
        report["bad"].append("model %s: bounds_model missing/invalid" % model_name)
        problems += 1
    if radius is not None and (not isinstance(radius, (int, float)) or not math.isfinite(float(radius)) or float(radius) < 0):
        report["bad"].append("model %s: bounds_model.radius invalid (%r)" % (model_name, radius))
        problems += 1

    limits = mesh.get("limits") or {}
    if limits.get("max_surface_verts") != MAX_SURF_VERTS or limits.get("max_surface_tris") != MAX_SURF_TRIS:
        report["warn"].append("model %s: limits not %d/%d verts/tris" % (model_name, MAX_SURF_VERTS, MAX_SURF_TRIS))

    # --- material.json ---
    mat_path = os.path.join(mdir, "material.json")
    mat, err = load_json(mat_path, "material")
    if err:
        report["bad"].append("model %s (%s): %s" % (model_name, room, err))
        return 1
    if mat is None:
        report["bad"].append("model %s (%s): material.json missing or unreadable" % (model_name, room))
        return 1
    if mat.get("format") != "bw_material":
        report["bad"].append("model %s: material.json format %r" % (model_name, mat.get("format")))
        problems += 1
    materials = mat.get("materials") or []
    # png fields are already relative to bw_models root (e.g. "textures/name_col.png")
    for mi, m in enumerate(materials):
        mname = m.get("name") or ("material[%d]" % mi)
        tx = m.get("textures") or {}
        for slot in ("colour", "nog"):
            t = tx.get(slot)
            if not t:
                report["warn"].append("model %s: material %s has no %s texture" % (model_name, mname, slot))
                continue
            png = t.get("png")
            if not png:
                report["bad"].append("model %s: material %s %s texture missing 'png'" % (model_name, mname, slot))
                problems += 1
                continue
            png_path = os.path.normpath(os.path.join(bw_models_dir, png))
            if not os.path.isfile(png_path):
                report["bad"].append("model %s: material %s %s texture not found: %s" % (model_name, mname, slot, png))
                problems += 1
            size = t.get("size") or []
            if isinstance(size, list) and len(size) == 2:
                w, h = size
                if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
                    report["bad"].append("model %s: material %s %s size invalid %r" % (model_name, mname, slot, size))
                    problems += 1
                elif (w & (w - 1)) != 0 or (h & (h - 1)) != 0:
                    report["warn"].append("model %s: material %s %s size not power of two: %sx%s" % (model_name, mname, slot, w, h))
                elif max(w, h) > 2048:
                    report["bad"].append("model %s: material %s %s size exceeds 2048: %sx%s" % (model_name, mname, slot, w, h))
                    problems += 1

    # --- collision.json ---
    col_path = os.path.join(mdir, "collision.json")
    col, err = load_json(col_path, "collision")
    if err:
        report["bad"].append("model %s (%s): %s" % (model_name, room, err))
        return 1
    if col is None:
        report["bad"].append("model %s (%s): collision.json missing or unreadable" % (model_name, room))
        return 1
    if col.get("format") != "bw_collision":
        report["bad"].append("model %s: collision.json format %r" % (model_name, col.get("format")))
        problems += 1
    boxes = col.get("data") or []
    col_box_count = len(boxes)
    row_box_count = int(row.get("collision_boxes") or 0)
    if col_box_count != row_box_count:
        report["bad"].append("model %s: collision.json boxes %d != index.json collision_boxes %d" % (model_name, col_box_count, row_box_count))
        problems += 1
    for bi, b in enumerate(boxes):
        if not isinstance(b, list) or len(b) != 6:
            report["bad"].append("model %s: collision box %d is not [x0 y0 z0 x1 y1 z1]: %r" % (model_name, bi, b))
            problems += 1
        elif any(not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in b):
            report["bad"].append("model %s: collision box %d contains non-finite value" % (model_name, bi))
            problems += 1
        elif any(b[i + 3] < b[i] for i in range(3)):
            report["warn"].append("model %s: collision box %d has x1<x0 or y1<y0 or z1<z0" % (model_name, bi))

    # --- lods / bin files ---
    lods = mesh.get("lods") or []
    row_lods = row.get("lods") or []
    if len(lods) != len(row_lods):
        report["warn"].append("model %s: mesh lods %d != index lod rows %d" % (model_name, len(lods), len(row_lods)))
    for li, lod in enumerate(lods):
        buffer_file = lod.get("buffer") or "lod%d.bin" % li
        bin_path = os.path.join(mdir, buffer_file)
        if not os.path.isfile(bin_path):
            report["bad"].append("model %s: LOD%d buffer missing: %s" % (model_name, li, buffer_file))
            problems += 1
            continue
        fsize = os.path.getsize(bin_path)
        expected = 0
        for surf in lod.get("surfaces") or []:
            verts = int(surf.get("verts") or 0)
            tris = int(surf.get("tris") or 0)
            index_type = surf.get("index_type")
            idx_bytes = INDEX_U32 if index_type == "u32" else INDEX_U16
            # per-vertex attrs are each 4-aligned (48 bytes total); index data is 4-aligned at its start
            expected += verts * VERTEX_BYTES + ((tris * 3 * idx_bytes + 3) & ~3)
            if verts > MAX_SURF_VERTS:
                report["bad"].append("model %s: LOD%d surface has %d verts > %d" % (model_name, li, verts, MAX_SURF_VERTS))
                problems += 1
            if tris > MAX_SURF_TRIS:
                report["bad"].append("model %s: LOD%d surface has %d tris > %d" % (model_name, li, tris, MAX_SURF_TRIS))
                problems += 1
            uv = surf.get("uv_check") or {}
            if uv:
                # 11-30: only damage to the mapping is a warning (non-finite UVs, or triangles whose UVs were
                # flattened by LOD simplification). Tiling UVs beyond +-16 come from the source OBJ and no BO7 limit
                # is verified, so that is an advisory note, not a warning.
                if uv.get("non_finite") or uv.get("uv_flattened"):
                    report["warn"].append("model %s: LOD%d surface UVs damaged (non_finite=%s uv_flattened=%s)" % (
                        model_name, li, uv.get("non_finite"), uv.get("uv_flattened")))
                if uv.get("outside_pm16"):
                    report.setdefault("info", []).append(
                        "model %s: LOD%d surface has %s UVs outside +-16 (advisory: tiling UVs from the source; "
                        "no BO7 range limit verified)" % (model_name, li, uv.get("outside_pm16")))
        views = lod.get("views") or []
        if views and all(isinstance(v, dict) and isinstance(v.get("offset"), int) and isinstance(v.get("bytes"), int)
                         for v in views):
            # 11-30: validate against what model_convert's writer does: it pads to a 4-byte boundary BEFORE each view
            # and never after the last one, so the file ends exactly at the end of the last view (the old formula
            # aligned the final index block too and flagged complete buffers, e.g. way_mill's 78-byte index block).
            cur = 0
            for vi, v in enumerate(views):
                start = (cur + 3) & ~3
                if v["offset"] % 4:
                    report["bad"].append("model %s: LOD%d view %d offset %d is not 4-aligned" % (
                        model_name, li, vi, v["offset"]))
                    problems += 1
                elif v["offset"] != start:
                    report["bad"].append("model %s: LOD%d view %d starts at %d, the writer puts it at %d" % (
                        model_name, li, vi, v["offset"], start))
                    problems += 1
                cur = v["offset"] + v["bytes"]
            if fsize != cur:
                report["bad"].append("model %s: LOD%d %s size %d != end of its last view %d" % (
                    model_name, li, buffer_file, fsize, cur))
                problems += 1
        else:
            # no usable view table: fall back to the attribute formula (index blocks 4-aligned at their start)
            pad_tolerance = 2 * max(1, len(lod.get("surfaces") or []))
            if abs(fsize - expected) > pad_tolerance:
                report["bad"].append("model %s: LOD%d %s size %d != expected %d (verts*48 + align4(tris*3*idx_bytes), tol %d)" % (
                    model_name, li, buffer_file, fsize, expected, pad_tolerance))
                problems += 1
            elif fsize != expected:
                report["warn"].append("model %s: LOD%d %s size %d vs expected %d (split-padding %d bytes)" % (
                    model_name, li, buffer_file, fsize, expected, fsize - expected))
        for vi, v in enumerate(views):
            if not isinstance(v, dict):
                report["bad"].append("model %s: LOD%d view %d is not an object" % (model_name, li, vi))
                problems += 1
                continue
            for key in ("offset", "bytes"):
                if not isinstance(v.get(key), int) or v[key] < 0:
                    report["bad"].append("model %s: LOD%d view %d %s invalid (%r)" % (model_name, li, vi, key, v.get(key)))
                    problems += 1
            if v.get("offset", 0) + v.get("bytes", 0) > fsize:
                report["bad"].append("model %s: LOD%d view %d runs past end of %s" % (model_name, li, vi, buffer_file))
                problems += 1
        try:
            audit_serialized_uv(model_name, li, mdir, lod, report)
        except (OSError, ValueError, TypeError, KeyError, struct.error) as exc:
            report.setdefault("uv_audit", {"surfaces": 0, "triangles": 0, "collapsed_uv_triangles": 0,
                                            "nonfinite_uv_vertices": 0, "invalid_indices": 0, "incomplete": 0})
            report["uv_audit"]["incomplete"] += 1
            report["warn"].append("model %s: LOD%d serialized UV audit incomplete: %s" % (model_name, li, exc))

    # --- cast files (optional, warn if declared missing) ---
    for li in range(len(lods)):
        cn = "%s_LOD%d.cast" % (model_name, li)
        cast_path = os.path.join(mdir, cn)
        if not os.path.isfile(cast_path):
            report["warn"].append("model %s: cast file missing: %s" % (model_name, cn))

    if problems:
        report["bad"].append("model %s (%s): %d problem(s)" % (model_name, room, problems))
        return 1
    report["ok"].append("model %s (%s): OK" % (model_name, room))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("path", help="bw_models directory or index.json")
    ap.add_argument("--rooms", default=None, help="comma-separated room filter")
    ap.add_argument("--quiet", action="store_true", help="print only summary line")
    ap.add_argument("--deep", action="store_true",
                    help="also run model_bundle_deep_check (decodes the bins, checks DDS/PNG headers)")
    ap.add_argument("--target", choices=["bo7", "bo3"], default="bo7",
                    help="validation target: bo7 (default, bundle as Kronos loads it) or "
                         "bo3 (additionally check the GDT/xmodel/image references the bundle implies)")
    ap.add_argument("--bo3-root", default=None,
                    help="BO3 Mod Tools root holding texture_assets/ art_assets/ source_data (*.gdt); "
                         "required with --target bo3")
    ap.add_argument("--bo3-xmodel-dir", default=None,
                    help="directory holding <model>.xmodel_export files from the repo emitter; "
                         "without it the BO3 xmodel check is skipped, not passed")
    a = ap.parse_args()

    path = a.path
    if path.lower().endswith(".json"):
        index_path = path
        bw_models_dir = os.path.dirname(path)
    else:
        bw_models_dir = path
        index_path = os.path.join(path, "index.json")
    if not os.path.isfile(index_path):
        fatal("index.json not found: %s" % index_path)

    rooms = set(a.rooms.split(",")) if a.rooms else None
    report = {"ok": [], "warn": [], "bad": [], "info": []}
    check_index(bw_models_dir, index_path, rooms, report)
    if a.deep:  # deep-check patch: decode the bins and the texture headers too
        try:
            import model_bundle_deep_check as _DC
            _deep = _DC.check_dir(bw_models_dir, rooms)
            report["bad"].extend("deep: " + b for b in _deep["bad"])
            report["warn"].extend("deep: " + w for w in _deep["warn"])
            report["info"].extend("deep: " + i for i in _deep["info"])
        except Exception as _e:  # noqa: BLE001 - the shallow result still stands
            report["warn"].append("deep check unavailable (%s)" % _e)

    if a.target == "bo3":  # dual-target patch (BO3 dual-target piece 2)
        try:
            import dual_target_check as _DUAL
        except ImportError:
            fatal("dual_target_check.py is missing next to model_bundle_check.py: BO3 checks need it")
        if not a.bo3_root:
            fatal("--target bo3 needs --bo3-root <BO3 Mod Tools root>")
        bo3 = _DUAL.check_bundle_bo3(bw_models_dir, a.bo3_root, xmodel_dir=a.bo3_xmodel_dir)
        for line in bo3["problems"]:
            report["bad"].append("[bo3] " + line)
        for line in bo3["warnings"]:
            report["warn"].append("[bo3] " + line)
        for line in bo3["notes"]:
            report.setdefault("info", []).append("[bo3] " + line)

    if not a.quiet:
        for line in report["ok"]:
            print("OK  %s" % line)
        for line in report["info"]:
            print("i   %s" % line)
        for line in report["warn"]:
            print("!   %s" % line)
        for line in report["bad"]:
            print("X   %s" % line)

    s = report.get("summary") or {}
    n_bad = len(report["bad"])
    n_warn = len(report["warn"])
    print("model_bundle_check: %d model(s) checked (%d ok, %d bad), %d warning(s)" % (s.get("models_total", 0), s.get("models_ok", 0), s.get("models_bad", 0), n_warn))
    uv = report.get("uv_audit")
    if uv:
        print("serialized UV audit: %d surface(s), %d triangle(s), %d collapsed UV triangle(s), %d non-finite UV vertex/vertices, %d incomplete surface/LOD audit(s)" % (
            uv["surfaces"], uv["triangles"], uv["collapsed_uv_triangles"], uv["nonfinite_uv_vertices"], uv["incomplete"]))
    if n_bad:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
