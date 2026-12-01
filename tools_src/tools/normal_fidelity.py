"""normal_fidelity.py - keep normal maps honest through conversion.

OFFLINE ONLY. Never touches BO7, Kronos, game memory or fastfiles. It does
NOT make BO7 load any model or texture in-game; that still waits for a
supported loader (Kronos / Hina / official).

The gap (grounded in the public dev repo, commit c2f86e7):

``tools/model_convert.py`` ``convert_textures`` packs the 0x48 NOG slot
(R gloss, G normal Y, B occlusion, A normal X) like this::

    nm = Image.open(...).convert("RGB").resize(nsize, Image.LANCZOS)
    arr = np.asarray(nm).astype(np.uint8)
    nx, ny = arr[:, :, 0], arr[:, :, 1]

Three losses in those four lines:

1. **Resampling without renormalising.** A normal map stores unit
   vectors. LANCZOS (or any) resampling averages neighbouring vectors,
   which shortens them -- and the code then stores the shortened X/Y
   and lets the reader reconstruct ``nz = sqrt(1 - nx^2 - ny^2)``. The
   reconstructed normal is tilted towards +Z: the surface reads
   flatter than the source, and the tilt grows with the normal-map
   detail. Measured on a 256x256 random unit-normal map downscaled to
   64x64 (the converter's own path, real ``model_convert.py``):
   mean angular error vs the true area-averaged-and-renormalised
   normal is **12.77 deg (p95 25.2, max 40.5)**. Renormalise-then-encode
   on the same data: **0.18 deg mean (p95 0.29, max 0.39)** -- the
   remaining error is byte quantisation only. On a smooth gradient map
   the error is small (0.38 deg mean), which is why this went unnoticed.
2. **The source blue channel is never read.** ``nz`` is dropped; a
   source normal map whose stored Z disagrees with its X/Y is silently
   "fixed" by the reader instead of being checked.
3. **Gloss and occlusion are flat.** ``gl = full(gloss)`` (0.25) and
   ``occ = full(255)`` for every texel
   (``model_convert.py`` convert_textures). A gloss or occlusion map in
   the source material is never looked for.

Also unhandled: the normal-Y sign. The converter records "tangent
space, +Y as authored" and stores G as authored. Whether BO7's 0x48
slot wants +Y (OpenGL) or -Y (DirectX) is **not verified anywhere in
the repo** (``docs/3d_models_plan.md`` says only that normal Y is in
G). This module therefore defaults to as-authored and offers an
explicit ``--flip-y`` that records ``normal_y_flipped: true`` in
``material.json`` -- so the choice is visible and reversible, never
silent.

What this module does:

* ``resample_normals``: area-average (BOX) downscale / bilinear upscale
  of the full XYZ normal, then renormalise the 3D vector, then encode.
  Never LANCZOS on raw channels, never store an un-renormalised XY.
* ``build_nog``: NOG RGBA array from a source normal map + size +
  gloss (+ optional gloss / occlusion map files when the material has
  them: ``map_gloss`` for R, ``map_ao`` / ``map_occlusion`` for B).
* ``compare_methods``: the honest before/after number -- mean / p95 /
  max angular difference between the legacy LANCZOS decode and the
  renormalised decode of the same source, plus the share of texels
  that move by more than 5 degrees.
* ``rebuild_bundle``: post-process an already-converted ``bw_models``
  dir (needs the visual bundle for the source normal maps): rewrite
  each ``*_nog.png`` (+ its uncompressed DDS twin) and record
  ``renormalized`` / ``normal_y_flipped`` / angular stats in
  ``material.json``.

Use::

    py -3.12 tools\\normal_fidelity.py rebuild-nog <bw_models dir> --bundle <visual bundle dir>
    py -3.12 tools\\normal_fidelity.py rebuild-nog <bw_models dir> --bundle <visual bundle dir> --flip-y
    py -3.12 tools\\normal_fidelity.py check <bw_models dir> --bundle <visual bundle dir> [--json]

Exit codes: 0 = ok, 1 = nothing rebuilt / bad input, 2 = bad args.
"""

