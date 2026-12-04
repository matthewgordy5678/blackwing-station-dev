"""model_bundle_deep_check.py - decode a bw_model bundle and check what the
shallow checker cannot see.

OFFLINE ONLY. Never touches BO7, Kronos, game memory or fastfiles. It does
NOT make BO7 load any model or texture in-game; that still waits for a
supported loader (Kronos / Hina / official).

The gap (grounded in the public dev repo, commit c2f86e7):

``tools/model_bundle_check.py`` never decodes a single vertex. It checks
that ``lod<N>.bin`` sizes match the declared verts/tris arithmetic, that
texture files exist, and that ``mesh.json``'s own ``uv_check`` dict says
``ok`` -- i.e. it trusts the converter's self-report. Measured with the
real checker on a bundle built by the repo's own test helper
(``tools/tests/make_test_bundle.py``):

* a NaN written into the first normal float of ``cube/lod0.bin`` and a
  colour PNG truncated to 0 bytes: ``model_bundle_check`` still prints
  ``2 model(s) checked (2 ok, 0 bad)`` and exits 0.
* a DDS labelled ``BC1/DXT1`` whose bytes are uncompressed RGBA (the
  Pillow behaviour ``model_convert_fix.py`` #5 proved: Pillow 10.2.0
  writes uncompressed 32-bit RGBA for every ``pixel_format`` asked
  for): the shallow checker never opens the file, so the lie passes.
* a surface declared ``index_type: u16`` with more than 65,535 verts:
  indices wrap silently; the shallow checker only checks the 32,000
  split limit, not the u16 range.
* ``material.json`` ``extra_slots`` (added by #5) are never looked at:
  a missing emissive/detail texture passes.
* collision boxes are only checked for ``hi >= lo``: a model with a
  huge mesh and zero boxes passes (as long as ``index.json`` agrees).

Separately, ``tools/check_model_lod_uv.py`` hardcodes four LODs
(``totals = [Counter() for _ in range(4)]`` and
``assert [r['lod'] for r in lods] == list(range(4))``), so a bundle
converted with ``--lods 1,0.5`` -- or the repo's own 2-LOD test bundle
-- fails with ``INCOMPLETE (AssertionError)`` and exit 2 even though
the bundle is valid. The patch in ``patches/`` fixes that.

What this module checks (by decoding the bins through the ``mesh.json``
view table, the same layout ``model_convert.py`` writes):

* per surface / LOD: finite positions / normals / tangents / UVs;
  normals and tangent-xyz unit length (bad when >5% of verts deviate
  by more than 0.02); tangent ``w`` is +/-1; index in range;
  ``u16`` only when verts <= 65,535; degenerate triangles
  (3D area < 1e-6); duplicate triangles (same sorted index triple);
  UV collapse (3D area > 1e-6 with UV area < 1e-10 -- the same rule as
  ``check_model_lod_uv.py``); UV flips (UV signed-area sign disagrees
  with the geometric normal, where the vertex normals agree enough to
  tell); UV stretch (p95/p5 per-triangle UV-density ratio, warned
  above 50x).
* per texture: PNG header (IHDR dims vs the declared size, corrupt /
  0-byte files); DDS header (magic, FourCC / DX10 ``dxgiFormat``,
  dims) vs the declared ``dds_format`` and size -- a mislabelled DDS
  is bad; ``extra_slots`` files exist.
* per model: collision boxes exist when the mesh is non-empty, and lie
  inside the mesh bounds; LOD triangle counts do not increase;
  ``switch_distance`` is finite and non-decreasing.
* any LOD count is accepted.

Exit codes: 0 = no bad problems (warnings tolerated, like the shallow
checker), 1 = at least one bad problem, 2 = bad input.

  model_bundle_deep_check.py check <bw_models dir> [--rooms r1,r2] [--json] [--quiet]
"""

import argparse
import json
import math
import os
import struct
import sys

import numpy as np

