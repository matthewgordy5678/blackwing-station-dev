#!/usr/bin/env python3
"""bw_universal_packer -- one configurable, material-bearing geometry packer for every exported map.

WHY THIS EXISTS
`bw_textured_room.py` proved the material-bearing path works but is hardcoded to one room: one GLB,
one image directory, one room centre (16,122,131) and one 220-node manifest. That is why the
Nacht/Kino/Giant own-map packs are models-only and render black: they were built by a path that
never had material bindings to carry.

The constants were hiding a fact worth measuring. Every exported map ships `<map>.materials.json`
whose material names ARE the glTF material names, and the join is complete:

  map       glb materials   joined   albedo on disk   normal   emissive   specular
  nacht              647      647         645           610       16        135
  giant              701      701         700           656       17        238
  kino              2711     2711        2701          2544       43        652
  origins           1605     1605        1597          1438       56        211

So the black geometry is fixable with ORIGINAL bindings. This tool is the generalisation:

  * map profile instead of constants (--map nacht|giant|kino|origins, or --glb/--materials)
  * scene traversal with WORLD matrices (bw_gltf_transform), so hierarchy and TRS are honoured --
    the old gather() used a node's local matrix only
  * triangles grouped BY MATERIAL, one model per material: the binding is the model name, so no
    material information can be silently dropped
  * one anchor for the whole map, subtracted from every vertex, so every model spawns at one point
    and the map reassembles itself (same trick bw_textured_shell uses for one room)
  * content-addressed textures (sha256) so identical images are stored once
  * an honest report: a material with no manifest row or no resolvable albedo is UNRESOLVED and is
    labelled -- never given an invented binding that looks real

  py -3.15 tools/re/bw_universal_packer.py survey --map nacht
  py -3.15 tools/re/bw_universal_packer.py stage  --map nacht --out F:/bw_p0_run/nacht_tex
  py -3.15 tools/re/bw_universal_packer.py stage  --map giant --region 16 122 131 --radius 400 --out ...
  py -3.15 tools/re/bw_universal_packer.py build  --map nacht --stage F:/bw_p0_run/nacht_tex --name geo

STATUS: survey and stage are offline and write only under --out. build executes the BO7 linker and
inherits custom_ff_core's gates (the owner's authorization decision, the gaming-mode guard and the
shared acts/linker lock), so it can never run concurrently with another linker build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

import numpy as np

import bw_gltf_transform as GT
import custom_ff_core as C

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

LINKER = C.linker_exe()
PROFILE = C.linker_profile(LINKER)

# One anchor per map: the geometric centre the placement script puts every model at. None = use the
# centre of the selected bounding box. These are only defaults; --anchor always wins.
MAPS = {
    "nacht": {
        "glb": r"D:/zm_bo7_staging/portable_blackwing_game/maps/nacht/assets/zm_prototype.glb",
        "materials": r"E:/zm_bo7_propmatch/gw/claude3_nacht_map/bo3/maps/zm_prototype.materials.json",
        "token": "nac",
    },
    "giant": {
        "glb": r"D:/zm_bo7_map_export/giant/graywolf/bo3/maps/zm_factory.glb",
        "materials": r"D:/zm_bo7_map_export/giant/graywolf/bo3/maps/zm_factory.materials.json",
        "token": "fac",
    },
    "kino": {
        "glb": r"D:/zm_bo7_map_export/kino/graywolf/bo3/maps/zm_theater.glb",
        "materials": r"D:/zm_bo7_map_export/kino/graywolf/bo3/maps/zm_theater.materials.json",
        "token": "the",
    },
    "origins": {
        "glb": r"D:/zm_bo7_map_export/origins/graywolf/bo3/maps/zm_tomb.glb",
        "materials": r"D:/zm_bo7_map_export/origins/graywolf/bo3/maps/zm_tomb.materials.json",
        "token": "tom",
    },
}

TECHSET = ",mc/lit_micro_tile_blend#e6142445"
FALLBACK_MAT_ID = "27fdaf69c446cfd4"    # the witness material the linker always has
MAX_VERTS, MAX_FACES = 6000, 8000       # CAST/zone limits bw_bulk_cast uses
ROLE_SUFFIX = {                          # conventional suffixes, used only when the manifest is silent
    "albedo": ("c", "color", "col", "diffuse"),
    "normal": ("n", "nml"),
    "emissive": ("e",),
    "specular": ("s", "specular"),
    "gloss": ("g",),
    "roughness": ("r",),
    "occlusion": ("o", "ao"),
}


# --------------------------------------------------------------------------------------- glTF reading
def load_glb(path):
    raw = open(path, "rb").read()
    if raw[:4] != b"glTF":
        raise SystemExit("%s is not a binary glTF" % path)
    jl = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + jl]), raw, 20 + jl + 8


def acc(J, raw, b0, i):
    a = J["accessors"][i]
    bv = J["bufferViews"][a["bufferView"]]
    off = b0 + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    n = NC[a["type"]]
    dt = np.dtype(CT[a["componentType"]])
    st = bv.get("byteStride", 0) or dt.itemsize * n
    if st == dt.itemsize * n:
        return np.frombuffer(raw, dt, a["count"] * n, off).reshape(-1, n)
    return np.stack([np.frombuffer(raw, dt, n, off + k * st) for k in range(a["count"])])



def vertex_colors(J, raw, b0, attrs, count):
    """Decode glTF COLOR_0 into CAST's linear RGBA vertex field."""
    if "COLOR_0" not in attrs:
        return None
    i = attrs["COLOR_0"]
    a = J["accessors"][i]
    values = np.asarray(acc(J, raw, b0, i), dtype=np.float64)
    if a["type"] not in ("VEC3", "VEC4") or len(values) != count:
        raise ValueError("invalid COLOR_0 shape")
    component = a["componentType"]
    if component in (5121, 5123) and a.get("normalized", False):
        values = values / float({5121: 255, 5123: 65535}[component])
    elif component != 5126 or a.get("normalized", False):
        raise ValueError("unsupported COLOR_0 encoding")
    if values.shape[1] == 3:
        values = np.column_stack((values, np.ones(count)))
    if not np.isfinite(values).all() or np.any(values < 0) or np.any(values > 1):
        raise ValueError("COLOR_0 outside [0, 1]")
    return values

def joined_colors(groups):
    if not any(g.get("color") is not None for g in groups):
        return None
    # glTF's default vertex color is white when a primitive lacks COLOR_0.
    return np.vstack([g["color"] if g.get("color") is not None else np.ones((len(g["pos"]), 4))
                      for g in groups])

def cast_surface(ch, surface):
    base = (ch["pos"], ch["nrm"], ch["uv"], ch["faces"], surface)
    return base + ({"c0": ch["color"]},) if ch.get("color") is not None else base


# -------------------------------------------------------------------------------------- materials join
def load_materials_manifest(path):
    """-> {name: row}, where a row is the export's own record of the material.

    This is the authoritative binding: `bw_textured_shell` measured room-level albedo coverage go from
    27% to 100% by reading it instead of guessing `i_<material>_c.png` (the single biggest surface in
    the Giant room, mtl_p7_tie_rod_metal_01, has no such file -- its albedo is a shared texture)."""
    if not path or not os.path.isfile(path):
        return {}
    d = json.load(open(path, encoding="utf-8-sig"))
    return {m["name"]: m for m in d.get("materials", []) if m.get("name")}


def resolve_texture(manifest_path, rel):
    if not rel:
        return None
    p = os.path.normpath(os.path.join(os.path.dirname(manifest_path), rel))
    return p if os.path.isfile(p) else None


def material_binding(row, manifest_path, image_roots, name, subs_dirs=None, subs_exclude=None):
    """-> {role: {"path": p, "binding": "manifest"|"substitute"|"name-convention"} | {"missing": path, ...}}

    subs_exclude: material names that must NOT take a substitute even when the declared albedo file is
    missing (2026-12-20: a substitute that changes the material's identity is worse than the neutral
    normal-only grey the packer already draws for a missing declared albedo)."""
    out = {}
    subs_dirs = [d for d in (subs_dirs or []) if d]
    for role in ("albedo", "normal", "emissive", "specular", "roughness", "occlusion", "gloss"):
        slot = (row or {}).get(role)
        if isinstance(slot, dict) and slot.get("path"):
            p = resolve_texture(manifest_path, slot["path"])
            if p:
                out[role] = {"path": p, "declared": slot["path"], "binding": "manifest"}
                continue
            # 2026-12-20 (antigravity, after claude_2 Kino grey-albedo QA): opt-in owner-approved
            # substitute lookup for missing declared albedos (explicitly labeled "substitute", never original).
            if role == "albedo" and subs_dirs and name not in (subs_exclude or ()):
                base = os.path.basename(str(slot["path"]).replace("\\", "/"))
                sub_hit = None
                for sdir in subs_dirs:
                    cand = os.path.join(sdir, base)
                    if os.path.isfile(cand):
                        sub_hit = cand
                        break
                if sub_hit:
                    out[role] = {"path": sub_hit, "declared": slot["path"], "binding": "substitute"}
                    continue
            out[role] = {"missing": slot["path"], "binding": "manifest"}
            continue
        hit = None
        for suf in ROLE_SUFFIX[role]:
            for root in image_roots:
                cand = os.path.join(root, "i_%s_%s.png" % (name, suf))
                if os.path.isfile(cand):
                    hit = cand
                    break
            if hit:
                break
        if hit:
            out[role] = {"path": hit, "binding": "name-convention"}
    return out


def cast_slots(binding):
    """Map resolved source roles to the slots supported by the CAST writer."""
    roles = {"albedo":"albedo", "normal":"normal", "specular":"specular",
             "gloss":"gloss", "roughness":"roughness", "emissive":"emissive", "occlusion":"ao"}
    return {slot: binding[role]["path"] for role, slot in roles.items()
            if isinstance(binding.get(role), dict) and binding[role].get("path")}


def cast_matches(path, ch, surf, slots):
    """Legacy cache keys omit normals, UVs and texture bindings. Verify before copying."""
    try:
        cast = C.read_cast(path)
        if len(cast["meshes"]) != 1 or cast["material_bindings"].get(surf, {}) != slots:
            return False
        m = cast["meshes"][0]
        expected_color = ch.get("color")
        if (expected_color is None) != ("c0" not in m):
            return False
        if expected_color is not None and not np.array_equal(m["c0"], np.asarray(expected_color, dtype=np.float32)):
            return False
        return (m["m"] == surf and
                np.array_equal(m["vp"], np.asarray(ch["pos"], dtype=np.float32)) and
                np.array_equal(m["vn"], np.asarray(ch["nrm"], dtype=np.float32)) and
                np.array_equal(m["u0"], np.asarray(ch["uv"], dtype=np.float32)) and
                np.array_equal(m["f"], np.asarray(ch["faces"], dtype=np.int64)))
    except (OSError, ValueError, KeyError, IndexError, struct.error, C.BadInput):
        return False



def material_rendering_evidence(source_materials, manifest_row):
    """Record source alpha semantics and the current material-document policy."""
    row = manifest_row or {}
    modes = sorted({str(x["material"].get("alphaMode", "OPAQUE")).upper()
                    for x in source_materials})
    requested = source_alpha_class(row)
    return {"source_manifest": row or None, "gltf_alpha_modes": modes,
            "manifest_alpha_class": requested, "material_doc_alpha_policy": "opaque",
            "requires_native_alpha_profile": requested != "opaque" or any(m != "OPAQUE" for m in modes),
            "native_alpha_profile_verified": False}


