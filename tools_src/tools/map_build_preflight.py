"""map_build_preflight.py - FAIL-FAST preflight for the Blackwing Station map build.

Validates a Map Maker project BEFORE the long build runs (Map Maker project ->
visual_bundle export -> model_convert -> look-alike pack -> map_import.py
build_bundle -> GSC pack). Today build_pack / build_bundle discover most of
these problems late or in game; this module fails in well under a second
instead.

STANDALONE, stdlib only. It does NOT import map_import, map_maker_core,
bo3_room_to_bo7_geo, gsc_bundle or any other repo module: every repo rule it
checks is re-implemented here from the repo code it cites, so it also runs on
a machine without the repo checked out (paths are resolved from the project
file and the --kronos / --maps-dir / --probe-dir / --map-export overrides).

Nothing here makes BO7 load new BO3 models. BO7 / Kronos v1.42 cannot load
new models, materials, zones or world textures; an imported map is invisible
collision walls on a host map's own ground + BO7 look-alike props. This tool
only checks the project before the build that produces that pack.

Usage:
    preflight <project.json>... [--bundle] [--part-max N] [--json]
              [--kronos DIR] [--maps-dir DIR] [--probe-dir DIR]
              [--map-export DIR]
    exit 0: all checks PASS (WARNs allowed)
    exit 1: any check FAIL
    exit 2: bad input (missing file, unparseable JSON, unknown flag)

API (for the map_import.py patch):
    preflight(project_path, ...) -> list of check dicts
    preflight_project(proj_dict, project_path=None, ...) -> list of checks
    preflight_bundle(project_paths, ...) -> report dict (per-pack + bundle checks)
    any_fail(checks) -> bool

Each check: {"id", "status": "PASS"|"WARN"|"FAIL", "message", "detail"}.
"detail" names the file / field / numbers behind the verdict.
"""

import argparse
import json
import math
import os
import re
import sys
import time

VERSION = "1.1.0"   # 12-01 merge d2: script size = gsc_pool_check rules (4 MB compiled pool, one pack at a time)

# --- Repo constants, copied from the cited lines (see CHECK_GROUNDING in README) ---
WORK_MARGIN = 80 + 40    # map_import.py L1697: loader work cap (80) + zombies/drops (40)
ROOM_SHARE = 3           # map_import.py L1732: unit_cap = room_free // 3
ROOM_MIN = 150           # map_import.py L1698: props give way until a 150-tile room fits
MACHINE_MODELS = 30      # map_import.py L1699: machine models spawned for the whole match
GRID = 32.0              # map_import.py: C = 32.0 grid cell
SCRIPT_CAP = 64          # gsc_bundle.py: Kronos links at most 64 custom scripts per match
BUNDLE_PART_MAX = 2400000  # map_import.py BUNDLE_PART_MAX: bytes of GSC SOURCE per bundle script (build_bundle split)

# --- 12-01 merge d2: the LOAD rule is the Kronos GSC byte pool (tools/gsc_pool_check.py, data/gsc_pool_report.md) ---
# Every custom script's COMPILED bytes go into ONE 4,194,304-byte region per match, first-fit in load order, 8-byte
# aligned; a script that does not fit is refused. Imported maps are installed ONE PACK AT A TIME (map_import.py
# one_map_install -> mods\blackwing_import_pick, every other blackwing_import_* mod taken out). So a pack must fit the
# pool together with the other installed mods - never the whole bundle at once. gsc_pool_check is used when it is
# importable (same tools folder); the constants below are its values for a machine without it.
POOL_BYTES = 4194304       # gsc_pool_check.POOL (0x400000)
POOL_ALIGN = 8             # gsc_pool_check.ALIGN
POOL_HEADROOM_WARN = 262144  # gsc_pool_check.HEADROOM_WARN
POOL_EST_RATIO = 0.90      # gsc_pool_check.EST_RATIO: compiled / source bytes when not measured (measured 0.55..0.89)
ONE_MOD = "blackwing_import_pick"   # map_import.ONE_MOD: the folder the one-map install uses
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import gsc_pool_check as _GPC
    POOL_BYTES, POOL_ALIGN, POOL_HEADROOM_WARN, POOL_EST_RATIO = _GPC.POOL, _GPC.ALIGN, _GPC.HEADROOM_WARN, _GPC.EST_RATIO
except Exception:  # noqa: BLE001 - standalone use: the constants above
    _GPC = None
ZSP_PER_ROOM = 4         # map_import.py L4584: room spawns kept per room
ZSP_MAX = 240            # map_import.py L4585: rows per pack (~40 bytes each)
MAX_PROPS = 80           # map_import.py L1649: props share the ~820 entity cap

# --- GSC size calibration, MEASURED 2026-12-01 from the repo's own generator ---
# bo3_room_to_bo7_geo.gen_loader_gsc (repo main) on synthetic plans:
#   0 tiles / 1 room  -> 46,838 bytes; 0 tiles / 25 rooms -> 49,427 bytes
#   1,000 tiles -> 98,578 bytes; 5,000 tiles -> 309,267 bytes
#   => 51.41 bytes/tile, ~108 bytes/room on top of the fixed template.
# GATE template in map_import.py (base 114,628 + MINIMAP 1,733 + ZS 6,004 +
# ZSP 10,337 chars, placeholders replaced by rows) -> ~132,700 bytes.
# Row bytes measured from the literal row formats in gen_import_gsc
# (map_import.py L4830-4890): prop 48, pad 45, door 46, machine 66, conn 48,
# zspawn 39. The estimator rounds each UP a little so it errs on the safe side.
CAL_FIXED_BYTES = 179900   # loader template (46,838) + GATE (~132,700) + head comment
CAL_BYTES_PER_TILE = 52
CAL_BYTES_PER_ROOM = 108
CAL_BYTES_PER_PROP_ROW = 50
CAL_BYTES_PER_PAD_ROW = 45
CAL_BYTES_PER_DOOR_ROW = 50
CAL_BYTES_PER_MACHINE_ROW = 70
CAL_BYTES_PER_CONN_ROW = 50
CAL_BYTES_PER_ZSPAWN_ROW = 40
CAL_USINGS_BYTES = 250     # estimate: loader #using lines + play-layer #usings
CAL_HEAD_RES_EXTRA = 600   # build_bundle L5580: head_res = usings + 600 + 64 * nkeys
# 12-01 merge d2 RE-CALIBRATION: the generator grew since the numbers above (zombie spawns from rooms, mood / zset
# blocks, named-wall self-test, marker checks). Measured on the 11 packs of bundle maps_v14_test (bundle.json
# source_bytes vs this estimate): real source = 1.21 .. 1.33 x the raw estimate. The estimate is scaled by
# CAL_SOURCE_SCALE so it errs on the SAFE side; compiled = source * POOL_EST_RATIO (0.90; measured 0.55 .. 0.89)
# then gives 1.215 x raw vs the measured compiled 0.70 .. 1.15 x raw.
CAL_SOURCE_SCALE = 1.35

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


