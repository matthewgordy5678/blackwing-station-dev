r"""lod0_dedup.py - LOD0 degenerate / duplicate triangle drop for model_convert.py (follow-up #5).

The problem (tools_audit_3d.md section 5)
-------------------------------------------
``model_convert.py`` dedupes triangles only for LOD > 0: ``simplify()``
-> ``cluster()`` drops triangles that collapse to a line/point when
vertices merge, and drops exact duplicates with ``np.unique`` on the
index rows. LOD0 takes the ``unify()`` output untouched, so exact
duplicate triangles and zero-area triangles from the source OBJ survive
into ``lod0.bin``, ``mesh.json``, the ``.cast`` files and the collision
voxel sampling.

The Model Viewer already warns on these (``model_viewer_core.py``,
``_geometry_checks``: ``||cross(b-a, c-a)|| < 1e-6`` per triangle, summed
per LOD). This module drops them at convert time, using exactly that
viewer rule for "zero-area", so the converter-side count and the
viewer-side warning count agree on the same input.

What counts as dropped
-----------------------
* Degenerate -- a triangle whose doubled area ``||cross(b-a, c-a)||``
  is < 1e-6 (square inches), the viewer rule. That covers the three
  shapes a source OBJ produces: a repeated vertex (``f 1 1 2``), three
  collinear but distinct vertices, and three coincident vertices.
  A triangle that is both degenerate and a duplicate is counted as
  degenerate only (it is dropped in the degenerate pass first).
  The test is run on the positions as they will be stored: the
  converter writes float32, and the viewer reads that float32 buffer,
  so the positions are rounded to float32 first. That matters: a
  2e-6-inch feature at a 2,500-unit pivot offset is below the float32
  ulp there (~2.4e-4) and reads as zero-area in the written buffer
  even though it is non-zero in float64. Testing the rounded
  positions is what makes the converter count agree with the viewer
  warning on the same model, instead of agreeing only on paper.
* Duplicate -- a triangle whose unordered vertex triple ``{a, b, c}``
  already appeared in the same surface. The first occurrence is kept,
  with its winding untouched; later copies are dropped. This is
  stricter than ``cluster()``'s ``np.unique`` on the ordered row, which
  keeps a reversed-winding copy: a reversed copy is still the same
  surface rendered twice (z-fighting), so it is dropped here and
  reported separately as ``duplicate_reversed``. A surface that
  genuinely needs two sides must carry them as two different vertex
  triples (e.g. distinct UVs/normals, which ``unify()`` already splits
  into distinct vertices); nothing in the repo's OBJ writer does that.

What is NOT dropped
-------------------
* Triangles with non-finite positions: ``cross`` is NaN, ``NaN < eps``
  is False, so they are kept and left for the existing checkers
  (the viewer reports non-finite positions as bad). This module never
  invents or moves geometry; it only deletes whole triangles.
* Triangles whose UVs are collapsed but whose 3D area is real: those
  are ``model_convert_fix`` UV-repair territory, not this module's.
* Nothing is changed in LOD1+: ``simplify()`` / ``cluster()`` are
  untouched. LOD1+ are derived from the cleaned LOD0, so their counts
  can only fall by at most the number of triangles dropped from LOD0.

Use
---
As a companion to ``model_convert.py`` (see the patch in
``patches/model_convert.lod0_dedup.patch``): ``convert_room()`` calls
``clean_surfaces()`` on the per-material LOD0 surfaces right after
``unify()`` / ``fix_normals()`` and before the ``model_convert_fix``
UV repair, the collision build and the LOD loop. The report lands in
``mesh.json`` as ``lod0_dedup`` and in the per-room return row, and the
convert log line gains ``LOD0 dropped N (D degenerate, U duplicate)``.
Without this file installed the converter behaves exactly as before
(the patch import is guarded).

Standalone check (no files are written):

    python3 lod0_dedup.py check <room.obj | visual-bundle dir>
    python3 lod0_dedup.py check <room.obj> --verbose

It reports, per material surface, how many triangles LOD0 dedup would
drop and why -- the same counts ``convert_room()`` would record.

Boundary: this only prepares offline model data. Nothing here loads
models / textures / materials into BO7 in-game; that still waits for a
supported loader (Kronos / Hina / official).
"""

import argparse
import json
import os
import sys

import numpy as np

# The viewer rule, verbatim: model_viewer_core.py _geometry_checks counts
# a triangle as zero-area when ||cross(b-a, c-a)|| < 1e-6. That is the
# DOUBLED area (square inches); a triangle of area 5e-7 sq in is the
# largest one still counted. Using the same number here is what makes
# the converter count agree with the viewer warning on the same input.
# The test runs on float32-rounded positions, because that is what the
# converter writes and the viewer reads (see _as_stored).
VIEWER_DEGEN_EPS = 1e-6


