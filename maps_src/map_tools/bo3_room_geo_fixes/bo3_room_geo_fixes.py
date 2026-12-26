"""bo3_room_geo_fixes.py -- standalone fixes for tools/bo3_room_to_bo7_geo.py.

Offline only. Does NOT make BO7 load BO3 models in-game, does not touch BO7,
does not bypass anti-tamper, and never publishes game assets.

What this module fixes (all grounded in the real file, read 2026-12-01 from
matthewgordy5678/blackwing-station-dev, tools_src/tools/bo3_room_to_bo7_geo.py,
4480 lines, latest commit touching it 986865d 2026-12-01):

1. MAPS covers only 3 maps with provisional hosts (original lines 63-69).
   -> load_maps_config(): the 3 current entries stay as defaults, every host
      is labelled PROVISIONAL, and new maps/hosts come from a JSON config
      file or --maps-config instead of editing the tool.
2. fit_footprint() (original lines 4252-4298) does ``import numpy`` with no
   fallback, so it raises ImportError without numpy.
   -> fit_footprint_stdlib(): pure-stdlib path producing the same result
      (verified equal against the numpy path in the tests); fit_footprint()
      tries numpy first and falls back, reporting which backend ran.
3. compile_check()/builtin_audit() (original lines 4091-4149) fail valid GSC
   when Forge/Phantom mods are not installed, because the reference set is
   empty and every builtin then looks "unknown".
   -> audit_builtins(): no Forge/Phantom .gsc found = status "skipped" with
      a reason naming the missing dirs, never a failure; compile_decision()
      passes a clean compile when the audit was skipped.
4. gen_probe_gsc()/forge_loadable() (original lines 3845-3862, 4024-4040)
   do ``open(POOL_LUA)`` with no existence check, so a missing Forge
   install crashes with a raw FileNotFoundError traceback.
   -> ForgePoolMissingError: a named error whose message names the missing
      file; gen_probe_plan(..., no_forge=True) skips the Forge-dependent
      step and reports exactly what was skipped.
5. prepare_hina_input.py is missing from the entire repo (2512-file tree
   listing, 2026-12-01: zero matches for "prepare_hina").
   -> PREPARE_HINA_SPEC / prepare_hina_input_spec(): where the file should
      live and what the converter expects from it, derived ONLY from the
      call site in tools_src/tools/bo3_to_bo7_offline_converter.pyw
      (lines 132-140). Labelled derived-from-call-sites; the file's real
      contents are NOT invented here.

This file is standalone: it does not import bo3_room_to_bo7_geo.py and does
not need bw_paths, Kronos, Forge, or BO7. The matching .patch file applies
the same fixes to the real tool; it is marked "for Claude to merge -- do
not apply automatically" (see INTEGRATION.md).
"""

import argparse
import copy
import glob
import importlib
import json
import math
import os
import re
import sys

# ---------------------------------------------------------------- fix 1: maps/hosts
# Exact defaults from the original file (lines 63-69). The third element of
# each entry was already only "provisional" in a code comment; here that
# status is data, and every output that names a host must carry it.
DEFAULT_MAPS = {
    "blackwing": ("zm_battlefront_outbreak.map", "blackwing", "zm_sat_ruby"),
    "mustafar": ("zm_battlefront_mustafar.map", "mustafar", "zm_sat_hornet"),
    "harvest": ("zm_harvest_feast.map", "harvest", "zm_sat_firefly"),
}
DEFAULT_ALIASES = {
    "harvest_feast": "harvest", "outbreak": "blackwing",
    "zm_battlefront_outbreak": "blackwing", "zm_battlefront_mustafar": "mustafar",
    "zm_harvest_feast": "harvest",
}
# Host display names, from the probe mod text in the original file
# (GEOPROBE_MODJSON / probe description, lines ~3882, ~4014).
HOST_DISPLAY = {
    "zm_sat_ruby": "Astra Malorum",
    "zm_sat_firefly": "Ashes of the Damned",
    "zm_sat_hornet": "Kowakujo",
}
PROVISIONAL_NOTE = "PROVISIONAL host -- not probe-verified; the probe/survey decides for real"


def host_label(host, status="provisional"):
    """How a host must appear in any output. Provisional hosts are never
    presented as verified."""
    if status == "verified":
        return "%s (verified by probe/survey)" % host
    return "%s (%s)" % (host, PROVISIONAL_NOTE)