def _check(cid, status, message, detail=""):
    return {"id": cid, "status": status, "message": message, "detail": detail or ""}


def any_fail(checks):
    return any(c["status"] == FAIL for c in checks)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _num3(v):
    return isinstance(v, (list, tuple)) and len(v) == 3 and all(_is_num(x) for x in v)


# ------------------------------------------------------------------------------------------------ path resolution
def _walk_up_for(start_dir, marker_rel):
    """Walk up from start_dir looking for marker_rel (e.g. data/maps). -> dir or None."""
    d = os.path.abspath(start_dir or ".")
    while True:
        if os.path.exists(os.path.join(d, marker_rel)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _resolve_roots(project_path, kronos=None, maps_dir=None, probe_dir=None,
                   map_export_dir=None):
    """Locate the Kronos root / maps dir / probe dir / map-export dir.

    Precedence: explicit flag > env (BW_KRONOS, BW_MAPS_DIR, BW_PROBE_DIR,
    BW_MAP_EXPORT) > discovered from the project file's location (a project
    under <workbench>/data/maps, or a Kronos tree next to it). Anything still
    unknown comes back None and the checks that need it say so (WARN, never a
    guessed path).
    """
    proj_dir = os.path.dirname(os.path.abspath(project_path)) if project_path else None
    kronos = kronos or os.environ.get("BW_KRONOS") or None
    maps_dir = maps_dir or os.environ.get("BW_MAPS_DIR") or None
    probe_dir = probe_dir or os.environ.get("BW_PROBE_DIR") or None
    map_export_dir = map_export_dir or os.environ.get("BW_MAP_EXPORT") or None
    if proj_dir and not maps_dir:
        root = _walk_up_for(proj_dir, os.path.join("data", "maps"))
        if root:
            maps_dir = os.path.join(root, "data", "maps")
    if proj_dir and not kronos:
        # kronos lives at <root>/cod25/kronos next to the workbench (bw_paths.kronos)
        root = _walk_up_for(proj_dir, os.path.join("data", "maps"))
        cand = os.path.join(root, "cod25", "kronos") if root else None
        if cand and os.path.isdir(cand):
            kronos = cand
        elif proj_dir and os.path.isdir(os.path.join(proj_dir, "geo_port_probe")):
            kronos = os.path.dirname(proj_dir)
    if not kronos:   # Claude merge 12-01: the shared tools config (bw_paths.kronos) when it is importable
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import bw_paths as _bwp
            if os.path.isdir(_bwp.kronos()):
                kronos = _bwp.kronos()
        except Exception:  # noqa: BLE001 - standalone use stays possible
            pass
    if kronos and not probe_dir:
        probe_dir = os.path.join(kronos, "geo_port_probe")
    if proj_dir and not map_export_dir:
        root = _walk_up_for(proj_dir, os.path.join("data", "maps"))
        if root:
            cand = os.path.join(root, "map_export")
            if os.path.isdir(cand):
                map_export_dir = cand
    if not map_export_dir:   # Claude merge 12-01: bw_paths.map_export(), as visual_bundle.source_mesh uses
        try:
            import bw_paths as _bwp
            if os.path.isdir(_bwp.map_export()):
                map_export_dir = _bwp.map_export()
        except Exception:  # noqa: BLE001
            pass
    return {"kronos": kronos, "maps_dir": maps_dir, "probe_dir": probe_dir,
            "map_export_dir": map_export_dir, "proj_dir": proj_dir}


def _resolve_existing(path, bases):
    """Resolve path (absolute, or relative to each base in order). -> abs path or None."""
    if not path or not isinstance(path, str):
        return None
    if os.path.isabs(path):
        return path if os.path.isfile(path) else None
    for b in bases:
        if not b:
            continue
        cand = os.path.normpath(os.path.join(b, path))
        if os.path.isfile(cand):
            return cand
    return None


# ------------------------------------------------------------------------------------------------ host navmesh
def _probe_candidates(bo7map, roots):
    """map_maker_core.probe_path (L67-76): per-map probe store, else the shared
    probe folder; the newer of the two wins. Returns candidate paths, newest first."""
    short = re.sub(r"[^a-z0-9]", "", bo7map.lower().replace("zm_sat_", "").replace("zm_", "")) or "map"
    cands = []
    kronos, probe_dir = roots.get("kronos"), roots.get("probe_dir")
    if kronos:
        cands.append(os.path.join(kronos, "geo_port_probe_" + short, bo7map + ".json"))
    if probe_dir:
        cands.append(os.path.join(probe_dir, bo7map + ".json"))
    existing = [p for p in cands if os.path.isfile(p)]
    existing.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return existing or cands  # fall back to the would-be paths so messages name them


def _probe_valid(path):
    """map_maker_core.probe_valid (L78-100), re-implemented: (ok, why)."""
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f).get("values", {})
    except (OSError, ValueError) as e:
        return False, "no probe json (%s)" % e
    if not isinstance(v, dict):
        return False, "probe json has no values object"
    if v.get("mapname") and v.get("mapname") != os.path.basename(path)[:-5]:
        return False, "written on %s" % v.get("mapname")
    try:
        if v.get("marker_done") is not None and float(v["marker_done"]) > float(v.get("time", 0)) + 1:
            return False, ("stale: its done marker (%s) is from an earlier map of the same "
                           "game session (time %s)" % (v["marker_done"], v.get("time")))
    except (TypeError, ValueError):
        pass
    if not str(v.get("result", "")).startswith("PASS"):
        return False, "no PASS result (%s)" % str(v.get("result", ""))[:40]
    return True, "ok"


def _host_base(proj, roots):
    """map_import.host_base (L1749-1758): budget base, or the MEASURED value in
    data/maps/host_measured.json when it is higher. -> (base, source)."""
    base = proj.get("budget", {}).get("base")
    if not _is_num(base):
        return None, "missing"
    base = int(base)
    src = "budget.base"
    md = roots.get("maps_dir")
    if md:
        try:
            with open(os.path.join(md, "host_measured.json"), encoding="utf-8") as f:
                meas = json.load(f).get("hosts", {}).get(proj.get("bo7map"), {})
            if int(meas.get("base", 0) or 0) > base:
                return int(meas["base"]), "host_measured.json"
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return base, src


def _machine_model_count(proj):
    """Count of machine_rows() rows that spawn a model (map_import.py L4990-5042
    + L1701-1702): perks get a model, box / PaP get one, wall-buys get none
    ("-"), and no model is spawned once MACHINE_MODELS (30) is reached.
    build_pap() adds one PaP when the project has none (L5012-5030)."""
    perks = proj.get("perks", []) or []
    buys = proj.get("buys", []) or []
    has_pap = any(str(b.get("kind", "")).lower() == "pap" for b in buys if isinstance(b, dict))
    n = 0
    for _ in perks:
        if n < MACHINE_MODELS:
            n += 1
    for b in buys:
        if not isinstance(b, dict):
            continue
        if str(b.get("kind", "")).lower() in ("mystery box", "box", "pap"):
            if n < MACHINE_MODELS:
                n += 1
    if not has_pap and n < MACHINE_MODELS:
        n += 1  # build_pap() auto-places one PaP at build time
    return n


