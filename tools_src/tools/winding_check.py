"""winding_check.py - winding / normal agreement + dropped-OBJ-data report.

OFFLINE ONLY. Never touches BO7, Kronos, game memory or fastfiles. It does
NOT make BO7 load any model or texture in-game; that still waits for a
supported loader (Kronos / Hina / official). It only reports what the
converter silently drops or silently gets wrong, so a bad room OBJ is
caught before it is converted, and a bad converted bundle is caught
before it is trusted.

The gap (grounded in the public dev repo, commit c2f86e7, file
``tools_src/tools/model_convert.py`` -- the repo moved tools under
``tools_src/`` after c2f86e7; ``read_room_obj`` is unchanged):

* ``read_room_obj`` keeps only the first two ``vt`` floats -- a third
  ``vt`` component (``vt u v w``) is dropped.
* ``v`` lines keep only ``x y z`` -- OBJ vertex colours
  (``v x y z r g b [a]``) are dropped.
* Face tokens are split on ``/`` and only ``p[0..2]`` are read, so a
  non-standard four-part face ``v/vt1/vt2/vn`` (a second UV set) is not
  just dropped: its second-UV index is silently read as the *normal*
  index. And a quad (or n-gon) face keeps only its first three
  corners -- the rest of the polygon is dropped.
* There is no winding-vs-normal check anywhere, so a room OBJ with
  inconsistent winding converts silently with inward normals. Worse,
  ``fix_normals`` synthesises missing/zero vertex normals *from the
  winding* (face-normal accumulation), so a flipped-winding room with
  no ``vn`` lines gets inward normals that then look "fixed".

What this module reports, and what it does NOT do:

* REPORTED ONLY -- nothing here is preserved into the converted
  bundle. The ``lod<N>.bin`` layout the converter writes has exactly
  one UV view (``uv0`` f32x2) and no colour view, so preserving a
  third ``vt`` component, a second UV set or vertex colours would need
  a new buffer view + a format-version bump. That is a follow-up, not
  built here. Do not claim otherwise.
* Winding agreement is a REPORT, not a fix. Flipping triangles
  silently would change tangents, UVs and LODs; the report says
  whether a whole surface is inverted (one flip would cure it) or
  only scattered triangles are wrong (hand-fix the source OBJ).

Checks:

* OBJ source (``winding_check.py obj <room.obj>``):
  dropped data -- ``vt`` lines with a third component, ``v`` lines
  with vertex colours, four-part face tokens (second UV set),
  quad/n-gon faces (corners beyond the third), faces with no ``vn``
  or no ``vt``; winding agreement per material -- per triangle, the
  geometric face normal (cross product of the wound edges) dotted
  with the mean of the triangle's vertex normals. Agree = dot > 0,
  disagree = dot < 0 (normal points into the surface), undecided =
  zero-area triangle, zero/missing normals, or normals perpendicular
  to the face (placeholder normals, as in the repo test bundle's wood
  quad). Verdicts: ``consistent`` (0 disagree), ``mixed`` (some),
  ``inverted`` (>= 90% of decidable tris disagree), ``no_normals``
  (no usable ``vn`` at all -- winding *is* the normal source, via
  ``fix_normals``), ``undecided`` (nothing decidable).
* Converted bundle (``winding_check.py bundle <bw_models dir>``):
  the same agreement test decoded from ``lod<N>.bin`` through the
  ``mesh.json`` view table (the layout ``model_convert.py`` writes),
  per surface / LOD. The same logic also ships as a patch for
  ``model_bundle_deep_check.py`` (``patches/``), so ``--deep`` reports
  it; and as a patch for ``model_convert.py`` that records the
  source-OBJ audit + per-surface LOD0 winding in ``mesh.json`` at
  convert time.

Thresholds follow the deep checker: any disagreeing triangle is a
warning; more than 5% of decidable triangles disagreeing is bad
(``WIND_BAD_PCT = 5.0``, same value as the deep checker's
``FLIP_BAD_PCT``).

Exit codes: 0 = no bad problems (warnings tolerated), 1 = at least one
bad problem, 2 = bad input.

  winding_check.py obj <room.obj> [--json] [--quiet]
  winding_check.py bundle <bw_models dir> [--rooms r1,r2] [--json] [--quiet]
"""

import argparse
import json
import math
import os
import struct
import sys

import numpy as np

WIND_BAD_PCT = 5.0        # disagreeing tris above this % of decidable is bad
WIND_INVERTED_PCT = 90.0  # ... and at/above this % the surface reads as inverted
DEGEN_AREA = 1e-6         # 3D triangle area below this is degenerate (same as deep checker)
MAX_LISTED = 20           # how many disagreeing triangle indices to list per surface