def load_maps_config(path=None, raw=None):
    """Load the map/host list.

    ``path``: JSON config file, or None for the built-in defaults.
    ``raw``: an already-parsed dict (same shape as the file) -- used by tests.
    Config shape::

        {"maps": {"kino": {"map_file": "zm_...map", "export_dir": "kino",
                            "host": "zm_sat_...", "host_status": "provisional",
                            "aliases": ["..."]},
                   ...},
         "aliases": {"zm_...": "kino"}}

    A map entry may also be the original 3-tuple list form
    ``["zm_....map", "export_dir", "zm_sat_..."]`` (host_status then
    defaults to "provisional"). Returns (maps, aliases) where maps maps
    key -> {"map_file", "export_dir", "host", "host_status"}.
    Raises ValueError on a malformed entry; FileNotFoundError if the file
    does not exist. The built-in defaults are returned unchanged when no
    config is given.
    """
    maps = {k: {"map_file": v[0], "export_dir": v[1], "host": v[2],
                "host_status": "provisional"} for k, v in DEFAULT_MAPS.items()}
    aliases = dict(DEFAULT_ALIASES)
    if path is None and raw is None:
        return maps, aliases
    if path is not None:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError("maps config must be a JSON object, got %s" % type(raw).__name__)
    for key, entry in (raw.get("maps") or {}).items():
        if isinstance(entry, (list, tuple)):
            if len(entry) != 3 or not all(isinstance(x, str) and x for x in entry):
                raise ValueError("map %r: list form must be [map_file, export_dir, host] strings" % key)
            maps[key] = {"map_file": entry[0], "export_dir": entry[1],
                         "host": entry[2], "host_status": "provisional"}
        elif isinstance(entry, dict):
            for field in ("map_file", "export_dir", "host"):
                if not isinstance(entry.get(field), str) or not entry.get(field):
                    raise ValueError("map %r: missing/non-string %r" % (key, field))
            status = entry.get("host_status", "provisional")
            if status not in ("provisional", "verified"):
                raise ValueError("map %r: host_status must be 'provisional' or 'verified', got %r"
                                 % (key, status))
            maps[key] = {"map_file": entry["map_file"], "export_dir": entry["export_dir"],
                         "host": entry["host"], "host_status": status}
            for alias in entry.get("aliases") or []:
                if not isinstance(alias, str) or not alias:
                    raise ValueError("map %r: alias must be a non-empty string" % key)
                aliases[alias] = key
        else:
            raise ValueError("map %r: entry must be an object or a 3-item list" % key)
    for alias, target in (raw.get("aliases") or {}).items():
        if target not in maps:
            raise ValueError("alias %r points at unknown map %r" % (alias, target))
        aliases[alias] = target
    return maps, aliases


def resolve_map(key, maps=None, aliases=None):
    """Original resolve_map() (lines 275-279), over an explicit map table."""
    if maps is None:
        maps, aliases = load_maps_config()
    if aliases is None:
        aliases = DEFAULT_ALIASES
    key = aliases.get(key, key)
    if key not in maps:
        raise ValueError("unknown map %r (known: %s)" % (key, ", ".join(sorted(maps))))
    return key


def map_host_entry(key, maps=None, aliases=None):
    """One map's host entry, with its provisional/verified status attached.
    Use this -- never a bare host string -- when writing plans, GSC headers
    or console output, so a provisional host is never shown as verified."""
    if maps is None:
        maps, aliases = load_maps_config()
    key = resolve_map(key, maps, aliases)
    entry = maps[key]
    display = HOST_DISPLAY.get(entry["host"], entry["host"])
    return {"map": key, "map_file": entry["map_file"], "export_dir": entry["export_dir"],
            "host": entry["host"], "host_display": display,
            "host_status": entry["host_status"],
            "host_label": host_label(entry["host"], entry["host_status"]),
            "note": PROVISIONAL_NOTE if entry["host_status"] != "verified" else
                    "host verified by probe/survey"}


def annotate_geo_plan(plan, key, maps=None, aliases=None):
    """Add the labelled host fields to a geo plan dict (the fix for
    run_geo(), original line ~1198, which passed MAPS[key][2] bare into
    gen_loader_gsc and stored no host status in the plan at all)."""
    entry = map_host_entry(key, maps, aliases)
    plan["host_map"] = entry["host"]
    plan["host_display"] = entry["host_display"]
    plan["host_status"] = entry["host_status"]
    plan["host_note"] = entry["note"]
    plan["host_label"] = entry["host_label"]
    return plan