def _plan_props(proj, cap, host_base, nmach):
    """map_import.plan_props (L1723-1731): props with a BO7 stand-in that fit
    beside the machines and a ROOM_MIN room under the work cap."""
    have = sum(1 for p in (proj.get("props", []) or []) if isinstance(p, dict) and p.get("bo7_model"))
    room = cap - WORK_MARGIN - host_base - nmach
    return max(0, min(have, room - ROOM_MIN)), have


def _room_free(cap, host_base, nprops, nmach):
    """map_import.room_free (L1759-1761)."""
    return cap - WORK_MARGIN - host_base - nprops - nmach


# ------------------------------------------------------------------------------------------------ source mesh
def _source_mesh_path(proj, project_path, roots):
    """visual_bundle.source_mesh (L102-117), re-implemented:
    handoff bundle_manifest.json source_mesh > import.source if it is a mesh
    file > <map-export>/<key>/whole_map/<key>.obj, key = import.from_project
    or the map key with imp_ / _lf / _start* stripped.
    -> (path or None, how it was resolved)."""
    proj_dir = roots.get("proj_dir")
    # 1. unpacked loader-handoff bundle: <root>/bundle_manifest.json next to project/
    if proj_dir and os.path.basename(proj_dir).lower() == "project":
        root = os.path.dirname(proj_dir)
        man = os.path.join(root, "bundle_manifest.json")
        try:
            with open(man, encoding="utf-8") as f:
                manifest = json.load(f)
            if (isinstance(manifest, dict) and manifest.get("format") == "blackwing_map_handoff"
                    and manifest.get("project") == proj.get("map")
                    and isinstance(manifest.get("payload_files"), list)):
                for e in manifest["payload_files"]:
                    if isinstance(e, dict) and e.get("kind") == "source_mesh":
                        member = e.get("path") or ""
                        parts = member.split("/")
                        if member and not any(p in ("", ".", "..") for p in parts):
                            p = os.path.join(root, *parts)
                            return (p if os.path.isfile(p) else None,
                                    "handoff bundle_manifest.json source_mesh -> %s" % member)
        except (OSError, ValueError):
            pass
    imp = proj.get("import") or {}
    src = imp.get("source") or ""
    bases = [b for b in (proj_dir, roots.get("maps_dir") and os.path.dirname(roots["maps_dir"]), os.getcwd()) if b]
    if isinstance(src, str) and src.lower().endswith((".obj", ".glb", ".gltf")):
        found = _resolve_existing(src, bases)
        return found, "import.source %s" % src
    # 3. BO3-room path: the map export's whole-map OBJ
    key = imp.get("from_project") or re.sub(r"^imp_|_lf$|_start.*$", "", proj.get("map") or "")
    med = roots.get("map_export_dir")
    if key and med:
        p = os.path.join(med, key, "whole_map", key + ".obj")
        return (p if os.path.isfile(p) else None,
                "default whole-map OBJ %s" % p)
    if key:
        return None, ("default whole-map OBJ <map-export>/%s/whole_map/%s.obj "
                      "(no map-export dir found to check)" % (key, key))
    return None, "import.source %r is not a mesh file and no from_project key" % src


def _plan_tile_counts(proj, project_path, roots):
    """Real tile counts when the build's <map>_plan.json exists next to the
    project or in data/maps (build_pack writes it, map_import.py L5193);
    else None (the caller falls back to the bounds-area estimate)."""
    key = proj.get("map")
    if not key:
        return None
    cands = []
    if roots.get("proj_dir"):
        cands.append(os.path.join(roots["proj_dir"], key + "_plan.json"))
    if roots.get("maps_dir"):
        cands.append(os.path.join(roots["maps_dir"], key + "_plan.json"))
    for p in cands:
        try:
            with open(p, encoding="utf-8") as f:
                plan = json.load(f)
            rooms = plan.get("rooms", [])
            counts = [len(r.get("tiles", [])) for r in rooms if isinstance(r, dict)]
            if counts:
                return {"total": sum(counts), "biggest": max(counts), "rooms": len(counts),
                        "source": os.path.basename(p)}
        except (OSError, ValueError):
            continue
    return None