NONUNIT_TOL = 0.02       # |n| - 1 beyond this counts as a non-unit normal/tangent
NONUNIT_BAD_PCT = 5.0    # ... bad when more than this % of verts deviate
DEGEN_AREA = 1e-6        # 3D triangle area below this is degenerate
UV_AREA_EPS = 1e-10      # same epsilons as model_convert / check_model_lod_uv
POS_AREA_EPS = 1e-6
STRETCH_WARN = 50.0      # p95/p5 UV-density ratio above this is warned
FLIP_BAD_PCT = 5.0       # flipped UVs above this % of tris is bad (any is a warning)
WIND_BAD_PCT = 5.0       # winding-check patch: disagreeing tris above this % of decidable is bad
WIND_INVERTED_PCT = 90.0  # winding-check patch: at/above this % the surface reads as inverted

FOURCC_FORMATS = {b"DXT1": "BC1/DXT1", b"DXT3": "BC2/DXT3", b"DXT5": "BC3/DXT5",
                  b"DX10": "DX10"}
DXGI_FORMATS = {71: "BC1/DXT1", 74: "BC2/DXT3", 77: "BC3/DXT5", 98: "BC7",
                99: "BC7", 83: "BC5", 80: "BC4"}


# ---------------------------------------------------------------------------
# DDS / PNG headers
# ---------------------------------------------------------------------------
def dds_info(path):
    """-> dict(format, width, height, mips) or {"error": ...}.

    Parses the DDS header only: magic, size, FourCC (or DX10 extended
    header with dxgiFormat). Never trusts the filename or a label.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(148)
    except OSError as e:
        return {"error": "unreadable: %s" % e}
    if len(head) < 128 or head[:4] != b"DDS ":
        return {"error": "not a DDS file (bad magic)"}
    try:
        _size, _flags, height, width = struct.unpack_from("<IIII", head, 4)
        _pitch, _depth, mips = struct.unpack_from("<III", head, 20)
        fourcc = head[84:88]
    except struct.error as e:
        return {"error": "short DDS header: %s" % e}
    fmt = FOURCC_FORMATS.get(fourcc)
    if fourcc == b"DX10":
        if len(head) < 148:
            return {"error": "short DX10 header"}
        dxgi = struct.unpack_from("<I", head, 128)[0]
        fmt = DXGI_FORMATS.get(dxgi, "DX10 dxgiFormat %d (unknown)" % dxgi)
    elif fourcc == b"\x00\x00\x00\x00":
        fmt = "uncompressed"
    elif fmt is None:
        fmt = "FourCC %r (unknown)" % fourcc
    return {"format": fmt, "width": int(width), "height": int(height),
            "mips": int(mips) if mips else 1}


def _fmt_family(fmt):
    """Blackwing 12-01 merge: compare DDS formats by family, so the converter's
    labels ("uncompressed A8R8G8B8", "BC7_UNORM_SRGB (DX10 99)") match the
    header names used here ("uncompressed", "BC7")."""
    f = str(fmt or "").strip().upper()
    for fam in ("UNCOMPRESSED", "BC7", "BC5", "BC4"):
        if f.startswith(fam):
            return fam
    if f.startswith(("BC1", "DXT1")):
        return "BC1"
    if f.startswith(("BC2", "DXT3")):
        return "BC2"
    if f.startswith(("BC3", "DXT5")):
        return "BC3"
    return f


def png_info(path):
    """-> dict(format, width, height, bit_depth, color_type) or {"error": ...}."""
    try:
        with open(path, "rb") as f:
            head = f.read(33)
    except OSError as e:
        return {"error": "unreadable: %s" % e}
    if len(head) < 8 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return {"error": "not a PNG file (bad magic)"}
    if len(head) < 33 or head[12:16] != b"IHDR":
        return {"error": "PNG without IHDR"}
    w, h, depth, ctype = struct.unpack_from(">IIBB", head, 16)
    return {"format": "PNG", "width": int(w), "height": int(h),
            "bit_depth": int(depth), "color_type": int(ctype)}


# ---------------------------------------------------------------------------
# Surface decode + checks
# ---------------------------------------------------------------------------
def _view_arrays(data, views, surface, nverts, ntris):
    """Decode one surface's views -> dict of numpy arrays (or None)."""
    by_attr = {(v.get("surface"), v.get("attr")): v for v in views
               if isinstance(v, dict)}
    out = {}
    for attr, comp, dt in (("position", 3, "<f4"), ("normal", 3, "<f4"),
                           ("tangent", 4, "<f4"), ("uv0", 2, "<f4")):
        v = by_attr.get((surface, attr))
        if not v:
            return None
        try:
            out[attr] = np.frombuffer(data, dtype=np.dtype(dt),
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


def check_surface(model, room, lod_no, si, surf, arr):
    """-> (bad[], warn[], info[]) for one decoded surface."""
    bad, warn, info = [], [], []
    tag = "%s LOD%d surface %d (%s)" % (model, lod_no, si, surf.get("material"))
    pos, nrm, tan, uv, idx = (arr["position"], arr["normal"], arr["tangent"],
                              arr["uv0"], arr["index"])
    nverts, ntris = len(pos), len(idx)
    for name, a in (("positions", pos), ("normals", nrm), ("tangents", tan), ("uv0", uv)):
        n_bad = int((~np.isfinite(a).all(axis=1)).sum())
        if n_bad:
            bad.append("%s: %d non-finite %s vertices" % (tag, n_bad, name))
    if nverts:
        ln = np.linalg.norm(nrm, axis=1)
        dev = float((np.abs(ln - 1.0) > NONUNIT_TOL).mean() * 100.0)
        if dev > NONUNIT_BAD_PCT:
            bad.append("%s: %.1f%% of normals are not unit length (>|%.2f|)"
                       % (tag, dev, NONUNIT_TOL))
        elif dev > 0:
            warn.append("%s: %.1f%% of normals are not unit length" % (tag, dev))
        tln = np.linalg.norm(tan[:, :3], axis=1)
        tdev = float((np.abs(tln - 1.0) > NONUNIT_TOL).mean() * 100.0)
        if tdev > NONUNIT_BAD_PCT:
            bad.append("%s: %.1f%% of tangents are not unit length" % (tag, tdev))
        elif tdev > 0:
            warn.append("%s: %.1f%% of tangents are not unit length" % (tag, tdev))
        w_bad = int((np.abs(np.abs(tan[:, 3]) - 1.0) > 1e-6).sum())
        if w_bad:
            bad.append("%s: %d tangents have handedness w != +/-1" % (tag, w_bad))
    if ntris:
        if idx.size and (idx.min() < 0 or idx.max() >= nverts):
            bad.append("%s: index out of range (max %d, %d verts)"
                       % (tag, int(idx.max()), nverts))
            return bad, warn, info  # further per-triangle checks are meaningless
        if surf.get("index_type") == "u16" and nverts > 65535:
            bad.append("%s: index_type u16 with %d verts (> 65535, indices wrap)"
                       % (tag, nverts))
        p = pos[idx]
        cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        area3 = np.linalg.norm(cross, axis=1) / 2.0
        degen = int((area3 < DEGEN_AREA).sum())
        if degen:
            pct = 100.0 * degen / ntris
            (bad if pct > 1.0 else warn).append(
                "%s: %d degenerate triangles (%.1f%%)" % (tag, degen, pct))
        order = np.sort(idx, axis=1)
        _, counts = np.unique(order, axis=0, return_counts=True)
        dup = int((counts - 1).sum())
        if dup:
            warn.append("%s: %d duplicate triangles" % (tag, dup))
        t = uv[idx]
        ab, ac = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        area2 = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2.0
        flat = int(((area3 > POS_AREA_EPS) & (area2 < UV_AREA_EPS)).sum())
        if flat:
            bad.append("%s: %d collapsed UV triangles (3D area but no UV area)"
                       % (tag, flat))
        # flipped UVs: UV signed area vs the geometric normal, where the
        # vertex normals agree enough with the face to tell.
        signed2 = (ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2.0
        avg_n = nrm[idx].mean(axis=1)
        ref = (cross * avg_n).sum(axis=1)
        mag = np.linalg.norm(cross, axis=1) * np.linalg.norm(avg_n, axis=1)
        tell = mag > 1e-12
        flipped = int(((signed2 < -UV_AREA_EPS) & (ref > 0)
                       | (signed2 > UV_AREA_EPS) & (ref < 0))[tell].sum()) if tell.any() else 0
        if flipped:
            pct = 100.0 * flipped / max(1, int(tell.sum()))
            # Blackwing 12-01 merge: mirrored UV islands are normal in game
            # art (tangent w carries the handedness), so flips only warn.
            warn.append("%s: %d flipped UV triangles (%.1f%% of decidable tris)"
                        % (tag, flipped, pct))
        # winding-check patch: winding vs vertex normals. The geometric
        # face normal (cross of the wound edges) dotted with the mean
        # vertex normal: agree when dot > 0, disagree when dot < 0.
        # This is a different diagnosis from flipped UVs above, and the
        # flipped-UV check can NOT see a winding error: reversing a
        # triangle's index order flips the UV signed area and the
        # geometric normal together, so their comparison is unchanged.
        # A fully flipped-winding bundle passes the unpatched deep
        # checker silently (0 bad, 0 warn) -- this block is what
        # catches it. Zero-area tris, zero/missing normals and normals
        # exactly perpendicular to the face are undecidable, not agreeing.
        _avg_n = nrm[idx].mean(axis=1)
        _ref = (cross * _avg_n).sum(axis=1)
        _mag = np.linalg.norm(cross, axis=1) * np.linalg.norm(_avg_n, axis=1)
        _dec = (area3 > DEGEN_AREA) & (_mag > 1e-12) & (np.abs(_ref) > 0)
        _n_dec = int(_dec.sum())
        _n_dis = int(((_ref < 0) & _dec).sum())
        _n_und = int(ntris - _n_dec)
        if _n_dec == 0:
            if _n_und:
                info.append("%s: winding undecidable (%d tris, no decidable triangle)"
                            % (tag, _n_und))
        elif _n_dis:
            _pct = 100.0 * _n_dis / _n_dec
            _verdict = "inverted" if _pct >= WIND_INVERTED_PCT else "mixed"
            _msg = ("%s: winding disagrees with normals on %d/%d decidable "
                    "triangles (%.1f%%, %s)" % (tag, _n_dis, _n_dec, _pct, _verdict))
            if _verdict == "inverted":
                _msg += " -- whole surface reads inverted; one flip would cure it"
            (bad if _pct > WIND_BAD_PCT else warn).append(_msg)
        else:
            info.append("%s: winding agrees with normals (%d/%d decidable tris)"
                        % (tag, _n_dec, _n_dec))
        if _n_und and _n_dec:
            info.append("%s: %d tris undecidable for winding "
                        "(zero area / placeholder normals)" % (tag, _n_und))
        # stretch: per-triangle UV density (sqrt(uv area / 3D area))
        ok = (area3 > POS_AREA_EPS) & (area2 > UV_AREA_EPS)
        if ok.sum() >= 8:
            dens = np.sqrt(area2[ok] / area3[ok])
            ratio = float(np.percentile(dens, 95) / max(np.percentile(dens, 5), 1e-12))
            if ratio > STRETCH_WARN:
                warn.append("%s: UV stretch p95/p5 ratio %.1f (> %.0f)"
                            % (tag, ratio, STRETCH_WARN))
            info.append("%s: UV density p50 %.4g, p95/p5 %.1f"
                        % (tag, float(np.median(dens)), ratio))
    return bad, warn, info


# ---------------------------------------------------------------------------
# Texture / material checks
# ---------------------------------------------------------------------------
def _check_texture_file(bw_dir, ref, declared_size, declared_format, model, mname, slot, report):
    if not ref:
        return
    path = os.path.normpath(os.path.join(bw_dir, ref))
    if not os.path.isfile(path):
        report["bad"].append("%s material %s %s: file missing: %s" % (model, mname, slot, ref))
        return
    if os.path.getsize(path) == 0:
        report["bad"].append("%s material %s %s: file is 0 bytes: %s" % (model, mname, slot, ref))
        return
    if ref.lower().endswith(".dds"):
        info = dds_info(path)
        if "error" in info:
            report["bad"].append("%s material %s %s: %s (%s)" % (model, mname, slot, info["error"], ref))
            return
        if declared_size and (info["width"], info["height"]) != tuple(declared_size):
            report["bad"].append("%s material %s %s: DDS is %dx%d, declared %s"
                                 % (model, mname, slot, info["width"], info["height"], declared_size))
        if declared_format and _fmt_family(declared_format) != _fmt_family(info["format"]):
            # BC7 is recorded as 98/99 (both map to "BC7"); uncompressed never matches a BC label
            report["bad"].append("%s material %s %s: DDS is %s, declared %s (label lies)"
                                 % (model, mname, slot, info["format"], declared_format))
    elif ref.lower().endswith(".png"):
        info = png_info(path)
        if "error" in info:
            report["bad"].append("%s material %s %s: %s (%s)" % (model, mname, slot, info["error"], ref))
            return
        if declared_size and (info["width"], info["height"]) != tuple(declared_size):
            report["bad"].append("%s material %s %s: PNG is %dx%d, declared %s"
                                 % (model, mname, slot, info["width"], info["height"], declared_size))


def check_model(model, room, mdir, bw_dir, report):
    """Decode one model folder. Appends to report; returns bad-problem count."""
    problems = 0

    def _bad(msg):
        nonlocal problems
        report["bad"].append(msg)
        problems += 1

    try:
        with open(os.path.join(mdir, "mesh.json"), encoding="utf-8") as f:
            mesh = json.load(f)
    except (OSError, ValueError) as e:
        _bad("%s (%s): mesh.json unreadable: %s" % (model, room, e))
        return 1
    try:
        with open(os.path.join(mdir, "material.json"), encoding="utf-8") as f:
            mat = json.load(f)
    except (OSError, ValueError) as e:
        _bad("%s (%s): material.json unreadable: %s" % (model, room, e))
        return 1
    lods = mesh.get("lods") or []
    if not lods:
        _bad("%s: mesh.json declares no LODs" % model)
        return 1
    # --- textures (decode headers, check extra slots) ---
    for m in mat.get("materials") or []:
        mname = m.get("name") or "?"
        tx = m.get("textures") or {}
        for slot in ("colour", "nog"):
            t = tx.get(slot) or {}
            _check_texture_file(bw_dir, t.get("png"), t.get("size"), None,
                                model, mname, slot, report)
            if t.get("dds"):
                _check_texture_file(bw_dir, t.get("dds"), t.get("size"),
                                    t.get("dds_format"), model, mname, slot + " dds", report)
        for slot, t in (m.get("extra_slots") or {}).items():
            if not isinstance(t, dict):
                continue
            _check_texture_file(bw_dir, t.get("png"), t.get("size"), None,
                                model, mname, "extra_slot " + slot, report)
            if t.get("dds"):
                _check_texture_file(bw_dir, t.get("dds"), t.get("size"),
                                    t.get("dds_format"), model, mname,
                                    "extra_slot " + slot + " dds", report)
        nog = tx.get("nog") or {}
        if nog and nog.get("renormalized") is False:
            report["warn"].append("%s material %s: NOG was built with legacy LANCZOS "
                                  "(no renormalise; see normal_fidelity.py)" % (model, mname))
    # --- geometry (decode the bins) ---
    prev_tris = None
    prev_switch = None
    total_tris = 0
    for li, lod in enumerate(lods):
        buf_path = os.path.join(mdir, lod.get("buffer") or "lod%d.bin" % li)
        if not os.path.isfile(buf_path):
            _bad("%s: LOD%d buffer missing" % (model, li))
            continue
        with open(buf_path, "rb") as stream:
            data = stream.read()
        views = lod.get("views") or []
        for si, surf in enumerate(lod.get("surfaces") or []):
            arr = _view_arrays(data, views, si, int(surf.get("verts") or 0),
                               int(surf.get("tris") or 0))
            if arr is None:
                _bad("%s LOD%d surface %d: views do not decode (offset/bytes/type)"
                     % (model, li, si))
                continue
            b, w, i = check_surface(model, room, li, si, surf, arr)
            for msg in b:
                _bad(msg)
            report["warn"].extend(w)
            report["info"].extend(i)
        tris = int(lod.get("tris") or 0)
        total_tris += tris
        if prev_tris is not None and tris > prev_tris:
            report["warn"].append("%s: LOD%d has %d tris, more than LOD%d (%d)"
                                  % (model, li, tris, li - 1, prev_tris))
        prev_tris = tris
        sw = lod.get("switch_distance")
        if sw is None or not isinstance(sw, (int, float)) or not math.isfinite(float(sw)):
            report["warn"].append("%s: LOD%d switch_distance missing/invalid (%r)"
                                  % (model, li, sw))
        elif prev_switch is not None and float(sw) < prev_switch:
            report["warn"].append("%s: LOD%d switch_distance %.1f < LOD%d %.1f"
                                  % (model, li, sw, li - 1, prev_switch))
        elif isinstance(sw, (int, float)):
            prev_switch = float(sw)
    # --- collision vs mesh bounds ---
    try:
        with open(os.path.join(mdir, "collision.json"), encoding="utf-8") as f:
            col = json.load(f)
    except (OSError, ValueError) as e:
        _bad("%s: collision.json unreadable: %s" % (model, e))
        return problems
    boxes = col.get("data") or []
    bounds = mesh.get("bounds_model") or {}
    lo, hi = bounds.get("lo"), bounds.get("hi")
    if total_tris and not boxes:
        _bad("%s: mesh has %d triangles but collision.json has 0 boxes" % (model, total_tris))
    if boxes and isinstance(lo, list) and isinstance(hi, list):
        for bi, b in enumerate(boxes):
            if len(b) == 6 and (any(b[i] < lo[i] - 0.5 for i in range(3))
                                or any(b[i + 3] > hi[i] + 0.5 for i in range(3))):
                report["warn"].append("%s: collision box %d lies outside the mesh bounds"
                                      % (model, bi))
                break
    return problems


def check_dir(bw_models_dir, rooms=None):
    """-> report dict {ok, warn, bad, info, summary}."""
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
        if check_model(model, room, mdir, bw_models_dir, report) == 0:
            report["ok"].append("model %s (%s): deep OK" % (model, room))
            n_ok += 1
        else:
            n_bad += 1
    report["summary"] = {"models_total": n_ok + n_bad, "models_ok": n_ok,
                         "models_bad": n_bad}
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("path", help="bw_models directory or index.json")
    ap.add_argument("--rooms", default=None, help="comma-separated room filter")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    path = a.path
    bw_dir = os.path.dirname(path) if path.lower().endswith(".json") else path
    rooms = set(a.rooms.split(",")) if a.rooms else None
    report = check_dir(bw_dir, rooms)
    if a.json:
        print(json.dumps(report, indent=1))
    elif not a.quiet:
        for line in report["ok"]:
            print("OK  %s" % line)
        for line in report["info"]:
            print("i   %s" % line)
        for line in report["warn"]:
            print("!   %s" % line)
        for line in report["bad"]:
            print("X   %s" % line)
    s = report.get("summary") or {}
    print("model_bundle_deep_check: %d model(s) checked (%d ok, %d bad), "
          "%d warning(s)" % (s.get("models_total", 0), s.get("models_ok", 0),
                             s.get("models_bad", 0), len(report["warn"])))
    return 1 if report["bad"] else 0


if __name__ == "__main__":
    sys.exit(main())
