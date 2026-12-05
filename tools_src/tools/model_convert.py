r"""model_convert.py - OFFLINE model converter: visual_bundle rooms -> BO7-ready model data ("bw_model" folders).

Input  : a visual bundle made by tools/visual_bundle.py (manifest.json + rooms/<room>/<room>.obj/.mtl + textures/).
Output : <bundle>\bw_models\  (one folder per model = per streaming room, plus shared textures):
           index.json                          every model, totals, the format notes
           textures\<name>_col.png / .dds      colour (sRGB) power-of-two, max 2048; DDS = BC7 when a real
                                                encoder is present (model_convert_fix.py verifies the
                                                header), else BC1 (opaque) / BC3 (alpha)
           textures\<name>_nog.png / .dds      packed Normal-Occlusion-Gloss like BO7's 0x48 slot:
                                               R = gloss, G = normal Y, B = occlusion, A = normal X (DDS uncompressed)
           <model>\mesh.json                   bounds, pivot, placement, LOD chain, surfaces, buffer views (glTF-like)
           <model>\lod<N>.bin                  little-endian buffers: position f32x3, normal f32x3, tangent f32x4,
                                               uv0 f32x2, index u16 (u32 when a surface ever needs it)
           <model>\material.json               per surface material: texture set, sort/alpha, source names
           <model>\collision.json              simplified collision: merged axis-aligned boxes (32-unit voxels)
           <model>\<model>_LOD<N>.cast         the same LODs as Cast (MIT, github.com/dtzxporter/cast; Blender/Maya
                                               plugins and community CoD tools read it). Units: cm, like GrayWolf's.

It ONLY writes files under the bundle folder. It never injects into a running game, never patches game / Kronos
binaries or memory and never builds or edits BO7 fastfiles (docs/3d_models_plan.md).

  model_convert.py convert <bundle dir or manifest.json> [--rooms r1,r2] [--lods 1,0.5,0.25,0.1] [--max-tex 2048]
                           [--no-dds] [--no-cast] [--out DIR] [--pow2 nearest|floor] [--mips] [--map-d-composite]
  model_convert.py convert-project <project.json>      (the bundle visual_bundle.py writes for that project)

BO7 facts used (read-only, from our GrayWolf exports of 1,158 BO7 surfaces in 604 models, docs/3d_models_plan.md):
  * 1 game unit = 1 inch; Z up; casts are written in cm (x 2.54);
  * largest surface seen: 32,883 verts / 32,767 triangles -> we split surfaces at 32,000 verts and 32,000 triangles;
  * one UV set (u0), one colour layer (c0), vertex normals; materials: albedo (0x47) + packed NOG (0x48, normal in
    A/G, occlusion B, gloss R), optional others (0x4A ...). LOD0 is what GrayWolf exports; stock models carry 2-4 LODs.
"""
import argparse
import hashlib
import json
import math
import os
import struct
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# model_convert_fix (upgrade #5): optional companion -- the converter
# still works exactly as before when it is not present.
try:
    import model_convert_fix as MCF
except ImportError:
    MCF = None

# texture_pow2_mips (upgrade #4): optional companion -- the converter
# still works exactly as before when it is not present.
try:
    import texture_pow2_mips as TPM
except ImportError:
    TPM = None

# lod0_dedup (follow-up #5): optional companion -- the converter
# still works exactly as before when it is not present.
try:
    import lod0_dedup as L0D
except ImportError:
    L0D = None

# normal_fidelity (Muse 12-01): optional companion -- legacy LANCZOS NOG when absent.
try:
    import normal_fidelity as NF
except ImportError:
    NF = None

# cast_colour (Muse 12-01): optional companion -- no c0 colour layer when absent.
try:
    import cast_colour as _CC
except ImportError:
    _CC = None

# map_d_composite (Muse 12-01 audit item #10, merge d2): optional companion -- records map_d and, only with
# --map-d-composite, writes a NEW *_dissolved.png next to the colour PNG (the source PNG is never overwritten).
# Default off; the converter behaves exactly as before when the module is not present.
try:
    import map_d_composite as MDC
except ImportError:
    MDC = None

# map_build_cache (Muse 12-01, merge d2): per-room convert cache. A room is reused only when its manifest row, OBJ,
# MTL, every texture it names, the convert options and every tools code file (code_version) are unchanged AND every
# recorded output re-hashes OK. BW_BUILD_CACHE=0 or the module missing = convert every room as before.
try:
    import map_build_cache as _MBC
except ImportError:
    _MBC = None

# map_build_timing (Muse 12-01, merge d2): per-stage build timing (stage <name>: <s>s + build_report.json).
# The build works exactly as before when the module is absent.
try:
    from map_build_timing import timed, write_build_report, reset_timings