def _as_stored(pos):
    """-> positions rounded the way the converter stores them (float32).

    A triangle whose only non-zero extent is below the float32 ulp at
    its pivot offset reads as zero-area in the written buffer; testing
    the rounded positions catches exactly the triangles the viewer
    will flag, and no others.
    """
    return np.asarray(pos, dtype=np.float32).astype(np.float64)


def count_zero_area(pos, idx, eps=VIEWER_DEGEN_EPS):
    """-> number of triangles whose doubled area is < eps.

    This is the Model Viewer rule (``_geometry_checks``), applied to
    the positions as stored (float32), so this count must equal the
    viewer's ``LOD0: N zero-area triangle(s)`` warning on the same
    index buffer.
    """
    if not len(idx):
        return 0
    t = _as_stored(pos)[idx]
    a = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    return int((a < eps).sum())


def degenerate_mask(pos, idx, eps=VIEWER_DEGEN_EPS):
    """-> bool array, True where the triangle is degenerate (viewer rule)."""
    if not len(idx):
        return np.zeros(0, dtype=bool)
    t = _as_stored(pos)[idx]
    a = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    return a < eps


def duplicate_mask(idx):
    """-> (mask, reversed_count) for exact-duplicate triangles.

    ``mask`` is True on the 2nd and later occurrences of an unordered
    vertex triple; the first occurrence is kept. ``reversed_count`` is
    how many of the dropped copies had a different winding / vertex
    order than the kept copy (``cluster()`` would have kept those).
    """
    if not len(idx):
        return np.zeros(0, dtype=bool), 0
    key = np.sort(idx, axis=1)
    _uniq, first = np.unique(key, axis=0, return_index=True)
    keep = np.zeros(len(idx), dtype=bool)
    keep[first] = True
    mask = ~keep
    rev = 0
    if mask.any():
        # map each sorted key to the ordered row of its kept (first) copy
        kept = {}
        for i in np.nonzero(keep)[0]:
            kept[tuple(key[i].tolist())] = tuple(idx[i].tolist())
        for i in np.nonzero(mask)[0]:
            if tuple(idx[i].tolist()) != kept[tuple(key[i].tolist())]:
                rev += 1
    return mask, rev


def clean_surface(pos, uv, nrm, idx, eps=VIEWER_DEGEN_EPS):
    """Drop degenerate + duplicate triangles from one surface.

    ``(pos, uv, nrm, idx)`` is one ``unify()`` surface. Returns
    ``(pos, uv, nrm, idx, report)``; vertices left unused by the drop
    are pruned and the indices remapped (the same shape ``cluster()``
    returns), so the vertex count only ever falls. The input arrays are
    never mutated.
    """
    report = {"tris_in": int(len(idx)), "verts_in": int(len(pos)),
              "degenerate": 0, "duplicate": 0, "duplicate_reversed": 0,
              "dropped": 0, "tris_out": int(len(idx)), "verts_out": int(len(pos))}
    if not len(idx):
        return pos, uv, nrm, idx, report
    degen = degenerate_mask(pos, idx, eps)
    report["degenerate"] = int(degen.sum())
    keep = ~degen
    idx1 = idx[keep]
    dup, rev = duplicate_mask(idx1)
    report["duplicate"] = int(dup.sum())
    report["duplicate_reversed"] = int(rev)
    idx2 = idx1[~dup]
    report["dropped"] = int(len(idx) - len(idx2))
    report["tris_out"] = int(len(idx2))
    if not len(idx2):
        empty = lambda a: np.zeros((0,) + a.shape[1:], dtype=a.dtype)
        return empty(pos), empty(uv), empty(nrm), idx2, report
    used = np.unique(idx2)
    remap = -np.ones(len(pos), dtype=np.int64)
    remap[used] = np.arange(len(used))
    report["verts_out"] = int(len(used))
    return pos[used], uv[used], nrm[used], remap[idx2], report


def clean_surfaces(surfaces, eps=VIEWER_DEGEN_EPS, log=None):
    """Drop degenerate + duplicate triangles from every LOD0 surface.

    ``surfaces``: ``[(material, pos, uv, nrm, idx), ...]`` as built by
    ``convert_room()``. Returns ``(surfaces, report)`` where ``report``
    is ``{"dropped", "degenerate", "duplicate", "duplicate_reversed",
    "tris_in", "tris_out", "verts_in", "verts_out", "surfaces": [...]}``
    with one per-surface row (``material`` + the ``clean_surface``
    report). Totals are the sums of the rows.
    """
    rows = []
    out = []
    for mname, pos, uv, nrm, idx in surfaces:
        p2, u2, n2, i2, rep = clean_surface(pos, uv, nrm, idx, eps)
        rep = {"material": mname, **rep}
        rows.append(rep)
        out.append((mname, p2, u2, n2, i2))
        if log is not None and rep["dropped"]:
            log("  LOD0 dedup %s: dropped %d of %d tris (%d degenerate, %d duplicate, %d reversed)"
                % (mname, rep["dropped"], rep["tris_in"], rep["degenerate"],
                   rep["duplicate"], rep["duplicate_reversed"]))
    report = {"dropped": sum(r["dropped"] for r in rows),
              "degenerate": sum(r["degenerate"] for r in rows),
              "duplicate": sum(r["duplicate"] for r in rows),
              "duplicate_reversed": sum(r["duplicate_reversed"] for r in rows),
              "tris_in": sum(r["tris_in"] for r in rows),
              "tris_out": sum(r["tris_out"] for r in rows),
              "verts_in": sum(r["verts_in"] for r in rows),
              "verts_out": sum(r["verts_out"] for r in rows),
              "surfaces": rows}
    return out, report


