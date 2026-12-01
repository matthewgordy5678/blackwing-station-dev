r"""validate_3d.py - OFFLINE 3D-export health check for the Blackwing Map Maker Validate tab.

What it does (upgrade #1, 2026-12-01):
  After Map Maker's 3D export (visual_bundle.py export -> model_convert.py
  convert -> model_bundle_check.py check), this module re-runs the bundle
  check *plus* a fresh UV-collapse decode on the project's bw_models/ and
  turns the result into per-room verdicts in exactly the shape Map Maker's
  Validate tab already uses (map_maker_core.validate() rows:
  {"level": "bad"|"warn"|"info", "kind", "text", "layer", "id"}).
  It also detects a stale bundle: a project saved after its last 3D export.

  Per room: PASS (green) / WARN / FAIL, with the named problems:
  missing texture, tri-count lie (index vs mesh sums), missing LOD buffer,
  bad collision-box count, UV damage (collapsed / non-finite UV triangles
  decoded fresh from the lod<N>.bin files, same rule as
  check_model_lod_uv.py: 3D area > 1e-6 sq in with UV area < 1e-10,
  or non-finite UVs). UVs outside +/-16 are advisory only, as in
  model_bundle_check.py.

What it does NOT do:
  * It does NOT load any model in BO7, change the look-alike, or fix a bad
    model. It only tells you, at edit time, which room is bad and why.
  * It does NOT touch BO7, Kronos, game memory, or any fastfile.
  * It does NOT publish anything. Bundles stay local; run
    tools\publish_safety.py before anything goes to GitHub/Drive.
  * It does NOT run on every edit. Decoding UVs reads the lod bins, which
    is too slow for Map Maker's after-every-edit validation. The Validate
    tab keeps CACHED rows from the last explicit check (button "Check 3D",
    or the end of a 3D export); run_validate() only appends the cache.
    See INTEGRATION.md.

Reuse (no new converter code):
  * model_bundle_check.py -- imported when it sits next to this file
    (tools_src/tools/), otherwise run as a subprocess with --rooms <room>.
  * check_model_lod_uv.py -- its UV rule is re-implemented here in pure
    stdlib (struct/array), so this module has no numpy dependency and works
    without a visual-bundle manifest. When a manifest is available the
    same rule is applied per room; the numpy tool remains the reference
    implementation for a full-bundle report.
  * Model Viewer -- "Open in Model Viewer" launches model_viewer.pyw with
    the bw_models dir and --model <room>. The REPO Viewer (commit 700d62e,
    imports model_viewer_core, category maps) is used first when it is the
    model_viewer.pyw next to this file in tools/; a local standalone
    model_viewer.pyw works too (same CLI: [path] --model NAME, and
    "check <path>"). Which Viewer is canonical is still undecided by the
    owner -- see README.md. The viewer path is also a setting:
    open_in_viewer(..., viewer_path=<path>).

Usage from Map Maker (see INTEGRATION.md for the patch):
  import validate_3d as V3
  result = V3.check_3d(proj, bw_models_dir, manifest_path=..., project_path=...)
  rows = result["rows"]            # Validate-tab rows, ready to append
  V3.record_baseline(project_path, manifest_path, bw_models_dir)   # after a good export

CLI (headless, same verdicts):
  py -3.12 validate_3d.py check <project.json> [--bundle DIR] [--manifest PATH]
          [--record] [--json]
  exit 0 = all rooms PASS, 1 = any room FAIL, 2 = no bundle / error.
  --record writes validate_3d_state.json next to bw_models/index.json.

State file (validate_3d_state.json, written by --record / record_baseline):
  {"project_sha256": ..., "manifest_sha256": ..., "recorded": ...}
  A bundle is STALE when the project file was saved after the visual
  bundle manifest, or when its hash differs from the recorded one.
  Without a state file, only the mtime comparison applies, and a first
  check reports "no baseline yet" as info, not as a failure.
"""

import argparse
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import time
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

STATE_FILE = "validate_3d_state.json"
UV_AREA3_MIN = 1e-6      # same rule as check_model_lod_uv.py
UV_AREA2_MAX = 1e-10
UV_TILE_ADVISORY = 16.0

# ------------------------------------------------------------------ small helpers