except ImportError:  # noqa: BLE001 - timing is optional, never break a build
    class timed(object):  # noqa: N801 - matches map_build_timing.timed
        """No-op stand-in: usable as both decorator and context manager."""

        def __init__(self, _stage, _report=None, log=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __call__(self, fn):
            return fn

    def write_build_report(_path, _stages=None, _counts=None):
        return None

    def reset_timings():
        return None

MAX_SURF_VERTS = 32000
_BC7_JOBS = []  # model_convert_fix: texconv jobs for textures that fell back
MAX_SURF_TRIS = 32000
CM = 2.54
VOXEL = 32.0
DEFAULT_LODS = [1.0, 0.5, 0.25, 0.10]

# These presets select only converter controls that already exist and are
# regression-tested: LOD ratios, maximum texture dimension, and mip output.
# They describe offline package preparation; they do not imply BO7 runtime
# support or guarantee in-game performance/fidelity.
QUALITY_PRESETS = {
    "original_fidelity": {
        "label": "Original Fidelity",
        "lods": [1.0, 0.75, 0.5, 0.25, 0.10],
        "max_tex": 4096,
        "pow2": "floor",
        "mips": False,
        "purpose": "retain full converter LOD0 and offer one gentler derived LOD step; allow textures up to 4096px",
        "limitations": "not bit-exact: current conversion may deduplicate/repair mesh data, resize textures, and convert material channels",
    },
    "balanced": {
        "label": "Balanced",
        "lods": list(DEFAULT_LODS),
        "max_tex": 2048,
        "pow2": "floor",
        "mips": False,
        "purpose": "existing converter defaults",
        "limitations": "offline conversion only; source textures may be resized and the exporter applies its existing mesh/material processing",
    },
    "performance": {
        "label": "Performance",
        "lods": [1.0, 0.25, 0.10],
        "max_tex": 1024,
        "pow2": "floor",
        "mips": True,
        "purpose": "smaller offline texture caps and fewer, more reduced derived LODs; runtime impact is unverified",
        "limitations": "mip outputs and smaller files do not establish that BO7/Kronos consumes them or that runtime frame rate improves",
    },
}


def quality_preset_settings(name="balanced"):
    """Return a copy of a supported offline quality preset's existing settings."""
    key = str(name or "balanced").strip().casefold().replace(" ", "_").replace("-", "_")
    aliases = {"original": "original_fidelity", "fidelity": "original_fidelity"}
    key = aliases.get(key, key)
    if key not in QUALITY_PRESETS:
        raise ValueError("unknown quality preset %r; choose %s" % (name, ", ".join(QUALITY_PRESETS)))
    return {**QUALITY_PRESETS[key], "name": key, "lods": list(QUALITY_PRESETS[key]["lods"])}


def _model_cache_options(profile_name, lods, max_tex, dds, cast, pow2, mips, flip_y, bundle):
    """Build cache identity from the profile and all effective output switches."""
    return {
        "quality_profile": profile_name,
        "lods": [float(x) for x in lods],
        "max_tex": int(max_tex),
        "dds": bool(dds),
        "cast": bool(cast),
        "cast_rig": bool(CAST_RIG),
        "pow2": pow2,
        "mips": bool(mips),
        "flip_y": bool(flip_y),
        "map_d_composite": bool(MDC is not None and MDC.OPT_IN),
        "model_prefix": os.path.basename(os.path.normpath(bundle)),
    }


# ------------------------------------------------------------------------------------------------ OBJ
def read_room_obj(path):
    """-> positions (n,3), uvs (m,2), normals (k,3), surfaces {mtl: [(vi,ti,ni) x3 ...]} (0-based, -1 = none)"""
    V, T, N = [], [], []
    surf, cur = {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                a = line.split(); V.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "vt":
                a = line.split(); T.append((float(a[1]), float(a[2])))
            elif c == "vn":
                a = line.split(); N.append((float(a[1]), float(a[2]), float(a[3])))
            elif c == "f ":
                tri = []
                for tok in line.split()[1:4]:
                    p = tok.split("/")
                    tri.append((int(p[0]) - 1, int(p[1]) - 1 if len(p) > 1 and p[1] else -1,
                                int(p[2]) - 1 if len(p) > 2 and p[2] else -1))
                surf.setdefault(cur, []).append(tri)
            elif line.startswith("usemtl"):
                cur = line[7:].strip()
    return (np.array(V, dtype=np.float64).reshape(-1, 3), np.array(T, dtype=np.float64).reshape(-1, 2),
            np.array(N, dtype=np.float64).reshape(-1, 3), surf)


# winding-check patch: what read_room_obj silently drops, and whether the
# winding agrees with the vertex normals. REPORT ONLY -- nothing here is
# preserved into the bundle: the lod<N>.bin layout has one UV view (uv0
# f32x2) and no colour view, so a third vt component, a second UV set or
# vertex colours cannot be carried without a format-version bump.
def _source_obj_audit(path):
    """-> counts of OBJ data read_room_obj drops (see winding_check.py)."""
    out = {"vt_lines": 0, "vt_with_w": 0, "v_lines": 0, "v_vertex_colours": 0,
           "v_homogeneous_w": 0, "faces": 0, "faces_no_vn": 0,
           "four_part_faces": 0, "quad_or_more_faces": 0, "dropped_corners": 0}
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                a = line.split()
                out["v_lines"] += 1
                if len(a) == 5:
                    out["v_homogeneous_w"] += 1
                elif len(a) >= 7:
                    out["v_vertex_colours"] += 1
            elif c == "vt":
                a = line.split()
                out["vt_lines"] += 1
                if len(a) >= 4:
                    out["vt_with_w"] += 1
            elif c == "f ":
                toks = line.split()[1:]
                out["faces"] += 1
                if len(toks) > 3:
                    out["quad_or_more_faces"] += 1
                    out["dropped_corners"] += len(toks) - 3
                # counted per corner token, like winding_check.py
                out["four_part_faces"] += sum(
                    1 for t in toks[:3] if len(t.split("/")) == 4)
                if any(len(t.split("/")) < 3 or not t.split("/")[2] for t in toks[:3]):
                    out["faces_no_vn"] += 1
    return out


def _winding_summary(pos, nrm, idx):
    """-> {tris, decidable, agree, disagree, undecided, pct_disagree, verdict}.

    Must be called on the RAW normals, before fix_normals() (which
    synthesises missing normals from the winding itself). Geometric face
    normal dotted with the mean vertex normal: agree dot > 0, disagree
    dot < 0; zero-area / zero / perpendicular normals are undecidable.
    """
    if not len(idx) or (np.linalg.norm(nrm, axis=1) < 1e-6).all():
        return {"tris": int(len(idx)), "decidable": 0, "agree": 0, "disagree": 0,
                "undecided": int(len(idx)), "pct_disagree": 0.0,
                "verdict": "no_normals" if len(idx) else "undecided"}
    p = pos[idx]
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area3 = np.linalg.norm(cross, axis=1) / 2.0
    ref = (cross * nrm[idx].mean(axis=1)).sum(axis=1)
    mag = np.linalg.norm(cross, axis=1) * np.linalg.norm(nrm[idx].mean(axis=1), axis=1)
    dec = (area3 > 1e-6) & (mag > 1e-12) & (np.abs(ref) > 0)
    n_dec, n_dis = int(dec.sum()), int(((ref < 0) & dec).sum())
    pct = round(100.0 * n_dis / n_dec, 1) if n_dec else 0.0
    verdict = ("consistent" if n_dis == 0 else
               "inverted" if pct >= 90.0 else "mixed") if n_dec else "undecided"
    return {"tris": int(len(idx)), "decidable": n_dec, "agree": int(((ref > 0) & dec).sum()),
            "disagree": n_dis, "undecided": int(len(idx) - n_dec),
            "pct_disagree": pct, "verdict": verdict}


def unify(V, T, N, tris):
    """corner list -> unique vertices (pos, uv, normal) + index array"""
    corners = np.array(tris, dtype=np.int64).reshape(-1, 3)        # (3*ntri, 3)
    key, inv = np.unique(corners, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    pos = V[key[:, 0]]
    uv = np.zeros((len(key), 2))
    if len(T):
        m = key[:, 1] >= 0
        uv[m] = T[key[m, 1]]
    nrm = np.zeros((len(key), 3))
    if len(N):
        m = key[:, 2] >= 0
        nrm[m] = N[key[m, 2]]
    return pos, uv, nrm, inv.reshape(-1, 3)


def face_normals(pos, idx):
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    n = np.cross(b - a, c - a)
    return n


def fix_normals(pos, nrm, idx):
    bad = np.linalg.norm(nrm, axis=1) < 1e-6
    if bad.any():
        acc = np.zeros_like(pos)
        fn = face_normals(pos, idx)
        for k in range(3):
            np.add.at(acc, idx[:, k], fn)
        nrm = np.where(bad[:, None], acc, nrm)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    ln[ln < 1e-12] = 1.0
    return nrm / ln


def tangents(pos, uv, nrm, idx):
    """per-vertex tangent xyz + handedness w (Lengyel)"""
    a, b, c = idx[:, 0], idx[:, 1], idx[:, 2]
    e1, e2 = pos[b] - pos[a], pos[c] - pos[a]
    d1, d2 = uv[b] - uv[a], uv[c] - uv[a]
    r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    ok = np.abs(r) > 1e-12
    r = np.where(ok, 1.0 / np.where(ok, r, 1.0), 0.0)
    sd = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r[:, None]
    td = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r[:, None]
    tan1 = np.zeros_like(pos); tan2 = np.zeros_like(pos)
    for k in (a, b, c):
        np.add.at(tan1, k, sd); np.add.at(tan2, k, td)
    t = tan1 - nrm * np.sum(nrm * tan1, axis=1, keepdims=True)
    ln = np.linalg.norm(t, axis=1, keepdims=True)
    fallback = np.cross(nrm, np.array([0.0, 0.0, 1.0]))
    fallback[np.linalg.norm(fallback, axis=1) < 1e-6] = (1.0, 0.0, 0.0)
    t = np.where(ln > 1e-9, t / np.where(ln > 1e-9, ln, 1.0), fallback / np.linalg.norm(fallback, axis=1, keepdims=True))
    w = np.where(np.sum(np.cross(nrm, t) * tan2, axis=1) < 0.0, -1.0, 1.0)
    return np.hstack([t, w[:, None]])


UV_AREA_EPS = 1e-10      # a triangle with less UV area than this has "no" texture space
POS_AREA_EPS = 1e-6      # ... while it still has real 3D area (square inches) -> its texture is smeared


def tri_areas(pos, uv, idx):
    """-> (3D area, UV area) per triangle"""
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    a3 = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2.0
    p, q, r = uv[idx[:, 0]], uv[idx[:, 1]], uv[idx[:, 2]]
    a2 = np.abs((q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1]) - (r[:, 0] - p[:, 0]) * (q[:, 1] - p[:, 1])) / 2.0
    return a3, a2


def flat_uv_count(pos, uv, idx):
    """triangles with real 3D area but (almost) no UV area: the texture is smeared across them"""
    if not len(idx):
        return 0
    a3, a2 = tri_areas(pos, uv, idx)
    return int(((a3 > POS_AREA_EPS) & (a2 < UV_AREA_EPS)).sum())


def uv_check(uv, idx, pos=None):
    fin = np.isfinite(uv).all(axis=1)
    a, b, c = uv[idx[:, 0]], uv[idx[:, 1]], uv[idx[:, 2]]
    area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])) / 2.0
    out = {"non_finite": int((~fin).sum()), "zero_area_tris": int((area < 1e-10).sum()),
           "range": [round(float(uv[fin].min()), 3), round(float(uv[fin].max()), 3)] if fin.any() else None,
           # advisory only (11-30): tiling UVs beyond +-16 come straight from the source OBJ; no BO7 limit is verified
           "outside_pm16": int((np.abs(uv[fin]) > 16).any(axis=1).sum()) if fin.any() else 0,
           "outside_pm16_advisory": True}
    if pos is not None:
        out["uv_flattened"] = flat_uv_count(pos, uv, idx)
    out["ok"] = out["non_finite"] == 0 and out.get("uv_flattened", 0) == 0
    return out