# ---------------------------------------------------------------------------
# Winding agreement on raw arrays (shared by the OBJ and bundle paths)
# ---------------------------------------------------------------------------
def winding_agreement(pos, nrm, idx):
    """-> dict for one surface's triangles.

    pos (n,3), nrm (n,3), idx (t,3). A triangle agrees when its geometric
    face normal (cross of the wound edges) points the same way as the
    mean of its vertex normals; it disagrees when they point opposite
    ways. Zero-area triangles, zero/missing normals and normals exactly
    perpendicular to the face are undecidable, not agreeing.
    """
    pos = np.asarray(pos, dtype=np.float64)
    nrm = np.asarray(nrm, dtype=np.float64)
    idx = np.asarray(idx, dtype=np.int64)
    out = {"tris": int(len(idx)), "decidable": 0, "agree": 0, "disagree": 0,
           "undecided": 0, "disagree_tris": [], "verdict": "undecided",
           "pct_disagree": 0.0, "no_normals": True}
    if not len(idx) or not len(pos):
        return out
    if len(nrm) == len(pos) and np.isfinite(nrm).all():
        out["no_normals"] = bool((np.linalg.norm(nrm, axis=1) < 1e-6).all())
    else:
        out["no_normals"] = True
    if out["no_normals"]:
        out["undecided"] = int(len(idx))
        out["verdict"] = "no_normals"
        return out
    p = pos[idx]
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area3 = np.linalg.norm(cross, axis=1) / 2.0
    avg_n = nrm[idx].mean(axis=1)
    ref = (cross * avg_n).sum(axis=1)
    mag = np.linalg.norm(cross, axis=1) * np.linalg.norm(avg_n, axis=1)
    decidable = (area3 > DEGEN_AREA) & (mag > 1e-12) & (np.abs(ref) > 0)
    # ref == 0 exactly (normals perpendicular to the face) is undecidable
    out["decidable"] = int(decidable.sum())
    out["agree"] = int(((ref > 0) & decidable).sum())
    out["disagree"] = int(((ref < 0) & decidable).sum())
    out["undecided"] = int(len(idx) - out["decidable"])
    bad_idx = [int(i) for i in np.nonzero((ref < 0) & decidable)[0][:MAX_LISTED]]
    out["disagree_tris"] = bad_idx
    if out["decidable"]:
        out["pct_disagree"] = round(100.0 * out["disagree"] / out["decidable"], 1)
        if out["disagree"] == 0:
            out["verdict"] = "consistent"
        elif out["pct_disagree"] >= WIND_INVERTED_PCT:
            out["verdict"] = "inverted"
        else:
            out["verdict"] = "mixed"
    else:
        out["verdict"] = "undecided"
    return out


def winding_messages(tag, wind):
    """-> (bad[], warn[], info[]) for one winding_agreement() result."""
    bad, warn, info = [], [], []
    if wind["no_normals"]:
        info.append("%s: no usable vertex normals (%d tris) -- winding decides "
                    "the normals (fix_normals synthesises them from winding)"
                    % (tag, wind["tris"]))
        return bad, warn, info
    if wind["decidable"] == 0:
        info.append("%s: winding undecidable (%d tris, no decidable triangle)"
                    % (tag, wind["tris"]))
        return bad, warn, info
    if wind["disagree"]:
        first = ", ".join(str(i) for i in wind["disagree_tris"][:5])
        msg = ("%s: winding disagrees with normals on %d/%d decidable "
               "triangles (%.1f%%, verdict %s; e.g. tri %s)"
               % (tag, wind["disagree"], wind["decidable"],
                  wind["pct_disagree"], wind["verdict"], first or "?"))
        if wind["verdict"] == "inverted":
            msg += " -- whole surface reads inverted; one flip would cure it"
        (bad if wind["pct_disagree"] > WIND_BAD_PCT else warn).append(msg)
    else:
        info.append("%s: winding agrees with normals (%d/%d decidable tris)"
                    % (tag, wind["agree"], wind["decidable"]))
    if wind["undecided"]:
        info.append("%s: %d tris undecidable (zero area / placeholder normals)"
                    % (tag, wind["undecided"]))
    return bad, warn, info