def material_provenance(j, names, manifest, image_roots, glb):
    """Preserve source material semantics and hash resolved local texture inputs."""
    def file_hash(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    rows = load_materials_manifest(manifest)
    source = {}
    for i, mat in enumerate(j.get("materials", [])):
        source.setdefault(mat.get("name") or ("mtl_%d" % i), []).append(
            {"index": i, "material": mat})
    digests, result = {}, {}
    for name in sorted(names):
        binding = material_binding(rows.get(name), manifest, image_roots, name)
        for slot in binding.values():
            path = slot.get("path")
            if path:
                if path not in digests:
                    digests[path] = file_hash(path)
                slot["sha256"] = digests[path]
        source_materials = source.get(name, [])
        result[name] = {"source_materials": source_materials, "bindings": binding,
                        "rendering_evidence": material_rendering_evidence(source_materials, rows.get(name)),
                        "ambiguous_source_name": len(source_materials) > 1}
    images = []
    for image in j.get("images", []):
        row = dict(image)
        uri = row.get("uri", "")
        if uri.startswith("data:"):
            row["uri"] = "data:sha256:" + hashlib.sha256(uri.encode()).hexdigest()
        images.append(row)
    return {"schema": "blackwing.material-provenance/1", "glb_materials": result,
            "gltf_textures": j.get("textures", []), "gltf_images": images,
            "gltf_samplers": j.get("samplers", []), "texture_files_hashed": len(digests),
            "manifest_sha256": file_hash(manifest) if os.path.isfile(manifest) else None,
            "glb_sha256": file_hash(glb),
            "native_rendering_verified": False}


# --------------------------------------------------------------------------------------- geometry walk
def walk_nodes(J):
    """Return rigid mesh world matrices in the declared game frame when evidenced."""
    order, info = GT.scene_nodes(J)
    parents = GT.parent_map(J)
    markers = [i for i in order if J["nodes"][i].get("name") == "cod_to_gltf"]
    frame = {"name": "legacy_unverified", "native_units_verified": False}
    inverse = np.eye(4)
    if markers:
        if len(markers) != 1:
            raise ValueError("multiple cod_to_gltf roots")
        root = markers[0]
        node = J["nodes"][root]
        roots = [i for i in order if i not in parents]
        if roots != [root] or "mesh" in node or "matrix" not in node:
            raise ValueError("cod_to_gltf must be the sole scene root with a matrix")
        matrix = GT.local_matrix(node)
        # Greyhound's documented game-inch Z-up to glTF-metre Y-up transform.
        scale = 0.0254
        expected = np.array([[scale,0,0,0],[0,0,scale,0],[0,-scale,0,0],[0,0,0,1]], float)
        if not np.allclose(matrix, expected, rtol=0, atol=1e-8):
            raise ValueError("cod_to_gltf matrix does not match the documented frame")
        inverse = np.linalg.inv(matrix)
        frame = {"name": "cod_inches_z_up", "source_root": root,
                 "source_to_game": inverse.T.reshape(-1).tolist(),
                 "native_units_verified": False}
    info["coordinate_frame"] = frame
    rows = []
    for i in order:
        node = J["nodes"][i]
        if "mesh" not in node:
            continue
        GT.check_rigid_node(node, i)
        rows.append((i, inverse @ GT.world_matrix(J, i, parents)))
    return rows, info


def node_groups(J, raw, b0, index, M, keep_geometry):
    """-> [{material, pos, nrm, uv, faces, centre, tris}] for one node, already in world space."""
    node = J["nodes"][index]
    groups = []
    for prim in J["meshes"][node["mesh"]]["primitives"]:
        if prim.get("mode", 4) != 4 or prim.get("targets"):
            raise SystemExit("node %d primitive is mode %r / morph %r; a rigid static writer cannot "
                             "carry it" % (index, prim.get("mode", 4), bool(prim.get("targets"))))
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        pos = acc(J, raw, b0, attrs["POSITION"]).astype(np.float64)
        nrm = acc(J, raw, b0, attrs["NORMAL"]).astype(np.float64) if "NORMAL" in attrs else None
        uv = acc(J, raw, b0, attrs["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in attrs else None
        idx = acc(J, raw, b0, prim["indices"]).reshape(-1).astype(np.int64) if "indices" in prim \
            else np.arange(len(pos), dtype=np.int64)
        color = vertex_colors(J, raw, b0, attrs, len(pos)) if keep_geometry else None
        pos, nrm, faces, _t = GT.transform_geometry(M, pos, nrm, idx.reshape(-1, 3))
        faces = faces.reshape(-1, 3)
        ok = ((faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2]))
        faces = faces[ok]
        if not len(faces):
            continue
        mi = prim.get("material")
        name = (J["materials"][mi].get("name") if mi is not None else None) or ("mtl_%d" % mi if mi is not None else "mtl_default")
        centre = (pos.min(0) + pos.max(0)) / 2.0
        groups.append({
            "material": name,
            "pos": pos if keep_geometry else None,
            "nrm": (nrm if nrm is not None else np.zeros_like(pos)) if keep_geometry else None,
            "uv": (uv if uv is not None else np.zeros((len(pos), 2))) if keep_geometry else None,
            "color": color,
            "faces": faces if keep_geometry else None,
            "centre": centre,
            "tris": int(len(faces)),
            "verts": int(len(pos)),
        })
    return groups


def quick_bounds(J, index, M):
    """World-space AABB of a node's primitives straight from the POSITION accessor min/max.

    glTF requires `min`/`max` on a POSITION accessor, so this costs nothing but arithmetic. A region
    build uses it to skip every node outside the box BEFORE its buffers are read -- staging one Giant
    room otherwise walks all 28,140 mesh nodes and 18M triangles to keep ~400."""
    node = J["nodes"][index]
    lo = np.array([np.inf] * 3)
    hi = np.array([-np.inf] * 3)
    corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    for prim in J["meshes"][node["mesh"]]["primitives"]:
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        a = J["accessors"][attrs["POSITION"]]
        if "min" not in a or "max" not in a:
            return None
        box = np.array([a["min"], a["max"]], float)
        world = (corners * (box[1] - box[0]) + box[0]) @ M[:3, :3].T + M[:3, 3]
        lo = np.minimum(lo, world.min(0))
        hi = np.maximum(hi, world.max(0))
    if not np.isfinite(lo).all():
        return None
    return lo, hi


def select(rows, J, raw, b0, region, radius, keep_geometry, log=print):
    """-> {material: [group, ...]}, per-material triangle totals, and the selected bounding box."""
    per_mat = {}
    lo = np.array([np.inf] * 3)
    hi = np.array([-np.inf] * 3)
    kept_nodes = 0
    skipped = 0
    for n, (i, M) in enumerate(rows):
        if region is not None:
            qb = quick_bounds(J, i, M)
            if qb is not None:
                c = (qb[0] + qb[1]) / 2.0
                r = float(np.linalg.norm(qb[1] - qb[0])) / 2.0
                if float(np.linalg.norm(c - np.asarray(region, float))) - r > radius:
                    skipped += 1
                    continue
        for g in node_groups(J, raw, b0, i, M, keep_geometry):
            if region is not None:
                d = float(np.linalg.norm(g["centre"] - np.asarray(region, float)))
                if d > radius:
                    continue
            kept_nodes += 1
            lo = np.minimum(lo, g["centre"])
            hi = np.maximum(hi, g["centre"])
            per_mat.setdefault(g["material"], []).append(g)
        if (n + 1) % 2000 == 0:
            log("  walked %d/%d mesh nodes" % (n + 1, len(rows)))
    if skipped:
        log("  skipped %d node(s) outside the region box before reading their buffers" % skipped)
    bbox = {"lo": lo.tolist(), "hi": hi.tolist(), "centre": ((lo + hi) / 2.0).tolist()} \
        if np.isfinite(lo).all() else None
    return per_mat, kept_nodes, bbox


def chunk_groups(groups, anchor):
    """Merge one material's groups into chunks under the CAST vertex/face caps, anchoring everything.

    -> [{name_suffix, pos, nrm, uv, faces, tris}] -- vertices re-based to `anchor` so every model
    spawns at the same world point."""
    merged_pos, merged_nrm, merged_uv, merged_faces, base = [], [], [], [], 0
    for g in groups:
        merged_pos.append(g["pos"])
        merged_nrm.append(g["nrm"])
        merged_uv.append(g["uv"])
        merged_faces.append(g["faces"] + base)
        base += len(g["pos"])
    if not merged_pos:
        return []
    pos = np.vstack(merged_pos)
    nrm = np.vstack(merged_nrm)
    uv = np.vstack(merged_uv)
    color = joined_colors(groups)
    faces = np.concatenate(merged_faces)
    out, chunk = [], []
    cur_verts = set()      # running vertex count: rebuilding the union per face is O(n^2) and hangs
    for f in faces:
        used = {int(f[0]), int(f[1]), int(f[2])}
        if chunk and (len(chunk) + 1 > MAX_FACES or len(cur_verts | used) > MAX_VERTS):
            out.append(chunk)
            chunk, cur_verts = [], set()
        chunk.append(f)
        cur_verts |= used
    if chunk:
        out.append(chunk)
    results = []
    for k, tris in enumerate(out):
        tri = np.array(tris, np.int64)
        used = np.unique(tri)
        remap = {int(v): j for j, v in enumerate(used)}
        f2 = np.array([[remap[int(v)] for v in t] for t in tri], np.int64)
        results.append({
            "suffix": "" if len(out) == 1 else "_c%d" % k,
            "pos": pos[used] - anchor,
            "nrm": nrm[used],
            "uv": uv[used],
            "color": None if color is None else color[used],
            "faces": f2,
            "tris": int(len(tri)),
        })
    return results


# ------------------------------------------------------------------------------------------ instancing
# An exported map is dominated by instances: 11k-76k mesh nodes drawn from 500-2,100 meshes. Baking
# every instance into its own triangles duplicates the map 12.7x-26.0x. When a node's transform is a
# uniform scale plus a rotation, ONE compiled model can serve every node sharing its mesh, material
# and scale, and the placement script reproduces the rest with an origin and an angle triple.
#
# CoD entity angles are (pitch, yaw, roll) degrees on a Z-up axis system. That pitch rotates local +X
# toward +Z is this project's own evidence, not a guess: its scripts set `angles = (90, y, r)` with
# the comment "90 = the ring stands up". So
#     forward = (cos p cos y, cos p sin y, sin p)      and      R = Rz(yaw) . Ry(-pitch) . Rx(roll)
# Yaw follows the atan2(y, x) the project already uses for facing.
def rotation_from_cod_angles(pitch, yaw, roll):
    p, y, r = np.radians([pitch, yaw, roll])
    cp, sp, cy, sy, cr, sr = (np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r))
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], float)
    Ry = np.array([[cp, 0, -sp], [0, 1, 0], [sp, 0, cp]], float)     # = Ry(-pitch)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]], float)
    return Rz @ Ry @ Rx