def uv_islands(pos, uv, idx):
    """island id per vertex: vertices joined by a triangle edge, or sitting at the same position with the SAME UV,
    belong together. unify() splits vertices at UV seams (and at hard normals); the second rule re-joins the
    normal-only splits, so islands follow the real UV seams. numpy union-find (no scipy), min-label + pointer jumps."""
    nv = len(pos)
    lab = np.arange(nv, dtype=np.int64)
    if not len(idx):
        return lab
    e = [idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [0, 2]]]
    key = np.round(np.hstack([pos, uv * 4096.0]), 3)
    _uk, grp = np.unique(key, axis=0, return_inverse=True)
    grp = grp.reshape(-1)
    order = np.arange(nv, dtype=np.int64)
    first = np.full(grp.max() + 1, nv, dtype=np.int64)
    np.minimum.at(first, grp, order)                  # lowest vertex index of each (pos, uv) group
    same = first[grp] != order
    if same.any():
        e.append(np.column_stack([order[same], first[grp][same]]))
    e = np.vstack(e)
    for _ in range(100):
        m = np.minimum(lab[e[:, 0]], lab[e[:, 1]])
        new = lab.copy()
        np.minimum.at(new, e[:, 0], m)
        np.minimum.at(new, e[:, 1], m)
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    return np.unique(lab, return_inverse=True)[1].reshape(-1)


def uv_density(pos, uv, idx):
    """median UV units per inch along the triangle edges (0 when there is no usable UV)"""
    if not len(idx):
        return 0.0
    a, b = idx[:, 0], idx[:, 1]
    dp = np.linalg.norm(pos[b] - pos[a], axis=1)
    du = np.linalg.norm(uv[b] - uv[a], axis=1)
    ok = (dp > 1e-9) & np.isfinite(du)
    return float(np.median(du[ok] / dp[ok])) if ok.any() else 0.0


# ------------------------------------------------------------------------------------------------ LOD (vertex clustering)
UV_CELL_K = 1.0          # UV cell = position cell x UV density x this: vertices whose UVs differ by more than ~one
                         # cell's worth of texture are never merged (11-30: LOD1-3 had 4,394 UV-flattened triangles)


def cluster(pos, uv, nrm, idx, cell, island=None, dens=0.0):
    """vertex clustering on a cell grid, split by normal octant + UV island + UV cell, so sharp edges AND
    UV seams survive and a cluster never averages far-apart UVs (that flattened LOD textures before 11-30)"""
    q = np.floor(pos / cell).astype(np.int64)
    oct_ = (nrm > 0).astype(np.int64) @ np.array([1, 2, 4])
    cols = [q, oct_]
    if island is not None:
        cols.append(island)
    if dens > 0.0:
        uvc = cell * dens * UV_CELL_K
        if uvc > 0.0:
            cols.append(np.floor(np.nan_to_num(uv) / uvc).astype(np.int64))
    keys = np.column_stack(cols)
    uk, lab = np.unique(keys, axis=0, return_inverse=True)
    lab = lab.reshape(-1)
    n = len(uk)
    cnt = np.bincount(lab, minlength=n).astype(np.float64)[:, None]
    P = np.zeros((n, 3)); U = np.zeros((n, 2)); Nn = np.zeros((n, 3))
    np.add.at(P, lab, pos); np.add.at(U, lab, uv); np.add.at(Nn, lab, nrm)
    P /= cnt; U /= cnt
    ln = np.linalg.norm(Nn, axis=1, keepdims=True); ln[ln < 1e-12] = 1.0
    Nn /= ln
    t = lab[idx]
    keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    t = t[keep]
    if len(t):
        t = np.unique(np.sort(t, axis=1) * 0 + t, axis=0)  # drop exact duplicates, keep winding
    used = np.unique(t)
    remap = -np.ones(n, dtype=np.int64); remap[used] = np.arange(len(used))
    return P[used], U[used], Nn[used], remap[t]


def simplify(pos, uv, nrm, idx, ratio):
    if ratio >= 0.999 or len(idx) < 64:
        return pos, uv, nrm, idx, 0.0
    target = max(16, int(len(idx) * ratio))
    ext = float(np.max(pos.max(axis=0) - pos.min(axis=0))) or 1.0
    island = uv_islands(pos, uv, idx)
    dens = uv_density(pos, uv, idx)
    lo, hi = ext / 4096.0, ext / 2.0
    best = None
    for _ in range(14):
        mid = math.sqrt(lo * hi)
        r = cluster(pos, uv, nrm, idx, mid, island, dens)
        if len(r[3]) > target:
            lo = mid
        else:
            hi = mid
            best = r + (mid,)
        if best and abs(len(best[3]) - target) < 0.08 * target:
            break
    if best is None:
        r = cluster(pos, uv, nrm, idx, hi, island, dens)
        best = r + (hi,)
    # reject cell sizes whose collapses flatten UVs: refine (more triangles) until no triangle that is flat in UV
    # but not in 3D is left beyond what the source already had
    base = flat_uv_count(pos, uv, idx)
    cell = best[4]
    for _ in range(8):
        if flat_uv_count(best[0], best[1], best[3]) <= base:
            break
        cell *= 0.7
        if cell < ext / 4096.0:
            break
        best = cluster(pos, uv, nrm, idx, cell, island, dens) + (cell,)
    return best


