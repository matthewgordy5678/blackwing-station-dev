r"""visible_walls.py - the VISIBLE WALLS layer for imported maps in BO7 (Kronos).

An imported map (tools/map_import.py) is invisible collision tiles on a BO7 host. This tool reads the same project
json (data/maps/imp_<key>.json: wall boxes, rooms, levels, anchor) and builds a SECOND, separate pack
mods/blackwing_visual_<key> that tiles visible BO7 stand-in props (panels / roller doors / corrugated sheets / ...)
along every exposed wall line, streamed per room near the player with its own small budget.

It does not touch map_import.py, bo3_room_to_bo7_geo.py (the shared loader template) or map_maker_core.py; it only
imports bo3_room_to_bo7_geo for its compile_check (acts gscc + gscd GetZero + builtin audit).

  visible_walls.py build <project.json> --host <bo7map> [--palette metal|holo|rock] [--rows 1] [--mod-dir DIR]
                         [--no-compile]
  visible_walls.py stats <project.json> --host <bo7map> [--palette ...]     (plan only, prints the counts)
  visible_walls.py switch <project.json> on|off|status                       (installs from staging into kronos/mods)

Planning (Python):
  1. Every wall / block / door box of a level is rasterised on the 32 grid (one level = one occupancy map, so collinear
     boxes merge into runs by construction and the faces between touching boxes vanish).
  2. Exposed faces = solid cell next to a free cell that lies inside one of the level's rooms (faces towards the void
     outside the map are skipped). A wall at most 64 thick with free space on BOTH sides gets ONE panel on its middle
     plane (it shows from both sides); thicker walls / blocks get a panel on each exposed face, 3 units out.
  3. Face edges merge into straight segments (same line, same room, similar height band); each segment is tiled with
     the palette's models at scale 1 (spacing by the model width, yaw along the wall, widest model first, a narrower
     filler for the rest). Door slabs get their own panels (flag d:<targetname>) that vanish once the door is bought.
  4. Streaming units = rooms (the room the panel faces into); a room with more than --unit-max panels is split into
     512-unit chunks so no single unit can exceed the live cap.

Runtime (GSC, see GSC_TEMPLATE): one step per second, at most ONE action per 1.5 s, whole units only, hysteresis
(in at radius 300, out at radius + 500 after 10 s), live cap 120 props, builds stop at 700 map entities, a pressure
release above 760 and a yield to the collision layer (when a collision room near a player is waiting for space, the
farthest visual unit goes and builds pause 20 s). Status line: dvar geo_vis_<key>_st.
"""
import argparse
import collections
import json
import math
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_room_to_bo7_geo as geo  # noqa: E402  (read-only use: KRONOS, compile_check)

PROTO = os.path.dirname(HERE)
PROP_DIR = os.path.join(PROTO, "data", "prop_match")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
STAGING = os.path.join(bw_paths.staging(), "mods")
G = 32.0                 # occupancy grid (the importer's wall boxes sit on a 32 grid)
THIN_MAX = 64.0          # walls up to this thick, free on both sides: one panel on the middle plane
FACE_OUT = 3.0           # face panels stand this far out of the collision face
MIN_SEG = 48.0           # shorter exposed pieces (wall end caps, 32 posts) are not drawn
CHUNK = 512.0            # split size for rooms over --unit-max panels
BAND_TOL = 64.0          # neighbouring cells with bands this close merge into one segment

# Palettes: wall models (any height) in preference order; the planner takes the widest whose height fits the wall
# band (+24), and a narrower one as filler. Models must be loadable on the host (bo7_candidates_<host>.json) or in
# PROBE_OK (spawn proven by the geo probe on that host).
PALETTES = {
    # solid industrial look: metal roller door 149 x 124, corrugated sheet 48 x 96 (low walls / fillers)
    "metal": ["door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"],
    # "hologram walls": blue force-field plane 300 x 224 (4 tris), roller door + corrugated for low walls / fillers
    "holo": ["zm_forcefield_test_plane", "door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"],
    # Mustafar dark rock (these BLOCK the player while visible on Paradox: keep notsolid unless testing)
    "rock": ["me_rock_cave_wall_01_dark", "me_rock_cave_wall_corner_03_skirt", "me_corrugated_metal4x8"],
}
DOOR_MODELS = ["door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"]
PROBE_OK = {"zm_sat_mantis": {"me_rock_cave_wall_01_dark", "me_rock_cave_wall_bend_01_dark",
                              "me_rock_cave_wall_corner_01_dark", "me_rock_cave_wall_corner_02_dark",
                              "me_rock_cave_wall_corner_01_skirt", "me_rock_cave_wall_corner_02_skirt",
                              "me_rock_cave_wall_corner_03_skirt"}}


def key_of(proj):
    return proj["map"].replace("imp_", "", 1)


def mod_name(proj):
    return "blackwing_visual_" + key_of(proj)


# ------------------------------------------------------------------------------------------------ models
def load_models(host, names):
    allp = json.load(open(os.path.join(PROP_DIR, "bo7_props_all.json"), encoding="utf-8"))
    cp = os.path.join(PROP_DIR, "bo7_candidates_%s.json" % host)
    cand = set(json.load(open(cp, encoding="utf-8"))) if os.path.isfile(cp) else set()
    out = {}
    for n in names:
        v = allp.get(n)
        if not v:
            raise SystemExit("model %s is not in bo7_props_all.json" % n)
        ok = n in cand or n in PROBE_OK.get(host, set())
        if not ok:
            raise SystemExit("model %s is not loadable on %s (not in %s, not probe-proven)" % (n, host, cp))
        sx, sy, sz = v["size"]
        long_y = sy >= sx
        out[n] = {"name": n, "lo": v["lo"], "hi": v["hi"], "w": sy if long_y else sx, "t": sx if long_y else sy,
                  "h": sz, "long_y": long_y}
    return out


def pick(models, length, height):
    """the model for one piece: widest whose height fits (h <= band + 24), else the lowest one"""
    fit = [m for m in models if m["h"] <= height + 24] or [min(models, key=lambda m: m["h"])]
    return sorted(fit, key=lambda m: -m["w"])


def tile_segment(models, length, height, overlap=0.0):
    """[(model, start, width)] along a segment: widest-first pieces, then fillers; the last piece may overhang
    a little (at most a quarter of its width) rather than leave a gap. overlap (12-01, lookalike.py: 0.04) = share of
    each model's width that overlaps its neighbour (the pitch is width * (1 - overlap)): no light seams between panels."""
    fit = pick(models, length, height)
    out, pos = [], 0.0
    while length - pos > MIN_SEG * 0.5:
        rest = length - pos
        m = None
        for c in fit:                                   # widest that fits the rest (or overhangs <= 25%)
            if c["w"] <= rest + 0.25 * c["w"]:
                m = c
                break
        if m is None:
            m = fit[-1]                                 # narrowest; the overhang is unavoidable
            if out and rest < 0.2 * m["w"]:
                break                                   # a sliver: the previous piece already nearly covers it
        pitch = m["w"] * (1.0 - overlap)
        out.append((m, pos, pitch))
        pos += pitch
    if out and pos > length:                            # centre the run: share the overhang at both ends
        sh = (pos - length) / 2.0
        out = [(m, s - sh, w) for m, s, w in out]
    return out


def place(m, cx, cy, bottom, nx, ny):
    """origin + yaw so the model's footprint middle lands on (cx, cy), its thin axis along the normal, its bottom at
    bottom. -> (ox, oy, oz, yaw)"""
    yaw = math.degrees(math.atan2(ny, nx))              # local +x -> normal
    if not m["long_y"]:
        yaw -= 90.0                                     # long-x model: local +y -> normal
    yaw = (yaw + 360.0) % 360.0
    mx = (m["lo"][0] + m["hi"][0]) / 2.0
    my = (m["lo"][1] + m["hi"][1]) / 2.0
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return cx - (mx * c - my * s), cy - (mx * s + my * c), bottom - m["lo"][2], yaw