# ---------------------------------------------------------------------------
# OBJ source: dropped data + per-material winding
# ---------------------------------------------------------------------------
def parse_obj(path):
    """Parse an OBJ keeping everything read_room_obj drops.

    Returns dict with V (n,3), Vcol (n,3) or None + has_colour per vert,
    T (m,3) keeping the third vt component, N (k,3), surf
    {material: [(vi, ti, ni, ti2) x3 ...]} (0-based, -1 = none; ti2 is
    the second-UV index from a four-part face token, else -1), and a
    ``dropped`` counts dict.
    """
    V, Vcol, T, N = [], [], [], []
    surf, cur = {}, None
    dropped = {"v_lines": 0, "v_homogeneous_w": 0, "v_vertex_colours": 0,
               "vt_lines": 0, "vt_with_w": 0, "vn_lines": 0,
               "faces": 0, "faces_no_vn": 0, "faces_no_vt": 0,
               "four_part_faces": 0, "quad_or_more_faces": 0,
               "dropped_corners": 0, "malformed_lines": 0}
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                a = line.split()
                dropped["v_lines"] += 1
                try:
                    vals = [float(x) for x in a[1:]]
                except ValueError:
                    dropped["malformed_lines"] += 1
                    continue
                if len(vals) < 3:
                    dropped["malformed_lines"] += 1
                    continue
                V.append(tuple(vals[:3]))
                if len(vals) == 4:      # v x y z w -- homogeneous w, not a colour
                    dropped["v_homogeneous_w"] += 1
                    Vcol.append(None)
                elif len(vals) >= 6:    # v x y z r g b [a] -- vertex colours
                    dropped["v_vertex_colours"] += 1
                    Vcol.append(tuple(vals[3:6]))
                else:
                    Vcol.append(None)
            elif c == "vt":
                a = line.split()
                dropped["vt_lines"] += 1
                try:
                    vals = [float(x) for x in a[1:]]
                except ValueError:
                    dropped["malformed_lines"] += 1
                    continue
                if len(vals) < 2:
                    dropped["malformed_lines"] += 1
                    continue
                if len(vals) >= 3:
                    dropped["vt_with_w"] += 1
                T.append((vals[0], vals[1], vals[2] if len(vals) >= 3 else 0.0))
            elif c == "vn":
                a = line.split()
                dropped["vn_lines"] += 1
                try:
                    N.append((float(a[1]), float(a[2]), float(a[3])))
                except (ValueError, IndexError):
                    dropped["malformed_lines"] += 1
            elif c == "f ":
                toks = line.split()[1:]
                dropped["faces"] += 1
                if len(toks) > 3:
                    dropped["quad_or_more_faces"] += 1
                    dropped["dropped_corners"] += len(toks) - 3
                tri = []
                for tok in toks[:3]:
                    p = tok.split("/")
                    try:
                        vi = int(p[0]) - 1 if p[0] else -1
                        ti = int(p[1]) - 1 if len(p) > 1 and p[1] else -1
                        if len(p) == 4:
                            # non-standard v/vt1/vt2/vn: read_room_obj
                            # reads p[2] as the NORMAL index -- flagged,
                            # never silently trusted.
                            dropped["four_part_faces"] += 1
                            ti2 = int(p[2]) - 1 if p[2] else -1
                            ni = int(p[3]) - 1 if p[3] else -1
                        else:
                            ti2 = -1
                            ni = int(p[2]) - 1 if len(p) > 2 and p[2] else -1
                    except ValueError:
                        dropped["malformed_lines"] += 1
                        tri = None
                        break
                    tri.append((vi, ti, ni, ti2))
                if tri is None:
                    continue
                if any(t[2] < 0 for t in tri):
                    dropped["faces_no_vn"] += 1
                if any(t[1] < 0 for t in tri):
                    dropped["faces_no_vt"] += 1
                surf.setdefault(cur, []).append(tri)
            elif line.startswith("usemtl"):
                cur = line[7:].strip()
    return {"V": np.array(V, dtype=np.float64).reshape(-1, 3) if V else np.zeros((0, 3)),
            "Vcol": Vcol, "T": T, "N": np.array(N, dtype=np.float64).reshape(-1, 3) if N else np.zeros((0, 3)),
            "surf": surf, "dropped": dropped}