# ------------------------------------------------------------------------------------------------ surfaces
def split_surface(pos, uv, nrm, tan, idx, max_tris=None, max_verts=None):
    """chunks of <= MAX_SURF_TRIS triangles AND <= MAX_SURF_VERTS vertices (or the given limits)"""
    max_tris, max_verts = max_tris or MAX_SURF_TRIS, max_verts or MAX_SURF_VERTS
    out, start = [], 0
    while start < len(idx):
        end = min(len(idx), start + max_tris)
        while True:
            part = idx[start:end]
            used = np.unique(part)
            if len(used) <= max_verts or end - start <= 1:
                break
            end = start + max(1, (end - start) * max_verts // len(used) - 1)
        remap = -np.ones(len(pos), dtype=np.int64); remap[used] = np.arange(len(used))
        out.append((pos[used], uv[used], nrm[used], tan[used], remap[part]))
        start = end
    return out


# ------------------------------------------------------------------------------------------------ collision
def collision_boxes(tris_world, voxel=VOXEL, max_boxes=4096):
    """triangles -> occupied voxels (surface sampling) -> greedy merge into boxes (x runs, then y, then z)"""
    if not len(tris_world):
        return [], 0
    a, b, c = tris_world[:, 0], tris_world[:, 1], tris_world[:, 2]
    pts = [a, b, c, (a + b + c) / 3.0]
    ln = np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - a, axis=1))
    big = ln > voxel
    if big.any():                                    # extra samples on big triangles
        A, B, C = a[big], b[big], c[big]
        steps = 6
        for i in range(steps + 1):
            for j in range(steps + 1 - i):
                u, v = i / steps, j / steps
                pts.append(A + (B - A) * u + (C - A) * v)
    P = np.vstack(pts)
    vox = np.unique(np.floor(P / voxel).astype(np.int64), axis=0)
    occ = {tuple(v) for v in vox}
    boxes = []
    done = set()
    for v in sorted(occ):
        if v in done:
            continue
        x, y, z = v
        x1 = x
        while (x1 + 1, y, z) in occ and (x1 + 1, y, z) not in done:
            x1 += 1
        y1 = y
        while all((xx, y1 + 1, z) in occ and (xx, y1 + 1, z) not in done for xx in range(x, x1 + 1)):
            y1 += 1
        z1 = z
        while all((xx, yy, z1 + 1) in occ and (xx, yy, z1 + 1) not in done for xx in range(x, x1 + 1)
                  for yy in range(y, y1 + 1)):
            z1 += 1
        for xx in range(x, x1 + 1):
            for yy in range(y, y1 + 1):
                for zz in range(z, z1 + 1):
                    done.add((xx, yy, zz))
        boxes.append([x * voxel, y * voxel, z * voxel, (x1 + 1) * voxel, (y1 + 1) * voxel, (z1 + 1) * voxel])
    return boxes[:max_boxes], len(vox)


# ------------------------------------------------------------------------------------------------ textures
_TEX_DONE = {}


def pow2_floor(n):
    return 1 << max(2, int(math.floor(math.log2(max(4, n)))))


def pow2_nearest(n):
    # texture_pow2_mips: nearest power of two in log space (see
    # texture_pow2_mips.pow2_nearest, the canonical implementation).
    n = max(4, int(n))
    _lo = 1 << int(math.floor(math.log2(n)))
    _hi = _lo << 1
    return _hi if n * n >= _lo * _hi else _lo


def convert_textures(mat, tex_src_dir, tex_out, max_tex, dds, log, pow2="floor", mips=False, flip_y=False):
    """one source material -> colour + NOG texture set (cached per source file)"""
    from PIL import Image
    if pow2 not in ("nearest", "floor"):
        raise ValueError("pow2 mode must be 'nearest' or 'floor', got %r" % (pow2,))
    res = {"colour": None, "nog": None, "notes": []}
    col_name = mat.get("colour_map")
    nrm_name = mat.get("normal_map")
    gloss = 0.25                                    # source mtl Ks 0.1 -> a matte default; documented assumption
    key = (col_name, nrm_name, pow2, mips, flip_y)  # texture_pow2_mips / normal_fidelity: these change the output
    if key in _TEX_DONE:
        return _TEX_DONE[key]
    base = os.path.splitext(col_name or nrm_name or mat["name"])[0]
    base = base[:-2] if base.endswith("_c") else base
    # Materials can share a colour map while using different normal maps.
    # Include both source names so exporting one material cannot overwrite another.
    texture_id = hashlib.blake2s(json.dumps(key).encode("utf-8"), digest_size=6).hexdigest()
    base = "%s_%s" % (base[:48], texture_id)
    size = None
    if col_name and os.path.isfile(os.path.join(tex_src_dir, col_name)):
        im = Image.open(os.path.join(tex_src_dir, col_name))
        has_a = im.mode in ("RGBA", "LA", "PA") and im.convert("RGBA").getextrema()[3][0] < 250
        im = im.convert("RGBA" if has_a else "RGB")
        w, h = im.size
        if TPM is not None:
            size, _psz = TPM.pow2_size(w, h, pow2, max_tex)
        else:  # no companion module: same rule, local functions only
            _fn = pow2_nearest if pow2 == "nearest" else pow2_floor
            size = (min(max_tex, _fn(w)), min(max_tex, _fn(h)))
        if size != (w, h):
            im = im.resize(size, Image.LANCZOS)
            res["notes"].append("colour resized %dx%d -> %dx%d (power of two, %s, max %d)" % (w, h, size[0], size[1], pow2, max_tex))
        p = os.path.join(tex_out, base + "_col.png")
        im.save(p)
        res["colour"] = {"png": "textures/" + os.path.basename(p), "size": list(size), "srgb": True, "alpha": has_a,
                         "semantic": "0x47 albedo", "target_format": "BC7 sRGB (BC1 when opaque is enough)"}
        if mips and TPM is not None:
            # texture_pow2_mips: PNG sidecar mip levels (level 0 is the file above)
            res["colour"]["mips"] = TPM.write_png_mips(im, p, kind="colour", url_prefix="textures/")
            res["notes"].append("colour PNG mips: %d levels" % res["colour"]["mips"]["levels"])
        if dds:
            dp = p[:-4] + ".dds"
            if mips and TPM is not None:
                # texture_pow2_mips: texconv -m 0 (full mip chain) when an
                # encoder exists; honest fallback + mip job otherwise.
                enc = TPM.encode_dds_with_mips(im, dp, srgb=True, kind="colour")
                res["colour"]["dds"] = "textures/" + os.path.basename(dp)
                res["colour"]["dds_format"] = enc["dds_format"]
                res["colour"]["bc7_status"] = enc["bc7_status"]
                res["colour"]["dds_mip_levels"] = enc["dds_mip_levels"]
                if enc.get("mip_job") is not None:
                    _BC7_JOBS.append(enc["mip_job"])
            elif MCF is not None:
                # model_convert_fix: real BC7 when an encoder exists,
                # verified by header; honest fallback otherwise.
                enc = MCF.encode_dds(im, dp, srgb=True, kind="colour")
                res["colour"]["dds"] = "textures/" + os.path.basename(dp)
                res["colour"]["dds_format"] = enc["dds_format"]
                res["colour"]["bc7_status"] = enc["bc7_status"]
                if enc["bc7_status"] != "encoded":
                    _BC7_JOBS.append(MCF.bc7_job(res["colour"]["png"], res["colour"]["dds"], True))
            else:
                im.convert("RGBA").save(dp, pixel_format="DXT5" if has_a else "DXT1")
                res["colour"]["dds"] = "textures/" + os.path.basename(dp)
                res["colour"]["dds_format"] = "BC3/DXT5" if has_a else "BC1/DXT1"
        if mips and TPM is None:
            res["notes"].append("mips requested but texture_pow2_mips.py is not present - written without mips")
    else:
        res["notes"].append("no colour map (stock BO3 material: re-skin in BO7)")
    # NOG: normal X -> A, normal Y -> G, occlusion -> B, gloss -> R
    nsize = size or (256, 256)
    if nrm_name and os.path.isfile(os.path.join(tex_src_dir, nrm_name)):
        _nm_src = Image.open(os.path.join(tex_src_dir, nrm_name))
        if size is None:
            # no colour map: size the NOG from the normal map itself,
            # with the same --pow2 rule (was: flat 256x256 default)
            if TPM is not None:
                nsize, _npsz = TPM.pow2_size(_nm_src.size[0], _nm_src.size[1], pow2, max_tex)
            else:
                _fn = pow2_nearest if pow2 == "nearest" else pow2_floor
                nsize = (min(max_tex, _fn(_nm_src.size[0])), min(max_tex, _fn(_nm_src.size[1])))
            res["notes"].append("NOG sized %dx%d -> %dx%d from normal map (power of two, %s)"
                                % (_nm_src.size[0], _nm_src.size[1], nsize[0], nsize[1], pow2))
    if NF is not None:
        # normal_fidelity (Muse 12-01): BOX area-average + 3D renormalise
        # instead of LANCZOS on raw X/Y bytes (which tilted detailed normals
        # towards +Z); optional map_ao / map_gloss into B / R.
        _textures = mat.get("textures") or {}

        def _src(name):
            return os.path.join(tex_src_dir, name) if name and os.path.isfile(os.path.join(tex_src_dir, name)) else None

        _arr, _rep = NF.build_nog(_src(nrm_name), nsize, gloss=gloss,
                                  occlusion_path=_src(_textures.get("map_ao") or _textures.get("map_occlusion")),
                                  gloss_path=_src(_textures.get("map_gloss")), flip_y=flip_y)
        nog = Image.fromarray(_arr, "RGBA")
        res["notes"].extend([_rep["note"], _rep["occlusion_note"], _rep["gloss_note"]])
        _nog_extra = {"renormalized": True, "normal_y_flipped": bool(flip_y), "resample": "BOX + renormalize",
                      "legacy_vs_renorm_deg": _rep["legacy_vs_renorm_deg"]}
    else:
        if nrm_name and os.path.isfile(os.path.join(tex_src_dir, nrm_name)):
            nm = _nm_src.convert("RGB").resize(nsize, Image.LANCZOS)
            arr = np.asarray(nm).astype(np.uint8)
            nx, ny = arr[:, :, 0], arr[:, :, 1]
            res["notes"].append("normal map from source (tangent space, +Y as authored)")
        else:
            nx = np.full((nsize[1], nsize[0]), 128, np.uint8); ny = nx.copy()
            res["notes"].append("flat normal (no source normal map)")
        if flip_y:
            ny = (255 - ny.astype(np.int32)).astype(np.uint8)
        occ = np.full_like(nx, 255)
        gl = np.full_like(nx, int(round(gloss * 255)))
        nog = Image.fromarray(np.dstack([gl, ny, occ, nx]), "RGBA")
        _nog_extra = {"renormalized": False, "normal_y_flipped": bool(flip_y), "resample": "LANCZOS (legacy)"}
    p = os.path.join(tex_out, base + "_nog.png")
    nog.save(p)
    res["nog"] = {"png": "textures/" + os.path.basename(p), "size": list(nsize), "srgb": False,
                  "layout": {"R": "gloss", "G": "normal_y", "B": "occlusion", "A": "normal_x"},
                  "semantic": "0x48 normal/occlusion/gloss", "gloss_default": gloss,
                  "target_format": "BC7 linear (or BC5 for normal XY + separate gloss/occlusion)"}
    res["nog"].update(_nog_extra)
    if mips and TPM is not None:
        # texture_pow2_mips: PNG sidecar mip levels, normals renormalised per level
        res["nog"]["mips"] = TPM.write_png_mips(nog, p, kind="nog", url_prefix="textures/")
        res["notes"].append("NOG PNG mips: %d levels (normals renormalised: %s)"
                            % (res["nog"]["mips"]["levels"], res["nog"]["mips"]["renormalized"]))
    if dds:
        dp = p[:-4] + ".dds"
        if mips and TPM is not None:
            enc = TPM.encode_dds_with_mips(nog, dp, srgb=False, kind="nog")
            res["nog"]["dds"] = "textures/" + os.path.basename(dp)
            res["nog"]["dds_format"] = enc["dds_format"]
            res["nog"]["bc7_status"] = enc["bc7_status"]
            res["nog"]["dds_mip_levels"] = enc["dds_mip_levels"]
            if enc.get("mip_job") is not None:
                _BC7_JOBS.append(enc["mip_job"])
        elif MCF is not None:
            # model_convert_fix: BC7 for the packed NOG when an
            # encoder exists (verified); uncompressed otherwise.
            enc = MCF.encode_dds(nog, dp, srgb=False, kind="nog")
            res["nog"]["dds"] = "textures/" + os.path.basename(dp)
            res["nog"]["dds_format"] = enc["dds_format"]
            res["nog"]["bc7_status"] = enc["bc7_status"]
            if enc["bc7_status"] != "encoded":
                _BC7_JOBS.append(MCF.bc7_job(res["nog"]["png"], res["nog"]["dds"], False))
        else:
            nog.save(dp)                          # uncompressed RGBA: lossless hand-off, compress in the builder
            res["nog"]["dds"] = "textures/" + os.path.basename(dp)
            res["nog"]["dds_format"] = "uncompressed A8R8G8B8"
    _TEX_DONE[key] = res
    return res