def _load_json(path):
    """-> (data, error-string-or-None)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s: %s" % (path, e)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _room_ids(proj):
    return [r["id"] for r in (proj.get("rooms") or []) if isinstance(r, dict) and r.get("id")]


# ------------------------------------------------------------------ bundle check reuse


def _load_bundle_checker():
    """import model_bundle_check from this file's folder (tools/) if present."""
    try:
        import model_bundle_check as mbc  # noqa: F401
        return mbc
    except ImportError:
        return None


def _bundle_check_subprocess(bw_models_dir, room, checker_path):
    """Fallback when model_bundle_check cannot be imported: run it once for
    this room and parse its lines. Returns (bad, warn, info, ok) strings."""
    cmd = [sys.executable, checker_path, "check", bw_models_dir, "--rooms", room]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return (["model %s: could not run model_bundle_check.py: %s" % (room, e)], [], [], [])
    bad, warn, info, ok = [], [], [], []
    for ln in (r.stdout + "\n" + r.stderr).splitlines():
        if ln.startswith("X   "):
            bad.append(ln[4:].strip())
        elif ln.startswith("!   "):
            warn.append(ln[4:].strip())
        elif ln.startswith("i   "):
            info.append(ln[4:].strip())
        elif ln.startswith("OK  "):
            ok.append(ln[4:].strip())
    return bad, warn, info, ok


def _bundle_check_room(bw_models_dir, index_path, room, checker):
    """Run model_bundle_check scoped to one room. Returns (bad, warn, info, ok).

    The checker's index-totals cross-check ("index totals.models is N,
    per-model count M") compares the WHOLE index against the filtered
    set, so it always fires for a one-room run. Those lines are dropped
    here -- they are only meaningful for a whole-bundle check, and the
    whole-bundle totals are still checked by the CLI / export step.
    """
    if checker is not None:
        report = {"ok": [], "warn": [], "bad": [], "info": []}
        try:
            checker.check_index(bw_models_dir, index_path, {room}, report)
        except Exception as e:  # noqa: BLE001 - a checker crash is a row, not a crash
            return (["model %s: model_bundle_check raised %s" % (room, e)], [], [], [])
        warn = [w for w in (report.get("warn") or []) if not w.startswith("index totals.")]
        return (list(report.get("bad") or []), warn,
                list(report.get("info") or []), list(report.get("ok") or []))
    checker_path = os.path.join(HERE, "model_bundle_check.py")
    if os.path.isfile(checker_path):
        bad, warn, info, ok = _bundle_check_subprocess(bw_models_dir, room, checker_path)
        warn = [w for w in warn if not w.startswith("index totals.")]
        return bad, warn, info, ok
    return (["model %s: model_bundle_check.py not found next to validate_3d.py" % room],
            [], [], [])


# ------------------------------------------------------------------ UV decode (pure stdlib)

def _array_from(view_bytes, fmt):
    """bytes -> array of floats / ints (little-endian file format)."""
    a = array("f" if fmt == "f" else ("H" if fmt == "H" else "I"))
    a.frombytes(view_bytes)
    if sys.byteorder != "little":
        a.byteswap()
    return a