# ------------------------------------------------------------------------------------------------ planning
def plan(proj, host, palette="metal", rows=1, unit_max=60, overlap=0.0):
    names = list(dict.fromkeys(PALETTES[palette] + DOOR_MODELS))
    models = load_models(host, names)
    wall_models = [models[n] for n in PALETTES[palette]]
    door_models = [models[n] for n in DOOR_MODELS]
    rooms = {r["id"]: r for r in proj["rooms"]}
    by_level = collections.defaultdict(list)
    for r in proj["rooms"]:
        by_level[r.get("level", 0)].append(r)
    ax, ay, az = proj["anchor_bo3"]

    # 1. occupancy per level
    solid = {}                                          # (lvl, ix, iy) -> [room, z0, z1, door_tn or ""]
    for w in proj["walls"]:
        if w.get("purpose") not in ("wall", "block", "door", "platform"):
            continue
        r = rooms.get(w["room"])
        if r is None:
            continue
        lvl = r.get("level", 0)
        cx, cy, cz = w["center"]
        hx, hy, hz = w["half"]
        a = math.radians(w.get("yaw", 0) or 0)
        ex = abs(hx * math.cos(a)) + abs(hy * math.sin(a))
        ey = abs(hx * math.sin(a)) + abs(hy * math.cos(a))
        z0, z1 = w.get("band") or (cz - hz, cz + hz)
        door = w.get("targetname", "") if w.get("purpose") == "door" else ""
        for ix in range(int(math.floor((cx - ex) / G + 0.01)), int(math.ceil((cx + ex) / G - 0.01))):
            for iy in range(int(math.floor((cy - ey) / G + 0.01)), int(math.ceil((cy + ey) / G - 0.01))):
                k = (lvl, ix, iy)
                if k in solid:
                    s = solid[k]
                    s[1], s[2] = min(s[1], z0), max(s[2], z1)
                    if door and not s[3]:
                        s[3] = door
                else:
                    solid[k] = [w["room"], z0, z1, door]

    room_cache = {}

    def room_at(lvl, ix, iy):
        k = (lvl, ix, iy)
        if k not in room_cache:
            px, py = (ix + 0.5) * G, (iy + 0.5) * G
            room_cache[k] = next((r["id"] for r in by_level[lvl]
                                  if r["bounds"]["x0"] <= px <= r["bounds"]["x1"]
                                  and r["bounds"]["y0"] <= py <= r["bounds"]["y1"]), None)
        return room_cache[k]

    # 2. exposed edges. key -> list of (along_index, z0, z1)
    edges = collections.defaultdict(list)
    stats = collections.Counter()
    DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
    for (lvl, ix, iy), (room, z0, z1, door) in solid.items():
        for dx, dy in DIRS:
            nb = (lvl, ix + dx, iy + dy)
            if nb in solid:
                continue
            free_room = room_at(lvl, ix + dx, iy + dy)
            if door:
                # door slab: one panel on its middle plane, emitted from its +x / +y side only
                if (dx, dy) not in ((1, 0), (0, 1)):
                    continue
                k = 1
                while (lvl, ix - dx * k, iy - dy * k) in solid and solid[(lvl, ix - dx * k, iy - dy * k)][3] == door:
                    k += 1
                line = ((ix + 1) * G - k * G / 2.0) if dx else ((iy + 1) * G - k * G / 2.0)
                rr = free_room or room_at(lvl, ix - dx * k, iy - dy * k) or room
                edges[(lvl, "x" if dx else "y", round(line, 2), dx, dy, "c", rr, door)].append(
                    (iy if dx else ix, z0, z1))
                stats["door_edges"] += 1
                continue
            # thickness along the normal (solid, non-door cells behind this face)
            k = 1
            while (lvl, ix - dx * k, iy - dy * k) in solid and not solid[(lvl, ix - dx * k, iy - dy * k)][3]:
                k += 1
            far = (lvl, ix - dx * k, iy - dy * k)
            thin = k * G <= THIN_MAX and far not in solid
            if thin:
                if (dx, dy) not in ((1, 0), (0, 1)):
                    continue                            # the +x / +y face emits the shared middle panel
                other = room_at(lvl, far[1], far[2])
                rr = free_room or other
                if rr is None:
                    stats["void_edges"] += 1
                    continue
                face = (ix + 1) * G if dx else (iy + 1) * G
                line = face - k * G / 2.0
                edges[(lvl, "x" if dx else "y", round(line, 2), dx, dy, "c", rr, "")].append((iy if dx else ix, z0, z1))
                stats["thin_edges"] += 1
            else:
                if free_room is None:
                    stats["void_edges"] += 1
                    continue
                face = ((ix + 1) * G if dx > 0 else ix * G) if dx else ((iy + 1) * G if dy > 0 else iy * G)
                edges[(lvl, "x" if dx else "y", round(face, 2), dx, dy, "f", free_room, "")].append(
                    (iy if dx else ix, z0, z1))
                stats["face_edges"] += 1

    # 3. merge into segments + 4. tile
    panels = []
    seg_n = 0
    segs = {}                                           # 12-01: segment id -> geometry (lookalike.py score / per-segment choice)
    for (lvl, axis, line, dx, dy, mode, room, door), cells in edges.items():
        cells.sort()
        runs, cur = [], None
        for i, z0, z1 in cells:
            if cur and i == cur[1] + 1 and abs(z0 - cur[2]) <= BAND_TOL and abs(z1 - cur[3]) <= BAND_TOL:
                cur[1], cur[2], cur[3] = i, min(cur[2], z0), max(cur[3], z1)
            else:
                cur = [i, i, z0, z1]
                runs.append(cur)
        for i0, i1, z0, z1 in runs:
            seg_n += 1
            s0, s1 = i0 * G, (i1 + 1) * G
            length = s1 - s0
            if length < MIN_SEG:
                continue
            height = z1 - z0
            sid = "%d|%s|%g|%d|%d|%s|%s|%d" % (lvl, axis, line, dx, dy, room, door, i0)
            segs[sid] = {"room": room, "level": lvl, "axis": axis, "line": line, "n": [dx, dy], "s0": s0, "s1": s1,
                         "z0": z0, "z1": z1, "door": door, "mode": mode, "length": length}
            pieces = tile_segment(door_models if door else wall_models, length, height, 0.0 if door else overlap)
            nx, ny = float(dx), float(dy)
            for pi, (m, st, wd) in enumerate(pieces):
                along = s0 + st + wd / 2.0
                off = 0.0
                if mode == "f":
                    off = FACE_OUT + m["t"] / 2.0 + (0.75 if pi % 2 else 0.0)
                elif pi % 2:
                    off = 0.75                          # neighbours never share a plane (no z-fight on overlaps)
                if dx:
                    cx, cy = line + nx * off, along
                else:
                    cx, cy = along, line + ny * off
                nrows = max(1, min(rows, int(math.ceil((height - 16) / m["h"])))) if not door else 1
                for rw in range(nrows):
                    bottom = z0 + rw * m["h"]
                    ox, oy, oz, yaw = place(m, cx, cy, bottom, nx, ny)
                    panels.append({"model": m["name"], "room": room, "level": lvl, "pos": [ox, oy, oz], "yaw": yaw,
                                   "at": [cx, cy], "door": door, "w": wd, "seg": sid})
    # 5. units
    floor = {r["id"]: r["bounds"]["floor_z"] for r in proj["rooms"]}
    by_room = collections.defaultdict(list)
    for p in panels:
        by_room[p["room"]].append(p)
    units = []
    for rid in sorted(by_room, key=lambda r: (rooms[r].get("level", 0), r)):
        ps = by_room[rid]
        b = rooms[rid]["bounds"]
        groups = {(): ps}
        if len(ps) > unit_max:
            groups = collections.defaultdict(list)
            for p in ps:
                groups[(math.floor(p["at"][0] / CHUNK), math.floor(p["at"][1] / CHUNK))].append(p)
        for gk, gp in sorted(groups.items()):
            if gk:
                x0 = max(b["x0"], gk[0] * CHUNK); x1 = min(b["x1"], (gk[0] + 1) * CHUNK)
                y0 = max(b["y0"], gk[1] * CHUNK); y1 = min(b["y1"], (gk[1] + 1) * CHUNK)
                xs = [p["at"][0] for p in gp] + [x0, x1]
                ys = [p["at"][1] for p in gp] + [y0, y1]
                x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
                name = "%s_%d_%d" % (rid, gk[0], gk[1])
            else:
                xs = [p["at"][0] for p in gp] + [b["x0"], b["x1"]]
                ys = [p["at"][1] for p in gp] + [b["y0"], b["y1"]]
                x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
                name = rid
            units.append({"name": name, "room": rid, "cx": (x0 + x1) / 2 - ax, "cy": (y0 + y1) / 2 - ay,
                          "hx": (x1 - x0) / 2, "hy": (y1 - y0) / 2, "floor": floor[rid] - az, "panels": gp})
    return {"palette": palette, "models": models, "units": units, "panels": panels, "stats": stats,
            "segments": seg_n, "segs": segs, "anchor_bo3": [ax, ay, az]}