# ------------------------------------------------------------------------------------------------ Cast writer
def _cast_prop(name, t, data):
    nb = name.encode("utf-8")
    if t == "s":
        payload = data.encode("utf-8") + b"\0"
        return struct.pack("<2sHI", b"s", len(nb), 1) + nb + payload
    tid = t[::-1].encode("ascii")    # 2 raw bytes, as cast.py writes them: "3v" for v3; "h" + a zero byte for h
    fmt = {"b": "B", "h": "H", "i": "I", "l": "Q", "f": "f", "v2": "f", "v3": "f", "v4": "f"}[t]
    arr = np.asarray(data)
    flat = arr.reshape(-1)
    count = len(flat) // {"v2": 2, "v3": 3, "v4": 4}.get(t, 1)
    np_t = {"B": np.uint8, "H": np.uint16, "I": np.uint32, "Q": np.uint64, "f": np.float32}[fmt]
    return struct.pack("<2sHI", tid, len(nb), count) + nb + flat.astype(np_t).tobytes()


def _cast_node(nid, nhash, props, kids=()):
    body = b"".join(props) + b"".join(kids)
    return struct.pack("<IIQII", nid, 24 + len(body), nhash, len(props), len(kids)) + body


CAST = {"root": 0x746F6F72, "model": 0x6C646F6D, "mesh": 0x6873656D, "material": 0x6C74616D, "file": 0x656C6966,
        "skeleton": 0x6C656B73, "bone": 0x656E6F62}
CAST_RIG = False                      # --cast-static-rig (off = the same .cast files as before)
RIG_MAX_TRIS, RIG_MAX_VERTS = 8000, 6000   # strict importers tear or refuse bigger surfaces


def static_rig_surfaces(surfaces):
    """cast surfaces for strict importers: every face wound with its vertex normals, then small surfaces"""
    out = []
    for pos, uv, nrm, tan, idx, mname in surfaces:
        idx = np.asarray(idx).reshape(-1, 3)
        if len(idx):
            p = np.asarray(pos, dtype=np.float64)[idx]
            face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
            bad = (face * np.asarray(nrm, dtype=np.float64)[idx].sum(axis=1)).sum(axis=1) < 0
            idx = idx.copy()
            idx[bad] = idx[bad][:, [0, 2, 1]]
        out += [c + (mname,) for c in split_surface(pos, uv, nrm, tan, idx, RIG_MAX_TRIS, RIG_MAX_VERTS)]
    return out