def _estimate_tiles(proj):
    """Floor-area tile estimate: each room's bounds area / GRID^2 cells
    (map_import.py C = 32.0; rooms are flood-filled over that grid). Walls are
    NOT in this number: wall tiles come from wall boxes, so this is a floor
    lower bound and the GSC estimate built on it is labelled an estimate."""
    total, biggest = 0, 0
    for r in proj.get("rooms", []) or []:
        b = r.get("bounds") or {}
        try:
            area = max(0.0, (float(b["x1"]) - float(b["x0"]))) * max(0.0, (float(b["y1"]) - float(b["y0"])))
        except (KeyError, TypeError, ValueError):
            continue
        n = int(area // (GRID * GRID))
        total += n
        biggest = max(biggest, n)
    return total, biggest


def _count_conn_rows(proj):
    """connection_rows (map_import.py L5044-5075): one row per door + one per
    open gap where two same-level rooms' bounds touch. The gap count here is
    the bounds-touch count (walls may close some of them, so this is an upper
    estimate)."""
    ndoors = len(proj.get("doors", []) or [])
    rooms = proj.get("rooms", []) or []
    gaps = 0
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if (ra.get("level", 0) != rb.get("level", 0)):
                continue
            ba, bb = ra.get("bounds") or {}, rb.get("bounds") or {}
            try:
                touch_x = (abs(float(ba["x1"]) - float(bb["x0"])) <= 1.0 or
                           abs(float(bb["x1"]) - float(ba["x0"])) <= 1.0)
                overlap_y = min(float(ba["y1"]), float(bb["y1"])) - max(float(ba["y0"]), float(bb["y0"]))
                touch_y = (abs(float(ba["y1"]) - float(bb["y0"])) <= 1.0 or
                           abs(float(bb["y1"]) - float(ba["y0"])) <= 1.0)
                overlap_x = min(float(ba["x1"]), float(bb["x1"])) - max(float(ba["x0"]), float(bb["x0"]))
            except (KeyError, TypeError, ValueError):
                continue
            if (touch_x and overlap_y > 0) or (touch_y and overlap_x > 0):
                gaps += 1
    return ndoors + gaps


def estimate_gsc_bytes(proj, tiles, biggest_rooms=0):
    """Estimated bytes of the pack's generated GSC (gen_import_gsc output),
    from the measured calibration. Excludes the map-mood / zombie-settings
    blocks (mood_zs_gsc, map_import.py L4905) - those are per-map extras the
    estimator cannot see, so the number is a lower estimate; the check treats
    anything within 10% of the limit as a WARN for that reason."""
    nrooms = len(proj.get("rooms", []) or [])
    nprops = sum(1 for p in (proj.get("props", []) or [])
                 if isinstance(p, dict) and p.get("bo7_model"))
    nmach = _machine_model_count(proj)
    nzsp = min(ZSP_MAX, ZSP_PER_ROOM * max(1, nrooms))
    nconn = _count_conn_rows(proj)
    est = (CAL_FIXED_BYTES + CAL_BYTES_PER_TILE * tiles + CAL_BYTES_PER_ROOM * nrooms
           + CAL_BYTES_PER_PROP_ROW * nprops
           + CAL_BYTES_PER_PAD_ROW * len(proj.get("pads", []) or [])
           + CAL_BYTES_PER_DOOR_ROW * len(proj.get("doors", []) or [])
           + CAL_BYTES_PER_MACHINE_ROW * nmach
           + CAL_BYTES_PER_CONN_ROW * nconn
           + CAL_BYTES_PER_ZSPAWN_ROW * nzsp)
    est = int(est * CAL_SOURCE_SCALE)
    return est, {"tiles": tiles, "rooms": nrooms, "props_with_model": nprops,
                 "machines": nmach, "conn_rows": nconn, "zspawn_rows": nzsp}


# ------------------------------------------------------------------------------------------------ script cap
def count_other_scripts(kronos):
    """Replica of gsc_bundle.load_order (gsc_bundle.py L159-189): scripts
    Kronos takes, in order - custom_scripts first, then every enabled mod in
    mods.json, each scripts folder's *.gscc plus *.gsc without a same-name
    .gscc. -> (count, note) or (None, why-not)."""
    if not kronos or not os.path.isdir(kronos):
        return None, "no Kronos root found (pass --kronos)"
    try:
        with open(os.path.join(kronos, "mods.json"), encoding="utf-8") as f:
            mods = json.load(f)
    except (OSError, ValueError):
        mods = {}
    enabled = []
    if isinstance(mods, dict):
        for name, rec in mods.items():
            if isinstance(rec, dict) and rec.get("enabled", True):
                enabled.append(name)
            elif rec is True:
                enabled.append(name)
    elif isinstance(mods, list):
        enabled = [m for m in mods if isinstance(m, str)]

    def dir_scripts(d):
        if not os.path.isdir(d):
            return []
        try:
            files = os.listdir(d)
        except OSError:
            return []
        gscc = {f[:-5] for f in files if f.endswith(".gscc")}
        out = [f for f in files if f.endswith(".gscc")]
        out += [f for f in files if f.endswith(".gsc") and f[:-4] not in gscc]
        return out

    total = len(dir_scripts(os.path.join(kronos, "custom_scripts")))
    for m in enabled:
        total += len(dir_scripts(os.path.join(kronos, "mods", m, "scripts")))
    return total, "%d scripts in custom_scripts + %d enabled mod(s)" % (
        len(dir_scripts(os.path.join(kronos, "custom_scripts"))), len(enabled))


def _ffd_parts(sizes, budget):
    """First-fit decreasing packing, exactly as build_bundle does it
    (map_import.py L5586-5597): biggest pack first into the first part with
    room. -> list of part sizes."""
    parts = []
    for size in sorted(sizes, reverse=True):
        for i, pt in enumerate(parts):
            if pt + size <= budget:
                parts[i] = pt + size
                break
        else:
            parts.append(size)
    return parts


# ------------------------------------------------------------------------------------------------ GSC byte pool
def pool_fit_one_pack(compiled_bytes, kronos):
    """One-map install as gsc_pool_check sees it: the installed mods minus every blackwing_import_* mod, plus this
    pack as mods/ONE_MOD (in NTFS load order), first-fit into the 4 MB pool, 8-byte aligned, 64 slots.
    -> dict(status PASS/WARN/FAIL, message, detail, other_scripts)."""
    alone_fits = compiled_bytes <= POOL_BYTES
    if not alone_fits:
        return {"status": FAIL, "other_scripts": None,
                "message": "pack ~%s compiled bytes is bigger than the whole %s-byte Kronos GSC pool: it can never load"
                           % ("{:,}".format(compiled_bytes), "{:,}".format(POOL_BYTES)),
                "detail": "gsc_pool_check.POOL; shrink the pack (fewer tiles / props / rooms)"}
    if _GPC is None or not kronos or not os.path.isdir(kronos):
        return {"status": PASS, "other_scripts": None,
                "message": "pack ~%s compiled bytes fits the %s-byte pool alone (installed mods not checked: %s)"
                           % ("{:,}".format(compiled_bytes), "{:,}".format(POOL_BYTES),
                              "gsc_pool_check not importable" if _GPC is None else "no Kronos root"),
                "detail": "one pack at a time (map_import.py bundle-switch one)"}
    try:
        mods = os.path.join(kronos, "mods")
        park = [m for m in (os.listdir(mods) if os.path.isdir(mods) else []) if m.startswith("blackwing_import_")]
        rows = _GPC.load_order(kronos, park=park)
        sizes = [_GPC.compiled_size(p) for _s, _f, p in rows]
        me = _GPC.ntfs_key(ONE_MOD)
        at = len(rows)
        for i, (src, _f, _p) in enumerate(rows):
            if src != "custom_scripts" and _GPC.ntfs_key(src) > me:
                at = i
                break
        rows.insert(at, (ONE_MOD, "zm_blackwing_import_<pack>.gsc", "(this pack)"))
        sizes.insert(at, (int(compiled_bytes), "estimate"))
        res, used = _GPC.simulate(rows, sizes)
    except Exception as e:  # noqa: BLE001 - never raise from a preflight
        return {"status": WARN, "other_scripts": None,
                "message": "GSC pool not checked against the installed mods (%s)" % e, "detail": ""}
    mine = res[at]
    other = len(rows) - 1
    bad = [r for r in res if r["result"] != "placed"]
    free = POOL_BYTES - used
    est = sum(1 for _b, how in sizes if how == "estimate") - 1
    detail = ("one pack at a time: %d other installed script(s) (blackwing_import_* mods parked: %s); pool used %s of "
              "%s; %d other size(s) estimated (py -3.12 tools\\gsc_pool_check.py --compile)"
              % (other, ", ".join(park) or "none", "{:,}".format(used), "{:,}".format(POOL_BYTES), est))
    if mine["result"] != "placed":
        return {"status": WARN, "other_scripts": other,
                "message": "pack ~%s compiled bytes would be %s with the mods installed now (other mods use the pool "
                           "first): park a mod before installing it" % ("{:,}".format(compiled_bytes), mine["result"]),
                "detail": detail}
    if bad:
        return {"status": WARN, "other_scripts": other,
                "message": "pack ~%s compiled bytes fits, but %d other script(s) would be refused with it: %s"
                           % ("{:,}".format(compiled_bytes), len(bad),
                              ", ".join("%s\\%s" % (r["source"], r["file"]) for r in bad[:6])),
                "detail": detail}
    if free < POOL_HEADROOM_WARN:
        return {"status": WARN, "other_scripts": other,
                "message": "pack ~%s compiled bytes fits, pool nearly full: %s bytes free" % (
                    "{:,}".format(compiled_bytes), "{:,}".format(free)), "detail": detail}
    return {"status": PASS, "other_scripts": other,
            "message": "pack ~%s compiled bytes fits the %s-byte pool with the installed mods (%s free)" % (
                "{:,}".format(compiled_bytes), "{:,}".format(POOL_BYTES), "{:,}".format(free)), "detail": detail}


# ------------------------------------------------------------------------------------------------ the checks
def preflight_project(proj, project_path=None, part_max=BUNDLE_PART_MAX,
                      kronos=None, maps_dir=None, probe_dir=None,
                      map_export_dir=None, other_scripts=None):
    """Run every per-project check on an already-loaded project dict.
    Returns a list of check dicts. Never raises for a bad project: a bad
    project produces FAIL checks (bad input at the CLI layer is exit 2)."""
    checks = []
    roots = _resolve_roots(project_path, kronos, maps_dir, probe_dir, map_export_dir)
    key = proj.get("map") if isinstance(proj, dict) else None

    if not isinstance(proj, dict):
        return [_check("project_parses", FAIL, "project is not a JSON object",
                       "loaded value is %s" % type(proj).__name__)]
    # -- shape ---------------------------------------------------------------
    missing = [f for f in ("map", "title", "bo7map", "rooms", "walls",
                           "anchor_bo3", "anchor_bo7")
               if f not in proj]
    if missing:
        checks.append(_check("project_fields", FAIL,
                             "project is missing field(s): %s" % ", ".join(missing),
                             "project %s" % (key or "?")))
    else:
        checks.append(_check("project_fields", PASS,
                             "project has map/title/bo7map/rooms/walls/anchor_bo3/anchor_bo7",
                             "map %s on %s" % (proj["map"], proj["bo7map"])))
    if proj.get("format") and proj.get("format") != "blackwing_map_maker":
        checks.append(_check("project_format", FAIL,
                             "format is %r, not blackwing_map_maker (map_maker_core.load_project refuses it)"
                             % proj.get("format"),
                             "field format"))
    rooms = proj.get("rooms") or []
    walls = proj.get("walls") or []
    if not isinstance(rooms, list) or not isinstance(walls, list):
        checks.append(_check("rooms_walls_present", FAIL,
                             "rooms/walls are not lists", "rooms=%r walls=%r" % (type(rooms).__name__, type(walls).__name__)))
        rooms, walls = [], []
    elif not rooms or not walls:
        checks.append(_check("rooms_walls_present", FAIL,
                             "project has %d room(s) and %d wall(s); build needs at least one of each"
                             % (len(rooms), len(walls)),
                             "map %s" % (key or "?")))
    else:
        checks.append(_check("rooms_walls_present", PASS,
                             "%d room(s), %d wall(s)" % (len(rooms), len(walls)),
                             "map %s" % (key or "?")))
    # -- room bounds ----------------------------------------------------------
    bad_bounds = []
    for r in rooms:
        if not isinstance(r, dict):
            bad_bounds.append("non-object room")
            continue
        b = r.get("bounds")
        rid = r.get("id") or "?"
        if not isinstance(b, dict):
            bad_bounds.append("room %s: no bounds" % rid)
            continue
        try:
            x0, x1, y0, y1 = float(b["x0"]), float(b["x1"]), float(b["y0"]), float(b["y1"])
            fz, cz = float(b["floor_z"]), float(b["ceiling_z"])
        except (KeyError, TypeError, ValueError):
            bad_bounds.append("room %s: bounds missing floor_z/ceiling_z/x0/x1/y0/y1" % rid)
            continue
        if not (x0 < x1 and y0 < y1):
            bad_bounds.append("room %s: bounds do not span (x0=%s x1=%s y0=%s y1=%s)" % (rid, x0, x1, y0, y1))
        if not (fz < cz):
            bad_bounds.append("room %s: floor_z %s is not below ceiling_z %s" % (rid, fz, cz))
    if bad_bounds:
        checks.append(_check("room_bounds", FAIL,
                             "%d room(s) have bad bounds: %s" % (len(bad_bounds), "; ".join(bad_bounds[:3])),
                             "rooms field bounds (floor_z/ceiling_z, x0<x1, y0<y1)"))
    elif rooms:
        checks.append(_check("room_bounds", PASS,
                             "all %d room(s) have bounds with floor_z < ceiling_z and x0<x1, y0<y1"
                             % len(rooms), "rooms[].bounds"))
    # -- anchors ---------------------------------------------------------------
    for name in ("anchor_bo3", "anchor_bo7"):
        if name in proj and not _num3(proj.get(name)):
            checks.append(_check("anchors_numeric", FAIL,
                                 "%s is not 3 numbers: %r" % (name, proj.get(name)),
                                 "field %s (gen_import_gsc formats it into the GSC anchor)" % name))
    if all(_num3(proj.get(n)) for n in ("anchor_bo3", "anchor_bo7")):
        checks.append(_check("anchors_numeric", PASS, "anchor_bo3 and anchor_bo7 are 3 numbers each",
                             "anchor_bo3=%s anchor_bo7=%s" % (proj["anchor_bo3"], proj["anchor_bo7"])))
    # -- budget ----------------------------------------------------------------
    budget = proj.get("budget") or {}
    if not isinstance(budget, dict):
        budget = {}
    cap, base = budget.get("cap"), budget.get("base")
    budget_ok = _is_num(cap) and _is_num(base) and cap > 0 and base >= 0
    if not budget_ok:
        checks.append(_check("budget_cap", FAIL,
                             "budget.cap/base missing or not numbers (cap=%r base=%r); "
                             "import defaults are cap 820 / base 503" % (cap, base),
                             "field budget (map_import.py import_mesh defaults)"))
    else:
        checks.append(_check("budget_cap", PASS, "budget cap %d, base %d" % (int(cap), int(base)),
                             "field budget"))
    # From here on, use coerced numbers (import defaults) so a broken budget
    # still yields FAIL checks instead of a crash; the FAIL above stands.
    cap = int(cap) if _is_num(cap) and cap > 0 else 820
    base = int(base) if _is_num(base) and base >= 0 else 503
    host_base, host_src = _host_base(proj, roots)
    if host_base is None:
        host_base = int(base)
    nmach = _machine_model_count(proj)
    nprops, have_props = _plan_props(proj, cap, host_base, nmach)
    free = _room_free(cap, host_base, nprops, nmach)
    plan = _plan_tile_counts(proj, project_path, roots)
    if plan:
        total_tiles, biggest = plan["total"], plan["biggest"]
        tile_note = "real tile counts from %s" % plan["source"]
    else:
        total_tiles, biggest = _estimate_tiles(proj)
        tile_note = "ESTIMATE from room-bounds area / 32^2 (no <map>_plan.json found)"
    if free <= 0:
        checks.append(_check("budget_room_free", FAIL,
                             "room_free is %d (cap %d - work margin %d - host %d (%s) - props %d - "
                             "machine models %d): no room can stream in" % (free, int(cap), WORK_MARGIN, host_base, host_src, nprops, nmach),
                             "map_import.room_free; %s" % tile_note))
    elif biggest > free:
        checks.append(_check("budget_room_free", FAIL,
                             "biggest room is %d tiles > %d free under the work cap: it will never "
                             "stream in (build_pack only prints a WARNING for this, map_import.py L5177)"
                             % (biggest, free),
                             "cap %d - margin %d - host %d (%s) - props %d - machines %d; %s"
                             % (int(cap), WORK_MARGIN, host_base, host_src, nprops, nmach, tile_note)))
    elif biggest > free // ROOM_SHARE:
        checks.append(_check("budget_room_free", WARN,
                             "biggest room %d tiles > %d (free / ROOM_SHARE %d): rooms will not "
                             "stream in fine steps (build_pack WARNING, map_import.py L5179)"
                             % (biggest, free // ROOM_SHARE, ROOM_SHARE),
                             "room_free %d; %s" % (free, tile_note)))
    else:
        checks.append(_check("budget_room_free", PASS,
                             "biggest room %d tiles <= %d free (%d per room at ROOM_SHARE %d)"
                             % (biggest, free, free // ROOM_SHARE, ROOM_SHARE),
                             "cap %d - margin %d - host %d (%s) - props %d - machines %d; %s"
                             % (int(cap), WORK_MARGIN, host_base, host_src, nprops, nmach, tile_note)))
    if 0 < free < 100:
        checks.append(_check("budget_room_free_low", WARN,
                             "only %d entities free per room: splitting rooms cannot help, cut the props "
                             "(fit_rooms, map_import.py L1772)" % free,
                             "room_free %d" % free))
    # -- host navmesh -----------------------------------------------------------
    bo7map = proj.get("bo7map")
    if not bo7map:
        checks.append(_check("host_navmesh", FAIL, "bo7map is missing, so no host navmesh can be found",
                             "field bo7map"))
    elif not roots.get("kronos") and not roots.get("probe_dir"):
        checks.append(_check("host_navmesh", WARN,
                             "cannot verify host navmesh for %s: no Kronos root / probe dir found "
                             "(pass --kronos; level_fit raises SystemExit 'no probe navmesh' without one)"
                             % bo7map, "probe search: kronos/geo_port_probe_<short>/<map>.json or "
                             "kronos/geo_port_probe/<map>.json (map_maker_core.probe_path)"))
    else:
        cands = _probe_candidates(bo7map, roots)
        found = [p for p in cands if os.path.isfile(p)]
        if not found:
            checks.append(_check("host_navmesh", FAIL,
                                 "no probe navmesh for %s: %s does not exist (level_fit raises "
                                 "SystemExit 'no probe navmesh for %s', map_import.py L5267)"
                                 % (bo7map, cands[0], bo7map),
                                 "probe_path candidates: %s" % "; ".join(cands)))
        else:
            ok, why = _probe_valid(found[0])
            if not ok:
                checks.append(_check("host_navmesh", FAIL,
                                     "probe navmesh for %s is not valid: %s" % (bo7map, why),
                                     "probe file %s (map_maker_core.probe_valid)" % found[0]))
            else:
                try:
                    with open(found[0], encoding="utf-8") as f:
                        vals = json.load(f).get("values", {})
                    has_nav = any(str(k).startswith("nav_") for k in vals)
                except (OSError, ValueError):
                    has_nav = False
                if not has_nav:
                    checks.append(_check("host_navmesh", WARN,
                                         "probe for %s is PASS but carries no nav_* grid keys; "
                                         "host_background will yield an empty navmesh" % bo7map,
                                         "probe file %s" % found[0]))
                else:
                    checks.append(_check("host_navmesh", PASS,
                                         "probe navmesh for %s is valid (PASS, %d nav grid keys)"
                                         % (bo7map, sum(1 for k in vals if str(k).startswith("nav_"))),
                                         "probe file %s" % found[0]))
    # -- source mesh ------------------------------------------------------------
    mesh, mesh_how = _source_mesh_path(proj, project_path, roots)
    if mesh:
        checks.append(_check("source_mesh", PASS, "source mesh exists: %s" % mesh,
                             "resolved via %s (visual_bundle.source_mesh)" % mesh_how))
    else:
        checks.append(_check("source_mesh", FAIL, "source mesh is missing: %s" % mesh_how,
                             "visual_bundle.source_mesh: import.source or the default whole-map OBJ; "
                             "without it there is nothing to re-export or re-convert"))
    # -- markers -----------------------------------------------------------------
    imp = proj.get("import") or {}
    markers = imp.get("markers")
    if markers:
        _wb = os.path.dirname(os.path.dirname(roots["maps_dir"])) if roots.get("maps_dir") else None
        bases = [b for b in (roots.get("proj_dir"), _wb, os.getcwd()) if b]   # Claude merge: "data/maps/..." is workbench-relative
        found = _resolve_existing(markers, bases)
        if not found:
            checks.append(_check("markers", FAIL,
                                 "markers file is missing: %s (import_mesh raises SystemExit "
                                 "'Could not read markers JSON', map_import.py L1074)" % markers,
                                 "field import.markers"))
        else:
            try:
                with open(found, encoding="utf-8") as f:
                    mk = json.load(f)
                if not isinstance(mk, dict):
                    raise ValueError("not a JSON object")
                checks.append(_check("markers", PASS, "markers file parses: %s" % found,
                                     "field import.markers (%d top-level keys)" % len(mk)))
            except (OSError, ValueError) as e:
                checks.append(_check("markers", FAIL, "markers file %s does not parse: %s" % (found, e),
                                     "field import.markers"))
    elif proj.get("perks") or proj.get("buys"):
        checks.append(_check("markers", WARN,
                             "project claims %d perk(s) / %d buy(s) but import.markers is not recorded; "
                             "if the machines came from a markers file, record its path so a rebuild "
                             "can find it" % (len(proj.get("perks") or []), len(proj.get("buys") or [])),
                             "field import.markers"))
    # machine positions must be usable by machine_rows (it indexes pos[0..2])
    bad_mach = []
    for coll, label in (("perks", "perk"), ("buys", "buy")):
        for m in proj.get(coll, []) or []:
            if not isinstance(m, dict) or not _num3(m.get("pos")):
                bad_mach.append("%s %s: pos is not 3 numbers" % (label, (m or {}).get("id") or (m or {}).get("name") or "?"))
    if bad_mach:
        checks.append(_check("machine_positions", FAIL,
                             "%d machine(s) have an unusable pos: %s" % (len(bad_mach), "; ".join(bad_mach[:3])),
                             "machine_rows indexes pos[0..2] (map_import.py L4990)"))
    # -- doors -------------------------------------------------------------------
    room_ids = {r.get("id") for r in rooms if isinstance(r, dict)}
    bad_doors = []
    for d in proj.get("doors", []) or []:
        if not isinstance(d, dict):
            bad_doors.append("non-object door")
            continue
        trig = d.get("trigger") or {}
        if not _num3((trig.get("center") if isinstance(trig, dict) else None)):
            bad_doors.append("door %s: trigger.center is not 3 numbers" % (d.get("id") or "?"))
        if not _is_num(d.get("price")):
            bad_doors.append("door %s: price is not a number" % (d.get("id") or "?"))
        for o in d.get("opens", []) or []:
            if o and o not in room_ids:
                bad_doors.append("door %s: opens unknown room %s" % (d.get("id") or "?", o))
    if bad_doors:
        checks.append(_check("doors_valid", FAIL, "%d door problem(s): %s" % (len(bad_doors), "; ".join(bad_doors[:3])),
                             "doors[] trigger/price/opens (gen_import_gsc door rows, map_import.py L4855)"))
    elif proj.get("doors"):
        checks.append(_check("doors_valid", PASS, "%d door(s) have a trigger centre, price and known rooms"
                             % len(proj["doors"]), "doors[]"))
    # -- props --------------------------------------------------------------------
    nprops_total = len(proj.get("props", []) or [])
    if nprops_total and have_props == 0:
        checks.append(_check("props_have_models", WARN,
                             "%d prop(s) but none has a BO7 stand-in: the pack will ship with no props "
                             "at all (cap_props / plan_props drop them silently)" % nprops_total,
                             "props[].bo7_model"))
    elif nprops_total:
        checks.append(_check("props_have_models", PASS,
                             "%d of %d prop(s) have a BO7 stand-in (%d fit the entity budget)"
                             % (have_props, nprops_total, nprops), "props[].bo7_model"))
    # -- spawns --------------------------------------------------------------------
    if not proj.get("player_spawns") and not proj.get("zombie_spawns"):
        checks.append(_check("spawns_present", WARN,
                             "no player_spawns / zombie_spawns recorded: the build falls back to a "
                             "start near the middle and 2 zombie spots per room (import docstring)",
                             "fields player_spawns / zombie_spawns"))
    # -- GSC size estimate ----------------------------------------------------------
    # 12-01 merge d2: TWO rules. (1) gsc_size_estimate = SOURCE bytes vs the bundle part budget (build_bundle cannot
    # split a pack across scripts). (2) gsc_pool = the LOAD rule: estimated COMPILED bytes (source * EST_RATIO, as
    # gsc_pool_check does for an unmeasured .gsc) in the 4 MB pool with the installed mods, one pack at a time.
    # Exact compiled sizes come after the build: map_import.py bundle-switch sizes / one (acts.exe).
    est, breakdown = estimate_gsc_bytes(proj, total_tiles)
    comp = int(est * POOL_EST_RATIO)
    pf = pool_fit_one_pack(comp, roots.get("kronos"))
    checks.append(_check("gsc_pool", pf["status"], pf["message"],
                         "ESTIMATE: source ~%d bytes * %.2f; %s" % (est, POOL_EST_RATIO, pf["detail"])))
    if other_scripts is None:
        other_scripts = pf.get("other_scripts")
    if other_scripts is not None:
        tot = other_scripts + 1
        checks.append(_check("script_cap", FAIL if tot > SCRIPT_CAP else WARN if tot >= 60 else PASS,
                             "1 pack script + %d other installed scripts = %d of %d" % (other_scripts, tot, SCRIPT_CAP),
                             "one pack at a time: blackwing_import_* mods are replaced by the picked pack"))
    head_res = CAL_USINGS_BYTES + CAL_HEAD_RES_EXTRA + 64  # 1 pack; bundle mode recomputes
    budget_bytes = part_max - head_res
    if est > budget_bytes:
        checks.append(_check("gsc_size_estimate", FAIL,
                             "estimated GSC source %d bytes > %d per-script budget (part_max %d - header ~%d): "
                             "this pack alone would fail the bundle (BUNDLE FAILED, map_import.py build_bundle) "
                             "after the full generation" % (est, budget_bytes, part_max, head_res),
                             "ESTIMATE: %s; %d tiles, %d rooms, %d props, %d machines; calibration: "
                             "52 B/tile, fixed ~179,900 B (measured, see module docstring)"
                             % (tile_note, breakdown["tiles"], breakdown["rooms"],
                                breakdown["props_with_model"], breakdown["machines"])))
    elif est > int(budget_bytes * 0.9):
        checks.append(_check("gsc_size_estimate", WARN,
                             "estimated GSC source %d bytes is within 10%% of the %d per-script budget "
                             "(mood / zombie blocks are NOT in the estimate)" % (est, budget_bytes),
                             "ESTIMATE: %s; %d tiles" % (tile_note, breakdown["tiles"])))
    else:
        checks.append(_check("gsc_size_estimate", PASS,
                             "estimated GSC source %d bytes <= %d per-script (bundle part) budget" % (est, budget_bytes),
                             "ESTIMATE: %s; %d tiles, %d rooms, %d props, %d machines"
                             % (tile_note, breakdown["tiles"], breakdown["rooms"],
                                breakdown["props_with_model"], breakdown["machines"])))
    checks.append(_check("estimates", PASS, "tile/GSC figures recorded",
                         "tiles=%d (%s); gsc_estimate_bytes=%d; room_free=%d; plan_props=%d; machine_models=%d"
                         % (total_tiles, tile_note, est, free, nprops, nmach)))
    return checks


def preflight(project_path, part_max=BUNDLE_PART_MAX, kronos=None, maps_dir=None,
              probe_dir=None, map_export_dir=None, other_scripts=None):
    """Load a project file and run the checks. Returns a list of check dicts.
    Raises FileNotFoundError / ValueError for bad input (the CLI maps those
    to exit 2); a project that loads but is broken returns FAIL checks."""
    with open(project_path, encoding="utf-8") as f:
        proj = json.load(f)
    if not isinstance(proj, dict):
        raise ValueError("%s: project JSON is not an object" % project_path)
    if proj.get("format") and proj.get("format") != "blackwing_map_maker":
        raise ValueError("%s: not a Map Maker project (format %r)" % (project_path, proj.get("format")))
    return preflight_project(proj, project_path, part_max=part_max, kronos=kronos,
                             maps_dir=maps_dir, probe_dir=probe_dir,
                             map_export_dir=map_export_dir, other_scripts=other_scripts)


def _estimates_for(proj, project_path, roots):
    plan = _plan_tile_counts(proj, project_path, roots)
    if plan:
        total = plan["total"]
    else:
        total, _big = _estimate_tiles(proj)
    est, _bd = estimate_gsc_bytes(proj, total)
    return est


def preflight_bundle(project_paths, part_max=BUNDLE_PART_MAX, kronos=None,
                     maps_dir=None, probe_dir=None, map_export_dir=None):
    """Bundle mode: per-project checks for every project, then bundle-level
    checks (per-pack size vs the part budget, FFD part count, script cap).
    Returns a report dict."""
    t0 = time.time()
    packs = []
    all_checks = []
    roots = None
    for pp in project_paths:
        with open(pp, encoding="utf-8") as f:
            proj = json.load(f)
        checks = preflight_project(proj, pp, part_max=part_max, kronos=kronos,
                                   maps_dir=maps_dir, probe_dir=probe_dir,
                                   map_export_dir=map_export_dir)
        roots = _resolve_roots(pp, kronos, maps_dir, probe_dir, map_export_dir)
        est = _estimates_for(proj, pp, roots)
        packs.append({"project": pp, "map": proj.get("map"), "checks": checks,
                      "gsc_estimate_bytes": est})
        all_checks.extend(checks)
    bundle_checks = []
    head_res = CAL_USINGS_BYTES + CAL_HEAD_RES_EXTRA + 64 * len(packs)
    budget = part_max - head_res
    big = [p["map"] for p in packs if p["gsc_estimate_bytes"] > budget]
    if big:
        bundle_checks.append(_check("bundle_part_budget", FAIL,
                                    "pack(s) %s alone exceed the %d-byte per-script budget "
                                    "(part_max %d - header ~%d); a pack cannot be split across scripts "
                                    "(map_import.py L5582)" % (", ".join(str(b) for b in big), budget, part_max, head_res),
                                    "estimated pack sizes: %s" % ", ".join(
                                        "%s=%d" % (p["map"], p["gsc_estimate_bytes"]) for p in packs)))
    else:
        parts = _ffd_parts([p["gsc_estimate_bytes"] for p in packs], budget)
        bundle_checks.append(_check("bundle_part_budget", PASS,
                                    "%d pack(s) fit in %d part(s) under the %d-byte per-script budget"
                                    % (len(packs), len(parts), budget),
                                    "estimated part sizes: %s" % ", ".join(str(s) for s in parts)))
        parts_n = len(parts)
    if packs:
        # 12-01 merge d2: the bundle is never installed whole (it overfills the 4 MB pool); each pack is installed
        # alone (bundle-switch one), so the load rules are per pack: gsc_pool + script_cap in each pack's checks.
        # Here: the biggest pack's compiled estimate, for the summary.
        top = max(packs, key=lambda p: p["gsc_estimate_bytes"])
        comp = int(top["gsc_estimate_bytes"] * POOL_EST_RATIO)
        bundle_checks.append(_check("gsc_pool_bundle", FAIL if comp > POOL_BYTES else PASS,
                                    "one pack at a time: biggest pack %s ~%s compiled bytes vs the %s-byte pool "
                                    "(the whole bundle, ~%s compiled, is never installed at once)" % (
                                        top["map"], "{:,}".format(comp), "{:,}".format(POOL_BYTES),
                                        "{:,}".format(int(sum(p["gsc_estimate_bytes"] for p in packs) * POOL_EST_RATIO))),
                                    "per-pack pool fit with the installed mods: each pack's gsc_pool check"))
    all_checks.extend(bundle_checks)
    return {"mode": "bundle", "projects": packs, "bundle_checks": bundle_checks,
            "checks": all_checks,
            "summary": {"pass": sum(1 for c in all_checks if c["status"] == PASS),
                        "warn": sum(1 for c in all_checks if c["status"] == WARN),
                        "fail": sum(1 for c in all_checks if c["status"] == FAIL)},
            "elapsed_s": round(time.time() - t0, 3)}


# ------------------------------------------------------------------------------------------------ CLI
def _fmt_report(report, json_out):
    if json_out:
        return json.dumps(report, indent=1)
    lines = []
    for pack in report.get("projects", []):
        lines.append("== %s (%s) ==" % (pack.get("map") or "?", pack["project"]))
        for c in pack["checks"]:
            lines.append("[%s] %s: %s" % (c["status"], c["id"], c["message"]))
            if c.get("detail"):
                lines.append("       %s" % c["detail"])
    for c in report.get("bundle_checks", []):
        lines.append("[%s] %s: %s" % (c["status"], c["id"], c["message"]))
        if c.get("detail"):
            lines.append("       %s" % c["detail"])
    s = report["summary"]
    lines.append("SUMMARY: %d PASS, %d WARN, %d FAIL (%.3fs)" % (s["pass"], s["warn"], s["fail"], report["elapsed_s"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="preflight",
                                 description="Fail-fast preflight for the Blackwing map build: "
                                             "validate project(s) before any GSC is generated.")
    ap.add_argument("projects", nargs="+", help="Map Maker project JSON file(s)")
    ap.add_argument("--bundle", action="store_true",
                    help="also run bundle-level checks (part budget, biggest pack vs the GSC pool)")
    ap.add_argument("--part-max", type=int, default=BUNDLE_PART_MAX,
                    help="bytes of GSC per script (default %d)" % BUNDLE_PART_MAX)
    ap.add_argument("--json", action="store_true", help="print a machine-readable JSON report")
    ap.add_argument("--kronos", default=None, help="Kronos root (probe files, mods.json)")
    ap.add_argument("--maps-dir", default=None, help="data/maps dir (host_measured.json, _plan.json)")
    ap.add_argument("--probe-dir", default=None, help="geo_port_probe dir")
    ap.add_argument("--map-export", default=None, help="map export root (whole-map OBJs)")
    a = ap.parse_args(argv)
    t0 = time.time()
    for pp in a.projects:
        if not os.path.isfile(pp):
            print("preflight: no such file: %s" % pp, file=sys.stderr)
            return 2
    try:
        if a.bundle or len(a.projects) > 1:
            report = preflight_bundle(a.projects, part_max=a.part_max, kronos=a.kronos,
                                      maps_dir=a.maps_dir, probe_dir=a.probe_dir,
                                      map_export_dir=a.map_export)
        else:
            pp = a.projects[0]
            with open(pp, encoding="utf-8") as f:
                proj = json.load(f)
            checks = preflight_project(proj, pp, part_max=a.part_max, kronos=a.kronos,
                                       maps_dir=a.maps_dir, probe_dir=a.probe_dir,
                                       map_export_dir=a.map_export)
            report = {"mode": "single", "projects": [{"project": pp, "map": proj.get("map"),
                                                       "checks": checks}],
                      "bundle_checks": [],
                      "checks": checks,
                      "summary": {"pass": sum(1 for c in checks if c["status"] == PASS),
                                  "warn": sum(1 for c in checks if c["status"] == WARN),
                                  "fail": sum(1 for c in checks if c["status"] == FAIL)},
                      "elapsed_s": round(time.time() - t0, 3)}
    except (OSError, ValueError) as e:
        print("preflight: bad input: %s" % e, file=sys.stderr)
        return 2
    print(_fmt_report(report, a.json))
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