def cod_angles_from_rotation(R):
    """Inverse of the CoD angle convention for an orthonormal rotation."""
    R = np.asarray(R, float)
    f = R[:, 0]
    horizontal = float(np.hypot(f[0], f[1]))
    pitch = float(np.degrees(np.arctan2(f[2], horizontal)))
    yaw = float(np.degrees(np.arctan2(f[1], f[0]))) if horizontal > 1e-12 else 0.0
    p, y = np.radians([pitch, yaw])
    cp, sp, cy, sy = np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], float)
    Ry = np.array([[cp, 0, -sp], [0, 1, 0], [sp, 0, cp]], float)
    B = Ry.T @ Rz.T @ R
    return pitch, yaw, float(np.degrees(np.arctan2(B[2, 1], B[1, 1])))


def decompose_world(M):
    """Accept only a positive, uniformly scaled rotation for instancing."""
    M = np.asarray(M, float)
    A = M[:3, :3]
    U, sv, Vt = np.linalg.svd(A)
    det = float(np.linalg.det(A))
    scale = float(sv.mean())
    rotation = U @ Vt
    uniform = bool(scale > 0 and np.max(np.abs(A - scale * rotation)) <= 1e-6 * scale)
    rigid = bool(uniform and det > 0 and np.linalg.det(rotation) > 0)
    return {"origin": M[:3, 3], "scale": scale, "rigid": rigid,
            "rotation": rotation if rigid else None,
            "mirrored": det < 0, "nonuniform": not uniform}