# ---------------------------------------------------------------- fix 2: fit_footprint stdlib fallback
def rot_z(v, deg):
    """Same as the original (lines 138-141)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def _footprint_points(rooms, step):
    pts = []
    for (x0, y0, x1, y1) in rooms:
        x = x0 + step / 2.0
        while x < x1:
            y = y0 + step / 2.0
            while y < y1:
                pts.append((x, y))
                y += step
            x += step
    return pts


def _fit_result(pts, hit, yaw, ci, cj, base, cx0, cy0, zref, step):
    ax, ay, az = cx0 + ci * step, cy0 + cj * step, zref + base
    return {"samples": len(pts), "on_flat_navmesh": int(hit),
            "fraction": round(hit / float(len(pts)), 4), "yaw": yaw,
            "anchor": [ax, ay, az],
            "dvars": 'set geo_<key>_anchor "%d %d %d"; set geo_<key>_yaw %d' % (ax, ay, az, yaw)}


def _fit_footprint_numpy(sg, rooms, flat_tol):
    """The original numpy implementation (lines 4252-4298), unchanged
    except for being a separate function so the fallback can be compared
    against it. Requires numpy."""
    np = importlib.import_module("numpy")
    grid, step, (cx0, cy0), zref = sg["grid"], sg["step"], sg["corner"], sg["zref"]
    pts = _footprint_points(rooms, step)
    if not pts:
        return None
    G = np.array([[np.nan if v is None else v for v in row] for row in grid], dtype=float)
    H, W = G.shape
    valid = ~np.isnan(G)
    best = None
    for yaw in (0, 90, 180, 270):
        offs = {}
        for px, py in pts:
            rx, ry, _ = rot_z((px, py, 0.0), yaw)
            k = (int(round(rx / step)), int(round(ry / step)))
            offs[k] = offs.get(k, 0) + 1
        score = np.zeros((H, W))
        for (dx, dy), wgt in offs.items():
            sh = np.full((H, W), np.nan)
            ys0, ys1 = max(0, -dy), min(H, H - dy)
            xs0, xs1 = max(0, -dx), min(W, W - dx)
            if ys0 >= ys1 or xs0 >= xs1:
                continue
            sh[ys0:ys1, xs0:xs1] = G[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx]
            with np.errstate(invalid="ignore"):
                score += wgt * (np.abs(sh - G) <= flat_tol)
        score[~valid] = -1
        j, i = np.unravel_index(int(np.argmax(score)), score.shape)
        if best is None or score[j, i] > best[0]:
            best = (float(score[j, i]), yaw, i, j, float(G[j, i]))
    hit, yaw, ci, cj, base = best
    return _fit_result(pts, hit, yaw, ci, cj, base, cx0, cy0, zref, step)


def fit_footprint_stdlib(sg, rooms, flat_tol):
    """Pure-stdlib re-implementation of fit_footprint(): same sampling,
    same 4 yaws, same scoring (footprint samples landing on navmesh within
    flat_tol of the anchor cell's height), same return dict. Tie-breaking
    matches numpy: np.argmax returns the FIRST maximum in row-major order,
    so this keeps the first (row, col) with a strictly greater score."""
    grid, step, (cx0, cy0), zref = sg["grid"], sg["step"], sg["corner"], sg["zref"]
    pts = _footprint_points(rooms, step)
    if not pts:
        return None
    H = len(grid)
    W = len(grid[0]) if H else 0
    best = None  # (hit, yaw, ci, cj, base)
    for yaw in (0, 90, 180, 270):
        offs = {}
        for px, py in pts:
            rx, ry, _ = rot_z((px, py, 0.0), yaw)
            k = (int(round(rx / step)), int(round(ry / step)))
            offs[k] = offs.get(k, 0) + 1
        # score[j][i] = weighted count of footprint samples on flat navmesh
        # when the anchor sits at cell (i, j).
        score = [[0.0] * W for _ in range(H)]
        for (dx, dy), wgt in offs.items():
            for j in range(H):
                sj = j + dy
                if not 0 <= sj < H:
                    continue
                grow = grid[j]
                srow = grid[sj]
                scrow = score[j]
                for i in range(W):
                    si = i + dx
                    if not 0 <= si < W:
                        continue
                    base_v = grow[i]
                    shifted = srow[si]
                    if base_v is None or shifted is None:
                        continue
                    if abs(shifted - base_v) <= flat_tol:
                        scrow[i] += wgt
        for j in range(H):
            for i in range(W):
                if grid[j][i] is None:
                    score[j][i] = -1.0
        # first maximum in row-major order, like np.argmax
        bj, bi, bscore = 0, 0, score[0][0]
        for j in range(H):
            for i in range(W):
                if score[j][i] > bscore:
                    bj, bi, bscore = j, i, score[j][i]
        if best is None or bscore > best[0]:
            best = (bscore, yaw, bi, bj, float(grid[bj][bi]))
    hit, yaw, ci, cj, base = best
    return _fit_result(pts, hit, yaw, ci, cj, base, cx0, cy0, zref, step)


def fit_footprint(sg, rooms, flat_tol, backend="auto"):
    """Drop-in for the original fit_footprint(). backend="auto" tries numpy
    and falls back to the stdlib path on ImportError; backend="numpy" or
    "stdlib" forces one path. Returns (result, backend_used)."""
    if backend == "stdlib":
        return fit_footprint_stdlib(sg, rooms, flat_tol), "stdlib"
    if backend == "numpy":
        return _fit_footprint_numpy(sg, rooms, flat_tol), "numpy"
    try:
        return _fit_footprint_numpy(sg, rooms, flat_tol), "numpy"
    except ImportError:
        print("fit: numpy unavailable -- stdlib fallback (same result, slower on huge grids)")
        return fit_footprint_stdlib(sg, rooms, flat_tol), "stdlib"


# ---------------------------------------------------------------- fix 3: Forge/Phantom audit = SKIPPED, never a failure
PROVEN_EXTRA_DEFAULT = {"playerphysicstrace": "rex_arena (zm_rex_arena.gsc, linked 11-29)"}
_KNOWN_KEYWORDS = {"if", "for", "while", "return", "switch", "foreach", "int", "float"}


def audit_builtins(gsc_text, proven_dirs, proven_extra=None):
    """Replacement for builtin_audit() (original lines 4091-4116).

    ``gsc_text``: the GSC source to audit (the original took a path; callers
    can read the file first -- see audit_builtins_file()).
    ``proven_dirs``: Forge/Phantom script dirs to build the reference set
    from (original PROVEN_DIRS: kronos/mods/forge_tool/scripts and
    kronos/mods/phantom_menu/scripts).

    Returns a dict. When NO proven .gsc file is found in any of the dirs
    (Forge/Phantom not installed), status is "skipped" with a reason naming
    the missing dirs, ``unknown`` is [] and ``banned`` is still checked --
    a skipped audit NEVER fails a valid script. When reference files ARE
    found, behaviour matches the original: unknown builtins are listed and
    status is "fail" iff unknown or banned are non-empty.
    """
    proven_extra = PROVEN_EXTRA_DEFAULT if proven_extra is None else proven_extra
    ref = ""
    found_files, found_dirs, missing_dirs = [], [], []
    for d in proven_dirs:
        if not os.path.isdir(d):
            missing_dirs.append(d)
            continue
        found_dirs.append(d)
        for p in sorted(glob.glob(os.path.join(d, "*.gsc"))):
            found_files.append(p)
            with open(p, encoding="utf-8", errors="replace") as f:
                ref += f.read()
    if not found_files:
        banned = [w for w in ("physicstrace", "vectortoangles", "getdvarstring")
                  if re.search(r"\b%s\b" % w, gsc_text)]
        return {"status": "skipped", "unknown": [], "banned": banned,
                "reason": ("Forge/Phantom reference scripts not found: no .gsc in %s "
                           "(Forge/Phantom mods are not installed here); builtin audit "
                           "SKIPPED, not failed" % ", ".join(proven_dirs)),
                "proven_files": 0, "proven_dirs_found": found_dirs,
                "proven_dirs_missing": missing_dirs}
    proven = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", ref))
    proven |= set(proven_extra)
    code = re.sub(r'"[^"\n]*"', '""', re.sub(r"//[^\n]*", "", gsc_text))
    defs = set(re.findall(r"^(?:autoexec\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*$", code, re.M))
    calls = set(re.findall(r"(?<![\w:.])([A-Za-z_]\w*)\s*\(", code))
    unknown = sorted(c for c in calls - defs - _KNOWN_KEYWORDS if c not in proven)
    banned = [w for w in ("physicstrace", "vectortoangles", "getdvarstring")
              if re.search(r"\b%s\b" % w, code)]
    return {"status": "fail" if (unknown or banned) else "ok",
            "unknown": unknown, "banned": banned, "reason": "",
            "proven_files": len(found_files), "proven_dirs_found": found_dirs,
            "proven_dirs_missing": missing_dirs}


def audit_builtins_file(gsc_path, proven_dirs, proven_extra=None):
    with open(gsc_path, encoding="utf-8") as f:
        return audit_builtins(f.read(), proven_dirs, proven_extra)


def compile_decision(getzero_count, audit):
    """The pass/fail rule compile_check() should use (original line 4149
    returned ``zero == 0 and not unknown and not banned``, which fails a
    clean compile whenever the audit had no reference files). A skipped
    audit never fails the compile; banned builtins still fail it."""
    if audit["status"] == "skipped":
        return getzero_count == 0 and not audit["banned"]
    return getzero_count == 0 and not audit["unknown"] and not audit["banned"]


# ---------------------------------------------------------------- fix 4: Forge pool Lua -- named error + --no-forge
class ForgePoolMissingError(FileNotFoundError):
    """Raised instead of a raw FileNotFoundError traceback when Forge's
    pool Lua is absent. The message names the missing file and the fix
    (install the Forge mod, or run the probe with --no-forge)."""


POOL_LUA_REL = os.path.join("mods", "forge_tool", "lua", "zm_builder_models_post.lua")

WALLISH = re.compile(r"(wall|floor|panel|plank|board|concrete|slab|barrier|fence|plate|platform|block|container|"
                     r"hatch|pillar|beam|sheet|metal4x8|corrugated|plywood|brick|cinder|jersey|hesco|crate_large)")


def load_forge_pool_text(pool_lua_path):
    """Read Forge's pool Lua. Raises ForgePoolMissingError naming the file
    when it is absent (original forge_loadable() line 3846 crashed here
    with an unhandled open())."""
    if not os.path.isfile(pool_lua_path):
        raise ForgePoolMissingError(
            "Forge pool Lua not found: %s\n"
            "The probe's Forge model list comes from that file (Forge mod install).\n"
            "Fix one of: install the Forge mod under kronos/mods/forge_tool, or "
            "re-run with --no-forge to skip the Forge-dependent step "
            "(model rows 0; navmesh/clone sections are still generated)."
            % pool_lua_path)
    with open(pool_lua_path, encoding="utf-8") as f:
        return f.read()


def parse_forge_pool(text, bo7map):
    """The parsing half of the original forge_loadable() (lines 3847-3862),
    without the file open and without sys.exit: an unknown map raises
    ValueError naming the maps Forge knows."""
    try:
        pool = text.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    except IndexError:
        raise ValueError("Forge pool Lua has no pool=[==[ ... ]==] block; not a Forge model list")
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    b = {c: i for i, c in enumerate(a)}
    s, maps = set(), set()
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', text):
        if name.startswith("Zombies: zm"):
            maps.add(name[9:])
        if name in ("Every mode", "Zombies: all maps", "Zombies: " + bo7map):
            s.update(pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]]
                     for j in range(0, len(c) - 2, 3))
    if bo7map not in maps:
        raise ValueError("unknown BO7 zombies map %r; Forge knows: %s" % (bo7map, ", ".join(sorted(maps))))
    return s


def forge_loadable(bo7map, pool_lua_path):
    """Forge model names loadable on ``bo7map``. Missing pool file ->
    ForgePoolMissingError (named, with the path); unknown map -> ValueError."""
    return parse_forge_pool(load_forge_pool_text(pool_lua_path), bo7map)


def gen_probe_plan(bo7map, nmodels=60, pool_lua_path=None, no_forge=False):
    """What gen_probe_gsc() should do (original lines 4024-4040), without
    crashing. Returns a plan dict; it never raises for a missing Forge
    install when no_forge=True. With no_forge, the Forge-dependent step
    (candidate Forge prop models) is skipped and reported as skipped --
    the probe GSC is still generated with 0 model rows (gstr_rows() in the
    original already emits one empty chunk function for an empty list, so
    the generated GSC stays structurally valid; the navmesh/clone sections
    do not need Forge props)."""
    if no_forge:
        return {"status": "partial_no_forge", "bo7map": bo7map, "model_count": 0,
                "model_names": [],
                "skipped": ["Forge candidate-prop model list (needs %s; "
                            "--no-forge given, so 0 model rows; navmesh/clone "
                            "sections still generated)"
                            % (pool_lua_path or POOL_LUA_REL)],
                "error": None}
    if pool_lua_path is None:
        raise ValueError("gen_probe_plan needs pool_lua_path (or no_forge=True)")
    names = sorted(n for n in forge_loadable(bo7map, pool_lua_path)
                   if WALLISH.search(n) and "_dst" not in n and "_dmg" not in n)
    return {"status": "ok", "bo7map": bo7map, "model_count": min(len(names), nmodels),
            "model_names": names[:nmodels], "skipped": [], "error": None}


# ---------------------------------------------------------------- fix 5: prepare_hina_input.py -- spec from call sites ONLY
# The file does not exist anywhere in the repo. This spec is derived ONLY
# from the single call site below; nothing about the file's real contents
# is asserted. Do NOT treat this as the file.
PREPARE_HINA_SPEC = {
    "status": "missing_from_repo",
    "status_label": "DERIVED FROM CALL SITES ONLY -- the file's real contents are unknown",
    "evidence": {
        "searched": "full dev-repo file tree (2512 files, 2026-12-01, via GitHub API)",
        "matches_for_prepare_hina": [],
        "nearest_existing_file": "tools_src/tools/prepare_handoff.py (different tool: barrel loader handoff, no .ff/.xpak inventory)",
    },
    "expected_location": "tools_src/tools/prepare_hina_input.py "
                         "(next to bo3_to_bo7_offline_converter.pyw, which does "
                         "`import prepare_hina_input` after sys.path.insert(0, HERE))",
    "call_site": {
        "file": "tools_src/tools/bo3_to_bo7_offline_converter.pyw",
        "lines": "132-140",
        "code": ("import prepare_hina_input  # share Map Maker's exact inventory logic\n"
                 "candidate = prepare_hina_input.build(\n"
                 "    usermap_path, candidate_path, project_key=project.get(\"map\"), "
                 "host=project.get(\"bo7map\"))"),
    },
    "expected_interface": {
        "function": "prepare_hina_input.build(usermap_path, candidate_path, project_key=None, host=None)",
        "inputs": {
            "usermap_path": "Path to the BO3 usermap folder (already validated by the caller: "
                            "is a dir; zone/ subfolder if present else the folder itself must "
                            "contain at least one .ff AND at least one .xpak)",
            "candidate_path": "Path of the JSON file to write "
                             "(caller: <temp>/bo3_fastfile_candidate.json, later zipped as "
                             "zonetool/bo3_fastfile_candidate.json)",
            "project_key": "project.get('map') -- the Map Maker project key (e.g. 'harvest')",
            "host": "project.get('bo7map') -- the BO7 host map reference",
        },
        "outputs": {
            "written_file": "candidate_path, a JSON inventory (never the archives themselves)",
            "return_value": "a dict (the caller reads candidate.get('same_stem_pair_candidates', []) "
                            "and counts len(...) as candidate_pair_count)",
            "return_keys_known_from_call_site": ["same_stem_pair_candidates"],
        },
    },
    "behaviour_known_from_call_site_and_docs": [
        "Indexes the original BO3 .ff/.xpak archives by name and SHA-256; the multi-GB archives stay in place and are never copied into the handoff ZIP.",
        "Same-stem .ff/.xpak names are CANDIDATES only, not verified pairings (docs/offline_world_converter.md; converter route_readiness.json: 'pairing_verified_by_zone_tool': False).",
        "The comment at the call site says it should 'share Map Maker's exact inventory logic' -- i.e. reuse the same inventory rules Map Maker uses, not a second implementation. Which Map Maker function that is, is NOT named at the call site and is unknown from the repo.",
        "Runs only when the user selected a BO3 usermap folder; otherwise the converter logs 'No BO3 usermap folder selected; ZoneTool fastfile inventory is not attached.' and candidate stays None.",
        "The surrounding converter labels the whole route 'source_handoff_prepared_target_contract_unavailable': Hina's BO7 ZoneTool release and accepted input contract are not public, so this inventory cannot be verified against the real tool yet.",
    ],
    "not_known_do_not_invent": [
        "The file's real implementation, CLI (if any), and full output schema beyond the one key above.",
        "Which Map Maker inventory function it shares, and whether it scans recursively or only zone/.",
        "Whether it records sizes/paths/hashes per file, and what else is in the JSON.",
        "Whether the file ever existed on Matthew's PC / in a private folder (it is absent from the public repo only).",
    ],
    "what_to_do_next": [
        "Ask Matthew / main-pc Claude: does prepare_hina_input.py exist on the main PC (e.g. under tools/ or a Map Maker folder)? If yes, copy it into tools_src/tools/ and re-run the converter's Hina path.",
        "If not, write it from the spec above as a NEW file (inventory by name + SHA-256, same-stem .ff/.xpak candidates, write JSON, return the dict) -- do not claim the result matches a lost original.",
        "Until then the converter's Hina path fails at `import prepare_hina_input` whenever a usermap folder is selected; without a usermap folder it works and simply omits the inventory.",
    ],
}


def prepare_hina_input_spec():
    """Deep copy of the derived-from-call-sites spec for prepare_hina_input.py."""
    return copy.deepcopy(PREPARE_HINA_SPEC)


# ---------------------------------------------------------------- CLI (thin wrapper; the functions above are the fix)
def main(argv=None):
    ap = argparse.ArgumentParser(description="Standalone fixes for bo3_room_to_bo7_geo.py (offline only).")
    sp = ap.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("maps", help="list maps/hosts, provisional status shown")
    m.add_argument("--config", default=None, help="JSON maps config file (see maps.example.json)")
    m.add_argument("--map", default=None, help="show one map's host entry")
    f = sp.add_parser("fit-demo", help="run fit_footprint on a synthetic grid, numpy vs stdlib")
    f.add_argument("--backend", choices=["auto", "numpy", "stdlib"], default="auto")
    a = sp.add_parser("audit", help="builtin audit of a GSC file (SKIPPED, never failed, when Forge/Phantom are absent)")
    a.add_argument("gsc")
    a.add_argument("--proven-dir", action="append", default=[], help="Forge/Phantom scripts dir (repeatable)")
    p = sp.add_parser("probe-plan", help="Forge probe plan, with --no-forge")
    p.add_argument("--bo7map", default="zm_sat_ruby")
    p.add_argument("--models", type=int, default=60)
    p.add_argument("--pool-lua", default=None)
    p.add_argument("--no-forge", action="store_true")
    sp.add_parser("hina-spec", help="print the derived-from-call-sites spec for prepare_hina_input.py")
    args = ap.parse_args(argv)
    if args.cmd == "maps":
        maps, aliases = load_maps_config(args.config)
        keys = [resolve_map(args.map, maps, aliases)] if args.map else sorted(maps)
        for k in keys:
            e = map_host_entry(k, maps, aliases)
            print("%-10s %-32s export %-12s host %s" % (k, e["map_file"], e["export_dir"], e["host_label"]))
        return 0
    if args.cmd == "fit-demo":
        sg = {"grid": [[0.0, 0.0, None], [0.0, 0.0, 0.0], [None, 0.0, 64.0]],
              "step": 128.0, "corner": (0.0, 0.0), "zref": 0.0}
        res, backend = fit_footprint(sg, [(-100, -100, 100, 100)], 8.0, backend=args.backend)
        print("backend=%s %s" % (backend, json.dumps(res)))
        return 0
    if args.cmd == "audit":
        res = audit_builtins_file(args.gsc, args.proven_dir)
        print(json.dumps(res, indent=1))
        return 0 if res["status"] != "fail" else 1
    if args.cmd == "probe-plan":
        try:
            plan = gen_probe_plan(args.bo7map, args.models, args.pool_lua, no_forge=args.no_forge)
        except ForgePoolMissingError as e:
            print("ERROR: %s" % e)
            return 2
        print(json.dumps(plan, indent=1))
        return 0
    if args.cmd == "hina-spec":
        print(json.dumps(prepare_hina_input_spec(), indent=1))
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