def write_cast(path, model_name, surfaces, mats, rig=None):
    """surfaces: [(pos, uv, nrm, tan, idx, mat_name)], positions in inches -> written in cm.
    rig (default CAST_RIG): one bone "tag_origin", every vertex weighted 1.0 to it, small surfaces"""
    rig = CAST_RIG if rig is None else rig
    if rig:
        surfaces = static_rig_surfaces(surfaces)
    h = [1000]

    def nh():
        h[0] += 1
        return h[0]
    _mats_by = {m["name"]: m for m in mats} if _CC is not None else {}  # cast_colour
    mat_nodes, mat_hash = [], {}
    for m in mats:
        files, props = [], [_cast_prop("n", "s", m["name"]), _cast_prop("t", "s", "pbr")]
        for slot, k in (("albedo", "colour"), ("normal", "nog")):
            t = (m.get("textures") or {}).get(k)
            if t:
                fh = nh()
                files.append(_cast_node(CAST["file"], fh, [_cast_prop("p", "s", "../" + t["png"])]))
                props.append(_cast_prop(slot, "l", [fh]))
        mh = nh()
        mat_hash[m["name"]] = mh
        mat_nodes.append(_cast_node(CAST["material"], mh, props, files))
    meshes = []
    for i, (pos, uv, nrm, tan, idx, mname) in enumerate(surfaces):
        props = [_cast_prop("n", "s", "%s_s%d" % (model_name, i)),
                 _cast_prop("vp", "v3", pos * CM), _cast_prop("vn", "v3", nrm), _cast_prop("vt", "v3", tan[:, :3]),
                 _cast_prop("u0", "v2", np.column_stack([uv[:, 0], 1.0 - uv[:, 1]])), _cast_prop("ul", "b", [1]),
                 _cast_prop("f", "i" if len(pos) > 65535 else "h", idx.reshape(-1))]
        if _CC is not None:  # cast_colour: c0/cl after ul, before f (GrayWolf order); scalar-only materials
            _c0 = _CC.decide_colour(_mats_by.get(mname, {}))
            if _c0["present"]:
                props.insert(-1, _cast_prop("c0", "v4", _CC.colour_layer(len(pos), _c0)))
                props.insert(-1, _cast_prop("cl", "b", [1]))
        if rig:
            props[-1:-1] = [_cast_prop("mi", "b", [1]), _cast_prop("wb", "b", np.zeros(len(pos), np.uint8)),
                            _cast_prop("wv", "f", np.ones(len(pos), np.float32))]
        if mname in mat_hash:
            props.append(_cast_prop("m", "l", [mat_hash[mname]]))
        meshes.append(_cast_node(CAST["mesh"], nh(), props))
    skel = []
    if rig:
        bone = _cast_node(CAST["bone"], nh(), [_cast_prop("n", "s", "tag_origin"), _cast_prop("p", "i", [0xFFFFFFFF]),
                                               _cast_prop("lp", "v3", [0.0, 0.0, 0.0]),
                                               _cast_prop("lr", "v4", [0.0, 0.0, 0.0, 1.0])])
        skel = [_cast_node(CAST["skeleton"], nh(), [], [bone])]
    model = _cast_node(CAST["model"], nh(), [_cast_prop("n", "s", model_name)], skel + meshes + mat_nodes)
    root = _cast_node(CAST["root"], nh(), [], [model])
    with open(path, "wb") as f:
        f.write(struct.pack("<IIII", 0x74736163, 1, 1, 0) + root)