def report(proj, pl, cap=120):
    per_room = collections.Counter(p["room"] for p in pl["panels"])
    per_model = collections.Counter(p["model"] for p in pl["panels"])
    us = [len(u["panels"]) for u in pl["units"]]
    print("visible walls %s on host, palette %s: %d panels in %d rooms / %d streaming units (%d segments; edges %s)"
          % (proj["map"], pl["palette"], len(pl["panels"]), len(per_room), len(pl["units"]), pl["segments"],
             dict(pl["stats"])))
    print("  models: " + ", ".join("%s %d" % kv for kv in per_model.most_common()))
    if us:
        s = sorted(us)
        print("  per unit: median %d, p90 %d, max %d (live cap %d)" % (s[len(s) // 2], s[int(len(s) * 0.9)], s[-1], cap))
    print("  per room: " + ", ".join("%s %d" % kv for kv in sorted(per_room.items())))
    return per_room


# ------------------------------------------------------------------------------------------------ GSC
GSC_TEMPLATE = r'''// zm_blackwing_visual_@KEY@.gsc (GENERATED by blackwing_bo7_prototype/tools/visible_walls.py - do not hand edit)
// VISIBLE WALLS for the imported map @MAP@ (@TITLE@) on @HOST@: @NPANELS@ BO7 stand-in props (palette @PALETTE@)
// tiled along the exposed wall lines, in @NUNITS@ streaming units (rooms; big rooms split in 512 chunks).
// A separate pack next to blackwing_import_@KEY@ (the invisible collision tiles). It only READS that pack's level fields
// (gp_imp_@KEY@_base / _anchored / _rooms / _spawned / _trest / _open), never writes them.
// OFF unless dvar bw_vis_@KEY@ 1, or kronos\geo_vis_cfg\settings.json values.run = 1 (or values.@KEY@_run = 1).
// Kronos rules: no literal 0 (int("0") / float("0")), append-built arrays, level fields only.
// Dvars:
//   bw_vis_@KEY@_radius 300   a unit streams in when a player is this close to its rectangle (0 = inside the room)
//                             and out beyond radius + 500 after 10 s
//   bw_vis_@KEY@_cap 120      most visible props live
//   bw_vis_@KEY@_entstop 700  no builds when the map would pass this many entities; above entstop + 60 the
//                             farthest unit goes (pressure release) and builds pause 20 s
//   bw_vis_@KEY@_snap 1       panel bottoms follow the host navmesh ground (like the collision tiles)
//   bw_vis_@KEY@_solid 0      1 = keep the props' own collision (default: notsolid)
//   bw_vis_@KEY@_flip 0       180 = turn every panel round (if the faces show their back)
//   bw_vis_@KEY@_anchor "x y z"  override; default: the collision layer's anchor, else geo_imp_@KEY@_anchor, else @ANCHOR@
// Status: dvar geo_vis_@KEY@_st and kronos\geo_port_dbg\vis_@KEY@.json.
// Row: model|dx|dy|dz|yaw|door ; Unit: name|cx|cy|floor|first|count|hx|hy|room   (offsets from the BO3 anchor @ANCHOR3@)
#using scripts\common\utility;

autoexec bwv_@KEY@_autoexec()
{
    level thread bwv_@KEY@_main();
}

bwv_@KEY@_log(gate, msg)
{
    level.bwv_@KEY@_lgg = gate;
    level.bwv_@KEY@_lgm = msg;
    if (!isdefined(level.bwv_@KEY@_lg))
    {
        level.bwv_@KEY@_lg = [];
    }
    if (isdefined(level.bwv_@KEY@_lg[level.bwv_@KEY@_lgg]) && level.bwv_@KEY@_lg[level.bwv_@KEY@_lgg] == level.bwv_@KEY@_lgm)
    {
        return;
    }
    level.bwv_@KEY@_lg[level.bwv_@KEY@_lgg] = level.bwv_@KEY@_lgm;
    setdvar(@"geo_vis_@KEY@_dbg", "vis @KEY@ " + level.bwv_@KEY@_lgg + ": " + level.bwv_@KEY@_lgm);
    nengine_store_set("geo_port_dbg", "vis_@KEY@." + level.bwv_@KEY@_lgg, level.bwv_@KEY@_lgm);
    nengine_store_set("geo_port_dbg", "vis_@KEY@.last", level.bwv_@KEY@_lgg + ": " + level.bwv_@KEY@_lgm);
    if (!isdefined(level.bwv_@KEY@_lsave) || gettime() - level.bwv_@KEY@_lsave >= 5000)
    {
        level.bwv_@KEY@_lsave = gettime();
        nengine_store_save("geo_port_dbg", "vis_@KEY@");
    }
}

bwv_@KEY@_init()
{
    level.bwv_@KEY@_rows = [];
    level.bwv_@KEY@_units = [];
@APPENDS@
    level.bwv_@KEY@_live = [];
    level.bwv_@KEY@_ents = [];
    level.bwv_@KEY@_tload = [];
    level.bwv_@KEY@_trest = [];
    for (level.bwv_@KEY@_i = int("0"); level.bwv_@KEY@_i < level.bwv_@KEY@_units.size; level.bwv_@KEY@_i++)
    {
        level.bwv_@KEY@_live[level.bwv_@KEY@_i] = int("0");
        level.bwv_@KEY@_ents[level.bwv_@KEY@_i] = [];
        level.bwv_@KEY@_tload[level.bwv_@KEY@_i] = int("0");
        level.bwv_@KEY@_trest[level.bwv_@KEY@_i] = int("0");
    }
    level.bwv_@KEY@_anchored = int("0");
    level.bwv_@KEY@_nlive = int("0");
    level.bwv_@KEY@_failed = int("0");
    level.bwv_@KEY@_made = int("0");
    level.bwv_@KEY@_yields = int("0");
    level.bwv_@KEY@_evicts = int("0");
    level.bwv_@KEY@_lastact = int("0");
    level.bwv_@KEY@_cool = int("0");
    level.bwv_@KEY@_state = "init";
    level.bwv_@KEY@_ok = int("1");
}

bwv_@KEY@_append(src)
{
    level.bwv_@KEY@_src = src;
    for (level.bwv_@KEY@_k = int("0"); level.bwv_@KEY@_k < level.bwv_@KEY@_src.size; level.bwv_@KEY@_k++)
    {
        level.bwv_@KEY@_rows[level.bwv_@KEY@_rows.size] = level.bwv_@KEY@_src[level.bwv_@KEY@_k];
    }
}

bwv_@KEY@_append_units(src)
{
    level.bwv_@KEY@_src = src;
    for (level.bwv_@KEY@_k = int("0"); level.bwv_@KEY@_k < level.bwv_@KEY@_src.size; level.bwv_@KEY@_k++)
    {
        level.bwv_@KEY@_units[level.bwv_@KEY@_units.size] = level.bwv_@KEY@_src[level.bwv_@KEY@_k];
    }
}

bwv_@KEY@_gate()
{
    if (!isdefined(level.bwv_@KEY@_gt))
    {
        level.bwv_@KEY@_gt = int("0");
        level.bwv_@KEY@_file = int("0");
    }
    if (level.bwv_@KEY@_gt % 10 == int("0"))
    {
        level.bwv_@KEY@_file = int("0");
        nengine_store_load("geo_vis_cfg", "settings");
        level.bwv_@KEY@_v = nengine_store_get("geo_vis_cfg", "run");
        if (isdefined(level.bwv_@KEY@_v) && ("" + level.bwv_@KEY@_v) == "1")
        {
            level.bwv_@KEY@_file = int("1");
        }
        level.bwv_@KEY@_v = nengine_store_get("geo_vis_cfg", "@KEY@_run");
        if (isdefined(level.bwv_@KEY@_v) && ("" + level.bwv_@KEY@_v) == "1")
        {
            level.bwv_@KEY@_file = int("1");
        }
    }
    level.bwv_@KEY@_gt = level.bwv_@KEY@_gt + 1;
    level.bwv_@KEY@_want = getdvarint(@"bw_vis_@KEY@", int("0"));
    if (level.bwv_@KEY@_want != 1 && level.bwv_@KEY@_file == 1)
    {
        level.bwv_@KEY@_want = int("1");
    }
}

bwv_@KEY@_map_ok()
{
    level.bwv_@KEY@_mn = getdvar(@"mapname", "");
    if (!isdefined(level.bwv_@KEY@_mn))
    {
        level.bwv_@KEY@_mn = "";
    }
    level.bwv_@KEY@_ls = "";
    if (isdefined(level.script))
    {
        level.bwv_@KEY@_ls = "" + level.script;
    }
    level.bwv_@KEY@_mapok = int("0");
    if (level.bwv_@KEY@_mn == "@HOST@" || level.bwv_@KEY@_ls == "@HOST@" || getdvarint(@"bw_vis_@KEY@_anymap", int("0")) == 1)
    {
        level.bwv_@KEY@_mapok = int("1");
    }
}

bwv_@KEY@_main()
{
    level.bwv_@KEY@_wt = int("0");
    while (!isdefined(level.gamemodebundle) && level.bwv_@KEY@_wt < 400)
    {
        wait 0.05;
        level.bwv_@KEY@_wt = level.bwv_@KEY@_wt + 1;
    }
    bwv_@KEY@_init();
    bwv_@KEY@_log("init", "" + level.bwv_@KEY@_rows.size + " panel rows in " + level.bwv_@KEY@_units.size + " units");
    for (;;)
    {
        wait 1;
        if (!isdefined(level.bwv_@KEY@_ok) || !isdefined(level.bwv_@KEY@_rows) || !isdefined(level.bwv_@KEY@_live))
        {
            bwv_@KEY@_init();
            bwv_@KEY@_log("state", "level fields were wiped - re-made");
        }
        bwv_@KEY@_gate();
        if (level.bwv_@KEY@_want != 1)
        {
            if (level.bwv_@KEY@_nlive > int("0"))
            {
                bwv_@KEY@_clear_all();
            }
            level.bwv_@KEY@_anchored = int("0");
            level.bwv_@KEY@_state = "off";
            bwv_@KEY@_status();
            continue;
        }
        bwv_@KEY@_map_ok();
        if (level.bwv_@KEY@_mapok != 1)
        {
            level.bwv_@KEY@_state = "wrong map " + level.bwv_@KEY@_mn + " (needs @HOST@; bw_vis_@KEY@_anymap 1 overrides)";
            bwv_@KEY@_status();
            continue;
        }
        bwv_@KEY@_anchor();
        if (level.bwv_@KEY@_anchored != 1)
        {
            bwv_@KEY@_status();
            continue;
        }
        bwv_@KEY@_doors();
        bwv_@KEY@_stream();
        bwv_@KEY@_status();
    }
}

// anchor: dvar override, else the collision layer's anchor (so panels sit on its tiles; followed if it changes),
// else (after 30 s without one) geo_imp_@KEY@_anchor or the planned point @ANCHOR@.
bwv_@KEY@_anchor()
{
    level.bwv_@KEY@_a = getdvar(@"bw_vis_@KEY@_anchor", "");
    if (isdefined(level.bwv_@KEY@_a) && level.bwv_@KEY@_a != "")
    {
        level.bwv_@KEY@_af = strtok(level.bwv_@KEY@_a, " ");
        if (level.bwv_@KEY@_af.size >= 3)
        {
            bwv_@KEY@_set_base((float(level.bwv_@KEY@_af[int("0")]), float(level.bwv_@KEY@_af[1]), float(level.bwv_@KEY@_af[2])), "dvar");
            return;
        }
    }
    if (isdefined(level.gp_imp_@KEY@_anchored) && level.gp_imp_@KEY@_anchored == 1 && isdefined(level.gp_imp_@KEY@_base))
    {
        bwv_@KEY@_set_base(level.gp_imp_@KEY@_base, "collision layer");
        return;
    }
    if (level.bwv_@KEY@_anchored == 1)
    {
        return;
    }
    if (!isdefined(level.bwv_@KEY@_await))
    {
        level.bwv_@KEY@_await = int("0");
    }
    level.bwv_@KEY@_await = level.bwv_@KEY@_await + 1;
    if (level.bwv_@KEY@_await < 30)
    {
        level.bwv_@KEY@_state = "waiting for the collision layer's anchor " + level.bwv_@KEY@_await + " s of 30";
        return;
    }
    level.bwv_@KEY@_a = getdvar(@"geo_imp_@KEY@_anchor", "");
    if (!isdefined(level.bwv_@KEY@_a) || level.bwv_@KEY@_a == "")
    {
        level.bwv_@KEY@_a = "@ANCHOR@";
    }
    level.bwv_@KEY@_af = strtok(level.bwv_@KEY@_a, " ");
    if (level.bwv_@KEY@_af.size >= 3)
    {
        bwv_@KEY@_set_base((float(level.bwv_@KEY@_af[int("0")]), float(level.bwv_@KEY@_af[1]), float(level.bwv_@KEY@_af[2])), "planned");
    }
}

bwv_@KEY@_set_base(p, why)
{
    if (level.bwv_@KEY@_anchored == 1 && isdefined(level.bwv_@KEY@_base) && distance(level.bwv_@KEY@_base, p) < 1)
    {
        return;
    }
    if (level.bwv_@KEY@_nlive > int("0"))
    {
        bwv_@KEY@_clear_all();
        level.bwv_@KEY@_lastact = gettime();
    }
    level.bwv_@KEY@_base = p;
    level.bwv_@KEY@_anchored = int("1");
    bwv_@KEY@_log("anchor", why + " " + int(p[int("0")]) + " " + int(p[1]) + " " + int(p[2]));
}

// level.bwv_@KEY@_dx/dy/dz -> level.bwv_@KEY@_w (world point), the collision layer's layout yaw applied around the anchor
bwv_@KEY@_world()
{
    level.bwv_@KEY@_ry = float(getdvar(@"geo_imp_@KEY@_yaw", "0"));
    level.bwv_@KEY@_rc = cos(level.bwv_@KEY@_ry);
    level.bwv_@KEY@_rs = sin(level.bwv_@KEY@_ry);
    level.bwv_@KEY@_w = level.bwv_@KEY@_base + (level.bwv_@KEY@_dx * level.bwv_@KEY@_rc - level.bwv_@KEY@_dy * level.bwv_@KEY@_rs, level.bwv_@KEY@_dx * level.bwv_@KEY@_rs + level.bwv_@KEY@_dy * level.bwv_@KEY@_rc, level.bwv_@KEY@_dz);
}

// level.bwv_@KEY@_near = 2D distance from the nearest living player to the rectangle cx cy hx hy (layout frame)
bwv_@KEY@_rect_near(cx, cy, hx, hy)
{
    level.bwv_@KEY@_ry = float(getdvar(@"geo_imp_@KEY@_yaw", "0"));
    level.bwv_@KEY@_rc = cos(level.bwv_@KEY@_ry);
    level.bwv_@KEY@_rs = sin(level.bwv_@KEY@_ry);
    level.bwv_@KEY@_near = 999999999;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwv_@KEY@_pi = int("0"); level.bwv_@KEY@_pi < level.players.size; level.bwv_@KEY@_pi++)
    {
        if (!isdefined(level.players[level.bwv_@KEY@_pi]) || !isalive(level.players[level.bwv_@KEY@_pi]))
        {
            continue;
        }
        level.bwv_@KEY@_pv = level.players[level.bwv_@KEY@_pi].origin - level.bwv_@KEY@_base;
        level.bwv_@KEY@_lx = level.bwv_@KEY@_pv[int("0")] * level.bwv_@KEY@_rc + level.bwv_@KEY@_pv[1] * level.bwv_@KEY@_rs;
        level.bwv_@KEY@_ly = level.bwv_@KEY@_pv[1] * level.bwv_@KEY@_rc - level.bwv_@KEY@_pv[int("0")] * level.bwv_@KEY@_rs;
        level.bwv_@KEY@_ex = abs(level.bwv_@KEY@_lx - cx) - hx;
        level.bwv_@KEY@_ey = abs(level.bwv_@KEY@_ly - cy) - hy;
        if (level.bwv_@KEY@_ex < int("0"))
        {
            level.bwv_@KEY@_ex = int("0");
        }
        if (level.bwv_@KEY@_ey < int("0"))
        {
            level.bwv_@KEY@_ey = int("0");
        }
        level.bwv_@KEY@_d = distance2d((float("0"), float("0"), float("0")), (level.bwv_@KEY@_ex, level.bwv_@KEY@_ey, float("0")));
        if (level.bwv_@KEY@_d < level.bwv_@KEY@_near)
        {
            level.bwv_@KEY@_near = level.bwv_@KEY@_d;
        }
    }
}

// level.bwv_@KEY@_cneed = the largest tile count of a collision room that a player is near but that is not built yet
// (it is waiting for space). Read-only look at the collision pack's fields; 0 when that pack is not running.
bwv_@KEY@_coll_need()
{
    level.bwv_@KEY@_cneed = int("0");
    if (!isdefined(level.gp_imp_@KEY@_rooms) || !isdefined(level.gp_imp_@KEY@_spawned) || !isdefined(level.gp_imp_@KEY@_anchored) || level.gp_imp_@KEY@_anchored != 1)
    {
        return;
    }
    level.bwv_@KEY@_crad = getdvarint(@"geo_imp_@KEY@_radius", 600);
    if (level.bwv_@KEY@_crad < 128)
    {
        level.bwv_@KEY@_crad = 600;
    }
    for (level.bwv_@KEY@_ci = int("0"); level.bwv_@KEY@_ci < level.gp_imp_@KEY@_rooms.size; level.bwv_@KEY@_ci++)
    {
        if (!isdefined(level.gp_imp_@KEY@_spawned[level.bwv_@KEY@_ci]) || level.gp_imp_@KEY@_spawned[level.bwv_@KEY@_ci] != int("0"))
        {
            continue;
        }
        if (isdefined(level.gp_imp_@KEY@_trest) && isdefined(level.gp_imp_@KEY@_trest[level.bwv_@KEY@_ci]) && gettime() < level.gp_imp_@KEY@_trest[level.bwv_@KEY@_ci])
        {
            continue;
        }
        level.bwv_@KEY@_cf = strtok(level.gp_imp_@KEY@_rooms[level.bwv_@KEY@_ci], "|");
        if (level.bwv_@KEY@_cf.size < 8)
        {
            continue;
        }
        bwv_@KEY@_rect_near(float(level.bwv_@KEY@_cf[1]), float(level.bwv_@KEY@_cf[2]), float(level.bwv_@KEY@_cf[6]), float(level.bwv_@KEY@_cf[7]));
        if (level.bwv_@KEY@_near < level.bwv_@KEY@_crad && int(level.bwv_@KEY@_cf[5]) > level.bwv_@KEY@_cneed)
        {
            level.bwv_@KEY@_cneed = int(level.bwv_@KEY@_cf[5]);
        }
    }
}

// one step per second, AT MOST ONE ACTION per 1.5 s (11-29: churn at the entity cap crashed BO7 twice):
//  * whole units only; a unit stays at least 10 s and streams out only beyond radius + 500 (hysteresis);
//  * live props never pass bw_vis_@KEY@_cap (120); a build needs map entities + its props + the collision layer's
//    waiting room to stay under bw_vis_@KEY@_entstop (700);
//  * to make space only a unit OUTSIDE the radius may go (no ping-pong between two near units);
//  * collision first: a collision room near a player that cannot fit -> the farthest visual unit goes, builds pause 20 s;
//  * pressure: map entities above entstop + 60 -> the farthest visual unit goes, builds pause 20 s;
//  * a build that meets the limit anyway is removed again and that unit rests 30 s.
bwv_@KEY@_stream()
{
    level.bwv_@KEY@_rad = getdvarint(@"bw_vis_@KEY@_radius", 300);
    if (level.bwv_@KEY@_rad < int("0"))
    {
        level.bwv_@KEY@_rad = 300;
    }
    level.bwv_@KEY@_cap = getdvarint(@"bw_vis_@KEY@_cap", 120);
    if (level.bwv_@KEY@_cap < 1 || level.bwv_@KEY@_cap > 200)
    {
        level.bwv_@KEY@_cap = 120;
    }
    level.bwv_@KEY@_stop = getdvarint(@"bw_vis_@KEY@_entstop", 700);
    if (level.bwv_@KEY@_stop < 300 || level.bwv_@KEY@_stop > 780)
    {
        level.bwv_@KEY@_stop = 700;
    }
    if (gettime() - level.bwv_@KEY@_lastact < 1500)
    {
        return;
    }
    level.bwv_@KEY@_nents = getentarray().size;
    level.bwv_@KEY@_best = int("-1");
    level.bwv_@KEY@_bestd = 999999999;
    level.bwv_@KEY@_out = int("-1");
    level.bwv_@KEY@_outd = int("-1");
    level.bwv_@KEY@_far = int("-1");
    level.bwv_@KEY@_fard = int("-1");
    level.bwv_@KEY@_any = int("-1");
    level.bwv_@KEY@_anyd = int("-1");
    for (level.bwv_@KEY@_ui = int("0"); level.bwv_@KEY@_ui < level.bwv_@KEY@_units.size; level.bwv_@KEY@_ui++)
    {
        level.bwv_@KEY@_uf = strtok(level.bwv_@KEY@_units[level.bwv_@KEY@_ui], "|");
        bwv_@KEY@_rect_near(float(level.bwv_@KEY@_uf[1]), float(level.bwv_@KEY@_uf[2]), float(level.bwv_@KEY@_uf[6]), float(level.bwv_@KEY@_uf[7]));
        if (level.bwv_@KEY@_live[level.bwv_@KEY@_ui] != int("0"))
        {
            level.bwv_@KEY@_held = gettime() - level.bwv_@KEY@_tload[level.bwv_@KEY@_ui];
            if (level.bwv_@KEY@_near > level.bwv_@KEY@_anyd)
            {
                level.bwv_@KEY@_any = level.bwv_@KEY@_ui;
                level.bwv_@KEY@_anyd = level.bwv_@KEY@_near;
            }
            if (level.bwv_@KEY@_held >= 10000 && level.bwv_@KEY@_near > level.bwv_@KEY@_rad + 500 && level.bwv_@KEY@_near > level.bwv_@KEY@_outd)
            {
                level.bwv_@KEY@_out = level.bwv_@KEY@_ui;
                level.bwv_@KEY@_outd = level.bwv_@KEY@_near;
            }
            if (level.bwv_@KEY@_held >= 10000 && level.bwv_@KEY@_near > level.bwv_@KEY@_rad && level.bwv_@KEY@_near > level.bwv_@KEY@_fard)
            {
                level.bwv_@KEY@_far = level.bwv_@KEY@_ui;
                level.bwv_@KEY@_fard = level.bwv_@KEY@_near;
            }
            continue;
        }
        if (gettime() < level.bwv_@KEY@_trest[level.bwv_@KEY@_ui])
        {
            continue;
        }
        if (level.bwv_@KEY@_near <= level.bwv_@KEY@_rad && level.bwv_@KEY@_near < level.bwv_@KEY@_bestd)
        {
            level.bwv_@KEY@_best = level.bwv_@KEY@_ui;
            level.bwv_@KEY@_bestd = level.bwv_@KEY@_near;
        }
    }
    // pressure release
    if (level.bwv_@KEY@_nents > level.bwv_@KEY@_stop + 60 && level.bwv_@KEY@_any >= int("0"))
    {
        bwv_@KEY@_evict(level.bwv_@KEY@_any, "pressure: map entities " + level.bwv_@KEY@_nents + " over " + (level.bwv_@KEY@_stop + 60));
        level.bwv_@KEY@_cool = gettime() + 20000;
        return;
    }
    // collision first
    bwv_@KEY@_coll_need();
    level.bwv_@KEY@_cfree = getdvarint(@"geo_imp_@KEY@_cap", 820) - 80 - level.bwv_@KEY@_nents;
    if (level.bwv_@KEY@_cneed > int("0") && level.bwv_@KEY@_cneed > level.bwv_@KEY@_cfree && level.bwv_@KEY@_any >= int("0"))
    {
        level.bwv_@KEY@_yields = level.bwv_@KEY@_yields + 1;
        if (level.bwv_@KEY@_far >= int("0"))
        {
            level.bwv_@KEY@_any = level.bwv_@KEY@_far;
        }
        bwv_@KEY@_evict(level.bwv_@KEY@_any, "yield: a collision room needs " + level.bwv_@KEY@_cneed + ", " + level.bwv_@KEY@_cfree + " free under its work cap");
        level.bwv_@KEY@_cool = gettime() + 20000;
        return;
    }
    // 1. a unit the players left streams out
    if (level.bwv_@KEY@_out >= int("0"))
    {
        bwv_@KEY@_evict(level.bwv_@KEY@_out, "left behind");
        return;
    }
    if (gettime() < level.bwv_@KEY@_cool)
    {
        level.bwv_@KEY@_state = "builds paused " + int((level.bwv_@KEY@_cool - gettime()) / 1000) + " s";
        return;
    }
    if (level.bwv_@KEY@_best < int("0"))
    {
        level.bwv_@KEY@_state = "idle";
        return;
    }
    // 2. the nearest missing unit, only when ALL its props fit
    level.bwv_@KEY@_uf = strtok(level.bwv_@KEY@_units[level.bwv_@KEY@_best], "|");
    level.bwv_@KEY@_need = int(level.bwv_@KEY@_uf[5]);
    if (level.bwv_@KEY@_nlive + level.bwv_@KEY@_need > level.bwv_@KEY@_cap || level.bwv_@KEY@_nents + level.bwv_@KEY@_need + level.bwv_@KEY@_cneed > level.bwv_@KEY@_stop)
    {
        if (level.bwv_@KEY@_far >= int("0"))
        {
            bwv_@KEY@_evict(level.bwv_@KEY@_far, "make space for " + level.bwv_@KEY@_uf[int("0")]);
            return;
        }
        level.bwv_@KEY@_state = "waiting: " + level.bwv_@KEY@_uf[int("0")] + " needs " + level.bwv_@KEY@_need + " (live " + level.bwv_@KEY@_nlive + " of " + level.bwv_@KEY@_cap + ", map entities " + level.bwv_@KEY@_nents + " + collision " + level.bwv_@KEY@_cneed + " vs " + level.bwv_@KEY@_stop + ")";
        return;
    }
    level.bwv_@KEY@_ui = level.bwv_@KEY@_best;
    bwv_@KEY@_build();
    level.bwv_@KEY@_lastact = gettime();
}

bwv_@KEY@_evict(ui, why)
{
    level.bwv_@KEY@_ui = ui;
    level.bwv_@KEY@_uf = strtok(level.bwv_@KEY@_units[level.bwv_@KEY@_ui], "|");
    bwv_@KEY@_clear_unit();
    level.bwv_@KEY@_evicts = level.bwv_@KEY@_evicts + 1;
    level.bwv_@KEY@_lastact = gettime();
    bwv_@KEY@_log("evict", level.bwv_@KEY@_uf[int("0")] + " out (" + why + "); live " + level.bwv_@KEY@_nlive);
}

// builds every row of unit level.bwv_@KEY@_ui, 8 per frame
bwv_@KEY@_build()
{
    level.bwv_@KEY@_uf = strtok(level.bwv_@KEY@_units[level.bwv_@KEY@_ui], "|");
    level.bwv_@KEY@_r0 = int(level.bwv_@KEY@_uf[4]);
    level.bwv_@KEY@_rn = int(level.bwv_@KEY@_uf[5]);
    level.bwv_@KEY@_sfz = float(level.bwv_@KEY@_uf[3]);
    level.bwv_@KEY@_ents[level.bwv_@KEY@_ui] = [];
    level.bwv_@KEY@_live[level.bwv_@KEY@_ui] = int("1");
    level.bwv_@KEY@_tload[level.bwv_@KEY@_ui] = gettime();
    level.bwv_@KEY@_bmade = int("0");
    level.bwv_@KEY@_bfail = int("0");
    level.bwv_@KEY@_capped = int("0");
    for (level.bwv_@KEY@_j = int("0"); level.bwv_@KEY@_j < level.bwv_@KEY@_rn; level.bwv_@KEY@_j++)
    {
        if (getentarray().size >= level.bwv_@KEY@_stop + 20)
        {
            level.bwv_@KEY@_capped = int("1");
            break;
        }
        level.bwv_@KEY@_row = level.bwv_@KEY@_rows[level.bwv_@KEY@_r0 + level.bwv_@KEY@_j];
        bwv_@KEY@_spawn_row();
        if (level.bwv_@KEY@_j % 8 == 7)
        {
            wait 0.05;
        }
    }
    if (level.bwv_@KEY@_capped == 1)
    {
        bwv_@KEY@_clear_unit();
        level.bwv_@KEY@_trest[level.bwv_@KEY@_ui] = gettime() + 30000;
        bwv_@KEY@_log("build", level.bwv_@KEY@_uf[int("0")] + " met the entity limit while building (" + level.bwv_@KEY@_bmade + " of " + level.bwv_@KEY@_rn + "): removed again, rests 30 s");
        return;
    }
    bwv_@KEY@_log("build", level.bwv_@KEY@_uf[int("0")] + ": " + level.bwv_@KEY@_bmade + " of " + level.bwv_@KEY@_rn + " props, " + level.bwv_@KEY@_bfail + " failed; live " + level.bwv_@KEY@_nlive + ", map entities " + getentarray().size);
}

bwv_@KEY@_door_open(tn)
{
    level.bwv_@KEY@_isopen = int("0");
    if (tn == "-" || tn == "")
    {
        return;
    }
    level.bwv_@KEY@_dl = " " + getdvar(@"geo_imp_@KEY@_doors", "") + " ";
    if (isdefined(level.gp_imp_@KEY@_open))
    {
        level.bwv_@KEY@_dl = level.bwv_@KEY@_dl + level.gp_imp_@KEY@_open + " ";
    }
    if (issubstr(level.bwv_@KEY@_dl, " " + tn + " "))
    {
        level.bwv_@KEY@_isopen = int("1");
    }
}

bwv_@KEY@_spawn_row()
{
    level.bwv_@KEY@_f = strtok(level.bwv_@KEY@_row, "|");
    if (level.bwv_@KEY@_f.size < 6)
    {
        return;
    }
    bwv_@KEY@_door_open(level.bwv_@KEY@_f[5]);
    if (level.bwv_@KEY@_isopen == 1)
    {
        return;
    }
    level.bwv_@KEY@_dx = float(level.bwv_@KEY@_f[1]);
    level.bwv_@KEY@_dy = float(level.bwv_@KEY@_f[2]);
    level.bwv_@KEY@_dz = float(level.bwv_@KEY@_f[3]);
    bwv_@KEY@_world();
    // ground snap: bottom follows the host navmesh like the collision tiles (lowest of 3 samples when within 64 of the
    // highest, else highest - 64), keeping the planned height above the room floor
    if (getdvar(@"bw_vis_@KEY@_snap", "1") == "1")
    {
        level.bwv_@KEY@_gz = undefined;
        level.bwv_@KEY@_gzl = undefined;
        for (level.bwv_@KEY@_gk = int("0"); level.bwv_@KEY@_gk < 3; level.bwv_@KEY@_gk++)
        {
            level.bwv_@KEY@_go = (float("0"), float("0"), float("0"));
            if (level.bwv_@KEY@_gk == 1)
            {
                level.bwv_@KEY@_go = (float("48"), float("48"), float("0"));
            }
            else if (level.bwv_@KEY@_gk == 2)
            {
                level.bwv_@KEY@_go = (float("-48"), float("-48"), float("0"));
            }
            level.bwv_@KEY@_gnp = getclosestpointonnavmesh(level.bwv_@KEY@_w + level.bwv_@KEY@_go);
            if (isdefined(level.bwv_@KEY@_gnp) && distance2d(level.bwv_@KEY@_gnp, level.bwv_@KEY@_w) < 200)
            {
                if (!isdefined(level.bwv_@KEY@_gz) || level.bwv_@KEY@_gnp[2] > level.bwv_@KEY@_gz)
                {
                    level.bwv_@KEY@_gz = level.bwv_@KEY@_gnp[2];
                }
                if (!isdefined(level.bwv_@KEY@_gzl) || level.bwv_@KEY@_gnp[2] < level.bwv_@KEY@_gzl)
                {
                    level.bwv_@KEY@_gzl = level.bwv_@KEY@_gnp[2];
                }
            }
        }
        if (isdefined(level.bwv_@KEY@_gz))
        {
            if (isdefined(level.bwv_@KEY@_gzl) && level.bwv_@KEY@_gzl > level.bwv_@KEY@_gz - 64)
            {
                level.bwv_@KEY@_gz = level.bwv_@KEY@_gzl;
            }
            else
            {
                level.bwv_@KEY@_gz = level.bwv_@KEY@_gz - 64;
            }
            level.bwv_@KEY@_w = (level.bwv_@KEY@_w[int("0")], level.bwv_@KEY@_w[1], level.bwv_@KEY@_gz + level.bwv_@KEY@_dz - level.bwv_@KEY@_sfz);
        }
    }
    level.bwv_@KEY@_m = spawn("script_model", level.bwv_@KEY@_w);
    if (!isdefined(level.bwv_@KEY@_m))
    {
        level.bwv_@KEY@_bfail = level.bwv_@KEY@_bfail + 1;
        level.bwv_@KEY@_failed = level.bwv_@KEY@_failed + 1;
        return;
    }
    level.bwv_@KEY@_m setmodel(level.bwv_@KEY@_f[int("0")]);
    level.bwv_@KEY@_m.angles = (float("0"), float(level.bwv_@KEY@_f[4]) + level.bwv_@KEY@_ry + float(getdvar(@"bw_vis_@KEY@_flip", "0")), float("0"));
    if (getdvar(@"bw_vis_@KEY@_solid", "0") != "1")
    {
        level.bwv_@KEY@_m notsolid();
    }
    level.bwv_@KEY@_m.bwv_door = level.bwv_@KEY@_f[5];
    level.bwv_@KEY@_ents[level.bwv_@KEY@_ui][level.bwv_@KEY@_ents[level.bwv_@KEY@_ui].size] = level.bwv_@KEY@_m;
    level.bwv_@KEY@_bmade = level.bwv_@KEY@_bmade + 1;
    level.bwv_@KEY@_made = level.bwv_@KEY@_made + 1;
    level.bwv_@KEY@_nlive = level.bwv_@KEY@_nlive + 1;
}

bwv_@KEY@_clear_unit()
{
    level.bwv_@KEY@_list = level.bwv_@KEY@_ents[level.bwv_@KEY@_ui];
    for (level.bwv_@KEY@_j = int("0"); level.bwv_@KEY@_j < level.bwv_@KEY@_list.size; level.bwv_@KEY@_j++)
    {
        if (isdefined(level.bwv_@KEY@_list[level.bwv_@KEY@_j]))
        {
            level.bwv_@KEY@_list[level.bwv_@KEY@_j] delete();
            level.bwv_@KEY@_nlive = level.bwv_@KEY@_nlive - 1;
        }
        if (level.bwv_@KEY@_j % 16 == 15)
        {
            wait 0.05;
        }
    }
    level.bwv_@KEY@_ents[level.bwv_@KEY@_ui] = [];
    level.bwv_@KEY@_live[level.bwv_@KEY@_ui] = int("0");
}

bwv_@KEY@_clear_all()
{
    for (level.bwv_@KEY@_ui = int("0"); level.bwv_@KEY@_ui < level.bwv_@KEY@_units.size; level.bwv_@KEY@_ui++)
    {
        if (level.bwv_@KEY@_live[level.bwv_@KEY@_ui] != int("0"))
        {
            bwv_@KEY@_clear_unit();
        }
    }
    level.bwv_@KEY@_nlive = int("0");
}

// bought doors: their panels go (every 2 s)
bwv_@KEY@_doors()
{
    if (!isdefined(level.bwv_@KEY@_dt))
    {
        level.bwv_@KEY@_dt = int("0");
    }
    level.bwv_@KEY@_dt = level.bwv_@KEY@_dt + 1;
    if (level.bwv_@KEY@_dt % 2 != int("0"))
    {
        return;
    }
    for (level.bwv_@KEY@_di = int("0"); level.bwv_@KEY@_di < level.bwv_@KEY@_units.size; level.bwv_@KEY@_di++)
    {
        if (level.bwv_@KEY@_live[level.bwv_@KEY@_di] == int("0"))
        {
            continue;
        }
        level.bwv_@KEY@_dlist = level.bwv_@KEY@_ents[level.bwv_@KEY@_di];
        for (level.bwv_@KEY@_dj = int("0"); level.bwv_@KEY@_dj < level.bwv_@KEY@_dlist.size; level.bwv_@KEY@_dj++)
        {
            if (!isdefined(level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj]) || !isdefined(level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj].bwv_door) || level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj].bwv_door == "-")
            {
                continue;
            }
            bwv_@KEY@_door_open(level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj].bwv_door);
            if (level.bwv_@KEY@_isopen == 1)
            {
                bwv_@KEY@_log("door", level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj].bwv_door + " bought: its panels go");
                level.bwv_@KEY@_dlist[level.bwv_@KEY@_dj] delete();
                level.bwv_@KEY@_nlive = level.bwv_@KEY@_nlive - 1;
            }
        }
    }
}

// self-check line: dvar geo_vis_@KEY@_st (and the debug store), written only when it changes
bwv_@KEY@_status()
{
    level.bwv_@KEY@_nu = int("0");
    level.bwv_@KEY@_rl = " ";
    level.bwv_@KEY@_nr = int("0");
    for (level.bwv_@KEY@_si = int("0"); level.bwv_@KEY@_si < level.bwv_@KEY@_units.size; level.bwv_@KEY@_si++)
    {
        if (level.bwv_@KEY@_live[level.bwv_@KEY@_si] == int("0"))
        {
            continue;
        }
        level.bwv_@KEY@_nu = level.bwv_@KEY@_nu + 1;
        level.bwv_@KEY@_sf = strtok(level.bwv_@KEY@_units[level.bwv_@KEY@_si], "|");
        if (!issubstr(level.bwv_@KEY@_rl, " " + level.bwv_@KEY@_sf[8] + " "))
        {
            level.bwv_@KEY@_rl = level.bwv_@KEY@_rl + level.bwv_@KEY@_sf[8] + " ";
            level.bwv_@KEY@_nr = level.bwv_@KEY@_nr + 1;
        }
    }
    if (!isdefined(level.bwv_@KEY@_cap))
    {
        level.bwv_@KEY@_cap = 120;
    }
    level.bwv_@KEY@_st = "vis @KEY@: rooms shown " + level.bwv_@KEY@_nr + " (units " + level.bwv_@KEY@_nu + " of " + level.bwv_@KEY@_units.size + "), props live " + level.bwv_@KEY@_nlive + " of cap " + level.bwv_@KEY@_cap + ", failed spawns " + level.bwv_@KEY@_failed + ", made " + level.bwv_@KEY@_made + ", evictions " + level.bwv_@KEY@_evicts + " (yields " + level.bwv_@KEY@_yields + "), map entities " + getentarray().size + "; " + level.bwv_@KEY@_state + ";" + level.bwv_@KEY@_rl;
    if (isdefined(level.bwv_@KEY@_stlast) && level.bwv_@KEY@_stlast == level.bwv_@KEY@_st)
    {
        return;
    }
    level.bwv_@KEY@_stlast = level.bwv_@KEY@_st;
    setdvar(@"geo_vis_@KEY@_st", level.bwv_@KEY@_st);
    nengine_store_set("geo_port_dbg", "vis_@KEY@.st", level.bwv_@KEY@_st);
    if (!isdefined(level.bwv_@KEY@_ssave) || gettime() - level.bwv_@KEY@_ssave >= 10000)
    {
        level.bwv_@KEY@_ssave = gettime();
        nengine_store_save("geo_port_dbg", "vis_@KEY@");
    }
}
'''

ROWS_PER_FN = 120


def fmt(v):
    s = "%.1f" % v
    return "0.0" if s in ("-0.0",) else s


def gen_gsc(proj, host, pl):
    key = key_of(proj)
    ax, ay, az = pl["anchor_bo3"]
    rows, units = [], []
    for u in pl["units"]:
        first = len(rows)
        for p in u["panels"]:
            x, y, z = p["pos"]
            rows.append("%s|%s|%s|%s|%s|%s" % (p["model"], fmt(x - ax), fmt(y - ay), fmt(z - az), fmt(p["yaw"]),
                                               p["door"] or "-"))
        units.append("%s|%s|%s|%s|%d|%d|%s|%s|%s" % (u["name"], fmt(u["cx"]), fmt(u["cy"]), fmt(u["floor"]), first,
                                                    len(u["panels"]), fmt(u["hx"]), fmt(u["hy"]), u["room"]))
    fns, appends = [], []
    for i in range(0, len(rows), ROWS_PER_FN):
        n = i // ROWS_PER_FN + 1
        body = "\n".join('    r[r.size] = "%s";' % r for r in rows[i:i + ROWS_PER_FN])
        fns.append("bwv_%s_rows_%d()\n{\n    r = [];\n%s\n    return r;\n}\n" % (key, n, body))
        appends.append("    bwv_%s_append(bwv_%s_rows_%d());" % (key, key, n))
    for i in range(0, len(units), ROWS_PER_FN):
        n = i // ROWS_PER_FN + 1
        body = "\n".join('    r[r.size] = "%s";' % r for r in units[i:i + ROWS_PER_FN])
        fns.append("bwv_%s_unitrows_%d()\n{\n    r = [];\n%s\n    return r;\n}\n" % (key, n, body))
        appends.append("    bwv_%s_append_units(bwv_%s_unitrows_%d());" % (key, key, n))
    a7 = proj["anchor_bo7"]
    rep = {"@KEY@": key, "@MAP@": proj["map"], "@TITLE@": proj.get("title", ""), "@HOST@": host,
           "@NPANELS@": str(len(rows)), "@PALETTE@": pl["palette"], "@NUNITS@": str(len(units)),
           "@ANCHOR@": "%g %g %g" % tuple(a7), "@ANCHOR3@": "%g %g %g" % (ax, ay, az), "@APPENDS@": "\n".join(appends)}
    g = GSC_TEMPLATE
    for k, v in rep.items():
        g = g.replace(k, v)
    return g + "\n" + "\n".join(fns)


def literal_zero_check(gsc):
    """Kronos rule: no literal integer 0 outside strings / comments (it compiles to GetZero = undefined)."""
    import re
    code = re.sub(r"//[^\n]*", "", gsc)
    code = re.sub(r'"[^"\n]*"', '""', code)
    return re.findall(r"(?<![\w.])0(?![\w.])", code)


# ------------------------------------------------------------------------------------------------ commands
def build(proj, host, palette, rows, mod_dir, no_compile, unit_max):
    pl = plan(proj, host, palette, rows, unit_max)
    report(proj, pl)
    gsc = gen_gsc(proj, host, pl)
    z = literal_zero_check(gsc)
    if z:
        raise SystemExit("literal 0 in the generated GSC (%d)" % len(z))
    mod = mod_dir or os.path.join(STAGING, mod_name(proj))
    os.makedirs(os.path.join(mod, "scripts"), exist_ok=True)
    gp = os.path.join(mod, "scripts", "zm_blackwing_visual_%s.gsc" % key_of(proj))
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gsc)
    key = key_of(proj)
    with open(os.path.join(mod, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Imported Map Visible Walls: %s" % proj.get("title", key), "author": "Blackwing Station",
                   "version": "0.1", "type": "script",
                   "description": "Visible stand-in walls (tools/visible_walls.py, palette %s) for blackwing_import_%s on %s. "
                                  "OFF unless dvar bw_vis_%s 1 or kronos/geo_vis_cfg/settings.json values.run = 1."
                                  % (palette, key, host, key)}, f, indent=4)
    pj = os.path.join(PROTO, "data", "maps", proj["map"] + "_visual_plan.json")   # not in the mod: Kronos mods hold scripts / lua / images only
    with open(pj, "w", encoding="utf-8") as f:
        json.dump({"project": proj["map"], "host": host, "palette": palette, "panels": len(pl["panels"]),
                   "units": [{k: v for k, v in u.items() if k != "panels"} | {"count": len(u["panels"])}
                             for u in pl["units"]],
                   "per_model": collections.Counter(p["model"] for p in pl["panels"])}, f, indent=1)
    print("mod   %s\n  gsc %s (%d bytes)" % (mod, gp, os.path.getsize(gp)))
    ok = True
    if not no_compile:
        ok = geo.compile_check(gp) is not False
    print("BUILD %s" % ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def switch(proj, cmd):
    key = key_of(proj)
    stage = os.path.join(STAGING, mod_name(proj))
    live = os.path.join(geo.KRONOS, "mods", mod_name(proj))
    sp = os.path.join(geo.KRONOS, "geo_vis_cfg", "settings.json")
    if cmd in ("on", "off"):
        if cmd == "on":
            if not os.path.isdir(stage):
                print("build the pack first")
                return 1
            if os.path.isdir(live):
                shutil.rmtree(live)
            shutil.copytree(stage, live)
            print("installed %s (+1 GSC script: Kronos links 64 per match)" % live)
        elif os.path.isdir(live):
            shutil.rmtree(live)
            print("parked: removed %s (staging copy kept)" % live)
        try:
            s = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            s = {"dvars": {}, "values": {}, "version": 1}
        s.setdefault("values", {})
        s["values"]["run"] = 1 if cmd == "on" else 0
        s["values"][key + "_run"] = 1 if cmd == "on" else 0
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(s, f, indent=4)
    inst = os.path.isdir(live)
    print("%s visible walls: %s" % (key, "installed in mods" if inst else "parked in staging" if os.path.isdir(stage)
                                    else "not built"))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "stats", "switch"])
    ap.add_argument("project")
    ap.add_argument("state", nargs="?", default="status", help="switch: on | off | status")
    ap.add_argument("--host", help="BO7 host map (default: the project's bo7map)")
    ap.add_argument("--palette", default="metal", choices=sorted(PALETTES))
    ap.add_argument("--rows", type=int, default=1, help="stacked rows of panels on tall walls (default 1)")
    ap.add_argument("--unit-max", type=int, default=60, help="split rooms with more panels into 512 chunks")
    ap.add_argument("--mod-dir")
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args()
    proj = json.load(open(a.project, encoding="utf-8"))
    host = a.host or proj["bo7map"]
    if host != proj["bo7map"]:
        print("warning: project host is %s, building for %s" % (proj["bo7map"], host))
    if a.cmd == "stats":
        for pal in ([a.palette] if a.palette else sorted(PALETTES)):
            report(proj, plan(proj, host, pal, a.rows, a.unit_max))
        return 0
    if a.cmd == "build":
        return build(proj, host, a.palette, a.rows, a.mod_dir, a.no_compile, a.unit_max)
    return switch(proj, a.state)


if __name__ == "__main__":
    sys.exit(main())
