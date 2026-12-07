r"""harvest_pack.py - HARVEST FEAST on zm_sat_firefly (Ashes of the Damned) as ONE ready-to-test Kronos mod.

Part of our own BO3 -> BO7 map port tool (docs\own_map_port_tool.md, section 3c). It builds
<BO7 Kronos>\cod25\kronos\mods\blackwing_harvest_test\ :
  mod.json
  scripts\zm_blackwing_harvest_test.gsc   the COLLISION layer: the streaming brush-clone loader that
                                          bo3_room_to_bo7_geo.py generates from the plan, plus a pack gate
                                          (switch dvar / store file), the visible-layer switch and milestone
                                          markers. Reads the visible layer ONLY through level.bw_harvest_feast_base /
                                          _anchored / _ents (never calls into blackwing_rooms).
  lua\blackwing_harvesttest_post.lua      settings rows BLACKWING_HARVESTTEST.rows (on/off, show debug), the
                                          no-click switch timer and a log mirror of the GSC markers.
The visible prop + play layers stay in blackwing_rooms\scripts\zm_blackwing_harvest_feast.gsc (bo3_map_to_bo7.py,
not edited here): when the test is switched on, the pack GSC sets that layer's own dvars (bw_harvest_feast_props /
bw_harvest_feast_play, see --layers) and both layers share its anchor.

Commands (Python 3.12 has Pillow + lupa on this PC):
  py -3.12 -I tools\harvest_pack.py build                         provisional (assumed) brush sizes
  py -3.12 -I tools\harvest_pack.py build --catalog "<BO7 Kronos>\cod25\kronos\geo_port_probe\zm_sat_firefly.json"
        [--props] [--scale-ok]                                    real brush sizes from the geo probe (one command)
  py -3 tools\harvest_pack.py on [--debug] | off | status        no-click switch (run before the game starts)
Build options: --plan <geo json> (reuse a plan, no re-tiling), --layers "props play", --radius 1500, --ent-cap 820,
  --cap 256 (collision height), --no-bsp (skip the exact .d3dbsp extras), --no-compile, --mod-dir <dir>.

Sources: the BO3 .map (via bo3_room_to_bo7_geo.py), plus the exact compiled world from the FORMATS agent's
tools\re\bo3_world_reader.py (data\re\bo3_world\zm_harvest_feast\collision.obj: world clip / solid brushes the .map
does not have are added as collision), and the BO3 navmesh from tools\re\hkt_tagfile_reader.py
(data\re\bo3_navmesh\zm_harvest_feast.json) for an offline reachability check after the tiles go in.

Writes only: the mod folder, data\geo_port\harvest_pack_firefly_* (plan, PNG, nav check, build info),
docs\harvest_pack_checklist.md, the compile scratch dir (BO3BO7_COMPILE_DIR or %TEMP%\bo3_room_to_bo7_geo), and for
on/off: lua\blackwing_harvesttest_on_post.lua + kronos\harvest_test_cfg\settings.json. Never scripts\compiled.
"""
import argparse
import collections
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)          # -I drops the script folder from sys.path
import bo3_room_to_bo7_geo as geo  # noqa: E402

PROTO = geo.PROTO                 # bw_paths workbench (tools exe) or the folder above tools\\
KRONOS = geo.KRONOS
MOD_DIR = os.path.join(KRONOS, "mods", "blackwing_harvest_test")
KEY = "harvest_test"
GP = "gp_" + KEY
BO7MAP = "zm_sat_firefly"
PLAY = geo.PLAY_PREFIX["harvest"]                     # bw_harvest_feast
NAME = "harvest_pack_firefly"
OLD_PLAN = os.path.join(PROTO, "data", "geo_port", "harvest_all_firefly_geo.json")
BSP_COLL = os.path.join(PROTO, "data", "re", "bo3_world", "zm_harvest_feast", "collision.obj")
NAVMESH = os.path.join(PROTO, "data", "re", "bo3_navmesh", "zm_harvest_feast.json")
CHECKLIST = os.path.join(PROTO, "docs", "harvest_pack_checklist.md")
# where the BO3 start lands on Ashes, written by tools\map_maker_core.py auto-anchor ({"anchor_bo7": [x, y, z], "yaw": 0,
# "score": ...}); build bakes it in as the visible layer's default anchor (--anchor overrides, --no-anchor ignores it)
ANCHOR_FILE = os.path.join(PROTO, "data", "geo_port", NAME + "_anchor.json")
CFG_DIR = os.path.join(KRONOS, "harvest_test_cfg")
CFG = os.path.join(CFG_DIR, "settings.json")
MARKER = os.path.join(KRONOS, "harvest_test", BO7MAP + ".json")
DBG = os.path.join(KRONOS, "geo_port_dbg", KEY + ".json")
LUA_NAME = "blackwing_harvesttest_post.lua"
LUA_ON_NAME = "blackwing_harvesttest_on_post.lua"

# entities the visible layer adds per switch (bo3_map_to_bo7.py header of zm_blackwing_harvest_feast.gsc)
VISIBLE_ENTS = {"floor": 153, "marks": 54, "props": 143, "play": 53}
VISIBLE_DVAR = {"floor": PLAY, "marks": PLAY + "_marks", "props": PLAY + "_props", "play": PLAY + "_play"}
BASE_ENTS_GUESS = 449          # zm_sat_ruby's census (sandbox_dbg); the probe's "entities" key gives firefly's


# ---------------------------------------------------------------- exact BO3 world extras (.d3dbsp)
def read_obj_groups(path):
    groups, cur, verts = collections.OrderedDict(), None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("o "):
                cur = line[2:].strip()
                groups[cur] = []
            elif line.startswith("v "):
                verts.append(tuple(float(t) for t in line.split()[1:4]))
            elif line.startswith("f ") and cur is not None:
                groups[cur].append([verts[int(t.split("/")[0]) - 1] for t in line.split()[1:]])
    return groups


def bsp_extra_brushes(map_br):
    """World clip / solid brushes of the compiled BSP that the .map source does not have (prefab / compiler
    added). Returned in map_brushes() form (faces = 3 points per polygon; brush_solid accepts either winding)."""
    if not os.path.isfile(BSP_COLL):
        return [], "no " + BSP_COLL
    have = []
    for b in map_br:
        s = b.get("_solid")
        if s is None:
            s = geo.brush_solid(b["faces"])
            b["_solid"] = s or False
        if s:
            have.append((s["lo"], s["hi"]))
    out, n_clip, n_solid = [], 0, 0
    for name, polys in read_obj_groups(BSP_COLL).items():
        m = re.match(r"(clip|solid)_world_b(\d+)$", name)
        if not m or not polys:
            continue
        pts = [p for poly in polys for p in poly]
        lo = [min(p[i] for p in pts) for i in range(3)]
        hi = [max(p[i] for p in pts) for i in range(3)]
        if m.group(1) == "clip":
            n_clip += 1
        else:
            n_solid += 1
        if any(max(abs(lo[i] - a[i]) for i in range(3)) < 2.0 and max(abs(hi[i] - b[i]) for i in range(3)) < 2.0
               for a, b in have):
            continue
        mat = "clip" if m.group(1) == "clip" else "caulk"
        faces = []
        for poly in polys:
            if len(poly) >= 3:
                faces.append((tuple(poly[0]), tuple(poly[1]), tuple(poly[2]), mat))
        if len(faces) >= 4:
            out.append({"ent": "bsp", "brush": int(m.group(2)), "classname": "worldspawn",
                        "kind": "clip" if mat == "clip" else "caulk", "faces": faces, "targetname": "",
                        "materials": [mat], "bsp_bounds": [lo, hi]})
    return out, "BSP %d clip + %d solid world brushes, %d not in the .map -> added" % (n_clip, n_solid, len(out))