# ------------------------------------------------------------------------------------------------ one model
def convert_room(bundle, room, out_root, lods, max_tex, dds, cast, log, pow2="floor", mips=False, flip_y=False):
    rid = room["room"]
    objp = os.path.join(bundle, room["mesh"]["file"])
    V, T, N, surf = read_room_obj(objp)
    src_audit = _source_obj_audit(objp)  # winding-check patch: report dropped OBJ data
    if not len(V):
        return None
    model = "bw_%s_%s" % (os.path.basename(os.path.normpath(bundle)), rid)
    mdir = os.path.join(out_root, rid)
    os.makedirs(mdir, exist_ok=True)
    tex_out = os.path.join(out_root, "textures")
    os.makedirs(tex_out, exist_ok=True)
    lo, hi = V.min(axis=0), V.max(axis=0)
    pivot = np.array([(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2]])
    mats_by = {m["name"]: m for m in room["materials"]}
    try:  # material_scalars (Muse 12-01): MTL scalars (Kd/Ks/Ns/d/Tr/illum) for this room
        import material_scalars as _MS
        _scalars = _MS.scalars_for_room(bundle, room)
    except Exception:  # noqa: BLE001 - optional companion; old behaviour when absent
        _MS, _scalars = None, {}
    material_rows, surfaces_lod0 = [], []
    winding_by_mname = {}  # winding-check patch: per-material LOD0 winding
    for mname, tris in surf.items():
        pos, uv, nrm, idx = unify(V, T, N, tris)
        winding_by_mname[mname] = _winding_summary(pos, nrm, idx)  # BEFORE fix_normals
        pos = pos - pivot
        nrm = fix_normals(pos, nrm, idx)
        surfaces_lod0.append((mname, pos, uv, nrm, idx))
        m = mats_by.get(mname, {"name": mname})
        tx = convert_textures(m, os.path.join(bundle, "textures"), tex_out, max_tex, dds, log, pow2, mips, flip_y)
        # model_convert_fix: carry emissive / detail / thermal /
        # specular / roughness maps the converter used to drop.
        extra = (MCF.carry_extra_slots(m, os.path.join(bundle, "textures"), tex_out, max_tex, dds)
                 if MCF is not None else {"slots": {}, "notes": [], "bc7_jobs": []})
        _BC7_JOBS.extend(extra["bc7_jobs"])
        material_rows.append({"name": mname, "textures": {"colour": tx["colour"], "nog": tx["nog"]},
                              "notes": tx["notes"] + extra["notes"],
                              "extra_slots": extra["slots"],
                              "alpha": "blend" if (tx["colour"] or {}).get("alpha") else "opaque",
                              "source": {"colour_map": m.get("colour_map"), "normal_map": m.get("normal_map")}})
        if _MS is not None and _scalars.get(mname):
            # material_scalars: record Kd/Ks/Ns/d in material.json and write a
            # solid-colour PNG when there is a Kd but no colour map. Gloss from
            # Ns is recorded in the row only (the shared NOG texture is cached
            # per source file, so it keeps the flat default).
            try:
                material_rows[-1]["notes"].extend(_MS.enrich_material_row(
                    material_rows[-1], _scalars[mname], os.path.join(bundle, "textures"), tex_out))
            except Exception as _e:  # noqa: BLE001 - never break a convert on scalar enrichment
                material_rows[-1]["notes"].append("scalar enrichment skipped (%s)" % _e)
        if _CC is not None:  # cast_colour: record the c0 decision for this material
            material_rows[-1]["cast_c0"] = _CC.cast_c0_report(material_rows[-1])
        if MDC is not None:  # map_d_composite (item #10): record map_d; composite only with --map-d-composite
            try:
                material_rows[-1]["notes"].extend(
                    MDC.maybe_composite(material_rows[-1], m, os.path.join(bundle, "textures"), tex_out,
                                        bundle_dir=bundle, room=room))
            except Exception as _e:  # noqa: BLE001 - never break a convert on map_d work
                material_rows[-1]["notes"].append("map_d work skipped (%s)" % _e)
    # lod0_dedup: drop degenerate + exact-duplicate triangles from
    # LOD0 at convert time (simplify() only dedupes LOD>0). Runs before
    # the UV repair, the collision build and the LOD loop, so the
    # derived LODs, the .cast files and the collision boxes all inherit
    # the cleaned LOD0. Guarded: without lod0_dedup.py installed the
    # converter behaves exactly as before.
    _lod0_dedup = None
    if L0D is not None:
        surfaces_lod0, _lod0_dedup = L0D.clean_surfaces(surfaces_lod0, log=log)
    # model_convert_fix: repair collapsed / non-finite UVs on LOD0
    # once, so the derived LODs inherit fixed UVs. Vertices shared
    # with healthy triangles are left alone and reported, never moved.
    if MCF is not None:
        for _i, (_m, _pos, _uv, _n, _idx) in enumerate(surfaces_lod0):
            _uv2, _rep = MCF.repair_surface_uvs(_pos, _uv, _idx)
            surfaces_lod0[_i] = (_m, _pos, _uv2, _n, _idx)
            if _rep["unrepairable_tris"]:
                log("  UV repair %s: %d collapsed tris unrepairable (shared verts) - see uv_repair.json"
                    % (surfaces_lod0[_i][0], len(_rep["unrepairable_tris"])))
    # collision from LOD0 (model space)
    allt = np.vstack([pos[idx] for _m, pos, _u, _n, idx in surfaces_lod0])
    boxes, nvox = collision_boxes(allt)
    lod_rows = []
    radius = float(np.linalg.norm(hi - lo) / 2.0)
    for li, ratio in enumerate(lods):
        buf = bytearray()
        views, surf_rows, cast_surfs = [], [], []
        ntri = nvert = 0
        _lod_err = 0.0
        for mname, pos, uv, nrm, idx in surfaces_lod0:
            p2, u2, n2, i2 = (pos, uv, nrm, idx) if li == 0 else simplify(pos, uv, nrm, idx, ratio)[:4]
            if MCF is not None and li:
                # model_convert_fix: geometric error of this LOD
                # against LOD0, for the measured switch distance.
                _lod_err = max(_lod_err, MCF.lod_error(pos, p2))
            if not len(i2):
                continue
            tan = tangents(p2, u2, n2, i2)
            for part in split_surface(p2, u2, n2, tan, i2):
                sp, su, sn, st, si = part
                rec = {"material": mname, "verts": len(sp), "tris": len(si),
                       "index_type": "u16" if len(sp) <= 65535 else "u32", "uv_check": uv_check(su, si, sp)}
                if li == 0:  # winding-check patch: LOD0 winding (simplify keeps winding for LOD>0)
                    rec["winding"] = winding_by_mname.get(mname)
                for nm_, arr, dt in (("position", sp, np.float32), ("normal", sn, np.float32), ("tangent", st, np.float32),
                                     ("uv0", su, np.float32),
                                     ("index", si.reshape(-1), np.uint16 if len(sp) <= 65535 else np.uint32)):
                    while len(buf) % 4:
                        buf.append(0)
                    b = np.ascontiguousarray(arr, dtype=dt).tobytes()
                    views.append({"surface": len(surf_rows), "attr": nm_, "offset": len(buf), "bytes": len(b),
                                  "type": {np.float32: "f32", np.uint16: "u16", np.uint32: "u32"}[dt],
                                  "components": 1 if nm_ == "index" else arr.shape[1]})
                    buf += b
                surf_rows.append(rec)
                cast_surfs.append((sp, su, sn, st, si, mname))
                ntri += len(si); nvert += len(sp)
        bn = "lod%d.bin" % li
        with open(os.path.join(mdir, bn), "wb") as f:
            f.write(bytes(buf))
        row = {"lod": li, "ratio": ratio, "tris": ntri, "verts": nvert, "surfaces": surf_rows, "buffer": bn,
               "views": views, "switch_distance": round(radius * (0 if li == 0 else 2 ** (li + 1)), 1)}
        if MCF is not None and li:
            # model_convert_fix: measured switch distance from the
            # real LOD error (the old radius formula stays in
            # "switch_distance" for comparison).
            row["switch_distance_measured"] = MCF.lod_switch_distance(_lod_err, radius)
            row["switch_distance_error_in"] = round(_lod_err, 3)
        if cast:
            cn = "%s_LOD%d.cast" % (model, li)
            write_cast(os.path.join(mdir, cn), model, cast_surfs, material_rows)
            row["cast"] = cn
        lod_rows.append(row)
    a = room["transform"]
    mesh = {"format": "bw_model", "version": 1, "name": model, "room": rid, "level": room.get("level", 0),
            "units": "inches (1 BO7 unit)", "up": "z", "handedness": "right", "uv": "v = 0 at the bottom (OBJ)",
            "pivot_world_bo7": [round(float(v), 3) for v in pivot],
            "placement": {"origin": [round(float(v), 3) for v in pivot], "angles": [0, 0, 0], "scale": 1.0,
                          "note": "spawn at origin with angles 0: vertices are model space = BO7 world - origin"},
            "bounds_model": {"lo": [round(float(v), 2) for v in lo - pivot], "hi": [round(float(v), 2) for v in hi - pivot],
                             "radius": round(radius, 2)},
            "source_transform": a, "limits": {"max_surface_verts": MAX_SURF_VERTS, "max_surface_tris": MAX_SURF_TRIS},
            "source_obj_audit": src_audit,  # winding-check patch: OBJ data read_room_obj drops
            "lods": lod_rows}
    if _lod0_dedup is not None:
        mesh["lod0_dedup"] = _lod0_dedup
    with open(os.path.join(mdir, "mesh.json"), "w", encoding="utf-8") as f:
        json.dump(mesh, f, indent=1)
    with open(os.path.join(mdir, "material.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "bw_material", "version": 1, "model": model, "materials": material_rows}, f, indent=1)
    with open(os.path.join(mdir, "collision.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "bw_collision", "version": 1, "model": model, "space": "model (same as mesh.json)",
                   "kind": "aabb_boxes", "voxel": VOXEL, "voxels": int(nvox), "boxes": len(boxes),
                   "box_layout": "x0 y0 z0 x1 y1 z1", "data": [[round(v, 1) for v in bx] for bx in boxes]}, f)
    return {"model": model, "room": rid, "lods": [(r["tris"], r["verts"]) for r in lod_rows], "surfaces": len(lod_rows[0]["surfaces"]),
            "materials": len(material_rows), "collision_boxes": len(boxes),
            "lod0_dedup": _lod0_dedup,
            "uv_problems": sum(1 for s in lod_rows[0]["surfaces"] if not s["uv_check"]["ok"]),
            "winding_disagree": sum(w["disagree"] for w in winding_by_mname.values())}


def _room_output_paths(out_root, rid):
    """All files convert_room wrote for one room (room dir + the textures its material.json names)."""
    paths = []
    room_dir = os.path.join(out_root, rid)
    if os.path.isdir(room_dir):
        for dp, _dn, fs in os.walk(room_dir):
            paths.extend(os.path.join(dp, fn) for fn in sorted(fs))
    try:
        with open(os.path.join(room_dir, "material.json"), encoding="utf-8") as _f:
            mat = json.load(_f)
    except (OSError, ValueError):
        mat = {}
    rels = []
    for m in mat.get("materials", []):
        for slot in ("colour", "nog"):
            tex = (m.get("textures") or {}).get(slot) or {}
            rels.extend(tex.get(k) for k in ("png", "dds") if tex.get(k))
        for slot in (m.get("extra_slots") or {}).values():
            if isinstance(slot, dict):
                rels.extend(slot.get(k) for k in ("png", "dds") if slot.get(k))
    for rel in rels:
        p = os.path.join(out_root, rel)
        if os.path.isfile(p) and p not in paths:
            paths.append(p)
    return paths


@timed("model_convert.convert")
def convert(bundle, rooms=None, lods=None, max_tex=None, dds=True, cast=True, out=None, log=print,
            pow2=None, mips=None, flip_y=False, quality_profile="balanced"):
    if bundle.lower().endswith(".json"):
        bundle = os.path.dirname(bundle)
    man = json.load(open(os.path.join(bundle, "manifest.json"), encoding="utf-8"))
    preset = quality_preset_settings(quality_profile)
    lods = list(lods) if lods is not None else preset["lods"]
    max_tex = int(max_tex if max_tex is not None else preset["max_tex"])
    pow2 = pow2 if pow2 is not None else preset["pow2"]
    mips = bool(mips if mips is not None else preset["mips"])
    if not lods or any(not (0.0 < float(ratio) <= 1.0) for ratio in lods):
        raise ValueError("LOD ratios must be in the range (0, 1]")
    if max_tex <= 0:
        raise ValueError("maximum texture dimension must be a positive integer")
    if pow2 not in ("nearest", "floor"):
        raise ValueError("pow2 mode must be 'nearest' or 'floor'")
    out = out or os.path.join(bundle, "bw_models")
    os.makedirs(out, exist_ok=True)
    _TEX_DONE.clear()
    _BC7_JOBS.clear()
    t0 = time.time()
    rows = []
    _cache = _copts = None
    if _MBC is not None and _MBC.cache_enabled():
        try:
            _cache = _MBC.CacheManifest(_MBC.manifest_path_for(out))
            _copts = _model_cache_options(preset["name"], lods, max_tex, dds, cast, pow2, mips, flip_y, bundle)
        except Exception as _cache_err:  # noqa: BLE001 - the cache must never break a convert
            _cache = None
            log("room cache disabled (%s)" % _cache_err)
    for room in man["rooms"]:
        if rooms and room["room"] not in rooms:
            continue
        _rkey = _rfp = None
        if _cache is not None:
            try:
                _rkey = "%s:%s" % (man.get("project") or os.path.basename(os.path.normpath(bundle)), room["room"])
                _rfp = _MBC.room_fingerprint_full(bundle, room, _copts, HERE)
                _rhit, _rwhy, _rent = _cache.check_room(_rkey, _rfp)
            except Exception as _exc:  # noqa: BLE001
                _rhit, _rwhy, _rent = False, "fingerprint failed (%s)" % _exc, None
            if _rhit and isinstance((_rent or {}).get("row"), dict):
                rows.append(_rent["row"])
                _BC7_JOBS.extend(_rent.get("bc7_jobs") or [])
                log("  %-22s SKIPPED (cache: inputs + options + tools code unchanged, outputs verified)" % room["room"])
                continue
            log("  %-22s REBUILT (cache: %s)" % (room["room"], _rwhy if not _rhit else "entry has no summary row"))
        _nj = len(_BC7_JOBS)
        r = convert_room(bundle, room, out, lods, max_tex, dds, cast, log, pow2, mips, flip_y)
        if r:
            rows.append(r)
            if _cache is not None and _rfp is not None:
                try:
                    _ent = _cache.record_room(_rkey, _rfp, _room_output_paths(out, room["room"]))
                    _ent["row"] = json.loads(json.dumps(r))
                    _ent["bc7_jobs"] = json.loads(json.dumps(_BC7_JOBS[_nj:]))
                except Exception as _exc:  # noqa: BLE001
                    log("  room cache entry not written (%s)" % _exc)
            _dd = r.get("lod0_dedup") or {}
            log("  %-22s LOD tris %s  surfaces %d  materials %d  collision boxes %d%s%s%s" % (
                r["room"], "/".join(str(t) for t, _v in r["lods"]), r["surfaces"], r["materials"], r["collision_boxes"],
                "  UV problems %d" % r["uv_problems"] if r["uv_problems"] else "",
                "  WINDING disagrees %d" % r["winding_disagree"] if r["winding_disagree"] else "",
                "  LOD0 dropped %d (%d degenerate, %d duplicate)" % (
                    _dd.get("dropped", 0), _dd.get("degenerate", 0), _dd.get("duplicate", 0))
                if _dd.get("dropped") else ""))
    if _cache is not None:
        try:
            _cache.save()
        except OSError as _exc:
            log("room cache not saved (%s)" % _exc)
    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fs in os.walk(out) for fn in fs)
    tot = [sum(r["lods"][i][0] for r in rows) for i in range(len(lods))]
    effective_quality = {"lods": [float(x) for x in lods], "max_texture_dimension": max_tex,
                         "pow2": pow2, "mips": mips}
    preset_quality = {"lods": preset["lods"], "max_texture_dimension": preset["max_tex"],
                      "pow2": preset["pow2"], "mips": preset["mips"]}
    idx = {"format": "bw_model_index", "version": 1, "made": time.strftime("%Y-%m-%d %H:%M"), "bundle": bundle,
           "project": man.get("project"), "host": man.get("host"), "lod_ratios": lods, "models": rows,
           "quality_profile": {"name": preset["name"], "label": preset["label"],
                               "purpose": preset["purpose"], "limitations": preset["limitations"],
                               "effective_settings": effective_quality,
                               "overridden_settings": [key for key in preset_quality if preset_quality[key] != effective_quality[key]],
                               "offline_only": True,
                               "runtime_performance_verified": False},
           "pow2_mode": pow2, "mips": mips, "max_texture_dimension": max_tex,
           "totals": {"models": len(rows), "tris_per_lod": tot, "bytes": size,
                      "textures": len(os.listdir(os.path.join(out, "textures"))) if os.path.isdir(os.path.join(out, "textures")) else 0},
           "runtime": "offline data only - not loaded by BO7; see docs/3d_models_plan.md"}
    if _BC7_JOBS:  # model_convert_fix: exact texconv commands for the fallback textures
        with open(os.path.join(out, "textures", "bc7_jobs.json"), "w", encoding="utf-8") as f:
            json.dump(_BC7_JOBS, f, indent=1)
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
    log("bw_models %s: %d models, triangles per LOD %s, %d texture files, %.1f MB (%.0f s)" % (
        out, len(rows), "/".join(str(t) for t in tot), idx["totals"]["textures"], size / 1048576.0, time.time() - t0))
    try:  # timing must never break a build
        write_build_report(os.path.join(out, "build_report.json"),
                           counts={"models": idx["totals"]["models"], "tris_per_lod": idx["totals"]["tris_per_lod"],
                                   "bytes": idx["totals"]["bytes"], "textures": idx["totals"]["textures"]})
    except Exception:  # noqa: BLE001
        pass
    reset_timings()
    return out, idx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["convert", "convert-project"])
    ap.add_argument("path")
    ap.add_argument("--rooms")
    ap.add_argument("--quality-preset", choices=tuple(QUALITY_PRESETS), default="balanced",
                    help="offline export settings only; does not certify BO7 runtime performance")
    ap.add_argument("--lods", default=None, help="override preset LOD ratios, e.g. 1,0.5,0.25,0.1")
    ap.add_argument("--max-tex", type=int, default=None, help="override preset maximum texture dimension")
    ap.add_argument("--pow2", choices=["nearest", "floor"], default=None,
                    help="power-of-two texture sizing: floor (default, legacy sizes) or nearest (1920->2048, less detail loss)")
    ap.add_argument("--mips", action="store_true", default=None,
                    help="also write mip chains: PNG sidecar levels + texconv -m 0 for DDS (see texture_pow2_mips.py)")
    ap.add_argument("--no-dds", action="store_true")
    ap.add_argument("--normal-flip-y", action="store_true",
                    help="negate normal-map Y in the NOG slot (DirectX-style); recorded in material.json, convention unverified")
    ap.add_argument("--no-cast", action="store_true")
    ap.add_argument("--cast-static-rig", action="store_true",
                    help="the .cast files get one bone (tag_origin), weights, faces turned to their normals and surfaces of "
                         "at most %d vertices, for importers that refuse a plain mesh" % RIG_MAX_VERTS)
    ap.add_argument("--map-d-composite", action="store_true",
                    help="opt-in (item #10): composite each material's MTL map_d onto its converted colour PNG and "
                         "write a NEW *_dissolved.png next to it; the source PNG is never overwritten")
    ap.add_argument("--out")
    a = ap.parse_args()
    global CAST_RIG
    CAST_RIG = a.cast_static_rig
    if a.map_d_composite:  # map_d_composite (item #10): opt-in only, default off
        if MDC is None:
            print("map_d_composite.py not found next to model_convert.py; --map-d-composite ignored")
        else:
            MDC.OPT_IN = True
    path = a.path
    if a.cmd == "convert-project":
        import visual_bundle as VB
        proj = json.load(open(path, encoding="utf-8"))
        path = VB.default_out(proj, VB.source_mesh(proj, project_path=path))
        if not os.path.isfile(os.path.join(path, "manifest.json")):
            print("no visual bundle yet - run visual_bundle.py export first (%s)" % path)
            return 1
    convert(path, set(a.rooms.split(",")) if a.rooms else None,
            [float(x) for x in a.lods.split(",")] if a.lods else None, a.max_tex,
            not a.no_dds, not a.no_cast, a.out, pow2=a.pow2, mips=a.mips, flip_y=a.normal_flip_y,
            quality_profile=a.quality_preset)
    return 0


if __name__ == "__main__":
    sys.exit(main())