def dropped_messages(path, dropped):
    """-> (bad[], warn[], info[]) for the dropped-data counts."""
    bad, warn, info = [], [], []
    tag = os.path.basename(path)
    if dropped["vt_with_w"]:
        warn.append("%s: %d/%d vt lines carry a third (w) component -- "
                    "read_room_obj keeps only u,v; w is dropped (reported, not preserved)"
                    % (tag, dropped["vt_with_w"], dropped["vt_lines"]))
    if dropped["v_vertex_colours"]:
        warn.append("%s: %d/%d v lines carry vertex colours (r g b) -- "
                    "read_room_obj keeps only x,y,z; colours are dropped (reported, not preserved)"
                    % (tag, dropped["v_vertex_colours"], dropped["v_lines"]))
    if dropped["v_homogeneous_w"]:
        info.append("%s: %d v lines carry a homogeneous w (kept out of positions by read_room_obj)"
                    % (tag, dropped["v_homogeneous_w"]))
    if dropped["four_part_faces"]:
        bad.append("%s: %d face corners use the non-standard v/vt1/vt2/vn form "
                   "(second UV set) -- read_room_obj reads the second-UV index as the "
                   "NORMAL index, so normals are misassigned, not just dropped"
                   % (tag, dropped["four_part_faces"]))
    if dropped["quad_or_more_faces"]:
        warn.append("%s: %d faces have >3 corners -- read_room_obj keeps only the "
                    "first three, %d corners dropped"
                    % (tag, dropped["quad_or_more_faces"], dropped["dropped_corners"]))
    if dropped["faces_no_vn"]:
        warn.append("%s: %d faces have no vertex normals -- fix_normals will "
                    "synthesise them from winding, so winding decides the normals"
                    % (tag, dropped["faces_no_vn"]))
    if dropped["malformed_lines"]:
        bad.append("%s: %d malformed lines (unparsable numbers / too few values)"
                   % (tag, dropped["malformed_lines"]))
    return bad, warn, info


def check_obj(path):
    """-> report dict {ok, warn, bad, info, dropped, materials} for one OBJ."""
    report = {"ok": [], "warn": [], "bad": [], "info": [], "materials": {}}
    try:
        parsed = parse_obj(path)
    except (OSError, ValueError) as e:
        report["bad"].append("%s: unreadable: %s" % (path, e))
        report["summary"] = {"materials": 0, "tris": 0, "disagree": 0}
        return report
    V, N, surf = parsed["V"], parsed["N"], parsed["surf"]
    dropped = parsed["dropped"]
    report["dropped"] = dropped
    b, w, i = dropped_messages(path, dropped)
    report["bad"].extend(b)
    report["warn"].extend(w)
    report["info"].extend(i)
    total_tris = total_disagree = 0
    for mname, tris in surf.items():
        corners = np.array(tris, dtype=np.int64).reshape(-1, 4)
        vi, ni = corners[:, 0], corners[:, 2]
        if (vi < 0).any() or (vi >= len(V)).any():
            report["bad"].append("%s material %s: face references a missing vertex"
                                 % (os.path.basename(path), mname))
            continue
        pos = V[vi].reshape(-1, 3, 3)
        nrm = np.zeros((len(vi), 3))
        ok_n = (ni >= 0) & (ni < len(N))
        nrm[ok_n] = N[ni[ok_n]]
        # winding per triangle, on the raw corners (no unify needed)
        idx = np.arange(len(vi)).reshape(-1, 3)
        wind = winding_agreement(pos.reshape(-1, 3), nrm, idx)
        tag = "%s material %s" % (os.path.basename(path), mname)
        report["materials"][str(mname)] = wind
        total_tris += wind["tris"]
        total_disagree += wind["disagree"]
        bb, ww, ii = winding_messages(tag, wind)
        report["bad"].extend(bb)
        report["warn"].extend(ww)
        report["info"].extend(ii)
    if not surf:
        report["bad"].append("%s: no faces found" % os.path.basename(path))
    elif total_disagree == 0 and not report["bad"]:
        report["ok"].append("%s: winding agrees, nothing dropped (%d tris)"
                            % (os.path.basename(path), total_tris))
    report["summary"] = {"materials": len(surf), "tris": total_tris,
                         "disagree": total_disagree}
    return report


# ---------------------------------------------------------------------------
# Converted bundle: decode the bins, same agreement test
# ---------------------------------------------------------------------------
def _view_arrays(data, views, surface, nverts, ntris):
    """Decode one surface's views -> dict of numpy arrays (or None).

    Same layout model_convert.py writes (position f32x3, normal f32x3,
    tangent f32x4, uv0 f32x2, index u16/u32); mirrors
    model_bundle_deep_check._view_arrays so this module stays standalone.
    """
    by_attr = {(v.get("surface"), v.get("attr")): v for v in views
               if isinstance(v, dict)}
    out = {}
    for attr, comp in (("position", 3), ("normal", 3)):
        v = by_attr.get((surface, attr))
        if not v:
            return None
        try:
            out[attr] = np.frombuffer(data, dtype=np.dtype("<f4"),
                                      count=nverts * comp,
                                      offset=v["offset"]).reshape(nverts, comp).astype(np.float64)
        except (ValueError, IndexError):
            return None
    v = by_attr.get((surface, "index"))
    if not v:
        return None
    idt = np.dtype("<u2" if v.get("type") == "u16" else "<u4")
    try:
        out["index"] = np.frombuffer(data, dtype=idt, count=ntris * 3,
                                     offset=v["offset"]).reshape(ntris, 3)
    except (ValueError, IndexError):
        return None
    return out