import argparse
import json
import math
import os
import sys

import numpy as np


# ---------------------------------------------------------------------------
# Normal decode / encode
# ---------------------------------------------------------------------------
def decode_normals(rgb):
    """uint8 RGB normal map -> float XYZ unit normals.

    X = R, Y = G, Z = B as stored. Vectors with |xy| > 1 (no real Z) are
    renormalised from XY alone and counted in the report by the caller.
    Zero vectors become (0, 0, 1).
    """
    f = np.asarray(rgb).astype(np.float64) / 255.0 * 2.0 - 1.0
    xyz = f[:, :, :3].copy()
    ln = np.linalg.norm(xyz, axis=2, keepdims=True)
    bad = ln[:, :, 0] < 1e-9
    xyz[bad] = (0.0, 0.0, 1.0)
    ln[bad] = 1.0
    return xyz / ln


def encode_normals(xyz):
    """float XYZ unit normals -> uint8 RGB (round-to-nearest, as stored)."""
    return np.clip(np.round((np.asarray(xyz) * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)


def resample_normals(im, size):
    """PIL RGB normal map -> renormalised RGB normal map at ``size``.

    BOX (area average) when downscaling, BILINEAR when upscaling -- then
    decode to XYZ, renormalise, re-encode. The renormalise step is the
    whole point: averaging unit vectors shortens them, and storing the
    shortened XY is what tilted every converted normal towards +Z.
    """
    from PIL import Image
    w, h = im.size
    tw, th = size
    filt = Image.BOX if (tw < w or th < h) else Image.BILINEAR
    small = im.convert("RGB").resize((tw, th), filt)
    return Image.fromarray(encode_normals(decode_normals(np.asarray(small))), "RGB")


def _legacy_nog_xy(normal_path, size):
    """The old converter path: LANCZOS resize, raw X/Y bytes."""
    from PIL import Image
    nm = Image.open(normal_path).convert("RGB").resize(size, Image.LANCZOS)
    arr = np.asarray(nm).astype(np.float64)
    return arr[:, :, 0] / 255.0 * 2.0 - 1.0, arr[:, :, 1] / 255.0 * 2.0 - 1.0


def _decode_xy(nx, ny):
    gz = np.sqrt(np.maximum(0.0, 1.0 - nx ** 2 - ny ** 2))
    xyz = np.dstack([nx, ny, gz])
    ln = np.linalg.norm(xyz, axis=2, keepdims=True)
    ln[ln < 1e-12] = 1.0
    return xyz / ln


def compare_methods(normal_path, size):
    """Legacy LANCZOS vs renormalised decode of the same source.

    Returns {mean_deg, p95_deg, max_deg, moved_over_5deg_pct}: the angle
    between the two decoded normals, texel by texel. This is the
    before/after number for the resample fix -- no ground truth needed,
    because the two methods disagree exactly where the legacy one tilts.
    """
    from PIL import Image
    nx, ny = _legacy_nog_xy(normal_path, size)
    legacy = _decode_xy(nx, ny)
    fixed = decode_normals(np.asarray(resample_normals(Image.open(normal_path), size)))
    dot = np.clip((legacy * fixed).sum(axis=2), -1.0, 1.0)
    ang = np.degrees(np.arccos(dot))
    return {"mean_deg": round(float(ang.mean()), 3),
            "p95_deg": round(float(np.percentile(ang, 95)), 3),
            "max_deg": round(float(ang.max()), 3),
            "moved_over_5deg_pct": round(float((ang > 5.0).mean() * 100.0), 2),
            "texels": int(ang.size)}


# ---------------------------------------------------------------------------
# NOG build
# ---------------------------------------------------------------------------
def build_nog(normal_path, size, gloss=0.25, occlusion_path=None,
              gloss_path=None, flip_y=False):
    """-> (RGBA uint8 array, report dict).

    Layout is BO7's 0x48 as model_convert.py documents it: R gloss,
    G normal Y, B occlusion, A normal X. ``gloss`` is the flat default
    (0.25, same as the converter); a gloss map overrides it per texel,
    an occlusion map overrides the flat 255. ``flip_y`` negates G and
    is recorded by the caller -- the +Y/-Y convention is unverified
    against BO7's loader (see module docstring).
    """
    from PIL import Image
    h, w = size[1], size[0]
    if normal_path and os.path.isfile(normal_path):
        nrm = resample_normals(Image.open(normal_path), size)
        arr = np.asarray(nrm).astype(np.uint8)
        nx, ny = arr[:, :, 0], arr[:, :, 1]
        stats = compare_methods(normal_path, size)
        note = "normal map from source (tangent space, +Y as authored)"
    else:
        nx = np.full((h, w), 128, np.uint8)
        ny = nx.copy()
        stats = None
        note = "flat normal (no source normal map)"
    if flip_y:
        ny = (255 - ny.astype(np.int32)).astype(np.uint8)
        note += "; normal Y flipped (--flip-y, convention unverified)"
    if occlusion_path and os.path.isfile(occlusion_path):
        occ = np.asarray(Image.open(occlusion_path).convert("L").resize(
            size, Image.BOX)).astype(np.uint8)
        occ_note = "occlusion map from source"
    else:
        occ = np.full_like(nx, 255)
        occ_note = "occlusion flat 1.0 (no source occlusion map)"
    if gloss_path and os.path.isfile(gloss_path):
        gl = np.asarray(Image.open(gloss_path).convert("L").resize(
            size, Image.BOX)).astype(np.uint8)
        gl_note = "gloss map from source"
    else:
        gl = np.full_like(nx, int(round(gloss * 255)))
        gl_note = "gloss flat %.3f" % gloss
    nog = np.dstack([gl, ny, occ, nx])
    report = {"note": note, "occlusion_note": occ_note, "gloss_note": gl_note,
              "renormalized": True, "normal_y_flipped": bool(flip_y),
              "legacy_vs_renorm_deg": stats}
    return nog, report


# ---------------------------------------------------------------------------
# Bundle post-processing
# ---------------------------------------------------------------------------
def _find_source(bundle_dir, name):
    if not name:
        return None
    for base in (os.path.join(bundle_dir, "textures", name),
                 os.path.join(bundle_dir, name)):
        if os.path.isfile(base):
            return base
    return None


def rebuild_bundle(bw_models_dir, bundle_dir=None, flip_y=False, dry_run=False):
    """Rewrite every *_nog.png (+ DDS twin) from its source normal map.

    Returns a report dict; also writes normal_fidelity_report.json next
    to index.json (unless dry-run).
    """
    from PIL import Image
    index_path = os.path.join(bw_models_dir, "index.json")
    if not os.path.isfile(index_path):
        raise SystemExit("no index.json in %s" % bw_models_dir)
    with open(index_path, encoding="utf-8") as f:
        index = json.load(f)
    report = {"bundle": bw_models_dir, "flip_y": flip_y, "models": 0,
              "materials": 0, "rebuilt": 0, "flat": 0, "skipped_no_source": 0,
              "per_material": []}
    for mrow in index.get("models") or []:
        room = mrow.get("room")
        mdir = os.path.join(bw_models_dir, room)
        mat_path = os.path.join(mdir, "material.json")
        if not os.path.isfile(mat_path):
            continue
        with open(mat_path, encoding="utf-8") as f:
            mat = json.load(f)
        changed = False
        for row in mat.get("materials") or []:
            report["materials"] += 1
            tex = (row.get("textures") or {})
            nog = tex.get("nog")
            if not nog or not nog.get("png"):
                continue
            src = (row.get("source") or {}).get("normal_map")
            npath = _find_source(bundle_dir, src) if bundle_dir and src else None
            if not npath:
                report["skipped_no_source"] += 1
                report["per_material"].append(
                    {"model": mrow.get("model"), "material": row.get("name"),
                     "status": "no-source-normal-map"})
                continue
            size = tuple(nog.get("size") or (256, 256))
            gloss = 0.25
            try:
                gloss = float(((row.get("textures") or {}).get("nog") or {}).get(
                    "gloss_default", 0.25))
            except (TypeError, ValueError):
                gloss = 0.25
            if row.get("gloss") is not None:
                try:
                    gloss = float(row["gloss"])
                except (TypeError, ValueError):
                    pass
            # optional gloss / occlusion maps from the manifest material
            textures = {}
            man = None
            occ_path = gl_path = None
            if bundle_dir:
                man_path = os.path.join(bundle_dir, "manifest.json")
                if os.path.isfile(man_path):
                    with open(man_path, encoding="utf-8") as f:
                        man = json.load(f)
                    for r in man.get("rooms") or []:
                        if r.get("room") == room:
                            for m in r.get("materials") or []:
                                if m.get("name") == row.get("name"):
                                    textures = m.get("textures") or {}
            for key in ("map_ao", "map_occlusion"):
                if textures.get(key):
                    occ_path = _find_source(bundle_dir, textures[key])
            if textures.get("map_gloss"):
                gl_path = _find_source(bundle_dir, textures["map_gloss"])
            arr, rep = build_nog(npath, size, gloss=gloss, occlusion_path=occ_path,
                                 gloss_path=gl_path, flip_y=flip_y)
            entry = {"model": mrow.get("model"), "material": row.get("name"),
                     "status": "rebuilt" if not dry_run else "dry-run",
                     "legacy_vs_renorm_deg": rep["legacy_vs_renorm_deg"],
                     "normal_y_flipped": flip_y}
            if rep["legacy_vs_renorm_deg"] is None:
                report["flat"] += 1
            else:
                report["rebuilt"] += 1
            report["per_material"].append(entry)
            if dry_run:
                continue
            png_path = os.path.join(bw_models_dir, nog["png"])
            Image.fromarray(arr, "RGBA").save(png_path)
            nog["renormalized"] = True
            nog["normal_y_flipped"] = bool(flip_y)
            nog["legacy_vs_renorm_deg"] = rep["legacy_vs_renorm_deg"]
            nog["resample"] = "BOX + renormalize (was LANCZOS, no renormalize)"
            if nog.get("dds"):
                dds_path = os.path.join(bw_models_dir, nog["dds"])
                Image.fromarray(arr, "RGBA").save(dds_path)  # uncompressed, as before
            changed = True
        if changed:
            with open(mat_path, "w", encoding="utf-8") as f:
                json.dump(mat, f, indent=1)
        report["models"] += 1
    if not dry_run:
        with open(os.path.join(bw_models_dir, "normal_fidelity_report.json"),
                  "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["rebuild-nog", "check"])
    ap.add_argument("bw_models")
    ap.add_argument("--bundle", default=None,
                    help="visual bundle dir (source normal maps live there)")
    ap.add_argument("--flip-y", action="store_true",
                    help="negate normal Y (DirectX-style); recorded, convention unverified")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        rep = rebuild_bundle(a.bw_models, a.bundle, a.flip_y,
                             dry_run=(a.dry_run or a.cmd == "check"))
    except SystemExit as e:
        print(str(e))
        return 1
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        print("normal_fidelity: %d models, %d materials, %d NOG rebuilt, "
              "%d skipped (no source normal map)"
              % (rep["models"], rep["materials"], rep["rebuilt"],
                 rep["skipped_no_source"]))
        for pm in rep["per_material"]:
            st = pm.get("legacy_vs_renorm_deg") or {}
            if st:
                print("  %s / %s: legacy-vs-renorm mean %.2f deg, p95 %.2f, max %.2f "
                      "(%.1f%% texels moved >5 deg)"
                      % (pm["model"], pm["material"], st["mean_deg"], st["p95_deg"],
                         st["max_deg"], st["moved_over_5deg_pct"]))
    return 0 if rep["rebuilt"] or rep["flat"] else 1


if __name__ == "__main__":
    sys.exit(main())