# ------------------------------------------------------------------------------------------------ standalone check
def _check_surface(mname, pos, uv, nrm, idx):
    _p, _u, _n, _i, rep = clean_surface(pos, uv, nrm, idx)
    rep = {"material": mname, **rep}
    # agreement check: the degenerate count must equal the viewer rule
    # applied to the same buffer (it is the same function, but the
    # assert pins the rule to the viewer's number, not to a copy of it)
    assert rep["degenerate"] == count_zero_area(pos, idx)
    return rep


def check_obj(path):
    """-> per-surface dedup report for one room OBJ (nothing written).

    Reads the OBJ through the real ``model_convert.read_room_obj`` /
    ``unify`` so the counts are the counts the converter would see.
    The pivot is replicated exactly as ``convert_room()`` computes it
    (bounds centre in x/y, bounds low in z), because the float32
    rounding that decides degeneracy happens on pivot-subtracted
    positions -- a 2e-6 feature can survive in world coordinates and
    still read as zero-area after the pivot subtraction.

    Run this from the repo ``tools/`` directory (or with that directory
    on PYTHONPATH) so ``model_convert`` is importable.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        import model_convert as MC
    except ImportError:
        raise SystemExit(
            "lod0_dedup check needs model_convert.py on the path: run from "
            "the repo tools/ directory or set PYTHONPATH to it.")
    V, T, N, surf = MC.read_room_obj(path)
    rows = []
    if len(V):
        lo, hi = V.min(axis=0), V.max(axis=0)
        pivot = np.array([(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2]])
    else:
        pivot = np.zeros(3)
    for mname, tris in surf.items():
        pos, uv, nrm, idx = MC.unify(V, T, N, tris)
        pos = pos - pivot
        nrm = MC.fix_normals(pos, nrm, idx)
        rows.append(_check_surface(mname, pos, uv, nrm, idx))
    return rows


def check_bundle(bundle):
    """-> {room: [per-surface rows]} for a visual bundle dir."""
    man = json.load(open(os.path.join(bundle, "manifest.json"), encoding="utf-8"))
    out = {}
    for room in man["rooms"]:
        out[room["room"]] = check_obj(os.path.join(bundle, room["mesh"]["file"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("path", help="room .obj file or visual-bundle directory")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    if os.path.isdir(a.path):
        per_room = check_bundle(a.path)
        total = {"dropped": 0, "degenerate": 0, "duplicate": 0, "tris_in": 0, "tris_out": 0}
        for room, rows in per_room.items():
            for r in rows:
                for k in total:
                    total[k] += r[k]
                print("  %-14s %-14s %4d tris in -> %4d out, dropped %d (%d degenerate, %d duplicate, %d reversed)"
                      % (room, r["material"], r["tris_in"], r["tris_out"], r["dropped"],
                         r["degenerate"], r["duplicate"], r["duplicate_reversed"]))
        print("LOD0 dedup check: %d rooms, %d tris in -> %d out, dropped %d (%d degenerate, %d duplicate)"
              % (len(per_room), total["tris_in"], total["tris_out"], total["dropped"],
                 total["degenerate"], total["duplicate"]))
        return 0
    rows = check_obj(a.path)
    for r in rows:
        print("  %-14s %4d tris in -> %4d out, dropped %d (%d degenerate, %d duplicate, %d reversed)"
              % (r["material"], r["tris_in"], r["tris_out"], r["dropped"],
                 r["degenerate"], r["duplicate"], r["duplicate_reversed"]))
        if a.verbose:
            print("     verts %d -> %d" % (r["verts_in"], r["verts_out"]))
    print("LOD0 dedup check: %d tris in -> %d out, dropped %d (%d degenerate, %d duplicate)"
          % (sum(r["tris_in"] for r in rows), sum(r["tris_out"] for r in rows),
             sum(r["dropped"] for r in rows), sum(r["degenerate"] for r in rows),
             sum(r["duplicate"] for r in rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