def check_bundle(bw_models_dir, rooms=None):
    """-> report dict {ok, warn, bad, info, summary} for a bw_models dir."""
    report = {"ok": [], "warn": [], "bad": [], "info": []}
    index_path = os.path.join(bw_models_dir, "index.json")
    try:
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError) as e:
        report["bad"].append("index: could not read %s: %s" % (index_path, e))
        report["summary"] = {"models_total": 0, "models_ok": 0, "models_bad": 0}
        return report
    n_ok = n_bad = 0
    total_disagree = 0
    for row in index.get("models") or []:
        if not isinstance(row, dict):
            continue
        room = row.get("room")
        if rooms and room not in rooms:
            continue
        model = row.get("model") or room or "?"
        mdir = os.path.join(bw_models_dir, room)
        if not os.path.isdir(mdir):
            report["bad"].append("model %s (%s): folder missing" % (model, room))
            n_bad += 1
            continue
        try:
            with open(os.path.join(mdir, "mesh.json"), encoding="utf-8") as f:
                mesh = json.load(f)
        except (OSError, ValueError) as e:
            report["bad"].append("%s (%s): mesh.json unreadable: %s" % (model, room, e))
            n_bad += 1
            continue
        model_bad = 0
        for li, lod in enumerate(mesh.get("lods") or []):
            buf_path = os.path.join(mdir, lod.get("buffer") or "lod%d.bin" % li)
            if not os.path.isfile(buf_path):
                report["bad"].append("%s: LOD%d buffer missing" % (model, li))
                model_bad += 1
                continue
            data = open(buf_path, "rb").read()
            for si, surf in enumerate(lod.get("surfaces") or []):
                arr = _view_arrays(data, lod.get("views") or [], si,
                                   int(surf.get("verts") or 0), int(surf.get("tris") or 0))
                if arr is None:
                    report["bad"].append("%s LOD%d surface %d: views do not decode"
                                         % (model, li, si))
                    model_bad += 1
                    continue
                wind = winding_agreement(arr["position"], arr["normal"], arr["index"])
                total_disagree += wind["disagree"]
                tag = "%s LOD%d surface %d (%s)" % (model, li, si, surf.get("material"))
                bb, ww, ii = winding_messages(tag, wind)
                report["bad"].extend(bb)
                report["warn"].extend(ww)
                report["info"].extend(ii)
                model_bad += len(bb)
        if model_bad == 0:
            report["ok"].append("model %s (%s): winding agrees" % (model, room))
            n_ok += 1
        else:
            n_bad += 1
    report["summary"] = {"models_total": n_ok + n_bad, "models_ok": n_ok,
                         "models_bad": n_bad, "disagree_tris": total_disagree}
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_report(report, quiet):
    if not quiet:
        for line in report["ok"]:
            print("OK  %s" % line)
        for line in report["info"]:
            print("i   %s" % line)
        for line in report["warn"]:
            print("!   %s" % line)
        for line in report["bad"]:
            print("X   %s" % line)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["obj", "bundle"])
    ap.add_argument("path", help="room .obj file, or bw_models directory / index.json")
    ap.add_argument("--rooms", default=None, help="bundle only: comma-separated room filter")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "obj":
        report = check_obj(a.path)
        if a.json:
            print(json.dumps(report, indent=1))
        else:
            _print_report(report, a.quiet)
            s = report.get("summary") or {}
            print("winding_check obj: %d material(s), %d tris, %d disagreeing, "
                  "%d warning(s)" % (s.get("materials", 0), s.get("tris", 0),
                                     s.get("disagree", 0), len(report["warn"])))
        return 1 if report["bad"] else 0
    path = a.path
    bw_dir = os.path.dirname(path) if path.lower().endswith(".json") else path
    rooms = set(a.rooms.split(",")) if a.rooms else None
    report = check_bundle(bw_dir, rooms)
    if a.json:
        print(json.dumps(report, indent=1))
    else:
        _print_report(report, a.quiet)
        s = report.get("summary") or {}
        print("winding_check bundle: %d model(s) checked (%d ok, %d bad), "
              "%d disagreeing tris, %d warning(s)"
              % (s.get("models_total", 0), s.get("models_ok", 0),
                 s.get("models_bad", 0), s.get("disagree_tris", 0),
                 len(report["warn"])))
    return 1 if report["bad"] else 0


if __name__ == "__main__":
    sys.exit(main())