def local_groups(J, raw, b0, mesh_index):
    """-> [{material, pos, nrm, uv, faces, tris, verts}] in the mesh's own space, one per primitive."""
    out = []
    for prim in J["meshes"][mesh_index]["primitives"]:
        if prim.get("mode", 4) != 4 or prim.get("targets"):
            raise SystemExit("mesh %d primitive is mode %r / morph %r; a rigid static writer cannot carry "
                             "it" % (mesh_index, prim.get("mode", 4), bool(prim.get("targets"))))
        attrs = prim.get("attributes") or {}
        if "POSITION" not in attrs:
            continue
        pos = acc(J, raw, b0, attrs["POSITION"]).astype(np.float64)
        nrm = acc(J, raw, b0, attrs["NORMAL"]).astype(np.float64) if "NORMAL" in attrs else np.zeros_like(pos)
        uv = acc(J, raw, b0, attrs["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in attrs \
            else np.zeros((len(pos), 2))
        idx = acc(J, raw, b0, prim["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in prim \
            else np.arange(len(pos), dtype=np.int64).reshape(-1, 3)
        ok = (idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 0] != idx[:, 2])
        idx = idx[ok]
        if not len(idx):
            continue
        mi = prim.get("material")
        name = (J["materials"][mi].get("name") if mi is not None else None) or \
               ("mtl_%d" % mi if mi is not None else "mtl_default")
        color = vertex_colors(J, raw, b0, attrs, len(pos))
        out.append({"material": name, "pos": pos, "nrm": nrm, "uv": uv, "color": color, "faces": idx,
                    "tris": int(len(idx)), "verts": int(len(pos))})
    return out


def safe_model_name(prefix, mesh_index, material, suffix=""):
    """A material-named model name inside the linker's 63-character, lowercase, unique budget.

    `register-bo7-models` rejects the whole batch with [BO7_MODEL_NAMES_INVALID] if any name is over
    63 characters, so the budget is enforced here rather than discovered at registration (measured:
    312 of 1,164 Nacht names were over the limit before this).
    """
    head = "%sinst_m%d_mtl_" % (prefix, mesh_index)
    suffix = suffix or ""
    room = 63 - len(head) - len(suffix)
    if room < 8:                      # pathological prefix/suffix: drop what cannot fit
        suffix = suffix[:max(0, len(suffix) - (8 - room))]
        room = 63 - len(head) - len(suffix)
    if len(material) <= room:
        return (head + material + suffix).lower()
    tag = hashlib.sha256(material.encode()).hexdigest()[:6]
    return (head + material[:max(0, room - 7)] + "_" + tag + suffix).lower()


def node_world_centre(J, index, M):
    qb = quick_bounds(J, index, M)
    return None if qb is None else (qb[0] + qb[1]) / 2.0


def _prim_tri_count(J, prim):
    return int(J["accessors"][prim["indices"]]["count"]) // 3 if "indices" in prim else 0


def split_faces(faces, pos, nrm, uv, color=None):
    """Chunk one (pos, nrm, uv, faces) set under the CAST vertex/face caps."""
    out, cur, verts = [], [], set()
    for f in faces:
        used = {int(f[0]), int(f[1]), int(f[2])}
        if cur and (len(cur) + 1 > MAX_FACES or len(verts | used) > MAX_VERTS):
            out.append(cur)
            cur, verts = [], set()
        cur.append(f)
        verts |= used
    if cur:
        out.append(cur)
    res = []
    for tri in out:
        tri = np.asarray(tri, np.int64)
        used = np.unique(tri)
        remap = np.full(int(tri.max()) + 1, -1, np.int64)
        remap[used] = np.arange(len(used))
        res.append({"pos": pos[used], "nrm": nrm[used], "uv": uv[used],
                    "color": None if color is None else color[used], "faces": remap[tri],
                    "tris": int(len(tri))})
    return res


def _cast_geom_hash(pos, faces, surf):
    """Geometry hash compatible with tools/bw_geometry_dedupe.mesh_hash on the written cast:
    reader indices are the stored triangles reversed (2,1,0), positions are f32 triples."""
    h = hashlib.sha256()
    h.update(str(surf or "").encode("utf-8", "replace"))
    h.update(np.asarray(pos, dtype="<f4").tobytes(order="C"))
    f = np.asarray(faces)
    if f.size:
        h.update(f[:, ::-1].astype("<u4").tobytes(order="C"))
    return h.hexdigest()


def _load_geom_cache():
    """Env-gated incremental cache (muse, 2026-12-15): BW_ASSET_CACHE_INDEX=<geometry index json>
    BW_ASSET_CACHE_ROOTS=<label>=<dir>[;<label>=<dir>...]. Returns (index, roots) or (None, {})."""
    path = os.environ.get("BW_ASSET_CACHE_INDEX", "").strip()
    if not path or not os.path.isfile(path):
        return None, {}
    try:
        index = json.loads(Path(path).read_text(encoding="utf-8")).get("index") or {}
    except (OSError, ValueError):
        return None, {}
    roots = {}
    for part in os.environ.get("BW_ASSET_CACHE_ROOTS", "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            roots[k.strip()] = v.strip()
    return index, roots




def bounded_model_name(name):
    """Keep long generated names distinct within the linker name limit."""
    if len(name) <= 63 and re.fullmatch(r"[a-z0-9_]+", name):
        return name
    clean = re.sub(r"[^a-z0-9_]", "_", name.lower())
    suffix = "_" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
    return clean[:63 - len(suffix)] + suffix


def spatial_baked_chunks(ch, cell=512.0):
    """Partition world-space triangles before float32 serialization."""
    faces = ch["faces"]
    if not len(faces):
        return []
    bins = np.floor(ch["pos"][faces].mean(axis=1) / cell).astype(np.int64)
    _, labels = np.unique(bins, axis=0, return_inverse=True)
    order = np.argsort(labels, kind="stable")
    cuts = np.flatnonzero(np.diff(labels[order])) + 1
    result = []
    for indices in np.split(order, cuts):
        tri = faces[indices]
        used, inverse = np.unique(tri, return_inverse=True)
        part = {k: ch[k][used] for k in ("pos", "nrm", "uv")}
        part["color"] = None if ch.get("color") is None else ch["color"][used]
        part.update(faces=inverse.reshape(-1, 3), tris=len(tri))
        result.append(part)
    return result


def cmd_stage_instanced(a):
    """Hybrid: instance the keys that repeat, bake the ones that do not.

    Pure instancing is not automatically better. Measured on the Nacht core (top 69 materials by
    triangles), of 1,917 unique (mesh, material, scale) keys 1,145 are used exactly ONCE: giving each
    its own compiled model yields 2,051 models where merging by material yields 1,502. A repeated key
    is pure profit, though -- one compiled model drawn N times.

    So a key with `--min-instances` (default 2) sites or more becomes one compiled model plus N
    placements, and everything else keeps the proven baked path. That combination measured 971 models
    and 2.53M compiled triangles against 1,502 / 9.68M baked and 2,051 / 3.22M fully instanced.
    """
    prof = MAPS[a.map]
    glb = a.glb or prof["glb"]
    man_p = a.materials or prof["materials"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    J, raw, b0 = load_glb(glb)
    mat_manifest = load_materials_manifest(man_p)
    image_roots = [os.path.dirname(os.path.normpath(os.path.join(os.path.dirname(man_p), "..", "images")))]
    rows, _info = walk_nodes(J)
    region = tuple(a.region) if a.region else None
    anchor = np.asarray(a.anchor, float)
    min_inst = max(2, int(a.min_instances))

    def inside(i, M):
        if region is None:
            return True
        c = node_world_centre(J, i, M)
        return c is not None and float(np.linalg.norm(c - np.asarray(region, float))) <= a.radius

    # ---- pass 1: material weights, then key site counts (accessor counts only, no vertex reads)
    weight, site_count, key_tris, key_rigid = {}, {}, {}, {}
    nonrigid_keys = set()
    for i, M in rows:
        if not inside(i, M):
            continue
        mesh = J["nodes"][i]["mesh"]
        for prim in J["meshes"][mesh]["primitives"]:
            mi = prim.get("material")
            name = (J["materials"][mi].get("name") if mi is not None else None) or "mtl_default"
            weight[name] = weight.get(name, 0) + _prim_tri_count(J, prim)
    order = sorted(weight, key=lambda m: -weight[m])
    if a.limit:
        order = order[:a.limit]
    chosen = set(order)
    for i, M in rows:
        if not inside(i, M):
            continue
        d = decompose_world(M)
        mesh = J["nodes"][i]["mesh"]
        material_tris = {}
        for prim in J["meshes"][mesh]["primitives"]:
            mi = prim.get("material")
            name = (J["materials"][mi].get("name") if mi is not None else None) or "mtl_default"
            if name in chosen:
                material_tris[name] = material_tris.get(name, 0) + _prim_tri_count(J, prim)
        # Count each node once per material, regardless of primitive count.
        for name, tris in material_tris.items():
            # Nonrigid transforms must be baked even when their mean scale
            # matches a rigid instance of the same mesh and material.
            k = (mesh, name, round(d["scale"], 6))
            if not d["rigid"]:
                nonrigid_keys.add(k)
                continue
            site_count[k] = site_count.get(k, 0) + 1
            key_tris[k] = tris
            key_rigid[k] = d["rigid"]
    inst_keys = {k for k, n in site_count.items() if n >= min_inst and key_rigid[k]}
    alone_keys = {k for k in site_count if k not in inst_keys}
    print("materials %d of %d | keys %d: %d instanced, %d baked (%.0fs)"
          % (len(chosen), len(weight), len(site_count), len(inst_keys), len(alone_keys), time.time() - t0))

    # ---- pass 2: sites for repeated keys, world geometry for the rest
    sites, err_sum, err_n, worst = {}, 0.0, 0, 0.0
    per_mat_world = {}
    local_centers = {}
    rng = np.random.default_rng(7)
    baked_groups = 0
    for i, M in rows:
        if not inside(i, M):
            continue
        mesh = J["nodes"][i]["mesh"]
        d = decompose_world(M)
        want_inst = any(k[0] == mesh for k in inst_keys)
        want_alone = not d["rigid"] or any(k[0] == mesh for k in alone_keys)
        if not want_inst and not want_alone:
            continue
        if want_inst and d["rigid"]:
            angles = cod_angles_from_rotation(d["rotation"])
            R = rotation_from_cod_angles(*angles)
            worst = max(worst, float(np.abs(R - d["rotation"]).max()))
            emitted_sites = set()
            local_parts = local_groups(J, raw, b0, mesh)
            if mesh not in local_centers:
                sums, counts = {}, {}
                for part in local_parts:
                    material = part["material"]
                    weights = np.bincount(part["faces"].reshape(-1), minlength=len(part["pos"]))
                    sums[material] = sums.get(material, np.zeros(3)) + weights @ part["pos"]
                    counts[material] = counts.get(material, 0) + int(weights.sum())
                local_centers[mesh] = {mat: value / counts[mat] for mat, value in sums.items()}
            for g in local_parts:
                k = (mesh, g["material"], round(d["scale"], 6))
                if k not in inst_keys:
                    continue
                n = len(g["pos"])
                if n:
                    take = rng.choice(n, size=min(4, n), replace=False)
                    v = g["pos"][take]
                    true_world = v @ M[:3, :3].T + M[:3, 3]
                    pred_world = (v * d["scale"]) @ R.T + d["origin"]
                    e = float(np.abs(true_world - pred_world).max())
                    err_sum += e * len(take)
                    err_n += len(take)
                    worst = max(worst, e)
                if k not in emitted_sites:
                    # Keep each material's triangle-corner centroid in place when
                    # a shared model approximates the source's scale/rotation.
                    center = local_centers[mesh][g["material"]]
                    correction = (M[:3, :3] - R * k[2]) @ center
                    sites.setdefault(k, []).append(
                        {"origin": (d["origin"] - anchor + correction).tolist(),
                         "angles": [round(float(x), 9) for x in angles]})
                    emitted_sites.add(k)
        if want_alone:
            for g in node_groups(J, raw, b0, i, M, True):
                # only the groups whose OWN key is baked: taking every chosen material here bakes the
                # instanced geometry a second time (measured: 9.1M compiled triangles instead of 2.5M)
                if g["material"] in chosen and (not d["rigid"] or
                    (mesh, g["material"], round(d["scale"], 6)) in alone_keys):
                    per_mat_world.setdefault(g["material"], []).append(g)
                    baked_groups += 1
    print("sites %d over %d keys; %d baked group(s) (%.0fs)"
          % (sum(len(v) for v in sites.values()), len(sites), baked_groups, time.time() - t0))

    # ---- pass 3: casts
    casts = out / "casts"
    casts.mkdir(exist_ok=True)
    _cache, _cache_roots = _load_geom_cache()
    _cache_stats = {"hits": 0, "misses": 0}

    emitted_names = set()
    def emit_cast(nm, ch, surf, slots):
        """Write one cast, or reuse a geometry-identical cast from the cache index when enabled.
        Cache key is the cast-side geometry hash (see _cast_geom_hash); cached files are copied
        (their bytes carry a per-run meta chunk, so file hashes never match across runs)."""
        if len(nm) > 63 or not re.fullmatch(r"[a-z0-9_]+", nm) or nm.lower() in emitted_names:
            raise ValueError("invalid or duplicate model name: " + nm)
        emitted_names.add(nm.lower())
        dest = str(casts / (nm + ".cast"))
        if _cache is not None:
            gh = _cast_geom_hash(ch["pos"], ch["faces"], surf)
            occ = (_cache.get(gh) or {}).get("occurrences") or []
            for o in occ:
                src_dir = _cache_roots.get(o.get("stage", ""))
                src = os.path.join(src_dir, "casts", o.get("file", "")) if src_dir else ""
                if src and os.path.isfile(src) and cast_matches(src, ch, surf, slots):
                    shutil.copyfile(src, dest)
                    _cache_stats["hits"] += 1
                    return True
            _cache_stats["misses"] += 1
            C.write_cast(dest, nm, [cast_surface(ch, surf)],
                         {surf: slots})
            _cache.setdefault(gh, {"occurrences": []})["occurrences"].append(
                {"stage": out.name, "file": nm + ".cast", "mesh": nm, "tris": ch["tris"]})
            return False
        C.write_cast(dest, nm, [cast_surface(ch, surf)],
                     {surf: slots})
        return False
    # A (mesh, material) pair can appear at more than one scale, and those are different models: the
    # scale is baked into the cast. The model NAME must carry it or the second compile is refused with
    # [BO7_NAME_COLLISION] -- measured on the Giant probe, 77 models became 49.
    scales_of = {}
    for (mesh, mat, sc) in inst_keys:
        scales_of.setdefault((mesh, mat), set()).add(sc)

    def scale_tag(mesh, mat, sc):
        # the tag's precision must be at least the key's: keys round the scale to 1e-6, so a 1e-5 tag
        # gave 23 distinct keys the same name and the build died on [BO7_NAME_COLLISION]
        return "" if len(scales_of[(mesh, mat)]) == 1 else "_s%09d" % int(round(sc * 1000000))

    models, mesh_cache, model_of_key = [], {}, {}
    for k in sorted(inst_keys):
        mesh, mat, sc = k
        if mesh not in mesh_cache:
            mesh_cache[mesh] = local_groups(J, raw, b0, mesh)
        gs = [g for g in mesh_cache[mesh] if g["material"] == mat]
        if not gs:
            continue
        _bd = material_binding(mat_manifest.get(mat), man_p, image_roots, mat)
        slots = cast_slots(_bd)
        textured = bool(slots)
        surf = mat if textured else "mtl_default"
        pos = np.vstack([g["pos"] * sc for g in gs])
        nrm = np.vstack([g["nrm"] for g in gs])
        uv = np.vstack([g["uv"] for g in gs])
        base, faces = 0, []
        for g in gs:
            faces.append(g["faces"] + base)
            base += len(g["pos"])
        chunks = split_faces(np.concatenate(faces), pos, nrm, uv, joined_colors(gs))
        names = []
        for ci, ch in enumerate(chunks):
            nm = safe_model_name(a.prefix, mesh, mat, scale_tag(mesh, mat, sc) +
                                 ("" if len(chunks) == 1 else "_c%d" % ci))
            cached = emit_cast(nm, ch, surf, slots)
            names.append(nm)
            models.append({"name": nm, "material": mat, "material_bound": textured, "kind": "instanced",
                           "tris": ch["tris"], "verts": int(len(ch["pos"])),
                           **({"cached_from_cache": True} if cached else {})})
        model_of_key[k] = names
    inst_models = len(models)

    baked_origins = {}
    for mat in sorted(per_mat_world):
        _bd = material_binding(mat_manifest.get(mat), man_p, image_roots, mat)
        slots = cast_slots(_bd)
        textured = bool(slots)
        surf = mat if textured else "mtl_default"
        for whole in chunk_groups(per_mat_world[mat], anchor):
            parts = spatial_baked_chunks(whole)
            for i, ch in enumerate(parts):
                suffix = whole["suffix"] + ("" if len(parts) == 1 else "_p%d" % i)
                nm = bounded_model_name("%sgeo_mtl_%s%s" % (a.prefix, mat, suffix))
                center = (ch["pos"].min(axis=0) + ch["pos"].max(axis=0)) * 0.5
                baked_origins[nm] = center.tolist()
                ch["pos"] = ch["pos"] - center
                cached = emit_cast(nm, ch, surf, slots)
                models.append({"name": nm, "material": mat, "material_bound": textured, "kind": "baked",
                               "tris": ch["tris"], "verts": int(len(ch["pos"])),
                               **({"cached_from_cache": True} if cached else {})})
    print("casts: %d instanced + %d baked = %d models (%.0fs)"
          % (inst_models, len(models) - inst_models, len(models), time.time() - t0))

    placements = []
    for k, ss in sites.items():
        for s_ in ss:
            for nm in model_of_key.get(k, []):
                placements.append({"model": nm, "origin": s_["origin"], "angles": s_["angles"]})
    for m in models:
        if m["kind"] == "baked":
            placements.append({"model": m["name"], "origin": baked_origins[m["name"]], "angles": [0.0, 0.0, 0.0]})

    model_triangles = {m["name"]: m["tris"] for m in models}
    drawn = sum(model_triangles[p["model"]] for p in placements)
    compiled = int(sum(m["tris"] for m in models))
    stage = {
        "schema": "BW-UNIVERSAL-STAGE-INSTANCED/2", "coordinate_frame": _info["coordinate_frame"], "map": a.map, "glb": glb,
        "materials_manifest": man_p, "anchor": [float(x) for x in anchor],
        "min_instances": min_inst,
        "models": models,
        "materials": sorted({m["material"] for m in models}),
        "unresolved_materials": sorted({m["material"] for m in models if not m["material_bound"]}),
        "instance_keys": len(inst_keys), "baked_keys": len(alone_keys | nonrigid_keys),
        "instance_sites": sum(len(v) for v in sites.values()), "placements": len(placements),
        "models_instanced": inst_models, "models_baked": len(models) - inst_models,
        "triangles_compiled": compiled, "triangles_drawn": drawn,
        "dedup_ratio_by_triangles": round(drawn / max(1, compiled), 2),
        "validation": {"worst_matrix_error": worst,
                       "mean_vertex_error": (err_sum / err_n) if err_n else 0.0,
                       "vertices_checked": err_n},
        "cache_hits": _cache_stats["hits"] if _cache is not None else 0,
        "cache_misses": _cache_stats["misses"] if _cache is not None else 0,
        "secs": round(time.time() - t0, 1),
    }
    provenance = material_provenance(J, stage["materials"], man_p, image_roots, glb)
    provenance_path = out / "material_provenance.json"
    with provenance_path.open("x", encoding="utf-8") as f:
        json.dump(provenance, f, indent=2, sort_keys=True)
    stage["material_provenance"] = {"path": provenance_path.name,
        "sha256": hashlib.sha256(provenance_path.read_bytes()).hexdigest()}
    (out / "stage.json").write_text(json.dumps(stage, indent=1), encoding="utf-8")
    if _cache is not None:
        _idx_path = os.environ.get("BW_ASSET_CACHE_INDEX", "").strip()
        if _idx_path:
            try:
                Path(_idx_path).write_text(json.dumps(
                    {"schema": "bw_asset_cache_geometry/1", "index": _cache}, indent=1), encoding="utf-8")
            except OSError:
                pass
    (out / "placements.json").write_text(json.dumps(
        {"anchor": [float(x) for x in anchor], "placements": placements}, indent=1), encoding="utf-8")
    (out / "bw_models.json").write_text(json.dumps({
        "format": "blackwing-own-map", "version": 1,
        "zone": "kmod_bw_%s_tex" % a.map, "mod_folder": "bw_%s_tex" % a.map,
        "models": [{"name": m["name"], "source": os.path.basename(glb), "placement": None,
                    "radius": None, "surfaces": None, "verts": m["verts"], "tris": m["tris"]}
                   for m in models]}, indent=1), encoding="utf-8")
    print("stage: %d models (%d instanced, %d baked), %d placements"
          % (len(models), inst_models, len(models) - inst_models, len(placements)))
    # missing-material report: what this stage cannot texture, by name and by weight
    mats = sorted({m["material"] for m in models})
    no_albedo = [m for m in mats if not any(x["material"] == m and x["material_bound"] for x in models)]
    alpha_classes = {}
    for m in mats:
        c = source_alpha_class(mat_manifest.get(m))
        alpha_classes[c] = alpha_classes.get(c, 0) + 1
    (out / "missing_materials.json").write_text(json.dumps({
        "schema": "BW-MISSING-MATERIALS/1", "map": a.map, "instanced": True,
        "no_colour_map": [{"material": m, "tris": sum(x["tris"] for x in models if x["material"] == m)}
                          for m in no_albedo],
        "alpha_classes": alpha_classes,
        "alpha_flattened": [m for m in mats if source_alpha_class(mat_manifest.get(m)) != "opaque"],
        "note": ("alpha materials are bound opaque because this linker build has no alpha shader "
                 "profile, so their cut-out edges draw solid; each one is listed"),
    }, indent=1), encoding="utf-8")
    print("geometry: %d triangles compiled for %d drawn (%.1fx reuse)"
          % (compiled, drawn, stage["dedup_ratio_by_triangles"]))
    print("validation: worst matrix error %.2e, mean vertex error %.2e over %d vertices"
          % (worst, (err_sum / err_n) if err_n else 0.0, err_n))
    return 0


def write_placement_gsc(path, zone_id, placements, anchor, map_name=None):
    """A placement script for an instanced stage: three arrays and one loop.

    Measured with acts (`gscc -g bo7 -p bo7`): the unrolled form costs about 0.06-0.1 s of compile
    time PER PLACEMENT (1,000 placements = 95 s, 3,000 = 191 s, and 10,913 timed out at 300 s), while
    the same 1,000 placements written as arrays plus a numeric `for` compile in 1.8 s. A numeric loop
    over `level` fields is fine for this compiler; the project's older note about avoiding `foreach`
    does not apply to it.
    """
    f = re.sub(r"[^a-z0-9_]", "_", zone_id.lower())
    L = "level.bwff_%s" % f
    lines = [
        "// Blackwing universal packer (generated %s): places the instances of zone %s." % (
            time.strftime("%Y-%m-%d"), zone_id),
        "// Every placement was validated against the source node transform when the stage was built.",
        "// The zone comes from Stock Mod Zones (mod.json: requires stock_mod_zones). Visual only: no collision.",
        "#using scripts\\common\\utility;",
        "#using scripts\\common\\callbacks;",
        "",
        "autoexec zm_bwff_%s_init()" % f,
        "{",
        "    level callback::add( #\"player_spawned\", &zm_bwff_%s_spawned );" % f,
        "}",
        "",
        "function zm_bwff_%s_spawned( params )" % f,
        "{",
        "    if ( !utility::iszm() )",
        "        return;",
    ]
    if map_name:
        lines += ["    if ( getdvar( @\"g_mapname\", \"\" ) != \"%s\" )" % C.asset_name(map_name),
                  "        return;"]
    lines += [
        "    if ( isdefined( %s_started ) )" % L,
        "        return;",
        "    %s_started = 1;" % L,
        "    self thread zm_bwff_%s_place();" % f,
        "}",
        "",
        "function zm_bwff_%s_place()" % f,
        "{",
        "    self endon( \"disconnect\" );",
        "    wait 5;",
        "    if ( !isdefined( self ) )",
        "        return;",
        "    %s_n = %d;" % (L, len(placements)),
        "    %s_base = ( %.6f, %.6f, %.6f );" % (L, anchor[0], anchor[1], anchor[2]),
    ]
    for i, p in enumerate(placements):
        o, ang = p["origin"], p["angles"]
        lines.append("    %s_o[%d] = ( %.6f, %.6f, %.6f );" % (L, i, o[0], o[1], o[2]))
        lines.append("    %s_a[%d] = ( %.6f, %.6f, %.6f );" % (L, i, ang[0], ang[1], ang[2]))
        lines.append("    %s_m[%d] = \"%s\";" % (L, i, p["model"]))
    lines += [
        "    for ( i = 0; i < %d; i++ )" % len(placements),
        "    {",
        "        e = spawn( \"script_model\", %s_base + %s_o[i] );" % (L, L),
        "        if ( isdefined( e ) )",
        "        {",
        "            e setmodel( %s_m[i] );" % L,
        "            e.angles = %s_a[i];" % L,
        "            e show();",
        "            %s_placed++;" % L,
        "        }",
        "    }",
        "    self iprintlnbold( \"Blackwing: \" + %s_placed + \" of \" + %s_n + \" model(s) of %s placed\" );"
        % (L, L, zone_id),
        "}", ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")
    return path


def check_gsc_long(path, timeout=900):
    """acts compile with a longer timeout than custom_ff_core.check_gsc's 300 s."""
    acts = C.acts_exe()
    if not acts:
        return None, "acts.exe not found (Kronos compiles the script at launch)"
    import subprocess
    import tempfile
    name = os.path.basename(path)
    with tempfile.TemporaryDirectory() as td:
        t0 = time.time()
        try:
            r = C._run_locked([acts, "gscc", path, "-o", os.path.join(td, os.path.splitext(name)[0]),
                               "-g", "bo7", "-p", "bo7", "--name", "custom_scripts/" + name],
                              capture_output=True, text=True, errors="replace",
                              cwd=os.path.dirname(acts), timeout=timeout)
        except Exception as exc:                                    # noqa: BLE001 - report, never hang
            return False, "timeout after %ds: %s" % (timeout, str(exc)[:120])
        out = os.path.join(td, os.path.splitext(name)[0] + ".gscc")
        ok = r.returncode == 0 and os.path.isfile(out)
        if ok:
            with open(out, "rb") as f:
                ok = f.read(16)[8:16] != bytes(8)
        return bool(ok), "%s in %.1fs" % ("ok" if ok else "FAILED", time.time() - t0)


def cmd_gsc(a):
    out = Path(a.stage)
    stage = json.loads((out / "stage.json").read_text(encoding="utf-8"))
    pl = json.loads((out / "placements.json").read_text(encoding="utf-8"))
    zone = a.zone or ("kmod_bw_%s_tex" % stage["map"])
    name = a.name or ("zm_bwff_" + re.sub(r"[^a-z0-9_]", "_", zone.lower()) + ".gsc")
    path = write_placement_gsc(out / name, zone, pl["placements"], pl["anchor"], a.map_name)
    print("script: %s (%d placements, %d lines)"
          % (path, len(pl["placements"]), len(path.read_text(encoding="utf-8").splitlines())))
    ok, msg = check_gsc_long(str(path))
    print("acts compile:", "not available" if ok is None else msg)
    return 0 if ok is not False else 1


# ------------------------------------------------------------------------------ textures (material doc)
def sha256_file(path, cap=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fit_image(src, cap, out_path):
    """Power-of-two shrink to <= cap on the long edge (the texture-cap lever), else a byte copy."""
    from PIL import Image
    im = Image.open(src)
    w, h = im.size
    if max(w, h) <= cap:
        shutil.copyfile(src, out_path)
        return w, h
    s = cap / float(max(w, h))
    size = (max(1, int(w * s)), max(1, int(h * s)))
    im.convert("RGBA").resize(size, Image.LANCZOS).save(out_path)
    return size


ALPHA_PROFILES = ("opaque", "cutout", "blend")


def source_alpha_class(row):
    """What the export says this material's alpha is: 'opaque', 'cutout', 'blend' or 'auto'.

    This exists because of a measured hard limit. The linker's own words, from its assembly:

        "Opaque lit profile plus emissive maps; source alpha materials are rejected unless
         excluded explicitly by name."

    so an alpha material cannot be honoured by this toolchain at all. Two honest outcomes exist and
    both are recorded rather than hidden: bind it as opaque (edges draw solid -- what
    bw_textured_room does, and what ships today) or exclude it by name (a hole where the fence was).
    Guessing 'cutout' is refused by the compiler with [BO7_MATERIAL_PROFILE_REQUIRED]."""
    row = row or {}
    a = str(row.get("alpha") or "opaque").lower()
    if a == "auto":
        return "cutout" if row.get("alpha_cutoff") is not None else "opaque"
    return a if a in ALPHA_PROFILES else "opaque"


def write_material_doc(per_mat, bindings, mat_manifest, anchor_unused, img_out, cap):
    """-> (doc path, {material: compiled-name}, stats). Content-addressed: one file per unique image."""
    os.makedirs(img_out, exist_ok=True)
    cache = {}      # sha256 -> stored path
    stats = {"unique_images": 0, "reused_images": 0, "synth_normal": 0, "real_normal": 0,
             "albedo_written": 0, "albedo_substituted": 0, "resized": 0, "alpha_resolved": {},
             "alpha_flattened": [], "alpha_preserved": [], "normal_only": 0}
    rows = []
    from PIL import Image
    for name in sorted(per_mat):
        b = bindings.get(name, {})
        alb = (b.get("albedo") or {})
        nor = (b.get("normal") or {})
        normal = None
        # ---- albedo (a material with no colour map cannot be textured at all)
        if alb.get("path"):
            h = sha256_file(alb["path"])
            dst = cache.get(h)
            if not dst:
                dst = os.path.join(img_out, h[:24] + ".png")
                w, hgt = fit_image(alb["path"], cap, dst)
                if max(w, hgt) >= cap:
                    stats["resized"] += 1
                cache[h] = dst
                stats["unique_images"] += 1
            else:
                stats["reused_images"] += 1
            stats["albedo_written"] += 1
            if alb.get("binding") == "substitute":
                stats["albedo_substituted"] += 1
            albedo = {"path": dst}
        elif nor.get("path"):
            # ---- normal-only (Giant t7_water_zm_der_vats): no colour map exists tree-wide.
            # bt7-verified 2026-12-16 (probe_bt7_stage2, p01 PASS): grey-synthesized albedo at
            # the normal's stored resolution + real normal is accepted by compile-bo7-material.
            # Resolution match colour<->normal is mandatory ([BO7_TEXTURE_SIZE]), so the grey
            # albedo is synthesized at exactly the stored normal's size. Never fabricate albedo art.
            nsrc = nor["path"]
            normal = None
            h = "%s@normalonly" % sha256_file(nsrc)
            ndst = cache.get(h)
            if not ndst:
                ndst = os.path.join(img_out, hashlib.sha256(h.encode()).hexdigest()[:24] + ".png")
                nw, nh = fit_image(nsrc, cap, ndst)
                if max(nw, nh) >= cap:
                    stats["resized"] += 1
                cache[h] = ndst
                stats["unique_images"] += 1
            else:
                stats["reused_images"] += 1
                nw, nh = Image.open(ndst).size
            gh = hashlib.sha256(("greyalbedo_%dx%d" % (nw, nh)).encode()).hexdigest()
            gdst = cache.get(gh)
            if not gdst:
                gdst = os.path.join(img_out, gh[:24] + ".png")
                Image.new("RGBA", (nw, nh), (128, 128, 128, 255)).save(gdst)
                cache[gh] = gdst
                stats["unique_images"] += 1
            albedo = {"path": gdst}
            normal = {"path": ndst, "encoding": "xy"}
            stats["real_normal"] += 1
            stats["normal_only"] += 1
        else:
            albedo = None
        # ---- normal: must match the STORED colour map's resolution, not the original's. The linker
        # refuses a mismatch outright ([BO7_TEXTURE_SIZE] Color and normal maps must have the same
        # resolution), so the cap applies first and the normal follows it.
        # (skipped when the normal-only branch above already stored a real normal)
        if albedo and normal is None:
            stored = Image.open(albedo["path"]).size
            normal = None
            if nor.get("path"):
                nsrc = nor["path"]
                nsize = Image.open(nsrc).size
                # a real normal is only usable when its aspect matches the albedo's: same UV layout.
                # A different aspect would be a different UV space, and scaling it into place would
                # be inventing a binding, so those get a flat normal instead and are counted.
                if abs((nsize[0] / float(nsize[1])) - (stored[0] / float(stored[1]))) < 1e-6:
                    # the cache key carries the target size: one normal file used by materials whose
                    # colour maps differ in resolution must be stored once per resolution, or the
                    # linker sees a mismatch it refuses
                    h = "%s@%dx%d" % (sha256_file(nsrc), stored[0], stored[1])
                    dst = cache.get(h)
                    if not dst:
                        # the FILE NAME is a hash of the whole key: truncating the sha prefix itself
                        # would give every resolution the same name and overwrite the others
                        dst = os.path.join(img_out, hashlib.sha256(h.encode()).hexdigest()[:24] + ".png")
                        im = Image.open(nsrc).convert("RGBA")
                        if im.size != stored:
                            im = im.resize(stored, Image.LANCZOS)
                        im.save(dst)
                        cache[h] = dst
                        stats["unique_images"] += 1
                    else:
                        stats["reused_images"] += 1
                    normal = {"path": dst, "encoding": "xy"}
                    stats["real_normal"] += 1
            if normal is None:
                h = hashlib.sha256(("flatnormal_%dx%d" % stored).encode()).hexdigest()
                dst = cache.get(h)
                if not dst:
                    dst = os.path.join(img_out, h[:24] + ".png")
                    Image.new("RGBA", stored, (128, 128, 255, 255)).save(dst)
                    cache[h] = dst
                    stats["unique_images"] += 1
                normal = {"path": dst, "encoding": "xy"}
                stats["synth_normal"] += 1
        elif not albedo:
            normal = None  # no albedo and no normal-only branch hit: truly untextured
        # else: normal-only branch above already stored a real normal - keep it

        row = mat_manifest.get(name) or {}
        sa = source_alpha_class(row)
        stats["alpha_resolved"][sa] = stats["alpha_resolved"].get(sa, 0) + 1
        if sa != "opaque":
            stats["alpha_preserved"].append(name)
        rec = {
            "name": name,
            # MEASURED 2026-12-15, twice: this linker build has NO alpha shader profile. Emitting the
            # source class here ("cutout"/"blend") makes compile-bo7-material refuse the WHOLE document
            # with [BO7_MATERIAL_PROFILE_REQUIRED] (reproduced on global_invisible and
            # mtl_p7_barbed_wire_01_snow). So the doc says opaque and the source class is preserved
            # beside it, which is evidence without breaking the build.
            "alpha": "opaque",
            "source_alpha": sa,
            "gloss_range": row.get("gloss_range") or [0.0, 8.0],
            "metalness_value": row.get("metalness_value", 0.0),
            "roughness_value": row.get("roughness_value", 0.6),
            "techset": row.get("techset") or TECHSET,
        }
        _cut = row.get("alpha_cutoff", row.get("alphaCutoff"))
        if _cut is not None:
            try:
                rec["alpha_cutoff"] = float(_cut)
            except (TypeError, ValueError):
                pass
        if albedo:
            rec["albedo"] = albedo
        if normal:
            rec["normal"] = normal
            rec["layers"] = [{"albedo": albedo, "normal": normal, "normal_scale": 1.0,
                              "roughness_value": rec["roughness_value"],
                              "tint": [1.0, 1.0, 1.0], "uv_scale": [1.0, 1.0]}] if albedo else []
        if albedo:
            rec["sources"] = [{"path": albedo["path"], "semantic": "0x04429A80"},
                              {"path": normal["path"], "semantic": "0x389DD40F"}]
        rows.append(rec)
    return rows, stats


# ---------------------------------------------------------------------------------------------- stages
def cmd_survey(a):
    prof = MAPS[a.map]
    glb = a.glb or prof["glb"]
    man_p = a.materials or prof["materials"]
    for p in (glb, man_p):
        if not os.path.isfile(p):
            raise SystemExit("missing source: " + p)
    t0 = time.time()
    J, raw, b0 = load_glb(glb)
    mat_manifest = load_materials_manifest(man_p)
    image_roots = [os.path.dirname(os.path.normpath(os.path.join(os.path.dirname(man_p), "..", "images")))]
    rows, info = walk_nodes(J)
    per_mat, kept, bbox = select(rows, J, raw, b0,
                                 tuple(a.region) if a.region else None, a.radius, False)

    mats = sorted(per_mat)
    bindings = {m: material_binding(mat_manifest.get(m), man_p, image_roots, m) for m in mats}
    tris = {m: sum(g["tris"] for g in per_mat[m]) for m in mats}
    alb_ok = [m for m in mats if (bindings[m].get("albedo") or {}).get("path")]
    alb_bad = [m for m in mats if m not in alb_ok]
    report = {
        "schema": "BW-UNIVERSAL-PACKER-SURVEY/1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "map": a.map,
        "glb": glb, "materials_manifest": man_p,
        "glb_materials": len(J.get("materials") or []),
        "manifest_materials": len(mat_manifest),
        "joined_glb_to_manifest": sum(1 for m in (J.get("materials") or []) if m.get("name") in mat_manifest),
        "scene": {"mesh_nodes": len(rows),
                  "nodes_not_in_scene": len(info.get("nodes_not_in_scene") or []),
                  "meshes_not_in_scene": len(info.get("meshes_not_in_scene") or [])},
        "region": {"centre": a.region, "radius": a.radius} if a.region else "all",
        "mesh_nodes_selected": kept,
        "materials_selected": len(mats),
        "triangles": int(sum(tris.values())),
        "vertices": int(sum(sum(g["verts"] for g in per_mat[m]) for m in mats)),
        "bbox": bbox,
        "albedo_resolved": len(alb_ok),
        "albedo_missing": len(alb_bad),
        "albedo_coverage_by_triangles": round(sum(tris[m] for m in alb_ok) / max(1, sum(tris.values())), 4),
        "albedo_missing_materials": alb_bad[:40],
        "roles_present": {r: sum(1 for m in mats if (bindings[m].get(r) or {}).get("path"))
                          for r in ("albedo", "normal", "emissive", "specular", "roughness", "occlusion", "gloss")},
        "roles_declared_in_manifest": {r: sum(1 for m in mats if ((mat_manifest.get(m) or {}).get(r)))
                                       for r in ("albedo", "normal", "emissive", "specular", "roughness",
                                                 "occlusion")},
        "top_materials": sorted(({"material": m, "tris": tris[m],
                                 "albedo": (bindings[m].get("albedo") or {}).get("path")} for m in mats),
                                key=lambda r: -r["tris"])[:15],
        "seconds": round(time.time() - t0, 1),
    }
    out = Path(a.out or ("F:/bw_p0_run/packer_survey_%s.json" % a.map))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("%-8s %5d materials  %9d tris  albedo %d/%d (%.1f%% of triangles)  nodes %d  %.0fs"
          % (a.map, len(mats), report["triangles"], len(alb_ok), len(mats),
             100.0 * report["albedo_coverage_by_triangles"], kept, time.time() - t0))
    if alb_bad:
        print("  no colour map (%d): %s" % (len(alb_bad), ", ".join(alb_bad[:6])))
    print("wrote", out)
    return 0


def cmd_stage(a):
    prof = MAPS[a.map]
    glb = a.glb or prof["glb"]
    man_p = a.materials or prof["materials"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    J, raw, b0 = load_glb(glb)
    mat_manifest = load_materials_manifest(man_p)
    image_roots = [os.path.dirname(os.path.normpath(os.path.join(os.path.dirname(man_p), "..", "images")))]
    rows, _info = walk_nodes(J)
    per_mat, kept, bbox = select(rows, J, raw, b0, tuple(a.region) if a.region else None, a.radius, True)
    print("selected %d mesh-node primitives, %d materials, %d triangles (%.0fs)"
          % (kept, len(per_mat), sum(g["tris"] for v in per_mat.values() for g in v), time.time() - t0))

    anchor = np.array(a.anchor if a.anchor else (bbox["centre"] if bbox else [0, 0, 0]), float)
    casts = out / "casts"
    casts.mkdir(exist_ok=True)
    bindings = {m: material_binding(mat_manifest.get(m), man_p, image_roots, m) for m in per_mat}
    excluded_alpha = {}
    if a.exclude_alpha:
        # the linker's own supported path for alpha materials: excluded explicitly by name. The
        # surfaces are then MISSING (a hole where the wire fence was) rather than drawn solid.
        for m in list(per_mat):
            sa = source_alpha_class(mat_manifest.get(m))
            if sa != "opaque":
                excluded_alpha[m] = {"alpha": sa,
                                     "tris": int(sum(g["tris"] for g in per_mat[m]))}
                per_mat.pop(m)
        print("excluded %d alpha material(s) by name (%d triangles) — holes, not solid edges"
              % (len(excluded_alpha), sum(v["tris"] for v in excluded_alpha.values())))
    models, unresolved = [], []
    order = sorted(per_mat, key=lambda m: -sum(g["tris"] for g in per_mat[m]))
    if a.limit:
        order = order[:a.limit]
    # incremental: a cast already written by an earlier run of the SAME stage is not rewritten. The
    # key is (material, triangles) so a geometry or source change still invalidates it.
    prior = {}
    if a.resume and (out / "stage.json").is_file():
        try:
            for m in json.loads((out / "stage.json").read_text(encoding="utf-8")).get("models", []):
                prior[m["name"]] = (m.get("material"), m.get("tris"))
        except Exception:                                            # noqa: BLE001 - a bad prior file just means no reuse
            prior = {}
    reused = 0
    for m in order:
        chunks = chunk_groups(per_mat[m], anchor)
        textured = bool((bindings[m].get("albedo") or {}).get("path"))
        for ch in chunks:
            # the model NAME is the material binding: "<map>geo_mtl_<material>" is what makes a pack
            # pass tools/bw_map_materials_audit.py and what proves in the manifest that it is textured
            name = "%sgeo_mtl_%s%s" % (a.prefix, m, ch["suffix"])
            if prior.get(name) == (m, ch["tris"]) and (casts / (name + ".cast")).is_file():
                if ch.get("color") is not None:
                    saved = C.read_cast(str(casts / (name + ".cast")))["meshes"][0].get("c0")
                    if saved is None or not np.array_equal(saved, np.asarray(ch["color"], dtype=np.float32)):
                        raise ValueError("resume has incompatible vertex colors; use a fresh output directory")
                reused += 1
                models.append({"name": name, "material": m, "material_bound": textured,
                               "tris": ch["tris"], "verts": int(len(ch["pos"]))})
                if not textured:
                    unresolved.append(m)
                continue
            surf_mtl = m if textured else "mtl_default"
            C.write_cast(str(casts / (name + ".cast")), name,
                         [cast_surface(ch, surf_mtl)],
                         {surf_mtl: {"albedo": (bindings[m]["albedo"]["path"] if textured else None),
                                     "normal": None}})
            models.append({"name": name, "material": m, "material_bound": textured,
                           "tris": ch["tris"], "verts": int(len(ch["pos"]))})
            if not textured:
                unresolved.append(m)
    print("casts written: %d models for %d materials%s (%.0fs)"
          % (len(models), len(set(m['material'] for m in models)),
             (", %d reused from an earlier run" % reused) if reused else "", time.time() - t0))

    stage = {"schema": "BW-UNIVERSAL-STAGE/1", "coordinate_frame": _info["coordinate_frame"], "map": a.map, "glb": glb, "materials_manifest": man_p,
             "anchor": anchor.tolist(), "bbox": bbox, "models": models,
             # only the materials that actually have models: otherwise the material document (and the
             # resident images it carries into the zone) covers the whole map while the stage holds
             # --limit of it -- measured at 647 rows for a 69-material stage
             "materials": sorted({m["material"] for m in models}),
             "unresolved_materials": sorted(set(unresolved)),
             "excluded_alpha_materials": excluded_alpha,
             "secs": round(time.time() - t0, 1)}
    (out / "stage.json").write_text(json.dumps(stage, indent=1), encoding="utf-8")
    # bw_models.json shape the material audit reads
    (out / "bw_models.json").write_text(json.dumps({
        "format": "blackwing-own-map", "version": 1,
        "zone": "kmod_bw_%s_tex" % a.map, "mod_folder": "bw_%s_tex" % a.map,
        "models": [{"name": m["name"], "source": os.path.basename(glb), "placement": None,
                    "radius": None, "surfaces": None, "verts": m["verts"], "tris": m["tris"]}
                   for m in models]}, indent=1), encoding="utf-8")
    print("stage: %s  (anchor %s)" % (out / "stage.json", anchor.round(1).tolist()))
    if unresolved:
        print("UNRESOLVED (no colour map, bound to the flat default and labelled): %d" % len(set(unresolved)))
    # missing-material report: what this stage cannot texture, by name and by weight
    tris_of = {m: int(sum(g["tris"] for g in per_mat[m])) for m in per_mat}
    (out / "missing_materials.json").write_text(json.dumps({
        "schema": "BW-MISSING-MATERIALS/1", "map": a.map,
        "no_colour_map": [{"material": m, "tris": tris_of.get(m, 0)} for m in sorted(set(unresolved))],
        "excluded_alpha": excluded_alpha,
        "total_triangles": int(sum(tris_of.values())),
        "untextured_triangles": int(sum(tris_of.get(m, 0) for m in set(unresolved))),
    }, indent=1), encoding="utf-8")
    return 0


def cmd_materials(a):
    """Build the material document from a staged map (no linker needed)."""
    out = Path(a.stage)
    stage = json.loads((out / "stage.json").read_text(encoding="utf-8"))
    mat_manifest = load_materials_manifest(stage["materials_manifest"])
    image_roots = [os.path.dirname(os.path.normpath(os.path.join(
        os.path.dirname(stage["materials_manifest"]), "..", "images")))]
    per_mat = {m: [None] for m in stage["materials"]}     # only names are needed to build the doc
    subs_dirs = [d for d in (getattr(a, "texture_subs", None) or []) if d]
    subs_exclude = {s.strip() for s in (getattr(a, "texture_subs_exclude", None) or []) if s and s.strip()}
    bindings = {m: material_binding(mat_manifest.get(m), stage["materials_manifest"], image_roots, m,
                                    subs_dirs=subs_dirs, subs_exclude=subs_exclude)
                for m in stage["materials"]}
    if subs_exclude:
        kept = sorted(m for m in subs_exclude if m in stage["materials"])
        print("texture-subs excluded (no substitute; neutral normal-only fallback): " + ", ".join(kept))
    rows, stats = write_material_doc(per_mat, bindings, mat_manifest, None, str(out / "mat" / "images"),
                                     a.tex_cap)
    doc = out / "mat" / ("%s.materials.json" % a.map)
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(json.dumps({"adapter": "bo3", "format": "greyhound-materials", "game": "bo3",
                               "version": 1, "materials": rows}, indent=1), encoding="utf-8")
    print("materials: %d rows  unique images %d (reused %d)  real normals %d  synthesised %d  substituted %d  cap %d"
          % (len(rows), stats["unique_images"], stats["reused_images"], stats["real_normal"],
             stats["synth_normal"], stats["albedo_substituted"], a.tex_cap))
    print("alpha resolution:", stats["alpha_resolved"])
    if stats["alpha_flattened"]:
        print("alpha flattened to opaque (edges draw solid; this linker build has no alpha profile): %d"
              % len(stats["alpha_flattened"]))
    print("doc:", doc)
    return 0


ARGV_BUDGET = 24000     # Windows caps a whole command line at 32767 characters; leave headroom


def register_all(names, project, out_dir):
    """Register every model name in as few calls as the command line allows.

    Two measured facts shape this. `register-bo7-models` refuses a second call that re-creates the
    netconststrings asset ([BO7_NAME_COLLISION]) unless it overwrites the SAME output folder it read
    from, and it refuses a folder that does not exist ([IO_ERROR]). So the batches chain in place
    through one directory, exactly as bw_textured_room does, and the folder is made first.
    `run_linker` is not usable here because it clears the step directory before every call.

    Each name costs `--name ` + the name + a space, not just the name: budgeting 3 characters per name
    built one 36k-character command line and the launch failed with
    `[WinError 206] The filename or extension is too long`.
    """
    os.makedirs(out_dir, exist_ok=True)
    prev = project
    batch, chars, batches = [], 0, []
    for n in names:
        cost = len(n) + 8                      # "--name " + n + separator
        # 256 is the linker's own per-call limit ("Provide 1-256 unique lowercase model names"),
        # independent of the command-line budget
        if batch and (chars + cost > ARGV_BUDGET or len(batch) >= 256):
            batches.append(batch)
            batch, chars = [], 0
        batch.append(n)
        chars += cost
    if batch:
        batches.append(batch)
    for i, b in enumerate(batches):
        cmd = [LINKER, "register-bo7-models", "--project", str(prev), "--out", str(out_dir),
               "--name", b[0]]
        for n in b[1:]:
            cmd += ["--name", n]
        r = C._run_locked(cmd, capture_output=True, text=True, errors="replace")
        text = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 0:
            raise SystemExit("register batch %d failed (exit %d): %s"
                             % (i + 1, r.returncode, text.strip()[-800:]))
        prev = Path(out_dir) / "project" / "project.bo7.json"
        print("  registered %d/%d names" % (min((i + 1) * len(b), len(names)), len(names)))
    return prev


def resume_checkpoint(build, models):
    """-> (project_path or None, compiled names, note). Returned project is not None only when
    progress.json is readable, names an existing project, covers exactly these models, and its
    recorded compiled count EQUALS the number of per-model compile reports actually on disk.
    A mismatch (e.g. progress.json written by an older packer that lost a model) is not trusted:
    the caller recompiles from the material project instead of silently skipping models."""
    prog = Path(build) / "progress.json"
    if not prog.is_file():
        return None, set(), "no progress.json"
    try:
        p = json.loads(prog.read_text(encoding="utf-8"))
        pj = Path(str(p.get("project", "")))
        if not pj.is_file():
            return None, set(), "progress.json project is missing: %s" % pj
        total = p.get("total")
        if total is not None and int(total) != len(models):
            return None, set(), "progress.json total %s != %d models in stage.json" % (total, len(models))
        found = {m["name"] for i, m in enumerate(models)
                 if ((Path(build) / ("x%05d" % i)) / "native-model-report.json").is_file()
                 or ((Path(build) / ("m%05d" % i)) / "native-model-report.json").is_file()}
        recorded = p.get("compiled")
        if not isinstance(recorded, int) or isinstance(recorded, bool):
            return None, set(), "progress.json has no integer compiled count"
        if recorded != len(found):
            return None, set(), ("resume count mismatch: progress.json says %d compiled, %d model report(s) "
                                 "on disk; checkpoint not trusted" % (recorded, len(found)))
        return pj, found, "checkpoint ok: %d of %d" % (len(found), len(models))
    except Exception as exc:                                   # noqa: BLE001 - a bad checkpoint just means no resume
        return None, set(), "unreadable progress.json: %s" % exc


def cmd_build(a):
    """Full zone: materials -> models -> register, through custom_ff_core (owner-gated + shared lock)."""
    out = Path(a.stage)
    stage = json.loads((out / "stage.json").read_text(encoding="utf-8"))
    profile_report = C.audit_linker_bundle(LINKER, PROFILE)
    if not profile_report.get("execution_authorized"):
        raise SystemExit("the linker execution gate is closed (owner decision required); stage/materials "
                         "and the survey stay available offline. This is not a bug to work around.")
    build = out / "build"
    build.mkdir(parents=True, exist_ok=True)
    # Disk preflight (prevents disk-full mid-build). Override with BW_MIN_BUILD_FREE_GB.
    import shutil as _shutil
    _min_gb = float(os.environ.get("BW_MIN_BUILD_FREE_GB", "30"))
    _free_gb = _shutil.disk_usage(str(build)).free / (1024**3)
    if _free_gb < _min_gb:
        raise SystemExit("disk preflight failed: %.1f GB free on build drive, need >= %.1f GB (set BW_MIN_BUILD_FREE_GB to override). Build not started." % (_free_gb, _min_gb))
    print("disk preflight: %.1f GB free (min %.1f GB)" % (_free_gb, _min_gb))
    doc = out / "mat" / ("%s.materials.json" % a.map)
    if not doc.is_file():
        raise SystemExit("run the materials stage first: " + str(doc))

    proj = C.run_linker(LINKER, "new-project",
                        ["new-project", "--name", a.name, "--profile", PROFILE], build)
    mrep = build / "compile-bo7-material" / "native-material-report.json"
    C.run_linker(LINKER, "compile-bo7-material",
                 ["compile-bo7-material", "--input", str(doc), "--project", str(proj)], build)
    ids = json.loads(mrep.read_text(encoding="utf-8-sig"))
    mid = {r["name"]: r["hash"] for r in ids["materials"]}
    print("material ids: %d" % len(mid))

    prev = Path(mrep).parent / "project" / "project.bo7.json"
    prev_dir = Path(mrep).parent / "project"
    # ---- ground truth: a model is in the chain if its step directory holds a compile report AND
    # --resume restored the matching checkpoint project. Checking m%05d only missed x%05d runs, and
    # skipping models when prev was not restored from progress.json caused [BO7_REGISTER_MODEL_MISSING].
    compiled = set()
    if a.resume:
        # 2026-12-20 release polish: cross-check progress.json's compiled count against the step reports
        # on disk; an inconsistent checkpoint falls back to the material project (recompile all).
        pj, found, note = resume_checkpoint(build, stage["models"])
        if pj is not None:
            prev, prev_dir = pj, pj.parent
            compiled = found
            print("resuming: %d of %d model(s) already compiled, %d to go (%s)"
                  % (len(compiled), len(stage["models"]), len(stage["models"]) - len(compiled), note))
        else:
            print("resume ignored: %s - compiling from the material project" % note)
    done = set(compiled)
    made, failed = [], []
    model_retries = max(0, int(getattr(a, "model_retries", 1)))
    allow_partial = bool(getattr(a, "allow_partial", False))
    retry_delay = float(getattr(a, "retry_delay", 2.0))
    lock_delay = float(getattr(a, "lock_delay", 15.0))

    def _write_progress():
        try:
            (build / "progress.json").write_text(json.dumps(
                {"project": str(prev), "compiled": len(done), "total": len(stage["models"]),
                 "failed": [{"name": n, "error": e} for n, e in failed]},
                indent=0), encoding="utf-8")
        except Exception:                                           # noqa: BLE001 - never fail a build on the checkpoint
            pass

    for i, m in enumerate(stage["models"]):
        if m["name"] in compiled:
            continue
        mid_id = mid.get(m["material"], FALLBACK_MAT_ID) if m["material_bound"] else FALLBACK_MAT_ID
        # a UNIQUE step directory per model, and a prefix that cannot collide with an earlier pass.
        # Alternating two directories was a bug: run_linker clears the step directory first, so one
        # failed compile left the surviving project in the directory the next iteration wiped.
        step = "x%05d" % i
        try:
            nxt = None
            lock_attempts = 0
            err_attempts = 0
            while True:
                try:
                    nxt = C.run_linker(LINKER, step,
                                       ["compile-bo7-model", "--input", str(out / "casts" / (m["name"] + ".cast")),
                                        "--project", str(prev), "--name", m["name"],
                                        "--scale", "1", "--material", mid_id], build)
                    if not nxt:
                        raise RuntimeError("compile produced no project")
                    break
                except Exception as exc:                            # noqa: BLE001
                    msg = str(exc)
                    # the acts/linker lock is fail-closed and SHARED with every other agent: a busy
                    # lock is not a bad model, so wait for the other build instead of dropping it
                    if "lock busy" in msg.lower() and lock_attempts < 5:
                        lock_attempts += 1
                        if lock_delay > 0:
                            time.sleep(lock_delay)
                        continue
                    # 2026-12-20 (antigravity, after claude_2 pack_17 QA): retry transient non-lock
                    # compile-bo7-model failures once before recording a failure.
                    if err_attempts < model_retries:
                        err_attempts += 1
                        if retry_delay > 0:
                            time.sleep(retry_delay)
                        continue
                    raise
        except Exception as exc:                                    # noqa: BLE001 - continue collecting failures for diagnosis
            failed.append((m["name"], str(exc)[-240:]))
            _write_progress()
            continue
        if not nxt:
            failed.append((m["name"], "compile produced no project"))
            _write_progress()
            continue
        nxt_p, nxt_dir = Path(nxt), Path(nxt).parent
        if prev_dir.resolve() != nxt_dir.resolve():
            shutil.rmtree(prev_dir, ignore_errors=True)
        prev, prev_dir = nxt_p, nxt_dir
        done.add(m["name"])
        # checkpoint after every model, so an interrupted multi-hour link resumes from here
        _write_progress()
        if len(done) % 25 == 0:
            print("  %d/%d models chained" % (len(done), len(stage["models"])))
    made = [m["name"] for m in stage["models"] if m["name"] in done]
    _write_progress()
    print("models chained: %d of %d, failed %d"
          % (len(made), len(stage["models"]), len(failed)))
    for n, e in failed[:6]:
        print("  FAILED %-40s %s" % (n, e.replace("\n", " ")[:150]))

    if failed and not allow_partial:
        print("STOP: refusing to register incomplete pack (%d failed of %d); pass --allow-partial to override"
              % (len(failed), len(stage["models"])))
        return 2

    reg_dir = build / "register"
    prev = register_all(made, prev, reg_dir)
    ff = reg_dir / "fastfiles" / (a.name + ".ff")
    print("zone: %s%s" % (ff, ("  %.1f MB" % (ff.stat().st_size / 1e6)) if ff.is_file() else "  (not produced)"))
    return 0


def cmd_split(a):
    """Split a staged map into zone packs of at most `--pack-size` models.

    Measured 2026-12-15: `register-bo7-models` takes 1-256 names per call and CANNOT be chained — a
    second call on a project that already holds the netconststrings asset fails with
    [BO7_NAME_COLLISION] whatever the output folder. So one zone holds at most 256 models, which is
    why the shipping packs are 250. A map is therefore a set of packs, each with its own zone and its
    own placement script; the game enables them together.
    """
    src = Path(a.stage)
    stage = json.loads((src / "stage.json").read_text(encoding="utf-8"))
    pl = json.loads((src / "placements.json").read_text(encoding="utf-8"))
    out = Path(a.out) if a.out else src / "packs"
    out.mkdir(parents=True, exist_ok=True)
    models = stage["models"]
    size = max(1, min(int(a.pack_size), 256))
    # 2026-12-20 (release polish): the built zone names come from `build --name <name-prefix>pNN`
    # (kmod_bw_kino_v1041_pNN). bw_models.json used to hard-code kmod_bw_<map>_tex_NN, which named a zone
    # that is never built. --zone-prefix makes the pack records name the zone that IS built.
    zone_prefix = (getattr(a, "zone_prefix", None) or "").strip()
    if zone_prefix:
        if not zone_prefix.startswith("kmod_") or len(zone_prefix) + 2 > 63:
            raise SystemExit("split --zone-prefix must start with kmod_ and leave room for the 2-digit pack number")
    by_name = {m["name"]: m for m in models}
    packs = [models[i:i + size] for i in range(0, len(models), size)]
    print("splitting %d models into %d pack(s) of <=%d" % (len(models), len(packs), size))
    for k, group in enumerate(packs, 1):
        d = out / ("pack_%02d" % k)
        d.mkdir(parents=True, exist_ok=True)
        names = {m["name"] for m in group}
        mats = sorted({m["material"] for m in group})
        st = dict(stage)
        st.update({"models": group, "materials": mats, "pack": k, "packs": len(packs),
                   "models_instanced": sum(1 for m in group if m.get("kind") == "instanced"),
                   "models_baked": sum(1 for m in group if m.get("kind") == "baked"),
                   "triangles_compiled": int(sum(m["tris"] for m in group)),
                   "placements": sum(1 for p in pl["placements"] if p["model"] in names)})
        (d / "stage.json").write_text(json.dumps(st, indent=1), encoding="utf-8")
        (d / "placements.json").write_text(json.dumps(
            {"anchor": pl["anchor"],
             "placements": [p for p in pl["placements"] if p["model"] in names]}, indent=1),
            encoding="utf-8")
        (d / "bw_models.json").write_text(json.dumps({
            "format": "blackwing-own-map", "version": 1,
            "zone": (zone_prefix + "%02d" % k) if zone_prefix else "kmod_bw_%s_tex_%02d" % (stage["map"], k),
            "mod_folder": ((zone_prefix + "%02d" % k)[5:] if zone_prefix else "bw_%s_tex_%02d" % (stage["map"], k)),
            "models": [{"name": m["name"], "source": os.path.basename(stage["glb"]), "placement": None,
                        "radius": None, "surfaces": None, "verts": m["verts"], "tris": m["tris"]}
                       for m in group]}, indent=1), encoding="utf-8")
        # hard-link the casts: same volume, no copy, and `build`/`gsc` find the layout they expect
        cd = d / "casts"
        cd.mkdir(exist_ok=True)
        for m in group:
            s = src / "casts" / (m["name"] + ".cast")
            t = cd / (m["name"] + ".cast")
            if s.is_file() and not t.exists():
                try:
                    os.link(s, t)
                except OSError:
                    shutil.copyfile(s, t)
        print("  pack_%02d: %3d models, %5d placements, %4d triangles"
              % (k, len(group), st["placements"], st["triangles_compiled"]))
    (out / "split.json").write_text(json.dumps({
        "source": str(src), "pack_size": size, "packs": len(packs),
        "models": [{"pack": k, "models": len(g), "first": g[0]["name"]}
                   for k, g in enumerate(packs, 1)]}, indent=1), encoding="utf-8")
    print("wrote", out)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Universal material-bearing geometry packer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--map", required=True, choices=sorted(MAPS))
        p.add_argument("--glb", default="")
        p.add_argument("--materials", default="")
        p.add_argument("--region", type=float, nargs=3, metavar=("X", "Y", "Z"))
        p.add_argument("--radius", type=float, default=400.0)
        p.add_argument("--prefix", default="")

    s = sub.add_parser("survey", help="what the source holds and what would ship (read-only)")
    common(s)
    s.add_argument("--out", default="")
    s.set_defaults(fn=cmd_survey)

    t = sub.add_parser("stage", help="build per-material casts (offline)")
    common(t)
    t.add_argument("--out", required=True)
    t.add_argument("--anchor", type=float, nargs=3)
    t.add_argument("--limit", type=int, default=0)
    t.add_argument("--exclude-alpha", action="store_true",
                   help="drop alpha materials by name (holes) instead of binding them opaque (solid edges)")
    t.add_argument("--resume", action="store_true",
                   help="reuse casts already written by an identical earlier run of this stage")
    t.set_defaults(fn=cmd_stage)

    ti = sub.add_parser("stage-instanced",
                        help="hybrid: one cast per repeated (mesh, material, scale) key, baked for the rest")
    common(ti)
    ti.add_argument("--out", required=True)
    ti.add_argument("--anchor", type=float, nargs=3, default=[0.0, 0.0, 0.0],
                    help="world point the placements are relative to (default 0,0,0 = absolute)")
    ti.add_argument("--limit", type=int, default=0)
    ti.add_argument("--min-instances", type=int, default=2,
                    help="a key used this many times or more becomes one model plus placements; "
                         "the rest stay baked (2 is the measured break-even)")
    ti.set_defaults(fn=cmd_stage_instanced)

    g = sub.add_parser("gsc", help="write and acts-compile the placement script for a stage")
    g.add_argument("--stage", required=True)
    g.add_argument("--zone", default="")
    g.add_argument("--name", default="")
    g.add_argument("--map-name", default="")
    g.set_defaults(fn=cmd_gsc)

    sp = sub.add_parser("split", help="split a staged map into <=256-model zone packs")
    sp.add_argument("--stage", required=True)
    sp.add_argument("--out", default="")
    sp.add_argument("--pack-size", type=int, default=250)
    sp.add_argument("--zone-prefix", default="",
                    help="zone name prefix incl. kmod_ (e.g. kmod_bw_kino_v1041_p) so bw_models.json names the built zone")
    sp.set_defaults(fn=cmd_split)

    m = sub.add_parser("materials", help="build the material document from a stage")
    m.add_argument("--map", required=True, choices=sorted(MAPS))
    m.add_argument("--stage", required=True)
    m.add_argument("--tex-cap", type=int, default=512)
    m.add_argument("--texture-subs", action="append", default=[],
                   help="optional folder(s) holding owner-approved substitute albedos (e.g. E:/zm_bo7_propmatch/gw/_subs)")
    m.add_argument("--texture-subs-exclude", action="append", default=[],
                   help="material name(s) that must never take a substitute (identity-changing rows): they keep the neutral normal-only fallback")
    m.set_defaults(fn=cmd_materials)

    b = sub.add_parser("build", help="link a zone from a stage (owner-gated)")
    b.add_argument("--map", required=True, choices=sorted(MAPS))
    b.add_argument("--stage", required=True)
    b.add_argument("--name", required=True)
    b.add_argument("--resume", action="store_true",
                   help="skip models whose step directory already holds a compiled project")
    b.add_argument("--model-retries", type=int, default=1,
                   help="retries for transient non-lock compile-bo7-model failures (default 1)")
    b.add_argument("--allow-partial", action="store_true",
                   help="register surviving models even if one or more model compiles failed")
    b.set_defaults(fn=cmd_build)

    a = ap.parse_args(argv)
    if a.cmd in ("survey", "stage") and not a.prefix:
        a.prefix = MAPS[a.map]["token"]
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