def make_plan(a):
    """bo3_room_to_bo7_geo.run_geo for all Harvest rooms, with the exact BSP extras merged into its brush list."""
    orig = geo.map_brushes
    info = {"bsp": "skipped (--no-bsp)"}

    def patched(path):
        br = orig(path)
        if not a.no_bsp:
            extra, msg = bsp_extra_brushes(br)
            info["bsp"] = msg
            info["bsp_added"] = [{"brush": e["brush"], "kind": e["kind"], "lo": [round(v, 1) for v in e["bsp_bounds"][0]],
                                  "hi": [round(v, 1) for v in e["bsp_bounds"][1]]} for e in extra]
            for e in extra:
                e.pop("bsp_bounds", None)
            print("  " + msg)
            br = br + extra
        return br

    ns = argparse.Namespace(map="harvest", rooms="all", catalog=a.catalog, anchor_bo3=None, gsc_out=None,
                            props=a.props, scale_ok=a.scale_ok, cap=a.cap, name=NAME, no_gsc=True, no_merge=False,
                            picket=16.0, sink=8.0, no_merge2=False, no_compile=True,
                            min_clip=getattr(a, "min_clip", 48.0), step_over=getattr(a, "step_over", 20.0))
    geo.map_brushes = patched
    try:
        plan = geo.run_geo(ns)
    finally:
        geo.map_brushes = orig
    plan["bsp_extras"] = info
    jp = os.path.join(geo.OUT_DATA, NAME + "_geo.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    return plan, jp


# ---------------------------------------------------------------- navmesh reachability check (offline)
def yaw_obb(center, half, yaw):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return tuple(center), [(c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0)], list(half)


def nav_check(plan, step=16.0, pad=12.0):
    """BO3 navmesh (exact, from the .hkt) rasterised at `step`; a cell is blocked when a tile (grown by `pad`, about a
    zombie's radius) holds the point 20 or 48 above the navmesh. Reachability from the BO3 start, 4-neighbour,
    steps under 20. Compared with the BO3 collision boxes themselves (baseline), all doors open; and with our
    tiles, doors open and doors closed. Lost = reachable in BO3 but not with our tiles."""
    if not os.path.isfile(NAVMESH):
        return {"error": "no " + NAVMESH}
    nm = json.load(open(NAVMESH, encoding="utf-8"))
    V = nm["vertices"]
    cells = {}
    for face in nm["faces"]:
        pts = [V[i] for i in face]
        for k in range(1, len(pts) - 1):
            a, b, c = pts[0], pts[k], pts[k + 1]
            x0, x1 = min(a[0], b[0], c[0]), max(a[0], b[0], c[0])
            y0, y1 = min(a[1], b[1], c[1]), max(a[1], b[1], c[1])
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9:
                continue
            for ix in range(int(math.floor(x0 / step)), int(math.floor(x1 / step)) + 1):
                px = (ix + 0.5) * step
                for iy in range(int(math.floor(y0 / step)), int(math.floor(y1 / step)) + 1):
                    py = (iy + 0.5) * step
                    l1 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / den
                    l2 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / den
                    l3 = 1.0 - l1 - l2
                    if min(l1, l2, l3) >= -1e-6:
                        cells.setdefault((ix, iy), l1 * a[2] + l2 * b[2] + l3 * c[2])
    catfull = {c["key"]: c["full"] for c in plan["catalog_entries"]}
    tiles_all = [(geo.tile_obb(t, catfull[t["cls"]]), t["flag"].startswith("d:"))
                 for r in plan["rooms"] for t in r["tiles"]]
    bo3 = []
    for r in plan["rooms"]:
        for bx in r["boxes"]:
            if bx.get("collision") and not bx.get("merged_into") and bx["purpose"] != "platform":
                bo3.append((yaw_obb(bx["center"], bx["half"], bx["yaw"]), bx["purpose"] == "door"))

    def in_obb_h(p, c, axes, hs, pad):
        # grown by pad sideways only (not along the vertical axis)
        d = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
        for j in range(3):
            grow = 0.0 if abs(axes[j][2]) > 0.7 else pad
            if abs(d[0] * axes[j][0] + d[1] * axes[j][1] + d[2] * axes[j][2]) > hs[j] + grow:
                return False
        return True

    def blocked(obbs, skip_doors):
        out = set()
        for (c, axes, hs), is_door in obbs:
            if skip_doors and is_door:
                continue
            ex = abs(axes[0][0]) * hs[0] + abs(axes[1][0]) * hs[1] + abs(axes[2][0]) * hs[2] + pad
            ey = abs(axes[0][1]) * hs[0] + abs(axes[1][1]) * hs[1] + abs(axes[2][1]) * hs[2] + pad
            for ix in range(int(math.floor((c[0] - ex) / step)), int(math.floor((c[0] + ex) / step)) + 1):
                for iy in range(int(math.floor((c[1] - ey) / step)), int(math.floor((c[1] + ey) / step)) + 1):
                    z = cells.get((ix, iy))
                    if z is None or (ix, iy) in out:
                        continue
                    for dz in (30.0, 56.0):     # above step height (18): kerbs and low ledges are walked over
                        if in_obb_h(((ix + 0.5) * step, (iy + 0.5) * step, z + dz), c, axes, hs, pad):
                            out.add((ix, iy))
                            break
        return out


    def reach(block):
        if start in block:
            return set()
        seen, todo = {start}, [start]
        while todo:
            ix, iy = todo.pop()
            z = cells[(ix, iy)]
            for n in ((ix + 1, iy), (ix - 1, iy), (ix, iy + 1), (ix, iy - 1)):
                if n in seen or n not in cells or n in block or abs(cells[n] - z) > 20.0:
                    continue
                seen.add(n)
                todo.append(n)
        return seen

    b_base, b_open, b_closed = blocked(bo3, True), blocked(tiles_all, True), blocked(tiles_all, False)
    anc = plan["anchor_bo3"]
    free = [k for k in cells if k not in b_base and k not in b_closed]
    start = min(free, key=lambda k: (k[0] + 0.5 - anc[0] / step) ** 2 + (k[1] + 0.5 - anc[1] / step) ** 2)
    r_base, r_open, r_closed = reach(b_base), reach(b_open), reach(b_closed)
    lost = r_base - r_open
    cut_off = lost - b_open           # free cells (no tile on them) that can no longer be reached: real islands

    def room_of(k):
        x, y = (k[0] + 0.5) * step, (k[1] + 0.5) * step
        for r in plan["rooms"]:
            b = r["bounds"]
            if b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]:
                return r["room"]
        return "(outside rooms)"

    per_room = collections.OrderedDict()
    for r in plan["rooms"]:
        per_room[r["room"]] = {"nav": 0, "reach_bo3": 0, "reach_tiles_open": 0, "reach_tiles_closed": 0, "lost": 0}
    per_room["(outside rooms)"] = {"nav": 0, "reach_bo3": 0, "reach_tiles_open": 0, "reach_tiles_closed": 0, "lost": 0}
    for k in cells:
        pr = per_room[room_of(k)]
        pr["nav"] += 1
        pr["reach_bo3"] += k in r_base
        pr["reach_tiles_open"] += k in r_open
        pr["reach_tiles_closed"] += k in r_closed
        pr["lost"] += k in lost
    spawns = []
    for r in plan["rooms"]:
        for zs in r.get("zombie_spawns", []):
            o = zs.get("origin") if isinstance(zs, dict) else zs
            if not o:
                continue
            k = (int(math.floor(o[0] / step)), int(math.floor(o[1] / step)))
            if k not in cells:
                near = [c for c in cells if abs(c[0] - k[0]) <= 4 and abs(c[1] - k[1]) <= 4]
                k = min(near, key=lambda c: (c[0] - k[0]) ** 2 + (c[1] - k[1]) ** 2) if near else None
            spawns.append({"room": r["room"], "origin": [round(v) for v in o[:3]],
                           "on_navmesh": k is not None,
                           "reach_bo3": bool(k and k in r_base), "reach_tiles_open": bool(k and k in r_open)})
    # 11-29 map maker: player start spots too (a start spot inside a tile traps the host on spawn / teleport)
    pstarts = []
    for r in plan["rooms"]:
        for ps in r.get("player_start_points", []):
            o = ps.get("origin")
            if not o:
                continue
            k = (int(math.floor(o[0] / step)), int(math.floor(o[1] / step)))
            pstarts.append({"room": r["room"], "origin": [round(v) for v in o[:3]], "on_navmesh": k in cells,
                            "in_tile": k in b_closed, "reach_tiles_open": k in r_open})
    lost_by_room = collections.Counter(room_of(k) for k in lost)
    lost_pts = sorted(lost)[:: max(1, len(lost) // 40)] if lost else []
    return {
        "step": step, "pad": pad, "nav_faces": len(nm["faces"]), "nav_cells": len(cells),
        "start_cell": [(start[0] + 0.5) * step, (start[1] + 0.5) * step],
        "blocked_bo3": len(b_base), "blocked_tiles_doors_open": len(b_open), "blocked_tiles_doors_closed": len(b_closed),
        "reach_bo3_doors_open": len(r_base), "reach_tiles_doors_open": len(r_open),
        "reach_tiles_doors_closed": len(r_closed),
        "lost": len(lost), "lost_by_room": dict(lost_by_room),
        "lost_covered": len(lost & b_open), "lost_cut_off": len(cut_off),
        "cut_off_by_room": dict(collections.Counter(room_of(k) for k in cut_off)),
        "cut_off_sample": [[(k[0] + 0.5) * step, (k[1] + 0.5) * step] for k in sorted(cut_off)[:: max(1, len(cut_off) // 40)]] if cut_off else [],
        "rooms_unreached_doors_open": [n for n, v in per_room.items() if v["reach_bo3"] and not v["reach_tiles_open"]],
        "lost_sample": [[(k[0] + 0.5) * step, (k[1] + 0.5) * step] for k in lost_pts],
        "gained": len(r_open - r_base),
        "zombie_spawns": len(spawns),
        "zombie_spawns_unreachable_tiles": [s for s in spawns if s["reach_bo3"] and not s["reach_tiles_open"]],
        "zombie_spawns_off_navmesh": sum(1 for s in spawns if not s["on_navmesh"]),
        "player_starts": len(pstarts),
        "player_starts_in_tile": [s for s in pstarts if s["in_tile"]],
        "player_starts_unreachable": [s for s in pstarts if s["on_navmesh"] and not s["in_tile"]
                                      and not s["reach_tiles_open"]],
        "per_room": per_room,
    }


# ---------------------------------------------------------------- entity budget
def budget(plan, base, layers, cap, radius):
    rooms = plan["rooms"]
    anc = plan["anchor_bo3"]
    vis = sum(VISIBLE_ENTS[l] for l in layers)
    free = cap - base - vis

    def rect_d(r, x, y):
        b = r["bounds"]
        ex = max(0.0, abs(x - (b["x0"] + b["x1"]) / 2.0) - (b["x1"] - b["x0"]) / 2.0)
        ey = max(0.0, abs(y - (b["y0"] + b["y1"]) / 2.0) - (b["y1"] - b["y0"]) / 2.0)
        return math.hypot(ex, ey)

    def at(x, y):
        near = sorted((rect_d(r, x, y), r["room"], len(r["tiles"])) for r in rooms if rect_d(r, x, y) < radius)
        # like the loader: nearest room first; the first room that does not fit is cut short at the cap and the
        # loader keeps retrying it (nothing farther is built while it waits)
        tot, fit, cut = 0, [], None
        for d, n, t in near:
            if tot + t <= free:
                tot += t
                fit.append(n)
            else:
                cut = "%s (%d of %d tiles)" % (n, max(0, free - tot), t)
                tot += max(0, free - tot)
                break
        return {"rooms_in_radius": len(near), "tiles_wanted": sum(t for _d, _n, t in near), "rooms_full": len(fit),
                "tiles_fit": tot, "first_cut": cut, "nearest": near[0][1] if near else None}

    spots = {"start": at(anc[0], anc[1])}
    for r in rooms:
        if r["room"].startswith("way_"):
            continue
        b = r["bounds"]
        spots[r["room"]] = at((b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0)
    per_room = sorted(((len(r["tiles"]), r["room"]) for r in rooms), reverse=True)
    return {"cap": cap, "base_entities": base, "visible_layers": layers, "visible_entities": vis,
            "free_for_tiles": free, "total_tiles": plan["total_tiles"], "largest_room": per_room[0],
            "rooms_over_free": [n for t, n in per_room if t > free], "radius": radius, "spots": spots,
            "per_room": [[n, t] for t, n in per_room]}


# ---------------------------------------------------------------- GSC (loader + pack gate)
PACK_HEAD = r'''// zm_blackwing_harvest_test.gsc  (GENERATED by blackwing_bo7_prototype/tools/harvest_pack.py - do not hand edit)
// HARVEST FEAST TEST PACK on @BO7MAP@: the collision layer of our own map port tool, plus a pack gate.
// OFF unless switched on (harmless to keep installed). On = any of:
//   dvar harvest_test 1   (BO7 Settings > BLACKWING STATION: HARVEST FEAST TEST > Harvest Feast Port Test = ON)
//   kronos\harvest_test_cfg\settings.json values.run = 1   (tools\harvest_pack.py on; re-read every 10 s)
//   dvar geo_@KEY@ 1      (console)
// dvar harvest_test off = forced off (wins over the file). God mode is NOT touched.
// When armed it switches the visible layer's own dvars on (@LAYERS_TXT@; dvar harvest_test_layers or the store key
// "layers" overrides: words floor / marks / props / play, or all / none) and turns back off only what it set.
// Show debug (dvar harvest_test_debug 1 or store key debug = 1): on-screen lines for every milestone and loader gate.
// Milestones: dvar harvest_test_marker ("<name>: <text>"), dvar harvest_test_state (one live summary line), file
//   kronos\harvest_test\@BO7MAP@.json  (keys marker, marker_<name>, marker_<name>_text, last, state, m<N> history:
//   armed, anchored, rooms, capped, doors, entities_max). Loader trail: kronos\geo_port_dbg\@KEY@.json.
// Plan: @PLANINFO@
'''

PACK_GSC = r'''
// ---------------------------------------------------------------- HARVEST PACK additions (tools/harvest_pack.py)
@GP@_hp_readfile()
{
    level.@GP@_hp_file = int("0");
    level.@GP@_hp_fdbg = int("0");
    level.@GP@_hp_flay = "";
    nengine_store_load("harvest_test_cfg", "settings");
    level.@GP@_hp_v = nengine_store_get("harvest_test_cfg", "run");
    if (isdefined(level.@GP@_hp_v) && ("" + level.@GP@_hp_v) == "1")
    {
        level.@GP@_hp_file = int("1");
    }
    level.@GP@_hp_v = nengine_store_get("harvest_test_cfg", "debug");
    if (isdefined(level.@GP@_hp_v) && ("" + level.@GP@_hp_v) == "1")
    {
        level.@GP@_hp_fdbg = int("1");
    }
    level.@GP@_hp_v = nengine_store_get("harvest_test_cfg", "layers");
    if (isdefined(level.@GP@_hp_v) && ("" + level.@GP@_hp_v) != "")
    {
        level.@GP@_hp_flay = "" + level.@GP@_hp_v;
    }
}

// one line at load (dvar only, no file while off): proves the script runs and what it read
@GP@_hp_loaded()
{
    @GP@_hp_readfile();
    gp_@KEY@_map_ok();
    level.@GP@_hp_t = int("0");
    level.@GP@_hp_armed = int("0");
    level.@GP@_hp_set = "";
    level.@GP@_hp_dbg = int("0");
    level.@GP@_hp_seq = int("0");
    setdvar("harvest_test_marker", "loaded: on " + level.@GP@_mn + " (map ok " + level.@GP@_mapok + "), switch file " + level.@GP@_hp_file + ", dvar harvest_test '" + getdvar("harvest_test", "") + "', " + level.@GP@_rows.size + " tile rows in " + level.@GP@_rooms.size + " rooms");
}

@GP@_hp_mark(name, text)
{
    level.@GP@_hp_mn = name;
    level.@GP@_hp_mt = text;
    if (!isdefined(level.@GP@_hp_seq))
    {
        level.@GP@_hp_seq = int("0");
    }
    level.@GP@_hp_seq = level.@GP@_hp_seq + 1;
    nengine_store_set("harvest_test", "marker", level.@GP@_hp_mn);
    nengine_store_set("harvest_test", "marker_" + level.@GP@_hp_mn, gettime());
    nengine_store_set("harvest_test", "marker_" + level.@GP@_hp_mn + "_text", level.@GP@_hp_mt);
    nengine_store_set("harvest_test", "m" + (level.@GP@_hp_seq % 300), "" + gettime() + "|" + level.@GP@_hp_mn + "|" + level.@GP@_hp_mt);
    nengine_store_set("harvest_test", "seq", level.@GP@_hp_seq);
    nengine_store_set("harvest_test", "last", level.@GP@_hp_mn + ": " + level.@GP@_hp_mt);
    if (isdefined(level.@GP@_hp_sum))
    {
        nengine_store_set("harvest_test", "state", level.@GP@_hp_sum);
    }
    if (isdefined(level.@GP@_hp_pent))
    {
        nengine_store_set("harvest_test", "entities_max", level.@GP@_hp_pent);
    }
    nengine_store_set("harvest_test", "mapname", "@BO7MAP@");
    nengine_store_set("harvest_test", "time", gettime());
    nengine_store_save("harvest_test", "@BO7MAP@");
    setdvar("harvest_test_marker", level.@GP@_hp_mn + ": " + level.@GP@_hp_mt);
    if (isdefined(level.@GP@_hp_dbg) && level.@GP@_hp_dbg == 1)
    {
        iprintln("HARVEST TEST " + level.@GP@_hp_mn + ": " + level.@GP@_hp_mt);
    }
}

// -> level.@GP@_want (1 = build), arms / disarms the pack and the visible layer's dvars
@GP@_hp_switch()
{
    if (!isdefined(level.@GP@_hp_t))
    {
        @GP@_hp_loaded();
    }
    if (level.@GP@_hp_t % 10 == 9)
    {
        @GP@_hp_readfile();
    }
    level.@GP@_hp_t = level.@GP@_hp_t + 1;
    level.@GP@_hp_dv = getdvar("harvest_test", "");
    if (!isdefined(level.@GP@_hp_dv))
    {
        level.@GP@_hp_dv = "";
    }
    level.@GP@_want = int("0");
    level.@GP@_hp_by = "";
    if (level.@GP@_hp_dv == "1" || level.@GP@_hp_dv == "on")
    {
        level.@GP@_want = int("1");
        level.@GP@_hp_by = "dvar harvest_test";
    }
    else if (level.@GP@_hp_dv != "off" && getdvarint(@"geo_@KEY@", int("0")) == 1)
    {
        level.@GP@_want = int("1");
        level.@GP@_hp_by = "dvar geo_@KEY@";
    }
    else if (level.@GP@_hp_dv != "off" && level.@GP@_hp_file == 1)
    {
        level.@GP@_want = int("1");
        level.@GP@_hp_by = "file kronos/harvest_test_cfg/settings.json";
    }
    level.@GP@_hp_dbg = int("0");
    if (getdvar("harvest_test_debug", "") == "1" || level.@GP@_hp_fdbg == 1)
    {
        level.@GP@_hp_dbg = int("1");
    }
    gp_@KEY@_map_ok();
    if (level.@GP@_want == 1 && level.@GP@_mapok == 1 && level.@GP@_hp_armed != 1)
    {
        level.@GP@_hp_armed = int("1");
        level.@GP@_hp_lay = getdvar("harvest_test_layers", "");
        if (!isdefined(level.@GP@_hp_lay) || level.@GP@_hp_lay == "")
        {
            level.@GP@_hp_lay = level.@GP@_hp_flay;
        }
        if (level.@GP@_hp_lay == "")
        {
            level.@GP@_hp_lay = "@LAYERS@";
        }
        if (level.@GP@_hp_lay == "all")
        {
            level.@GP@_hp_lay = "floor props play";
        }
        level.@GP@_hp_lay = " " + level.@GP@_hp_lay + " ";
        level.@GP@_hp_set = "";
@ANCHOR_ON@
@LAYER_ON@
        level.@GP@_hp_pa = int("0");
        level.@GP@_hp_prn = int("-1");
        level.@GP@_hp_pcut = int("0");
        level.@GP@_hp_pdoor = int("-1");
        level.@GP@_hp_pent = int("0");
        level.@GP@_hp_psave = int("0");
        level.@GP@_hp_sum = "armed";
        @GP@_hp_mark("armed", "by " + level.@GP@_hp_by + "; visible layers switched on by us:" + level.@GP@_hp_set + " (asked:" + level.@GP@_hp_lay + "); debug " + level.@GP@_hp_dbg + "; god mode not touched");
        if (level.@GP@_hp_dbg == 1)
        {
            iprintlnbold("HARVEST FEAST TEST armed - walls stream in around you");
        }
    }
    else if (level.@GP@_want != 1 && level.@GP@_hp_armed == 1)
    {
        level.@GP@_hp_armed = int("0");
@LAYER_OFF@
        @GP@_hp_mark("off", "switched off; visible layers set back to 0:" + level.@GP@_hp_set);
        level.@GP@_hp_set = "";
    }
}

// milestones: anchored, rooms streamed N, entities used, doors opened (dvar every second, file on change / 15 s)
@GP@_hp_progress()
{
    if (!isdefined(level.@GP@_hp_pa))
    {
        level.@GP@_hp_pa = int("0");
        level.@GP@_hp_prn = int("-1");
        level.@GP@_hp_pcut = int("0");
        level.@GP@_hp_pdoor = int("-1");
        level.@GP@_hp_pent = int("0");
        level.@GP@_hp_psave = int("0");
    }
    level.@GP@_hp_ents = getentarray().size;
    if (level.@GP@_hp_ents > level.@GP@_hp_pent)
    {
        level.@GP@_hp_pent = level.@GP@_hp_ents;
    }
    if (level.@GP@_anchored == 1 && level.@GP@_hp_pa != 1)
    {
        level.@GP@_hp_pa = int("1");
        level.@GP@_hp_at = "";
        if (isdefined(level.@GP@_lg) && isdefined(level.@GP@_lg["anchor"]))
        {
            level.@GP@_hp_at = level.@GP@_lg["anchor"];
        }
        @GP@_hp_mark("anchored", level.@GP@_hp_at);
    }
    else if (level.@GP@_anchored != 1 && level.@GP@_hp_pa == 1)
    {
        level.@GP@_hp_pa = int("0");
    }
    level.@GP@_hp_rn = int("0");
    level.@GP@_hp_cut = int("0");
    level.@GP@_hp_names = "";
    for (level.@GP@_hp_i = int("0"); level.@GP@_hp_i < level.@GP@_rooms.size; level.@GP@_hp_i++)
    {
        if (level.@GP@_spawned[level.@GP@_hp_i] == int("0"))
        {
            continue;
        }
        level.@GP@_hp_rn = level.@GP@_hp_rn + 1;
        level.@GP@_hp_rf = strtok(level.@GP@_rooms[level.@GP@_hp_i], "|");
        level.@GP@_hp_names = level.@GP@_hp_names + " " + level.@GP@_hp_rf[int("0")];
        if (level.@GP@_spawned[level.@GP@_hp_i] == 2)
        {
            level.@GP@_hp_cut = level.@GP@_hp_cut + 1;
            level.@GP@_hp_names = level.@GP@_hp_names + "(cut)";
        }
    }
    level.@GP@_hp_dl = level.@GP@_open + " " + getdvar(@"geo_@KEY@_doors", "");
    level.@GP@_hp_dt = strtok(level.@GP@_hp_dl, " ");
    level.@GP@_hp_dn = level.@GP@_hp_dt.size;
    level.@GP@_hp_capv = 820;
    if (isdefined(level.@GP@_cap))
    {
        level.@GP@_hp_capv = level.@GP@_cap;
    }
    level.@GP@_hp_sum = "anchored " + level.@GP@_hp_pa + " | rooms " + level.@GP@_hp_rn + " of " + level.@GP@_rooms.size + " (cut short " + level.@GP@_hp_cut + ") | tiles " + level.@GP@_live + " | entities " + level.@GP@_hp_ents + " (max " + level.@GP@_hp_pent + ", cap " + level.@GP@_hp_capv + ") | doors opened " + level.@GP@_hp_dn;
    setdvar("harvest_test_state", level.@GP@_hp_sum);
    if (level.@GP@_hp_pa == 1 && level.@GP@_hp_rn != level.@GP@_hp_prn)
    {
        level.@GP@_hp_prn = level.@GP@_hp_rn;
        @GP@_hp_mark("rooms", "" + level.@GP@_hp_rn + " streamed:" + level.@GP@_hp_names + "; tiles " + level.@GP@_live + ", entities " + level.@GP@_hp_ents);
    }
    if (level.@GP@_hp_cut > level.@GP@_hp_pcut)
    {
        @GP@_hp_mark("capped", "" + level.@GP@_hp_cut + " room(s) cut short at the entity cap " + level.@GP@_hp_capv + "; entities " + level.@GP@_hp_ents);
    }
    level.@GP@_hp_pcut = level.@GP@_hp_cut;
    if (level.@GP@_hp_dn != level.@GP@_hp_pdoor)
    {
        if (level.@GP@_hp_pdoor >= int("0") || level.@GP@_hp_dn > int("0"))
        {
            @GP@_hp_mark("doors", "" + level.@GP@_hp_dn + " opened:" + level.@GP@_hp_dl);
        }
        level.@GP@_hp_pdoor = level.@GP@_hp_dn;
    }
    level.@GP@_hp_psave = level.@GP@_hp_psave + 1;
    if (level.@GP@_hp_psave >= 15)
    {
        level.@GP@_hp_psave = int("0");
        nengine_store_set("harvest_test", "state", level.@GP@_hp_sum);
        nengine_store_set("harvest_test", "entities_now", level.@GP@_hp_ents);
        nengine_store_set("harvest_test", "entities_max", level.@GP@_hp_pent);
        nengine_store_set("harvest_test", "time", gettime());
        nengine_store_save("harvest_test", "@BO7MAP@");
    }
}
'''


def patch_once(s, old, new):
    if s.count(old) != 1:
        sys.exit("harvest_pack: loader template changed (expected exactly one %r) - update harvest_pack.py" % old[:80])
    return s.replace(old, new)


def gen_pack_gsc(plan, layers, radius, ent_cap, planinfo, anchor7=None):
    s = geo.gen_loader_gsc(KEY, plan, BO7MAP)
    L = "level." + GP
    # 1. the pack gate replaces the bare geo_<key> dvar check
    s = patch_once(s, '        %s_want = getdvarint(@"geo_%s", int("0"));\n' % (L, KEY), "        %s_hp_switch();\n" % GP)
    s = patch_once(s, 'gp_%s_log("dvar", "geo_%s is off");' % (KEY, KEY),
                   'gp_%s_log("dvar", "off (harvest_test / switch file / geo_%s)");' % (KEY, KEY))
    # 2. milestones once per loop step
    s = patch_once(s, '        gp_%s_log("dvar", "geo_%s is on");\n' % (KEY, KEY),
                   '        gp_%s_log("dvar", "on (" + %s_hp_by + ")");\n        %s_hp_progress();\n' % (KEY, L, GP))
    # 3. load line right after init
    s = patch_once(s, '    gp_%s_log("init", ' % KEY, '    %s_hp_loaded();\n    gp_%s_log("init", ' % (GP, KEY))
    # 4. show debug: every loader gate line on screen too
    s = patch_once(s, '    nengine_store_set("geo_port_dbg", "%s." + %s_lgg, %s_lgm);\n' % (KEY, L, L),
                   '    if (isdefined(%s_hp_dbg) && %s_hp_dbg == 1)\n    {\n        iprintln("geo " + %s_lgg + ": " + %s_lgm);\n    }\n'
                   '    nengine_store_set("geo_port_dbg", "%s." + %s_lgg, %s_lgm);\n' % (L, L, L, L, KEY, L, L))
    # 5. pack defaults for streaming radius / entity cap
    if radius != 1500:
        s = patch_once(s, 'getdvarint(@"geo_%s_radius", 1500);' % KEY, 'getdvarint(@"geo_%s_radius", %d);' % (KEY, radius))
        s = patch_once(s, '        %s_rad = 1500;\n' % L, '        %s_rad = %d;\n' % (L, radius))
    if ent_cap != 820:
        s = patch_once(s, 'getdvarint(@"geo_%s_cap", 820);' % KEY, 'getdvarint(@"geo_%s_cap", %d);' % (KEY, ent_cap))
        s = patch_once(s, '        %s_cap = 820;\n' % L, '        %s_cap = %d;\n' % (L, ent_cap))
    on, off = [], []
    for lay in ("floor", "marks", "props", "play"):
        dv = VISIBLE_DVAR[lay]
        on.append('        if (issubstr(%s_hp_lay, " %s ") && getdvarint(@"%s", int("0")) != 1)\n        {\n'
                  '            setdvar(@"%s", "1");\n            %s_hp_set = %s_hp_set + " %s";\n        }\n'
                  % (L, lay, dv, dv, L, L, lay))
        off.append('        if (issubstr(%s_hp_set + " ", " %s "))\n        {\n            setdvar(@"%s", "0");\n        }\n'
                   % (L, lay, dv))
    anc_on = ""
    if anchor7:
        # 11-29 map maker auto anchor: where the BO3 start lands on the host (best navmesh fit). Set only when nobody
        # set the visible layer's anchor dvar (console / menu win); the loader follows that layer's anchor.
        av = "%d %d %d" % tuple(int(round(v)) for v in anchor7[:3])
        anc_on = ('        if (getdvar(@"%s_anchor", "") == "")\n        {\n            setdvar(@"%s_anchor", "%s");\n'
                  '            %s_hp_set = %s_hp_set + " anchor(%s)";\n        }' % (PLAY, PLAY, av, L, L, av))
    pack = PACK_GSC.replace("@ANCHOR_ON@\n", anc_on + ("\n" if anc_on else ""))
    pack = pack.replace("@LAYER_ON@", "".join(on).rstrip("\n")).replace("@LAYER_OFF@", "".join(off).rstrip("\n"))
    pack = pack.replace("@LAYERS@", " ".join(layers)).replace("@GP@", GP).replace("@KEY@", KEY).replace("@BO7MAP@", BO7MAP)
    head = PACK_HEAD.replace("@BO7MAP@", BO7MAP).replace("@KEY@", KEY).replace("@PLANINFO@", planinfo) \
        .replace("@LAYERS_TXT@", "default: " + (" + ".join(VISIBLE_DVAR[l] for l in layers) or "none"))
    s = head + s
    # the pack functions go before the generated row tables
    cut = s.index("\ngp_%s_rows_1()\n{" % KEY) + 1
    s = s[:cut] + pack.lstrip("\n") + "\n" + s[cut:]
    return s


# ---------------------------------------------------------------- Lua
LUA = r'''-- blackwing_harvesttest_post.lua  (GENERATED by blackwing_bo7_prototype/tools/harvest_pack.py - do not hand edit)
-- HARVEST FEAST TEST PACK (BO7 Kronos, 11-29), Lua side of scripts/zm_blackwing_harvest_test.gsc:
--  * settings rows for BO7's own Settings pages: blackwing_menu/lua/blackwing_native_pages_post.lua reads
--    BLACKWING_HARVESTTEST.rows lazily ({ name, dvar, desc, opts = { { label, value } } }, first option = default)
--    once it has a sharedRows(secs, "BLACKWING_HARVESTTEST", ...) line.
--  * the no-click switch: when tools/harvest_pack.py on wrote lua/blackwing_harvesttest_on_post.lua
--    (BLACKWING_HARVESTTEST_ON = true) a 0.5 s timer keeps dvar harvest_test = "1" (the Dvar API cannot create a new
--    dvar at load; the GSC also reads kronos/harvest_test_cfg/settings.json, so either one switches it on).
--  * a log mirror: the GSC's dvars harvest_test_marker / geo_harvest_test_dbg go to poi_reg.log
--    ("k1 mod: blackwing harvesttest: gsc ...") when they change. The live summary is dvar harvest_test_state.
-- Only global: BLACKWING_HARVESTTEST (rawset).
do
  local G = _G
  local old = rawget(G, "BLACKWING_HARVESTTEST")
  if type(old) == "table" then old.alive = false end
  local P = { alive = true, seen = {}, setTries = 0 }
  P.rows = {
    { name = "HARVEST FEAST PORT TEST", dvar = "harvest_test",
      desc = "Test of our BO3 map port: Harvest Feast's real walls (invisible collision) plus its props and doors on "
        .. "Ashes of the Damned. ON: start a solo Standard match on Ashes of the Damned; walls stream in around you. "
        .. "God mode is not changed. Progress: kronos/harvest_test/zm_sat_firefly.json. Turn OFF when done.",
      opts = { { "OFF", "off" }, { "ON", "1" } } },
    { name = "HARVEST TEST DEBUG", dvar = "harvest_test_debug",
      desc = "Shows the Harvest Feast test's progress lines on screen (anchored, rooms streamed, entities, doors).",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
  }
  rawset(G, "BLACKWING_HARVESTTEST", P)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing harvesttest: " .. tostring(s)) end
  end
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" and type(k) == "string" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name)
    local D = rawget(G, "Dvar")
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
      ok, v = pcall(f, name)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return nil
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then
      pcall(f, dkey(name), s)
      if getDvar(name) ~= s then pcall(f, name, s) end
    end
    if getDvar(name) ~= s then
      local ex = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(ex) == "function" then pcall(ex, "set " .. name .. " \"" .. s .. "\"", 0) end
    end
    return getDvar(name) == s
  end
  P.setDvar, P.getDvar = setDvar, getDvar

  local function tick()
    if rawget(G, "BLACKWING_HARVESTTEST_ON") == true then
      local cur = getDvar("harvest_test")
      if cur ~= "1" and cur ~= "on" and cur ~= "off" and P.setTries < 600 then
        P.setTries = P.setTries + 1
        local ok = setDvar("harvest_test", "1")
        if ok then
          log("switch file: harvest_test set to 1 (try " .. P.setTries .. ")")
        elseif P.setTries == 1 or P.setTries % 60 == 0 then
          log("switch file: could not set harvest_test yet (try " .. P.setTries .. ", now " .. tostring(cur) .. "); the GSC store file starts it anyway")
        end
      end
    end
    for _, k in ipairs({ "harvest_test_marker", "geo_harvest_test_dbg" }) do
      local v = getDvar(k)
      if v ~= nil and v ~= P.seen[k] then
        P.seen[k] = v
        log("gsc " .. k .. ": " .. v)
      end
    end
  end

  local function getScreen()
    local L = rawget(G, "LUI")
    local gr = field(L, "GetRoot")
    if type(gr) == "function" then
      local ok, r = pcall(gr)
      if ok and r ~= nil then return r end
    end
    return field(L, "primaryRoot")
  end
  local function startTimer()
    if not P.alive then return end
    local scr = getScreen()
    if not scr then return end
    if P.timer then
      local ok, par = pcall(function() return P.timer:getParent() end)
      if ok and par == scr then return end
      pcall(function() P.timer:closeTree() end)
      P.timer = nil
    end
    pcall(function()
      local cls = field(rawget(G, "LUI"), "UIElement")
      local t = cls.new()
      pcall(function() t:SetHandleMouse(false) end)
      pcall(function() t:setFocusable(false) end)
      scr:addElement(t)
      P.timer = t
      local lastErr
      local function loop()
        if not P.alive or P.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(500) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else P.timer = nil end
      end
      loop()
    end)
  end
  P.tick = tick

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if P.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("rows published (harvest_test, harvest_test_debug)" .. (rawget(G, "BLACKWING_HARVESTTEST_ON") == true and "; switch file present" or ""))
end
'''

LUA_ON = r'''-- Blackwing HARVEST FEAST TEST trigger (made by blackwing_bo7_prototype\tools\harvest_pack.py on; delete = off).
-- Marks the switch as on (BLACKWING_HARVESTTEST_ON) and tries dvar harvest_test "1" at load and on every Kronos
-- re-require; blackwing_harvesttest_post.lua keeps retrying every 0.5 s, and the GSC also reads
-- kronos/harvest_test_cfg/settings.json. Only global: BLACKWING_HARVESTTEST_ON (rawset).
do
  local G = _G
  rawset(G, "BLACKWING_HARVESTTEST_ON", true)
  local function switchOn()
    local P = rawget(G, "BLACKWING_HARVESTTEST")
    if type(P) == "table" and type(P.setDvar) == "function" then pcall(P.setDvar, "harvest_test", "1") end
  end
  pcall(switchOn)
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() pcall(switchOn) end)
  end
end
'''

MODJSON = {
    "name": "Blackwing Harvest Feast Port Test",
    "author": "Blackwing Station",
    "version": "0.1",
    "type": "script",
    "description": "Our BO3 map port: Harvest Feast's real walls as invisible collision on Ashes of the Damned "
                   "(zm_sat_firefly), with the blackwing_rooms props + play layer. OFF unless Settings > BLACKWING "
                   "STATION: HARVEST FEAST TEST is ON or tools/harvest_pack.py on. Progress: "
                   "kronos/harvest_test/zm_sat_firefly.json.",
}


def lua_check(paths):
    try:
        from lupa import lua51
    except ImportError:
        print("  lua check skipped (no lupa)")
        return None
    ok = True
    for p in paths:
        rt = lua51.LuaRuntime(unpack_returned_tuples=True)
        src = open(p, encoding="utf-8").read()
        try:
            rt.execute("return function() " + src + "\nend")       # compile only
            before = set(rt.eval("(function() local t = {} for k in pairs(_G) do t[#t+1] = k end return t end)()").values())
            rt.execute(src)                                         # mock run (no game tables: every call is pcall'd)
            after = set(rt.eval("(function() local t = {} for k in pairs(_G) do t[#t+1] = k end return t end)()").values())
            print("  lua OK  %s  (new globals: %s)" % (os.path.basename(p), ", ".join(sorted(after - before)) or "none"))
        except Exception as e:      # noqa: BLE001
            ok = False
            print("  lua FAILED %s: %s" % (os.path.basename(p), e))
    return ok


# ---------------------------------------------------------------- checklist
def write_checklist(bud, nav, plan, layers):
    sp = bud["spots"]["start"]
    lines = [
        "# Harvest Feast port test: owner checklist",
        "",
        "Generated by `tools\\harvest_pack.py build` (catalog **%s**, %d tiles). Mod: `kronos\\mods\\blackwing_harvest_test\\`."
        % (plan["catalog"], plan["total_tiles"]),
        "",
        "## Before you start",
        "1. Close the game, then run `py -3 \"<workbench>\\tools\\harvest_pack.py\" on` "
        "(add `--debug` for on-screen progress lines). Or, in game: Settings > BLACKWING STATION: HARVEST FEAST TEST > "
        "Harvest Feast Port Test = ON (that row appears once the menu has its `sharedRows` line).",
        "2. Start a **solo Standard** match on **Ashes of the Damned** (Select Match row 58). Don't use the "
        "BLACKWING STATION rows. This test switches on %s by itself." % (
            "the look-alike props and the play layer (doors, machines)" if "props" in layers
            else "the play layer (doors, machines; no look-alike props, to leave entities for the walls)" if "play" in layers
            else "no visible layer"),
        "3. Wait about 10 s after you spawn. The visible layer appears, you are moved to the farm's start, and the walls "
        "stream in around you.",
        "",
        "## Test (about 10 minutes)",
        "1. **Walk the farm.** Go from the square to the longhouse, the docks, the fields, the barn, the chapel and the "
        "kitchen. Nothing should stop you in a doorway or an open path that BO3 lets you through.",
        "2. **Check the walls block you.** Run straight into the walls of 3 different buildings, and try to jump or "
        "mantle over one. You should be stopped where the BO3 wall is (a little proud of the props is fine). Note any wall "
        "you can walk through and the room it is in.",
        "3. **Buy a door.** Buy the longhouse door (start/longhouse) and walk through it. Before you buy, the doorway "
        "must block you; after you buy, it must be open.",
        "4. **Watch zombies get to you.** Stand in one place in the square for one round, then in the longhouse. The "
        "zombies should walk around the walls (not through them) and still reach you. Note any that get stuck behind "
        "a wall.",
        "5. Quit. Then run `py -3 \"<workbench>\\tools\\harvest_pack.py\" status` (or just "
        "send `kronos\\harvest_test\\zm_sat_firefly.json`) and `harvest_pack.py off`.",
        "",
        "## What the progress file should show",
        "Markers in order: `armed` > `anchored` > `rooms` (a count each time rooms stream in or out) > `doors` when you "
        "buy one. `capped` means the entity cap cut a room short (see the budget below): walls there are only partly "
        "in. `harvest_pack.py on --layers play` leaves out the look-alike props (143 entities more for walls); "
        "`--layers \"props play\"` puts them back. Key `state` = the live summary line (rooms, tiles, entities, max entities, doors).",
        "",
        "Note: the Settings row needs one line in `blackwing_menu\\lua\\blackwing_native_pages_post.lua` "
        "(`sharedRows(secs, \"BLACKWING_HARVESTTEST\", \"bw_harvesttest\", \"BLACKWING STATION: HARVEST FEAST TEST\", "
        "\"harvest test file\")`). Until that is in, use `harvest_pack.py on`.",
        "",
        "## Entity budget (offline estimate)",
        "- Cap %d. The base map is about %d entities (%s). The visible layers (%s) use about %d. That leaves "
        "**%d for wall tiles**." % (bud["cap"], bud["base_entities"],
                                    "probe census" if bud.get("base_from_probe") else "provisional: Astra Malorum's count",
                                    " + ".join(layers) or "none", bud["visible_entities"], bud["free_for_tiles"]),
        "- At the start point, %d rooms are within %d units and want %d tiles. Nearest first, %d rooms fit in full%s "
        "(%d tiles in all). Inside each room the door slabs and walls come first, then platforms, then the clip "
        "blocks around props, so a cut-short room loses its prop blocks first."
        % (sp["rooms_in_radius"], bud["radius"], sp["tiles_wanted"], sp["rooms_full"],
           (" and then " + sp["first_cut"] + " is cut short") if sp["first_cut"] else "", sp["tiles_fit"]),
        "- The largest room is %s with %d tiles. Zombies alive also count against the cap."
        % (bud["largest_room"][1], bud["largest_room"][0]),
        "",
        "## Offline navmesh check (BO3 navmesh, all doors open)",
    ]
    if "error" in nav:
        lines.append("- skipped: " + nav["error"])
    else:
        lines += [
            "- Of %d navmesh cells (%d units each), %d are reachable from the start with the BO3 collision and %d with our "
            "tiles. %d are lost: %d of them sit under a tile that sticks out past the BO3 wall (a strip along the "
            "walls), and **%d are free but cut off** (islands)%s. Rooms that can't be reached at all: %s."
            % (nav["nav_cells"], nav["step"], nav["reach_bo3_doors_open"], nav["reach_tiles_doors_open"], nav["lost"],
               nav["lost_covered"], nav["lost_cut_off"],
               (" (" + ", ".join("%s %d" % kv for kv in sorted(nav["cut_off_by_room"].items())) + ")")
               if nav["lost_cut_off"] else "", ", ".join(nav["rooms_unreached_doors_open"]) or "none"),
            "- With every door closed, %d cells are reachable from the start. Zombie spawns that BO3 reaches but our tiles "
            "cut off: %d." % (nav["reach_tiles_doors_closed"], len(nav["zombie_spawns_unreachable_tiles"])),
            "- Player start spots: %d; inside a collision tile: %d; cut off: %d." % (
                nav["player_starts"], len(nav["player_starts_in_tile"]), len(nav["player_starts_unreachable"])),
        ]
    lines += ["", "Regenerate after the geo probe: `py -3.12 -I tools\\harvest_pack.py build --catalog "
              "\"<BO7 Kronos>\\cod25\\kronos\\geo_port_probe\\zm_sat_firefly.json\"` (add `--props` / `--scale-ok` only "
              "if the probe allows them).", ""]
    with open(CHECKLIST, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


# ---------------------------------------------------------------- build
def run_build(a):
    try:
        import storage_manager as _sm
        _sm.require_space(a.mod_dir, _sm._SPACE_MINIMUMS["conversion_gb"], "harvest pack build")
    except ImportError:
        pass
    if a.plan:
        plan = json.load(open(a.plan, encoding="utf-8"))
        jp = a.plan
        print("plan  %s (reused, %d tiles, catalog %s)" % (jp, plan["total_tiles"], plan["catalog"]))
    else:
        plan, jp = make_plan(a)
    base, from_probe = BASE_ENTS_GUESS, False
    if a.catalog not in ("assumed", "ideal") and os.path.isfile(a.catalog):
        v = json.load(open(a.catalog, encoding="utf-8")).get("values", {})
        try:
            base, from_probe = int(v.get("entities")), True
        except (TypeError, ValueError):
            pass
    # spawn order inside each room: door slabs, walls, platforms, then the clip blocks around props (a room cut short at
    # the entity cap keeps its walls and loses prop blocks first)
    prio = {"d": 0, "w": 1, "p": 2, "b": 3}
    for r in plan["rooms"]:
        r["tiles"].sort(key=lambda t: prio.get(t["flag"][:1], 4))
    if a.layers == "auto":
        # props + play when the start room's door slabs + walls fit beside them, else play only (doors, machines)
        anc = plan["anchor_bo3"]
        sr = [r for r in plan["rooms"] if r["bounds"]["x0"] <= anc[0] <= r["bounds"]["x1"]
              and r["bounds"]["y0"] <= anc[1] <= r["bounds"]["y1"]]
        need = max([sum(1 for t in r["tiles"] if t["flag"][:1] in ("d", "w")) for r in sr] or [0])
        free_props = a.ent_cap - base - VISIBLE_ENTS["props"] - VISIBLE_ENTS["play"]
        layers = ["props", "play"] if need <= free_props else ["play"]
        print("layers auto: start room needs %d door + wall tiles; %d free with props + play -> %s"
              % (need, free_props, " + ".join(layers)))
    else:
        layers = [w for w in a.layers.replace(",", " ").split() if w in VISIBLE_ENTS]
    bud = budget(plan, base, layers, a.ent_cap, a.radius)
    bud["base_from_probe"] = from_probe
    nav = nav_check(plan)
    os.makedirs(os.path.join(a.mod_dir, "scripts"), exist_ok=True)
    os.makedirs(os.path.join(a.mod_dir, "lua"), exist_ok=True)
    planinfo = "%s (catalog %s, %d tiles in %d rooms, BO3 anchor %s; BSP extras: %s)" % (
        os.path.basename(jp), plan["catalog"], plan["total_tiles"], len(plan["rooms"]),
        " ".join("%g" % v for v in plan["anchor_bo3"]), plan.get("bsp_extras", {}).get("bsp", "n/a"))
    anchor7, anc_from = None, "none (host position / visible layer default)"
    if getattr(a, "anchor", None):
        anchor7, anc_from = [float(t) for t in a.anchor.replace(",", " ").split()][:3], "--anchor"
    elif not getattr(a, "no_anchor", False) and os.path.isfile(ANCHOR_FILE):
        try:
            aj = json.load(open(ANCHOR_FILE, encoding="utf-8"))
            if int(aj.get("yaw", 0)) % 360 == 0 and len(aj.get("anchor_bo7", [])) >= 3:
                anchor7 = [float(v) for v in aj["anchor_bo7"][:3]]
                anc_from = "%s (score %s)" % (os.path.basename(ANCHOR_FILE), aj.get("score", "?"))
            else:
                anc_from = "%s ignored: yaw %s (tiles and the visible layer are yaw 0 only)" % (
                    os.path.basename(ANCHOR_FILE), aj.get("yaw"))
        except (OSError, ValueError):
            anc_from = "%s unreadable" % os.path.basename(ANCHOR_FILE)
    planinfo += "; anchor " + (("%d %d %d from " % tuple(int(round(v)) for v in anchor7)) if anchor7 else "") + anc_from
    print("anchor: " + (("%d %d %d from " % tuple(int(round(v)) for v in anchor7)) if anchor7 else "") + anc_from)
    gsc = os.path.join(a.mod_dir, "scripts", "zm_blackwing_harvest_test.gsc")
    with open(gsc, "w", encoding="utf-8", newline="\n") as f:
        f.write(gen_pack_gsc(plan, layers, a.radius, a.ent_cap, planinfo, anchor7))
    lua = os.path.join(a.mod_dir, "lua", LUA_NAME)
    with open(lua, "w", encoding="utf-8", newline="\n") as f:
        f.write(LUA)
    with open(os.path.join(a.mod_dir, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(MODJSON, f, indent=4)
        f.write("\n")
    print("mod   %s" % a.mod_dir)
    print("  gsc %s (%d bytes)" % (gsc, os.path.getsize(gsc)))
    ok = True
    if not a.no_compile:
        ok = geo.compile_check(gsc) is not False
        tmp_on = os.path.join(os.environ.get("TEMP", "."), "harvest_pack_on_check.lua")
        with open(tmp_on, "w", encoding="utf-8") as f:
            f.write(LUA_ON)
        ok = (lua_check([lua, tmp_on]) is not False) and ok
        os.remove(tmp_on)
    if os.path.isdir(os.path.join(a.mod_dir, "scripts", "compiled")):
        print("  note: scripts\\compiled exists (Kronos makes it when it compiles the mod); we never write there")
    write_checklist(bud, nav, plan, layers)
    info = {"plan": jp, "catalog": plan["catalog"], "total_tiles": plan["total_tiles"], "layers": layers,
            "anchor_bo7": anchor7, "anchor_from": anc_from,
            "budget": bud, "navcheck": nav, "bsp_extras": plan.get("bsp_extras"), "gsc": gsc, "compile_ok": ok}
    ip = os.path.join(geo.OUT_DATA, NAME + "_build.json")
    with open(ip, "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print("budget: cap %d - base %d (%s) - visible %d (%s) = %d free for tiles; largest room %s %d; start: %d rooms in"
          " radius want %d tiles, %d fit in full%s" % (
              bud["cap"], base, "probe" if from_probe else "guess", bud["visible_entities"], "+".join(layers) or "none",
              bud["free_for_tiles"], bud["largest_room"][1], bud["largest_room"][0],
              bud["spots"]["start"]["rooms_in_radius"], bud["spots"]["start"]["tiles_wanted"],
              bud["spots"]["start"]["rooms_full"],
              (", first cut " + bud["spots"]["start"]["first_cut"]) if bud["spots"]["start"]["first_cut"] else ""))
    if "error" not in nav:
        print("navmesh: %d cells; reachable from start (doors open) BO3 %d / tiles %d; lost %d (under a tile %d, free but"
              " cut off %d %s); rooms unreached %s; gained %d; doors closed %d; zombie spawns %d (cut off by tiles %d,"
              " off navmesh %d)" % (
                  nav["nav_cells"], nav["reach_bo3_doors_open"], nav["reach_tiles_doors_open"], nav["lost"],
                  nav["lost_covered"], nav["lost_cut_off"], dict(nav["cut_off_by_room"]) if nav["lost_cut_off"] else "",
                  nav["rooms_unreached_doors_open"] or "none", nav["gained"], nav["reach_tiles_doors_closed"],
                  nav["zombie_spawns"], len(nav["zombie_spawns_unreachable_tiles"]), nav["zombie_spawns_off_navmesh"]))
        print("player starts: %d; inside a tile %d %s; cut off %d" % (
            nav["player_starts"], len(nav["player_starts_in_tile"]),
            [s["origin"][:2] for s in nav["player_starts_in_tile"]][:8], len(nav["player_starts_unreachable"])))
    else:
        print("navmesh: " + nav["error"])
    print("info  %s\nlist  %s" % (ip, CHECKLIST))
    print("switch: %s (build never changes it)" % switch_state())
    return ok


# ---------------------------------------------------------------- switch
def switch_state():
    trig = os.path.isfile(os.path.join(MOD_DIR, "lua", LUA_ON_NAME))
    run = None
    if os.path.isfile(CFG):
        try:
            run = json.load(open(CFG, encoding="utf-8")).get("values", {}).get("run")
        except (OSError, ValueError):
            run = "unreadable"
    return "ON" if (trig or run == 1) else "OFF (trigger lua %s, store run=%s)" % ("present" if trig else "absent", run)


def run_switch(cmd, debug=False, layers=None):
    trig = os.path.join(MOD_DIR, "lua", LUA_ON_NAME)
    if cmd == "on":
        if not os.path.isfile(os.path.join(MOD_DIR, "scripts", "zm_blackwing_harvest_test.gsc")):
            print("no mod yet - build it first: py -3.12 -I tools\\harvest_pack.py build")
            return 1
        with open(trig, "w", encoding="utf-8", newline="\n") as f:
            f.write(LUA_ON)
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(CFG, "w", encoding="utf-8", newline="\n") as f:
            vals = {"run": 1, "debug": 1 if debug else 0}
            if layers:
                vals["layers"] = layers
            json.dump({"dvars": {}, "values": vals, "version": 1}, f, indent=4)
            f.write("\n")
        print("harvest test ON for the next game start%s%s." % (" (debug lines on screen)" if debug else "",
                                                                (", visible layers: " + layers) if layers else ""))
    elif cmd == "off":
        if os.path.isfile(trig):
            os.remove(trig)
        if os.path.isdir(CFG_DIR):
            # run = 0 instead of deleting: a running game that re-reads the store sees it switched off
            with open(CFG, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"dvars": {}, "values": {"run": 0, "debug": 0}, "version": 1}, f, indent=4)
                f.write("\n")
        print("harvest test OFF (a running game keeps dvar harvest_test until restart; set harvest_test off to stop now).")
    print("switch      : " + switch_state())
    for label, p in (("progress", MARKER), ("loader dbg", DBG)):
        if os.path.isfile(p):
            try:
                v = json.load(open(p, encoding="utf-8")).get("values", {})
            except (OSError, ValueError):
                v = {}
            print("%-12s: %s" % (label, p))
            for k in ("last", "state", "entities_max", "marker_anchored_text", "marker_rooms_text", "marker_doors_text",
                      "harvest_test.last", "harvest_test.census"):
                if k in v:
                    print("   %-22s %s" % (k, v[k]))
        else:
            print("%-12s: (none yet) %s" % (label, p))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build", help="(re)generate mods\\blackwing_harvest_test")
    b.add_argument("--catalog", default="assumed", help="assumed (provisional) | ideal | <geo probe json>")
    b.add_argument("--props", action="store_true", help="also use the probe's hidden-collision props as tiles")
    b.add_argument("--scale-ok", action="store_true", help="plan with setscale() (only if the probe's T2 says so)")
    b.add_argument("--cap", type=float, default=256.0, help="collision height above the floor (default 256)")
    b.add_argument("--plan", default=None, help="reuse this geo plan JSON instead of re-tiling (e.g. %s)" % OLD_PLAN)
    b.add_argument("--no-bsp", action="store_true", help="do not add the .d3dbsp-only brushes")
    b.add_argument("--layers", default="auto", help="visible layers the pack switches on: auto (props + play when the "
                   "start room's walls fit beside them, else play) or words from floor marks props play")
    b.add_argument("--radius", type=int, default=1500, help="stream radius default baked into the GSC")
    b.add_argument("--ent-cap", type=int, default=820, help="entity cap default baked into the GSC")
    b.add_argument("--mod-dir", default=MOD_DIR)
    b.add_argument("--no-compile", action="store_true")
    b.add_argument("--min-clip", type=float, default=48.0, help="BO3 blocks smaller than this in both x and y get no "
                   "collision (BO7 tiles are 69+ wide and ~200 tall; 0 = tile them anyway)")
    b.add_argument("--step-over", type=float, default=20.0, help="collision whose top is at most this above the floor "
                   "is walked over: no tiles (0 = off)")
    b.add_argument("--anchor", default=None, help="BO7 \"x y z\" for the BO3 start (default: %s if present)" % ANCHOR_FILE)
    b.add_argument("--no-anchor", action="store_true", help="ignore the anchor file (host position decides, as before)")
    for c in ("on", "off", "status"):
        s = sp.add_parser(c)
        if c == "on":
            s.add_argument("--debug", action="store_true", help="on-screen progress lines")
            s.add_argument("--layers", default=None, help="visible layers to switch on, e.g. \"play\" (saves entities)"
                                                          " or \"props play\" (the build default) or none")
    a = ap.parse_args()
    if a.cmd == "build":
        return 0 if run_build(a) else 1
    return run_switch(a.cmd, getattr(a, "debug", False), getattr(a, "layers", None))


if __name__ == "__main__":
    sys.exit(main())