def _uv_check_model(mdir, mesh, model_name, room):
    """Decode every LOD buffer fresh and flag collapsed / non-finite UVs.

    Same rule as check_model_lod_uv.py: a triangle whose 3D area is
    > 1e-6 sq in but whose UV area is < 1e-10 is collapsed; a vertex
    with a non-finite UV is bad. UVs outside +/-16 are advisory only.
    Returns (flagged, advisory) where flagged is a list of dicts
    {lod, material, surface, collapsed, nonfinite} and advisory is a
    list of short strings. Never raises for a malformed buffer: it
    returns the problem as a flagged entry with surface -1 instead.
    """
    flagged, advisory = [], []
    lods = mesh.get("lods") or []
    for li, lod in enumerate(lods):
        buffer_file = lod.get("buffer") or ("lod%d.bin" % li)
        bin_path = os.path.join(mdir, buffer_file)
        if not os.path.isfile(bin_path):
            continue  # model_bundle_check already reports the missing buffer
        try:
            with open(bin_path, "rb") as f:
                data = f.read()
        except OSError as e:
            flagged.append({"lod": li, "material": "?", "surface": -1,
                            "collapsed": 0, "nonfinite": 0,
                            "error": "could not read %s: %s" % (buffer_file, e)})
            continue
        views = {}
        for v in lod.get("views") or []:
            if isinstance(v, dict) and v.get("attr") in ("position", "uv0", "index"):
                views[(v.get("surface"), v.get("attr"))] = v
        for si, surf in enumerate(lod.get("surfaces") or []):
            mat = surf.get("material") or "?"
            try:
                pv = views[(si, "position")]
                uvv = views[(si, "uv0")]
                iv = views[(si, "index")]
            except KeyError:
                continue  # view table incomplete; bundle check covers the sizes
            try:
                pos = _array_from(data[pv["offset"]:pv["offset"] + pv["bytes"]], "f")
                uv = _array_from(data[uvv["offset"]:uvv["offset"] + uvv["bytes"]], "f")
                itype = surf.get("index_type") or iv.get("type") or "u16"
                idx = _array_from(data[iv["offset"]:iv["offset"] + iv["bytes"]],
                                  "H" if itype == "u16" else "I")
            except (ValueError, OverflowError, struct.error) as e:
                flagged.append({"lod": li, "material": mat, "surface": si,
                                "collapsed": 0, "nonfinite": 0,
                                "error": "could not decode LOD%d surface %d: %s" % (li, si, e)})
                continue
            nverts = surf.get("verts") or (len(pos) // 3)
            collapsed = 0
            nonfinite = sum(1 for k in range(0, len(uv), 2)
                            if not (math.isfinite(uv[k]) and math.isfinite(uv[k + 1])))
            outside = sum(1 for k in range(len(uv)) if abs(uv[k]) > UV_TILE_ADVISORY)
            for t in range(0, len(idx) - 2, 3):
                a, b, c = idx[t], idx[t + 1], idx[t + 2]
                if a >= nverts or b >= nverts or c >= nverts:
                    flagged.append({"lod": li, "material": mat, "surface": si,
                                    "collapsed": 0, "nonfinite": 0,
                                    "error": "LOD%d surface %d index %d out of range (%d verts)"
                                             % (li, si, max(a, b, c), nverts)})
                    break
                ax, ay, az = pos[a * 3], pos[a * 3 + 1], pos[a * 3 + 2]
                bx, by, bz = pos[b * 3], pos[b * 3 + 1], pos[b * 3 + 2]
                cx, cy, cz = pos[c * 3], pos[c * 3 + 1], pos[c * 3 + 2]
                ux, uy = bx - ax, by - ay
                vx, vy, vz = cx - ax, cy - ay, cz - az
                # 3D area = | (b-a) x (c-a) | / 2
                cx3 = uy * vz - (bz - az) * vy
                cy3 = (bz - az) * vx - ux * vz
                cz3 = ux * vy - uy * vx
                area3 = math.sqrt(cx3 * cx3 + cy3 * cy3 + cz3 * cz3) / 2.0
                if area3 <= UV_AREA3_MIN:
                    continue
                au0, av0 = uv[a * 2], uv[a * 2 + 1]
                au1, av1 = uv[b * 2], uv[b * 2 + 1]
                au2, av2 = uv[c * 2], uv[c * 2 + 1]
                area2 = abs((au1 - au0) * (av2 - av0) - (av1 - av0) * (au2 - au0)) / 2.0
                if area2 < UV_AREA2_MAX:
                    collapsed += 1
            if collapsed or nonfinite:
                flagged.append({"lod": li, "material": mat, "surface": si,
                                "collapsed": collapsed, "nonfinite": nonfinite})
            elif outside:
                advisory.append("LOD%d %s: %d UVs outside +/-%d (tiling, advisory)"
                                % (li, mat, outside, int(UV_TILE_ADVISORY)))
    return flagged, advisory


def _lod_totals_check(mesh, row, model_name):
    """Index row lods vs the mesh.json per-surface sums (the tri-count lie).
    Returns a list of bad strings."""
    bad = []
    row_lods = row.get("lods") or []
    mesh_lods = mesh.get("lods") or []
    if len(mesh_lods) != len(row_lods):
        bad.append("model %s: mesh lods %d != index lod rows %d"
                   % (model_name, len(mesh_lods), len(row_lods)))
    for li, lod in enumerate(mesh_lods):
        if li >= len(row_lods):
            break
        tris = sum(int(s.get("tris") or 0) for s in lod.get("surfaces") or [])
        verts = sum(int(s.get("verts") or 0) for s in lod.get("surfaces") or [])
        want_tris, want_verts = row_lods[li][0], row_lods[li][1]
        if tris != int(want_tris):
            claims = ", ".join("surface %d claims %s" % (si, s.get("tris"))
                               for si, s in enumerate(lod.get("surfaces") or []))
            bad.append("model %s: LOD%d tris in index.json is %s, sum of its surfaces is %d (%s)"
                       % (model_name, li, want_tris, tris, claims))
        if verts != int(want_verts):
            bad.append("model %s: LOD%d verts in index.json is %s, sum of its surfaces is %d"
                       % (model_name, li, want_verts, verts))
    return bad


# ------------------------------------------------------------------ stale detection


def check_stale(project_path, manifest_path, bw_models_dir):
    """-> dict(stale: bool, reason, project_mtime, manifest_mtime, state: ...).

    A bundle is stale when the project file was saved after the visual
    bundle manifest, or when its hash differs from the recorded baseline
    (validate_3d_state.json, written by record_baseline after an export).
    No manifest -> {"stale": False, "reason": "no manifest"}; no project
    file -> the mtime part is skipped.
    """
    out = {"stale": False, "reason": "", "project_mtime": None,
           "manifest_mtime": None, "state": None}
    if not manifest_path or not os.path.isfile(manifest_path):
        out["reason"] = "no visual bundle manifest found"
        return out
    out["manifest_mtime"] = os.path.getmtime(manifest_path)
    if project_path and os.path.isfile(project_path):
        out["project_mtime"] = os.path.getmtime(project_path)
        if out["project_mtime"] > out["manifest_mtime"] + 1.0:
            out["stale"] = True
            out["reason"] = ("project saved after the last 3D export "
                             "(project %s > manifest %s) - re-export"
                             % (time.strftime("%Y-%m-%d %H:%M", time.localtime(out["project_mtime"])),
                                time.strftime("%Y-%m-%d %H:%M", time.localtime(out["manifest_mtime"]))))
            return out
    state_path = os.path.join(bw_models_dir, STATE_FILE) if bw_models_dir else None
    if state_path and os.path.isfile(state_path):
        state, err = _load_json(state_path)
        out["state"] = state if isinstance(state, dict) else None
        if err:
            out["reason"] = "state file unreadable: %s" % err
        elif project_path and os.path.isfile(project_path) and out["state"]:
            try:
                if _sha256_file(project_path) != out["state"].get("project_sha256"):
                    out["stale"] = True
                    out["reason"] = "project changed since the recorded 3D export baseline - re-export"
            except OSError as e:
                out["reason"] = "could not hash project: %s" % e
    elif project_path and os.path.isfile(project_path):
        out["reason"] = "no recorded baseline yet (run 3D export, or Check 3D with --record)"
    return out


def record_baseline(project_path, manifest_path, bw_models_dir):
    """Write validate_3d_state.json next to bw_models/index.json after a
    successful 3D export. Returns the state dict (or None on failure)."""
    if not bw_models_dir or not os.path.isdir(bw_models_dir):
        return None
    state = {"recorded": time.strftime("%Y-%m-%d %H:%M"),
             "project": project_path, "manifest": manifest_path}
    try:
        if project_path and os.path.isfile(project_path):
            state["project_sha256"] = _sha256_file(project_path)
        if manifest_path and os.path.isfile(manifest_path):
            state["manifest_sha256"] = _sha256_file(manifest_path)
    except OSError:
        return None
    try:
        with open(os.path.join(bw_models_dir, STATE_FILE), "w", encoding="utf-8", newline="\n") as f:
            json.dump(state, f, indent=1)
    except OSError:
        return None
    return state


# ------------------------------------------------------------------ bundle location


def locate_bundle(project_path, bundle_dir=None):
    """-> (bundle_dir, manifest_path, bw_models_dir) or (None, None, None).

    bundle_dir is the visual-bundle folder (contains manifest.json and
    bw_models/). When it is not given, this tries visual_bundle.py the
    same way Map Maker's check_model_bundle does (source_mesh +
    default_out); without visual_bundle it cannot guess the export root
    and returns None.
    """
    if bundle_dir:
        manifest = os.path.join(bundle_dir, "manifest.json")
        return (bundle_dir, manifest if os.path.isfile(manifest) else None,
                os.path.join(bundle_dir, "bw_models"))
    if not project_path:
        return None, None, None
    try:
        import visual_bundle as VB  # noqa: F401  (tools/ sibling, same as Map Maker)
        proj, _err = _load_json(project_path)
        if proj is None:
            return None, None, None
        source = VB.source_mesh(proj, project_path=project_path)
        bdir = VB.default_out(proj, source)
        manifest = os.path.join(bdir, "manifest.json")
        return (bdir, manifest if os.path.isfile(manifest) else None,
                os.path.join(bdir, "bw_models"))
    except Exception:  # noqa: BLE001 - locate is best-effort; check_3d reports no-bundle
        return None, None, None


# ------------------------------------------------------------------ the check itself


def check_3d(proj, bw_models_dir=None, manifest_path=None, project_path=None,
             bundle_dir=None):
    """Check one project's bw_models and return a structured result.

    proj: the Map Maker project dict (needs rooms[].id).
    bw_models_dir: folder with index.json (or None to locate from the project).
    manifest_path: visual-bundle manifest.json (for dropped tris / _outside).
    project_path: the saved project .json (for the stale check).

    result["rooms"][room] = {"level": "pass"|"warn"|"fail"|"missing",
        "model": <model name or None>, "bad": [...], "warn": [...],
        "info": [...], "uv": [flagged dicts], "tris_per_lod": [...]}
    result["rows"] = Validate-tab rows (map_maker_core.validate() shape).
    Passing rooms get NO individual Validate row (the tab lists problems);
    they are counted in the summary row and listed in result["rooms"].
    """
    if bw_models_dir is None:
        _bdir, manifest_path, bw_models_dir = locate_bundle(project_path, bundle_dir)
    if manifest_path is None and bundle_dir:
        cand = os.path.join(bundle_dir, "manifest.json")
        manifest_path = cand if os.path.isfile(cand) else None
    result = {"status": "no_bundle", "bundle_dir": bundle_dir,
              "manifest_path": manifest_path, "bw_models_dir": bw_models_dir,
              "project_path": project_path, "rooms": {}, "rows": [],
              "counts": {"pass": 0, "warn": 0, "fail": 0, "missing": 0},
              "stale": check_stale(project_path, manifest_path, bw_models_dir or ""),
              "summary": ""}
    rooms = _room_ids(proj)
    if not bw_models_dir or not os.path.isfile(os.path.join(bw_models_dir, "index.json")):
        result["rows"] = [{"level": "warn", "kind": "3d bundle",
                           "text": "No bw_models output yet - run 3D export first",
                           "layer": None, "id": None}]
        result["summary"] = "3D bundle: no bw_models output yet (run 3D export)"
        return result

    index, err = _load_json(os.path.join(bw_models_dir, "index.json"))
    if err or not isinstance(index, dict) or not isinstance(index.get("models"), list):
        result["status"] = "error"
        result["rows"] = [{"level": "bad", "kind": "3d bundle",
                           "text": "bw_models/index.json unreadable: %s" % (err or "not an index"),
                           "layer": None, "id": None}]
        result["summary"] = "3D bundle: index.json unreadable"
        return result
    by_room = {}
    for row in index.get("models") or []:
        if isinstance(row, dict) and row.get("room"):
            by_room[row["room"]] = row

    manifest = None
    if manifest_path and os.path.isfile(manifest_path):
        manifest, _err = _load_json(manifest_path)

    checker = _load_bundle_checker()
    rows = []

    # stale bundle: one project-level row (warn), before the per-room rows
    if result["stale"].get("stale"):
        rows.append({"level": "warn", "kind": "3d stale",
                     "text": "3D bundle is stale: %s" % result["stale"]["reason"],
                     "layer": None, "id": None})
    elif result["stale"].get("reason", "").startswith("no recorded baseline"):
        rows.append({"level": "info", "kind": "3d stale",
                     "text": "3D bundle: no recorded baseline yet - re-export to record one",
                     "layer": None, "id": None})

    # dropped / _outside triangles from the visual bundle manifest
    if isinstance(manifest, dict):
        dropped = (manifest.get("totals") or {}).get("dropped_outside_area") or 0
        if dropped:
            rows.append({"level": "warn", "kind": "3d export",
                         "text": "3D export dropped %d tris outside the play area (see manifest)" % dropped,
                         "layer": None, "id": None})
        outside = [r for r in (manifest.get("rooms") or [])
                   if isinstance(r, dict) and r.get("room") == "_outside"]
        if outside:
            rows.append({"level": "info", "kind": "3d export",
                         "text": "_outside bucket: %d tris, %d verts (not in any room)"
                                 % (outside[0].get("triangles", 0), outside[0].get("verts", 0)),
                         "layer": None, "id": None})

    for rid in rooms:
        row = by_room.get(rid)
        if row is None:
            in_manifest = isinstance(manifest, dict) and any(
                isinstance(r, dict) and r.get("room") == rid for r in manifest.get("rooms") or [])
            if in_manifest:
                level, bad = "warn", ["room %s: in the visual bundle but no model in bw_models - re-export" % rid]
            else:
                level, bad = "info", ["room %s: no source geometry in the visual bundle" % rid]
            result["rooms"][rid] = {"level": "missing" if in_manifest else "pass",
                                    "model": None, "bad": bad if in_manifest else [],
                                    "warn": [], "info": [] if in_manifest else bad,
                                    "uv": [], "tris_per_lod": []}
            result["counts"]["missing" if in_manifest else "pass"] += 1
            if in_manifest:
                rows.append({"level": "warn", "kind": "3d bundle", "text": bad[0],
                             "layer": "rooms", "id": rid})
            continue

        model_name = row.get("model") or ("bw_%s" % rid)
        mdir = os.path.join(bw_models_dir, rid)
        bad, warn, info, _ok = _bundle_check_room(bw_models_dir,
                                                  os.path.join(bw_models_dir, "index.json"),
                                                  rid, checker)
        # Tolerated warnings (model_bundle_check.py: exit 0, warnings
        # tolerated): a missing optional .cast file is normal for a valid
        # bundle, so it must not downgrade the room or flood the Validate
        # tab with a warn row per healthy room. It stays visible in the
        # result dict / CLI as info.
        tolerated, warn = [w for w in warn if ": cast file missing:" in w], \
            [w for w in warn if ": cast file missing:" not in w]
        info += tolerated
        # LOD totals: index row vs mesh.json per-surface sums
        mesh, mesh_err = _load_json(os.path.join(mdir, "mesh.json"))
        uv_flagged, uv_advisory = [], []
        if mesh_err:
            bad.append("model %s (%s): %s" % (model_name, rid, mesh_err))
            mesh = None
        else:
            bad += _lod_totals_check(mesh, row, model_name)
            uv_flagged, uv_advisory = _uv_check_model(mdir, mesh, model_name, rid)
            for fl in uv_flagged:
                if fl.get("error"):
                    bad.append(fl["error"])
                else:
                    bad.append("LOD%d %s surface %d: %d collapsed UV triangles, "
                               "%d non-finite UV vertices"
                               % (fl["lod"], fl["material"], fl["surface"],
                                  fl["collapsed"], fl["nonfinite"]))
            info += uv_advisory

        level = "fail" if bad else ("warn" if warn else "pass")
        result["rooms"][rid] = {"level": level, "model": model_name, "bad": bad,
                                "warn": warn, "info": info, "uv": uv_flagged,
                                "tris_per_lod": [list(t) for t in (row.get("lods") or [])]}
        result["counts"][level] += 1
        for text in bad:
            rows.append({"level": "bad", "kind": "3d bundle", "text": "room %s: %s" % (rid, text),
                         "layer": "rooms", "id": rid})
        for text in warn:
            # the bundle checker already prefixes most warnings with "model ...";
            # keep them short enough for the Validate treeview
            rows.append({"level": "warn", "kind": "3d bundle", "text": "room %s: %s" % (rid, text),
                         "layer": "rooms", "id": rid})

    # models in the bundle whose room is not in the project any more
    for rid in sorted(set(by_room) - set(rooms)):
        rows.append({"level": "warn", "kind": "3d bundle",
                     "text": "model for room %s is in bw_models but the room is not in the project - stale export?"
                             % rid, "layer": None, "id": None})
        result["counts"]["warn"] += 1

    c = result["counts"]
    any_fail = c["fail"] > 0
    # Warnings are tolerated, exactly as in model_bundle_check.py
    # (exit 0 = all OK, warnings tolerated): a bundle whose only
    # problems are warnings -- e.g. the optional .cast files are missing,
    # which every valid bundle in the tests has -- is still a PASS.
    # Only a FAIL room, or a room missing from the bundle, downgrades it.
    result["status"] = "fail" if any_fail else ("warn" if c["missing"] else "pass")
    result["summary"] = ("3D bundle: %d room(s) PASS, %d warn, %d fail, %d missing%s"
                         % (c["pass"], c["warn"], c["fail"], c["missing"],
                            " - STALE, re-export" if result["stale"].get("stale") else ""))
    rows.append({"level": "bad" if any_fail else ("warn" if c["missing"] else "info"),
                 "kind": "3d bundle", "text": result["summary"],
                 "layer": None, "id": None})
    result["rows"] = rows
    return result


def validate_rows(proj, project_path=None, bundle_dir=None, bw_models_dir=None):
    """Validate-tab rows only (what map_maker_core.validate_3d_rows calls)."""
    try:
        return check_3d(proj, bw_models_dir=bw_models_dir, project_path=project_path,
                        bundle_dir=bundle_dir)["rows"]
    except Exception as e:  # noqa: BLE001 - a 3D check failure is a row, never a crash
        return [{"level": "warn", "kind": "3d bundle",
                 "text": "3D bundle check failed: %s" % e, "layer": None, "id": None}]


# ------------------------------------------------------------------ Model Viewer launch


def resolve_viewer(viewer_path=None, tools_dir=None):
    """Find model_viewer.pyw. Order: explicit path, then the file next to
    this module (tools/ when installed -- the REPO Viewer, commit 700d62e),
    then tools_dir if given. Returns a path or None.

    The repo Viewer and the local standalone Viewer share the CLI used
    here ([path] --model NAME, and "check <path>"), so either works.
    Which one is canonical is still the owner's decision -- see README.md.
    """
    if viewer_path and os.path.isfile(viewer_path):
        return viewer_path
    for cand in (os.path.join(HERE, "model_viewer.pyw"),
                 os.path.join(tools_dir, "model_viewer.pyw") if tools_dir else None):
        if cand and os.path.isfile(cand):
            return cand
    return None


def open_in_viewer(bw_models_dir, room, viewer_path=None, tools_dir=None):
    """Launch the Model Viewer on one room's model (separate process, no
    window here). Returns (True, command-list) or (False, reason-string)."""
    viewer = resolve_viewer(viewer_path, tools_dir)
    if viewer is None:
        return False, "model_viewer.pyw not found (expected next to validate_3d.py in tools/)"
    if not bw_models_dir or not os.path.isdir(bw_models_dir):
        return False, "bw_models folder not found: %s" % bw_models_dir
    cmd = [sys.executable, viewer, bw_models_dir, "--model", room]
    try:
        kw = {}
        if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW
        subprocess.Popen(cmd, cwd=os.path.dirname(viewer), **kw)  # noqa: S603 - local tool, fixed args
    except OSError as e:
        return False, "could not start the Model Viewer: %s" % e
    return True, cmd


# ------------------------------------------------------------------ CLI


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("project", help="Map Maker project .json")
    ap.add_argument("--bundle", default=None, help="visual-bundle folder (has manifest.json + bw_models/)")
    ap.add_argument("--manifest", default=None, help="visual-bundle manifest.json")
    ap.add_argument("--record", action="store_true", help="record a stale baseline after the check")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args(argv)

    proj, err = _load_json(a.project)
    if err or not isinstance(proj, dict):
        print("validate_3d: could not read project %s: %s" % (a.project, err or "not an object"))
        return 2
    result = check_3d(proj, bundle_dir=a.bundle, manifest_path=a.manifest, project_path=a.project)
    if a.record and result.get("bw_models_dir"):
        record_baseline(a.project, result.get("manifest_path"), result["bw_models_dir"])
    if a.json:
        print(json.dumps(result, indent=1))
    else:
        for rid, r in result["rooms"].items():
            mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "missing": "MISS"}.get(r["level"], "?")
            print("%-6s room %s (%s)" % (mark, rid, r.get("model") or "-"))
            for text in r["bad"]:
                print("  X %s" % text)
            for text in r["warn"]:
                print("  ! %s" % text)
            for text in r["info"]:
                print("  i %s" % text)
        print(result["summary"])
        if result["stale"].get("stale"):
            print("STALE: %s" % result["stale"]["reason"])
    return {"pass": 0, "warn": 1, "fail": 1, "no_bundle": 2, "error": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
