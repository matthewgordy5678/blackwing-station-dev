"""make_startroom.py - STARTING ROOM packs (main pc helper, 11-30).

Owner idea: "get the starting room on each map and then put it in the starting room game mode." BO7's Starting Room
mode (Select Match > ADDITIONAL MODES, gametype zm_rb_startroom_sat) keeps the players in the host map's start area.
This tool cuts OUR map's start room (+ the rooms behind its first doors, under a tile / size cap) out of an imported
Map Maker project and puts it on each host's start area. One bundled GSC holds every (map, host) start room; a small
separate hook script switches the right one on when the match is Starting Room.

Read-only use of map_maker_core (derive_plan for tile counts, fit_score / host_background / dead_cells for the anchor
search); the packs are built with the importer's own CLI (tools\\map_import.py build). Nothing here edits the shared
tools or the loader template.

    py -3.12 tools\\startroom\\make_startroom.py projects     start-room projects (data\\maps\\imp_<map>_start*.json)
    py -3.12 tools\\startroom\\make_startroom.py build        + importer builds (scratch) + the bundle + the mode hook
    py -3.12 tools\\startroom\\make_startroom.py hook         only the mode hook pack
    options: --maps blackwing,mustafar,harvest,giant  --hosts firefly,ruby,locust,hornet  --tiles 150  --half 1000
             --no-compile

12-01 round 2 (Mustafar): anchors scored for FLAT OPEN ground (MAPS flat_tol; houses = no navmesh), quarter turns
(each variant sets dvar geo_imp_startroom_yaw), per-host anchor_r, Paradox Junction back as a host (open ground north
of the Cul-de-sac, outside the dead zone), MAPS mood (map_mood preset in the merged loader) and clear_host (plain host
script_models inside the cut hidden at match start; dvar bw_clear_host 0 = show again; status bw_clear_host_st).
Build with --hosts locust,mantis for Mustafar (mantis is not in DEFAULT_HOSTS).

Output (STAGING only, never kronos\\mods):
    D:\\zm_bo7_staging\\mods\\blackwing_startroom\\scripts\\zm_blackwing_startroom_rooms.gsc   (all start rooms, 1 script)
    D:\\zm_bo7_staging\\mods\\blackwing_startroom_mode\\scripts\\zm_blackwing_startroom_mode.gsc (mode hook, 1 script)
    D:\\zm_bo7_staging\\startroom_work\\<key>\\  per-pack importer builds (inputs of the bundle)
    data\\maps\\startroom_report.json
"""
import argparse
import copy
import json
import math
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROTO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import map_maker_core as M  # noqa: E402  (read-only helpers)
import map_remove_hide as RH  # noqa: E402  (12-01 shared Remove / Hide step)
from bo7_native import modular_room_adapter as MRA  # noqa: E402

MAPS_DIR = os.path.join(PROTO, "data", "maps")
PY = sys.executable
STAGING = r"D:\zm_bo7_staging\mods"
WORK = r"D:\zm_bo7_staging\startroom_work"
BUNDLE_MOD = os.path.join(STAGING, "blackwing_startroom")
HOOK_MOD = os.path.join(STAGING, "blackwing_startroom_mode")
BUNDLE_NAME = "zm_blackwing_startroom_rooms"
HOOK_NAME = "zm_blackwing_startroom_mode"

# our maps: pick name (bw_startroom_pick value) -> source project (level-fit projects: their _plan.json tile counts
# match the room ids)
# 12-01 per-map options (all optional; a CLI --half / --yaws given explicitly wins):
#   half   rooms inside this box round the start spawn (default HALF)
#   yaws   layout turns tried by place() (default [0]: the 11-30 behaviour). NOTE 12-01: the importer loader does
#          not bake proj["yaw"] (only the runtime dvar geo_imp_startroom_yaw turns a layout), so a non-zero yaw
#          needs that dvar set by the mode hook first - keep [0] until then
#   hosts  only these hosts for this map (default: every --hosts host)
#   bo3    data\maps\<file>: BO3 truth from the real .map (player spawns, start-zone zombie spawns, door / box prices),
#          see apply_bo3()
#   dist_w place() distance penalty weight (default 0.0003; small = navmesh fit first)   anchor_r search radius
#   zsp    zombie spawns per room added by tools\spawn_placer.py on the HOST navmesh after placement (0 = off)
MAPS = {
    "blackwing": {"src": "imp_blackwing_lf", "title": "Blackwing Station", "start": "Arrival Bay"},
    # 12-01 (mustafar start room = BO3): the whole BO3 start_zone (landing pad r04-r10, its east strip r12-r14, the ramp
    # r07 / r11 / r15) needs half 1800; Totenreich only (the one host whose tile + entity budget fits all 12 rooms)
    # 12-01 round 2 (in game: Totenreich's village houses stood inside the round-1 room): the anchor search now scores
    # FLAT OPEN ground (flat_tol 48: host navmesh within 48 of each room floor; houses = no navmesh, slopes / steps =
    # off by > 48), every quarter turn (the merged loader now sets geo_imp_startroom_yaw per variant), and Paradox
    # Junction (mantis) is a host again: its open ground north of the Cul-de-sac is outside the host dead zone
    # (anchor_r per host). mood = map_mood preset run by the merged loader for this map's variants (lava glow: the
    # lighting bank only exists on mantis; elsewhere only the sun tint).
    "mustafar": {"src": "imp_mustafar_m_lf", "title": "Mustafar", "start": "landing pad", "half": 1800.0,
                 "yaws": [0, 90, 180, 270],
                 "hosts": ["locust", "mantis"], "bo3": "startroom_bo3_mustafar.json", "zsp": 2,
                 "dist_w": 0.00002, "flat_tol": 48.0, "anchor_r": {"locust": 2000.0, "mantis": 3000.0},
                 "mood": "mustafar_lava_glow", "clear_host": True,
                 # 12-01 claude-sr-bounds (owner: "remove some of the map stuff"): plain host script_models hidden in
                 # the cut's rooms rectangle + this margin (was CLEAR_MARGIN 256): Paradox's crates / junk / vehicles
                 # round the pad; the gameplay blocklist (CLEAR_BLOCK) still keeps box / PaP / perks / wall-buys / doors
                 "clear_margin": 1200.0,
                 # 12-01 PAD RAISE (owner 16:30 on Paradox: "where the landing platform"): the look-alike profile
                 # (data\lookalike\imp_mustafar_start_zm_sat_mantis_profile.json "pad") now lays one raised slab, top =
                 # highest host ground + 16 (tiles 16-49 over the lowest navmesh sample, median ~29). Tiles, look-alike
                 # pieces, player / zombie spawns all snap to the LIVE host navmesh (anchor z cancels out), so a plain
                 # anchor lift moves nothing visible but would float the machines; only the anchor-relative rows need it:
                 # pad_lift -> level.gp_imp_startroom_floorlift (machines: ground snap + this, map_import) and
                 # level.gp_imp_startroom_padz (the ambience fx height, map_mood) for that variant.
                 "pad_lift": {"mantis": 28.0},
                 # 12-01 claude-mus-gameplay: BO3 GAMEPLAY per host variant, run by the mode hook (gen_hook bw_sr_gp):
                 #   pts   every player's Essence set to this once at the match start (BO3: 500)
                 #   r1h   round-1 zombies' health capped to this (BO3 round 1 = 150; only lowers)
                 #   swz   Star Wars zombie looks on for this match (bw_sw_zombies 1), class weights "id:pct,..." (the
                 #         other looks 0) written into zm_blackwing_enemies.gsc level.bw_swz_cw once its table is built
                 #   hud   dvar bw_sr_hud (the HUD theme itself: mods/mustafar_hud Lua, by the lobby handoff bwsr=)
                 #   nooob 1 = 12-01 claude-sr-bounds: BO7's Starting Room confines players to the HOST start room
                 #         (out-of-bounds: red chromatic screen, then put back; log "put back by the host" 10/17/23 s);
                 #         our pad is ~1421 from the Cul-de-sac, so every live player gets out-of-bounds immunity
                 #         (outofbounds::enableoobimmunity, the call BO7 World Builder's "nooob" map rule uses)
                 "gameplay": {"mantis": {"pts": 500, "r1h": 150, "swz": "trooper_white:30,trooper_heavy:15,droid:25",
                                         "hud": "MUSTAFAR", "nooob": 1, "bound": [-1184, 1184, -1440, 1440]}}},
    "harvest": {"src": "imp_harvest_lf", "title": "Harvest Feast", "start": "village square"},
    "giant": {"src": "imp_giant_fb_lf", "title": "The Giant", "start": "teleporter courtyard"},
}
# BO7 hosts that run Starting Room. Rex Infernus (scarab) has no player-blocking class (excluded everywhere); Paradox
# Junction (mantis) has its start area INSIDE the host dead zone (host_deadzones.json: walls do not block there).
HOSTS = {
    "firefly": ("zm_sat_firefly", "Ashes of the Damned"),
    "ruby": ("zm_sat_ruby", "Astra Malorum"),
    "locust": ("zm_sat_locust", "Totenreich"),
    "hornet": ("zm_sat_hornet", "Kowakujo"),
    "mantis": ("zm_sat_mantis", "Paradox Junction"),
}
DEFAULT_HOSTS = ["firefly", "ruby", "locust", "hornet"]
EXCLUDED = {"scarab": "Rex Infernus: no player-blocking brush class (excluded by the importer too)"}

TILE_CAP = 200          # start room + its first door rooms, all loaded at once (players stay in the start area); the real cap is
                        # min(this, 820 - 120 - host entities - machine models - 10)
HALF = 1000.0           # rooms must sit in a ~2000 x 2000 box round our start spawn (room centre inside HALF + 100)
DEPTH = 3               # doors deep from the start zone
ANCHOR_R = 1400.0       # host anchor search radius round the host start (player spawn)
CAP, WORK_MARGIN = 820, 120
FENCE_T = 48.0          # half thickness of a cut fence (3 cells, like --wall-cells 3)


def log(*a):
    print(*a, flush=True)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(obj, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


# ===================================================================================================== host start areas
def host_start(h):
    """the host's player start: the geo probe's nav_origin (where the host stood when the probe armed, 7.5 s into a
    Standard match = the spawn structs of the start zone). Starting Room uses the same start zone."""
    v = M.probe_values(HOSTS[h][0])
    o = [float(t) for t in str(v.get("nav_origin", "")).split()][:3]
    if len(o) != 3:
        raise SystemExit("no nav_origin in the %s probe" % h)
    ents = v.get("entities")
    try:
        ents = int(ents)
        if ents > 650:
            ents = 520      # same rule as map_import.set_host (probe run with other packs live)
    except (TypeError, ValueError):
        ents = 500
    try:                    # 12-01: the in-game measured base wins when higher (data\maps\host_measured.json)
        hm = load(os.path.join(MAPS_DIR, "host_measured.json")).get("hosts", {}).get(HOSTS[h][0], {})
        ents = max(ents, int(hm.get("base", 0)))
    except (OSError, ValueError, TypeError):
        pass
    return o, ents


# ===================================================================================================== room graph
def rect_dist(b, x, y):
    return math.hypot(max(b["x0"] - x, 0, x - b["x1"]), max(b["y0"] - y, 0, y - b["y1"]))


def zone_depths(proj, start_zone):
    rooms = {r["id"]: r for r in proj["rooms"]}
    adj = {}
    for d in proj["doors"]:
        zs = {d.get("zone_a", ""), d.get("zone_b", "")} | {rooms[o]["zone"] for o in d.get("opens", []) if o in rooms}
        zs.discard("")
        for a in zs:
            for b in zs:
                if a != b:
                    adj.setdefault(a, set()).add(b)
    depth = {start_zone: 0}
    q = [start_zone]
    while q:
        z = q.pop(0)
        for n in sorted(adj.get(z, ())):
            if n not in depth:
                depth[n] = depth[z] + 1
                q.append(n)
    return depth


def candidates(src, half=HALF, depth_max=DEPTH):
    """rooms in door order (start zone first), nearest first inside a zone; same level as the start; inside the box"""
    sp = src["player_spawns"][0]
    rooms = {r["id"]: r for r in src["rooms"]}
    sr = rooms.get(sp["room"]) or rooms[M.nearest_room(src["rooms"], sp["pos"][0], sp["pos"][1])]
    lvl = sr.get("level", 0)
    depth = zone_depths(src, sr["zone"])
    x, y = sp["pos"][0], sp["pos"][1]
    out = []
    for r in src["rooms"]:
        if r.get("level", 0) != lvl or r["zone"] not in depth or depth[r["zone"]] > depth_max:
            continue
        b = r["bounds"]
        if abs(b["floor_z"] - sr["bounds"]["floor_z"]) > 160:
            continue
        cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
        if r["id"] != sr["id"] and (abs(cx - x) > half + 100 or abs(cy - y) > half + 100):
            continue
        out.append((depth[r["zone"]], rect_dist(b, x, y), r["id"]))
    out.sort()
    return sr, [c[2] for c in out], depth


# ===================================================================================================== the cut
def inside(b, x, y, pad=0.0):
    return b["x0"] - pad <= x <= b["x1"] + pad and b["y0"] - pad <= y <= b["y1"] + pad


def box_rect(w):
    c, h = w["center"], w["half"]
    return c[0] - h[0], c[1] - h[1], c[0] + h[0], c[1] + h[1]


def rect_hits(rect, b, pad=0.0):
    x0, y0, x1, y1 = rect
    return x0 < b["x1"] + pad and x1 > b["x0"] - pad and y0 < b["y1"] + pad and y1 > b["y0"] - pad


def door_sides(d, rooms):
    """the rooms just in front of and behind a door trigger (thin axis = the door normal)"""
    c, h = d["trigger"]["center"], d["trigger"]["half"]
    ax = 0 if h[0] <= h[1] else 1
    off = h[ax] + 48.0
    out = []
    for s in (-1, 1):
        p = [c[0], c[1]]
        p[ax] += s * off
        hit = None
        for r in rooms:
            if inside(r["bounds"], p[0], p[1]):
                hit = r["id"]
                break
        out.append(hit)
    return out


def cut(src, keep_ids, key, title, host, host_title, base_ents, keep_props):
    """a new project with only the kept rooms: outward doors sealed (slab -> wall), boundary walls of dropped rooms kept
    (clipped), fences where the floor ran on into a dropped room, machines / spawns inside, no pads"""
    keep = set(keep_ids)
    rooms_all = src["rooms"]
    kr = [copy.deepcopy(r) for r in rooms_all if r["id"] in keep]
    kb = [r["bounds"] for r in kr]
    lo_z = min(b["floor_z"] for b in kb)
    hi_z = max(b["floor_z"] for b in kb)
    bx0 = min(b["x0"] for b in kb) - 160
    by0 = min(b["y0"] for b in kb) - 160
    bx1 = max(b["x1"] for b in kb) + 160
    by1 = max(b["y1"] for b in kb) + 160

    def zband_ok(band):
        return band[0] < hi_z + 200 and band[1] > lo_z + 16

    def nearest_kept(x, y):
        return M.nearest_room(kr, x, y)

    # doors: keep the ones with kept rooms on both sides; seal the ones between a kept and a dropped room
    doors, sealed, dropped_doors = [], [], []
    for d in src["doors"]:
        a, b = door_sides(d, rooms_all)
        ins = [s in keep for s in (a, b)]
        c = d["trigger"]["center"]
        near = any(inside(r["bounds"], c[0], c[1], 64) for r in kr)
        if all(ins):
            nd = copy.deepcopy(d)
            nd["opens"] = [o for o in nd.get("opens", []) if o in keep] or [a if a in keep else b]
            doors.append(nd)
        elif any(ins) or near:
            sealed.append(d["id"])
        else:
            dropped_doors.append(d["id"])
    keep_door = {d["id"] for d in doors}
    seal = set(sealed)

    walls = []
    for w in src["walls"]:
        if not zband_ok(w.get("band", [lo_z, lo_z + 256])):
            continue
        r = box_rect(w)
        mine = w["room"] in keep
        touches = any(rect_hits(r, b, 8.0) for b in kb)
        if not (mine or touches):
            continue
        if w["purpose"] == "door":
            tn = w.get("targetname", "")
            if tn in keep_door:
                pass
            elif tn in seal or touches:
                w = dict(w, purpose="wall", targetname="", sealed_from=tn)
            else:
                continue
        nw = copy.deepcopy(w)
        # clip to the kept area (+160): a long wall of a dropped room only matters where it borders a kept room
        x0, y0, x1, y1 = r
        cx0, cy0, cx1, cy1 = max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1)
        if cx1 - cx0 < 8 or cy1 - cy0 < 8:
            continue
        if (cx0, cy0, cx1, cy1) != (x0, y0, x1, y1) and abs(w.get("yaw", 0)) < 0.01:
            nw["center"] = [(cx0 + cx1) / 2.0, (cy0 + cy1) / 2.0, w["center"][2]]
            nw["half"] = [(cx1 - cx0) / 2.0, (cy1 - cy0) / 2.0, w["half"][2]]
            nw["clipped"] = True
        if nw["room"] not in keep:
            nw["room"] = nearest_kept(nw["center"][0], nw["center"][1])
        walls.append(nw)

    # fences: kept room edges that run on into a dropped room's floor with no wall over them
    fences = []
    other = [r for r in rooms_all if r["id"] not in keep and r.get("level", 0) == kr[0].get("level", 0)]

    def covered(px, py, fz):
        for w in walls:
            band = w.get("band", [fz - 8, fz + 256])
            if band[0] > fz + 60 or band[1] < fz + 40:
                continue
            x0, y0, x1, y1 = box_rect(w)
            if x0 - 12 <= px <= x1 + 12 and y0 - 12 <= py <= y1 + 12:
                return True
        return False

    for r in kr:
        b = r["bounds"]
        fz = b["floor_z"]
        for o in other:
            ob = o["bounds"]
            if abs(ob["floor_z"] - fz) > 64:
                continue
            edges = []
            if abs(b["x1"] - ob["x0"]) <= 33:
                edges.append((0, b["x1"], max(b["y0"], ob["y0"]), min(b["y1"], ob["y1"]), +1))
            if abs(b["x0"] - ob["x1"]) <= 33:
                edges.append((0, b["x0"], max(b["y0"], ob["y0"]), min(b["y1"], ob["y1"]), -1))
            if abs(b["y1"] - ob["y0"]) <= 33:
                edges.append((1, b["y1"], max(b["x0"], ob["x0"]), min(b["x1"], ob["x1"]), +1))
            if abs(b["y0"] - ob["y1"]) <= 33:
                edges.append((1, b["y0"], max(b["x0"], ob["x0"]), min(b["x1"], ob["x1"]), -1))
            for ax, e, s0, s1, out in edges:
                if s1 - s0 < 64:
                    continue
                run, t = [], s0 + 16
                while t < s1:
                    px, py = (e + out * 20, t) if ax == 0 else (t, e + out * 20)
                    run.append((t, covered(px, py, fz)))
                    t += 32
                seg = None
                segs = []
                for t, cov in run + [(s1 + 16, True)]:
                    if not cov and seg is None:
                        seg = t - 16
                    elif cov and seg is not None:
                        segs.append((seg, t - 16))
                        seg = None
                for a0, a1 in segs:
                    if a1 - a0 < 64:
                        continue
                    mid = e + out * FENCE_T
                    if ax == 0:
                        c = [mid, (a0 + a1) / 2.0, fz + 124.0]
                        h = [FENCE_T, (a1 - a0) / 2.0, 132.0]
                        fs = [0, -out]
                    else:
                        c = [(a0 + a1) / 2.0, mid, fz + 124.0]
                        h = [(a1 - a0) / 2.0, FENCE_T, 132.0]
                        fs = [1, -out]
                    fences.append({"id": "sr_fence%d" % (len(fences) + 1), "room": r["id"], "purpose": "wall",
                                   "targetname": "", "center": c, "half": h, "yaw": 0.0, "band": [fz - 8.0, fz + 256.0],
                                   "src": "startroom", "kind": "fence", "floor_side": fs, "back_free": 0.0})
    walls.extend(fences)

    def in_kept(p, pad=64.0):
        for r in kr:
            b = r["bounds"]
            if inside(b, p[0], p[1], pad) and b["floor_z"] - 96 <= p[2] <= b["floor_z"] + 220:
                return r["id"]
        return None

    def keep_layer(lay, pad=64.0):
        out = []
        for o in src.get(lay, []):
            rid = o.get("room") if o.get("room") in keep else in_kept(o["pos"], pad)
            if rid:
                no = copy.deepcopy(o)
                no["room"] = rid
                out.append(no)
        return out

    sp = src["player_spawns"][0]
    proj = {k: copy.deepcopy(v) for k, v in src.items() if k not in ("rooms", "walls", "doors", "pads", "buys", "perks",
                                                                       "zombie_spawns", "player_spawns", "props", "log")}
    proj.update({
        "map": key, "title": title, "bo7map": host, "bo7_title": host_title, "builder": "import_pack", "base_plan": None,
        "made": M.now(), "yaw": 0,
        "anchor_bo3": [float(sp["pos"][0]), float(sp["pos"][1]),
                       float(next(r for r in kr if r["id"] == keep_ids[0])["bounds"]["floor_z"])],
        "rooms": kr, "walls": walls, "doors": doors, "pads": [],
        "buys": keep_layer("buys", 96.0), "perks": keep_layer("perks", 96.0),
        "zombie_spawns": keep_layer("zombie_spawns", 0.0),
        "player_spawns": [s for s in keep_layer("player_spawns", 0.0)] or [copy.deepcopy(sp)],
        "props": (keep_layer("props", 0.0)[:12] if keep_props else []),
        "log": ["%s start room cut from %s by tools/startroom/make_startroom.py" % (M.now(), src["map"])],
    })
    proj.setdefault("import", {})
    proj["import"] = dict(proj["import"])
    proj["import"]["startroom"] = {"from": src["map"], "rooms": list(keep_ids), "sealed_doors": sealed,
                                   "fences": len(fences), "tile_cap": None}
    proj["budget"] = dict(src.get("budget") or {"cap": CAP, "radius": 600, "layers": "props"})
    proj["budget"]["base"] = base_ents
    proj["budget"]["visible"] = len([p for p in proj["props"] if p.get("bo7_model")])
    proj["asset_overrides"] = {}
    return proj


def count_tiles(proj):
    plan, _cf = M.derive_plan(proj)
    return plan["total_tiles"], plan


def machine_models(proj):
    n = sum(1 for p in proj["perks"]) + sum(1 for b in proj["buys"] if b.get("kind") in ("mystery box", "box", "pap"))
    return min(n, 30)


def touching(a, b):
    """two room rectangles share an edge (within one 32 cell, at least 64 of overlap) at about the same floor height"""
    if abs(a["floor_z"] - b["floor_z"]) > 64:
        return False
    ox = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    oy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if (abs(a["x1"] - b["x0"]) <= 33 or abs(a["x0"] - b["x1"]) <= 33) and oy >= 64:
        return True
    if (abs(a["y1"] - b["y0"]) <= 33 or abs(a["y0"] - b["y1"]) <= 33) and ox >= 64:
        return True
    return ox > 0 and oy > 0


def links(src):
    """room graph: same-zone rooms that touch, plus the two rooms on either side of every door"""
    rooms = src["rooms"]
    g = {r["id"]: set() for r in rooms}
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            if a["zone"] == b["zone"] and touching(a["bounds"], b["bounds"]):
                g[a["id"]].add(b["id"])
                g[b["id"]].add(a["id"])
    for d in src["doors"]:
        s = [x for x in door_sides(d, rooms) if x]
        if len(s) == 2 and s[0] != s[1]:
            g[s[0]].add(s[1])
            g[s[1]].add(s[0])
    return g


def select(src, key, title, host, host_title, base_ents, tile_cap, half, keep_props):
    """greedy: start room first, then rooms in door order (start zone, nearest first) that join a kept room by floor
    or by a door; a room that pushes the cut over the cap is skipped. Rooms the check cannot reach are dropped after."""
    sr, cands, depth = candidates(src, half)
    g = links(src)
    keep = [sr["id"]]
    proj = cut(src, keep, key, title, host, host_title, base_ents, keep_props)
    cap = min(tile_cap, CAP - WORK_MARGIN - base_ents - machine_models(proj) - 10)
    tiles, _p = count_tiles(proj)
    skipped = {}
    grew = True
    while grew:
        grew = False
        for rid in cands:
            if rid in keep or rid in skipped or not (g.get(rid, set()) & set(keep)):
                continue
            trial = cut(src, keep + [rid], key, title, host, host_title, base_ents, keep_props)
            cap_t = min(tile_cap, CAP - WORK_MARGIN - base_ents - machine_models(trial) - 10)
            t, _p = count_tiles(trial)
            if t <= cap_t:
                keep.append(rid)
                proj, tiles, cap = trial, t, cap_t
                grew = True
            else:
                skipped[rid] = t
    dropped = []
    for _round in range(3):
        ck = M.run_checks(proj)
        un = [r for r in ck["reach"]["unreached"] if r != sr["id"]]
        if not un:
            break
        dropped += un
        keep = [r for r in keep if r not in un]
        proj = cut(src, keep, key, title, host, host_title, base_ents, keep_props)
        tiles, _p = count_tiles(proj)
    # zombie spawns standing inside a wall tile are left out (the check flags them; zombies use the host navmesh anyway)
    plan, cf = M.derive_plan(proj)
    rects = M._tile_rects(plan, cf)
    bad = [z["id"] for z in proj["zombie_spawns"] if M._in_rects(rects, z["pos"])]
    proj["zombie_spawns"] = [z for z in proj["zombie_spawns"] if z["id"] not in bad]
    proj["import"]["startroom"]["tile_cap"] = cap
    proj["import"]["startroom"]["tiles"] = tiles
    proj["import"]["startroom"]["skipped_over_cap"] = sorted(skipped)
    proj["import"]["startroom"]["dropped_unreached"] = dropped
    proj["import"]["startroom"]["spawns_in_walls_removed"] = bad
    zones = sorted(set(r["zone"] for r in proj["rooms"]), key=lambda z: depth.get(z, 9))
    proj["import"]["startroom"]["zones"] = {z: depth.get(z) for z in zones}
    return proj, tiles, cap


# ===================================================================================================== host placement
def coordinate_alignment_preview(proj):
    """Return one source-preserving offline transform/audit for a Startroom project."""
    transform = M._project_coordinate_transform(proj)
    preview = MRA.transform_map_maker_project(proj, transform)
    return {"schema": "blackwing_startroom_coordinate_preview/1",
            "status": "offline_estimates_only", "runtime_verified": False,
            "coordinate_transform": transform.to_dict(),
            "alignment_audit": preview["coordinate_preview"]["alignment_audit"],
            "source_project_modified": False}


def attach_coordinate_contract(proj):
    """Persist the shared transform contract on a generated copy, never on its source map."""
    transform = M._project_coordinate_transform(proj)
    contract = transform.to_dict()
    contract["runtime_anchor_source"] = "explicit Startroom host-map anchor"
    contract["runtime_rotation_source"] = "Startroom map yaw"
    contract["runtime_anchor_is_player_relative"] = False
    contract["runtime_verified"] = False
    proj["coordinate_transform"] = contract
    return coordinate_alignment_preview(proj)


def place(proj, h, yaws=(0,), dist_w=0.0003, anchor_r=ANCHOR_R, flat_tol=None):
    """anchor = where our start spawn lands: the host navmesh cell near the host's player start with the most room
    floor on navmesh (300 height tolerance, as the importer), the spawn itself on navmesh, no dead-zone floor; a small
    distance penalty keeps it on the host start (Starting Room keeps players in the start zone).
    12-01: yaws = layout turns tried (multiples of 90, like map_maker_core.auto_anchor); the best sets proj["yaw"].
    dist_w = weight of the distance penalty (default 0.0003 per unit of the cut's middle from the host start, 0.0001
    of the spawn); a small value lets the navmesh fit win inside anchor_r.
    12-01 round 2: flat_tol (e.g. 48) = only host navmesh within that height of each room floor counts: houses (no
    navmesh) AND slopes / steps / porches then count against a spot (the open flat ground wins)."""
    host = HOSTS[h][0]
    st, _ents = host_start(h)
    bg = M.host_background(host)
    if bg is None or not bg["zmap"]:
        raise SystemExit("no navmesh grid for %s" % host)
    best = None
    pts = M._room_samples(proj)
    # the middle of the cut (area weighted), as an offset from our spawn: it should land on the host start too
    a3 = proj["anchor_bo3"]
    ar = [((r["bounds"]["x1"] - r["bounds"]["x0"]) * (r["bounds"]["y1"] - r["bounds"]["y0"]), r["bounds"]) for r in proj["rooms"]]
    tot = sum(a for a, _b in ar) or 1.0
    ox0 = sum(a * (b["x0"] + b["x1"]) / 2.0 for a, b in ar) / tot - a3[0]
    oy0 = sum(a * (b["y0"] + b["y1"]) / 2.0 for a, b in ar) / tot - a3[1]
    per_yaw = {}
    for yaw in yaws:
        # Use Map Maker's shared BO3->host transform for the map's room-centre
        # offset as well as its detailed navmesh scoring. This keeps the
        # Startroom anchor search in the same source-origin/yaw/unit contract.
        offset_transform = M._project_coordinate_transform(proj, host_anchor=(0.0, 0.0, 0.0), yaw=yaw)
        ox, oy, _oz = offset_transform.transform_vector((ox0, oy0, 0.0))
        for (i, j), z in bg["zmap"].items():
            x = bg["corner"][0] + i * bg["step"]
            y = bg["corner"][1] + j * bg["step"]
            d = math.hypot(x - st[0], y - st[1])
            dc = math.hypot(x + ox - st[0], y + oy - st[1])
            if min(d, dc) > anchor_r or abs(z - st[2]) > 300:
                continue
            sc = M.fit_score(proj, [x, y, z], yaw, flat_tol, pts)
            if sc is None or sc["dead"] > 0:
                continue
            val = sc["total"] + 0.5 * sc["start"] - dist_w * dc - dist_w / 3.0 * d
            if yaw not in per_yaw or val > per_yaw[yaw][0]:
                per_yaw[yaw] = (val, round(sc["total"], 3), round(sc["start"], 3))
            if best is None or val > best[0]:
                best = (val, [round(x, 1), round(y, 1), round(z, 1)], sc, d, dc, yaw)
    if best is None:
        return None
    _v, a7, sc, d, dc, yaw = best
    proj["anchor_bo7"] = a7
    proj["yaw"] = yaw
    proj["anchor_note"] = ("startroom %s: host start %s, anchor %.0f away, yaw %d; %.0f%% of floor on host navmesh (start "
                           "room %.0f%%), no dead-zone floor%s" % (M.now(), " ".join("%d" % v for v in st), d, yaw,
                                                                 100 * sc["total"], 100 * sc["start"],
                                                                 ", flat within %g" % flat_tol if flat_tol else ""))
    return {"anchor": a7, "yaw": yaw, "host_start": st, "dist": round(d), "centre_dist": round(dc), "fit": sc["total"],
            "flat_tol": flat_tol, "obstruction": round(1.0 - sc["total"], 4),
            "start_fit": sc["start"], "rooms_on": sc["rooms_on"], "rooms": sc["rooms"], "per_room": sc.get("per_room"),
            "per_yaw": {str(k): {"fit": v[1], "start_fit": v[2]} for k, v in sorted(per_yaw.items())}}


# ===================================================================================================== BO3 truth
def apply_bo3(proj, path, log=print):
    """12-01: the BO3 map's own gameplay spots (data\\maps\\<bo3 file>, made from the real .map by the start-room work):
        player_spawns  [[x, y, z, yaw], ...]  first = info_player_start (= the anchor: players are moved to it)
        zombie_spawns  [[x, y, z, "riser"], ...]  the start zone's spawner structs
        door_prices    {door id: cost}   buy_prices {kind: cost}
    Only spots inside the kept rooms are used. -> summary dict"""
    if not path:
        return None
    fp = path if os.path.isabs(path) else os.path.join(MAPS_DIR, path)
    if not os.path.isfile(fp):
        log("  bo3 file %s missing: source project spawns kept" % fp)
        return {"missing": fp}
    b3 = load(fp)
    kr = proj["rooms"]

    def room_at(x, y, z, pad=8.0):
        for r in kr:
            b = r["bounds"]
            if inside(b, x, y, pad) and b["floor_z"] - 160 <= z <= b["floor_z"] + 220:
                return r["id"]
        return None
    out = {"player_spawns": 0, "zombie_spawns": 0, "doors": {}, "buys": {}}
    ps = []
    for i, p in enumerate(b3.get("player_spawns", [])):
        rid = room_at(p[0], p[1], p[2])
        if rid:
            fz = next(r for r in kr if r["id"] == rid)["bounds"]["floor_z"]
            ps.append({"id": "ps%d" % (len(ps) + 1), "pos": [float(p[0]), float(p[1]), float(fz) + 8.0],
                       "yaw": float(p[3]) if len(p) > 3 else 0.0, "room": rid, "from": "bo3"})
    if ps:
        proj["player_spawns"] = ps
        proj["anchor_bo3"] = [ps[0]["pos"][0], ps[0]["pos"][1], proj["anchor_bo3"][2]]
        out["player_spawns"] = len(ps)
    zs = [z for z in proj["zombie_spawns"] if z.get("from") != "bo3"]
    for i, z in enumerate(b3.get("zombie_spawns", [])):
        rid = room_at(z[0], z[1], z[2])
        if rid:
            zs.append({"id": "zbo3_%d" % (i + 1), "pos": [float(z[0]), float(z[1]), float(z[2])], "room": rid,
                       "kind": z[3] if len(z) > 3 else "riser", "from": "bo3"})
            out["zombie_spawns"] += 1
    proj["zombie_spawns"] = zs
    for d in proj["doors"]:
        if d["id"] in b3.get("door_prices", {}):
            d["price"] = int(b3["door_prices"][d["id"]])
            out["doors"][d["id"]] = d["price"]
    for bu in proj["buys"]:
        k = bu.get("kind")
        if k in b3.get("buy_prices", {}):
            bu["price"] = int(b3["buy_prices"][k])
            out["buys"][k] = bu["price"]
    # 12-01 claude-mus-gameplay: BO3 WALL BUYS ("wall_buys" list: bo3 name, menu name, BO7 gun, BO3 price, BO3 spot,
    # facing). A spot outside the kept rooms is moved straight onto the nearest kept room edge (40 inside), so a wall
    # buy that stood just behind the cut stays where the BO3 player would look for it. No model (map_import
    # machine_rows: wall-buys are use points); fx wbglow = a looped yellow light on the spot.
    wb = (b3.get("wall_buys") or {}).get("list") or []
    proj["buys"] = [bu for bu in proj["buys"] if bu.get("from") != "bo3_wallbuy"]
    out["wall_buys"] = []
    for i, w in enumerate(wb):
        x, y = float(w["pos"][0]), float(w["pos"][1])
        best = None
        for r in kr:
            b = r["bounds"]
            pad = min(40.0, (b["x1"] - b["x0"]) / 2.0, (b["y1"] - b["y0"]) / 2.0)
            cx = min(max(x, b["x0"] + pad), b["x1"] - pad)
            cy = min(max(y, b["y0"] + pad), b["y1"] - pad)
            d = math.hypot(cx - x, cy - y)
            if best is None or d < best[0]:
                best = (d, cx, cy, r)
        if best is None:
            continue
        d, cx, cy, r = best
        fz = float(r["bounds"]["floor_z"])
        proj["buys"].append({"id": "wb%d" % (i + 1), "kind": "wall-buy", "what": w["bo3"], "bo7_weapon": w.get("bo7", ""),
                             "label": w.get("name") or w["bo3"], "price": int(w.get("price") or 1000),
                             "pos": [round(cx, 1), round(cy, 1), fz + 40.0], "yaw": 0.0, "facing": w.get("facing"),
                             "room": r["id"], "bo7_model": "", "fx": "wbglow", "from": "bo3_wallbuy",
                             "bo3_pos": list(w["pos"]), "moved": round(d, 1)})
        out["wall_buys"].append("%s -> %s %d (room %s, moved %.0f)" % (w["bo3"], w.get("bo7", "?"),
                                                                     int(w.get("price") or 0), r["id"], d))
    proj["import"]["startroom"]["bo3"] = dict(out, file=fp)
    return out


def pad_lift_of(info, h):
    """12-01 PAD RAISE: the map's pad_lift for host h (number or {host: number}) -> float (0 = none)"""
    v = info.get("pad_lift") or 0.0
    if isinstance(v, dict):
        v = v.get(h, 0.0)
    return float(v or 0.0)


def lift_machines(proj, lift):
    """12-01 PAD RAISE (unused since the loader ground-snaps machines + floorlift): raise machine rows by lift"""
    n = 0
    for lay in ("perks", "buys"):
        for o in proj.get(lay, []):
            o["pos"] = [o["pos"][0], o["pos"][1], float(o["pos"][2]) + lift]
            n += 1
    proj["pad_lift"] = lift
    proj["import"]["startroom"]["pad_lift"] = {"units": lift, "machines": n}
    return n


def add_room_spawns(proj, per_room, log=print):
    """12-01: tools\\spawn_placer.py on the placed project (host navmesh, away from walls / player spawns, near openings);
    the importer's room-spawn table (zspawn_rows) moves host zombies to these. -> spawn_placer result (short)"""
    if not per_room:
        return None
    try:
        import spawn_placer as SP
    except ImportError as e:
        return {"error": "spawn_placer not importable: %s" % e}
    res = SP.place(proj, per_room=per_room, dry_run=True, log=lambda *a: None)
    have = {z["id"] for z in proj["zombie_spawns"]}
    for z in res["added"]:
        if z["id"] in have:
            z = dict(z, id=z["id"] + "_sp")
        proj["zombie_spawns"].append(z)
    return {"added": len(res["added"]), "skipped": [(s["room"], s["reason"]) for s in res["skipped"]]}


# ===================================================================================================== importer CLI
def run_build(proj_path, mod_dir, compile_it):
    # 12-01: the importer's preflight (map_build_preflight) reads <map>_plan.json next to the project for the real
    # tile counts, else it estimates from room AREA (a 1024 x 1024 landing pad = "1024 tiles": false FAIL). Write the
    # derived plan there first.
    try:
        pj = load(proj_path)
        plan, _cf = M.derive_plan(pj)
        dump(plan, os.path.join(os.path.dirname(proj_path), pj["map"] + "_plan.json"))
    except Exception as e:  # noqa: BLE001
        log("  plan for the preflight not written: %s" % e)
    args = [PY, "-I", os.path.join(TOOLS, "map_import.py"), "build", proj_path, "--mod-dir", mod_dir]
    if not compile_it:
        args.append("--no-compile")
    r = subprocess.run(args, capture_output=True, text=True, cwd=PROTO)
    out = (r.stdout or "") + (r.stderr or "")
    return r.returncode == 0 and "BUILD OK" in out, out


# ===================================================================================================== one loader
# 16 copies of the importer loader (~170 KB of template each) would add ~1 MB of compiled GSC to Kronos's 4 MB custom
# region. Every start room is built with the SAME project key (GKEY), so the 16 generated loaders differ only in their
# data. merge() keeps ONE copy of the code and turns the data into per-variant functions picked by dvar
# bw_startroom_key (set by the mode hook). Safety: after the known data spots are cut out, all variants must be
# byte-identical, else the merge stops.
GKEY = "imp_startroom"
DATA_FN = re.compile(r"\n(gp_%s_(rows_\d+|roomrows_\d+|doorrows_\d+|ip_machrows|ip_proprows|ip_psrows|ip_padrows|ip_doorrows|ip_connrows|zsp_rowsf))\(\)\n\{\n(.*?)\n\}\n"
                     % GKEY, re.S)


def dispatched(name):
    """data functions the loader calls itself (one dispatcher per name picks the variant copy); tile / room / door rows
    are only called by init (replaced by the variant loader). 12-01: + ip_connrows (room gaps / doors), zsp_rowsf (room
    spawns)"""
    return name.startswith("ip_") or name == "zsp_rowsf"


def skeleton(text):
    """-> (skeleton text with @@...@@ placeholders, data dict). Raises SystemExit when a spot is not found once."""
    K = "gp_" + GKEY
    L = "level." + K
    d = {"fns": {}, "init": []}
    t = text.replace("\r\n", "\n")
    # comments: dropped (they name the host / anchor of one variant)
    t = "\n".join(l for l in t.split("\n") if not l.lstrip().startswith("//"))
    t = t.replace("\n\n\n", "\n\n")

    def fn(m):
        d["fns"][m.group(2)] = m.group(3)
        if not dispatched(m.group(2)):
            return "\n"         # tile / room / door rows: only init calls them (replaced by the variant loader)
        return "\n@@FN:%s@@\n" % m.group(2)
    t = DATA_FN.sub(fn, t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    # init: the append calls
    lines, out, first = t.split("\n"), [], True
    for l in lines:
        if re.match(r"^    %s_append(_rooms|_doors)?\(%s_(rows|roomrows|doorrows)_\d+\(\)\);$" % (K, K), l):
            d["init"].append(l.strip())
            if first:
                out.append("    %s_sr_load();" % K)
                first = False
            continue
        out.append(l)
    if first:
        raise SystemExit("merge: no append lines in gp_init")
    t = "\n".join(out)

    def once(pat, rep, name):
        nonlocal t
        m = list(re.finditer(pat, t, re.S))
        if len(m) != 1:
            raise SystemExit("merge: spot %s found %d times (loader template changed?)" % (name, len(m)))
        d[name] = m[0].groupdict()
        t = t[:m[0].start()] + rep + t[m[0].end():]
    once(r'    if \(%s_mn == "(?P<h>zm_[a-z_]+)" \|\| %s_ls == "zm_[a-z_]+" \|\| ' % (re.escape(L), re.escape(L)),
         '    if ((%s_vhost != "" && (%s_mn == %s_vhost || %s_ls == %s_vhost)) || ' % (L, L, L, L, L), "host")
    once(r'is on, but this is not zm_[a-z_]+ \(', 'is on, but this is not the start room host " + %s_vhost + " (' % L, "hostmsg")
    once(r'        %s_a = "(?P<a>-?\d+ -?\d+ -?\d+)";' % re.escape(L), '        %s_a = %s_vanchor;' % (L, L), "anchor")
    # 12-01: the teleport (far) radius: one line "level.gp_<key>_ip_tel = int("N");" in the gate (START ON MAP rework)
    once(r'%s_ip_tel = int\("(?P<r>\d+)"\);' % re.escape(L), '%s_ip_tel = %s_vteler;' % (L, L), "teler")
    once(r'", start room " \+ int\("(?P<n>-?\d+)"\) \+', '", start room " + %s_vsr +' % L, "srlog")
    once(r'    %s_sr = int\("(?P<n>-?\d+)"\);' % re.escape(L), '    %s_sr = %s_vsr;' % (L, L), "sr")
    # 12-01: the far-room rescue tests the start room index too (@STARTROOM@)
    once(r'int\("(?P<n>-?\d+)"\) >= int\("0"\) && %s_ofar >= ' % re.escape(L), '%s_vsr >= int("0") && %s_ofar >= ' % (L, L),
         "sr2")
    once(r'(?P<b>    level\.gp_%s_census_done = int\("1"\);\n).*?(?=    gp_%s_log\("census", )' % (GKEY, GKEY),
         '    level.gp_%s_census_done = int("1");\n    level.gp_%s_missing = "";\n' % (GKEY, GKEY), "census")
    return t, d


def merge(variants, out_text_path, extras=None):
    """variants: [(real key, host map, generated loader text)] -> one loader text (key GKEY) holding every variant.
    12-01 extras {key: {"yaw": quarter turn, "mood": map_mood preset}}: each variant sets dvar geo_imp_startroom_yaw
    (the loader + look-alike turn the layout by it) and level.gp_imp_startroom_vmood; one mood block (the first preset
    named) runs while a mood variant is live."""
    extras = extras or {}
    K = "gp_" + GKEY
    L = "level." + K
    sk, datas = None, []
    for key, host, text in variants:
        t, d = skeleton(text)
        if sk is None:
            sk = t
        elif t != sk:
            import difflib
            diff = "\n".join(list(difflib.unified_diff(sk.split("\n"), t.split("\n"), lineterm="", n=1))[:30])
            raise SystemExit("merge: %s differs from the first variant outside the data spots:\n%s" % (key, diff))
        datas.append((key, host, d))
    # every data function: one dispatcher + one copy per variant
    fn_names = sorted(set(n for _k, _h, d in datas for n in d["fns"] if dispatched(n)))
    parts = []
    for name in fn_names:
        disp = ["%s_%s()\n{" % (K, name)]
        for i, (key, _h, d) in enumerate(datas):
            if name in d["fns"]:
                disp.append('    if (%s_v == "%s")\n    {\n        return %s_v%d_%s();\n    }' % (L, key, K, i, name))
        disp.append("    r = [];\n    return r;\n}")
        parts.append("\n".join(disp))
    sk_out = sk
    for name in fn_names:
        sk_out = sk_out.replace("\n@@FN:%s@@\n" % name, "\n" + parts[fn_names.index(name)] + "\n")
    if "@@FN:" in sk_out:
        raise SystemExit("merge: a data function placeholder was left")
    # variant data functions + the loader for the chosen variant
    vfn, load = [], ["%s_sr_load()\n{" % K,
                     '    %s_v = getdvar(@"bw_startroom_key", "");' % L,
                     '    %s_vhost = "";' % L, '    %s_vanchor = "";' % L, "    %s_vteler = 4000;" % L,
                     '    %s_vsr = int("-1");' % L, '    %s_vmood = int("0");' % L, '    %s_vclr = int("0");' % L, '    %s_clr_rows = [];' % L]
    for i, (key, host, d) in enumerate(datas):
        for name, body in sorted(d["fns"].items()):
            vfn.append("%s_v%d_%s()\n{\n%s\n}\n" % (K, i, name, body))
        load.append('    if (%s_v == "%s")\n    {' % (L, key))
        load.append('        %s_vhost = "%s";' % (L, d["host"]["h"]))
        load.append('        %s_vanchor = "%s";' % (L, d["anchor"]["a"]))
        load.append("        %s_vteler = %d;" % (L, int(d["teler"]["r"])))
        if d["sr"]["n"] != d["srlog"]["n"] or d["sr"]["n"] != d["sr2"]["n"]:
            raise SystemExit("merge: %s start room index differs between its two spots" % key)
        load.append('        %s_vsr = int("%s");' % (L, d["sr"]["n"]))
        ex = extras.get(key) or {}
        load.append('        setdvar(@"geo_%s_yaw", "%d");' % (GKEY, int(ex.get("yaw", 0) or 0)))
        # 12-01 PAD RAISE: the raised pad's height for this variant (map_mood ambience fx rise with it)
        load.append('        %s_padz = float("%g");' % (L, float(ex.get("padz") or 0.0)))
        load.append('        %s_floorlift = float("%g");' % (L, float(ex.get("padz") or 0.0)))
        if ex.get("mood"):
            load.append('        %s_vmood = int("1");' % L)
        if ex.get("clear"):
            # 12-01 claude-remove-hide: the shared Remove / Hide fields (tools\map_remove_hide.py, same as import packs)
            cb = ex["clear"]
            load.extend(RH.cfg_lines(GKEY, cb["s"], cb["rect"], cb.get("host"), indent="        "))
        for l in d["init"]:
            load.append("        " + re.sub(r"%s_(rows|roomrows|doorrows)_(\d+)\(\)" % K,
                                            lambda m: "%s_v%d_%s_%s()" % (K, i, m.group(1), m.group(2)), l))
        load.append("    }")
    load.append("}\n")
    # re-load when the hook picks (or changes) the variant: at the top of the main loop, before the gate
    hook = ("    for (;;)\n    {\n        wait 1;\n"
            '        if (getdvar(@"bw_startroom_key", "") != %s_v)\n        {\n'
            "            %s_clear_all();\n            %s_init();\n"
            '            %s_log("variant", "start room " + %s_v + ": " + %s_rows.size + " tile rows in " + %s_rooms.size + " rooms");\n'
            "        }\n") % (L, K, K, K, L, L, L)
    clear_on = any((extras.get(k) or {}).get("clear") for k, _h, _d in datas)
    if clear_on:
        hook += "        %s_clr_tick();\n" % K
        snap_at = '    %s_log("start", "waiting for level.gamemodebundle (max 20 s)");\n' % K
        if sk_out.count(snap_at) != 1:
            raise SystemExit("merge: main start line not found once (clear snapshot)")
        sk_out = sk_out.replace(snap_at, "    %s_clr_snap();\n" % K + snap_at)
        sk_out = sk_out.rstrip("\n") + "\n" + RH.gsc_functions(GKEY).rstrip("\n")
    moods = [e.get("mood") for k, _h, _d in datas for e in [extras.get(k) or {}] if e.get("mood")]
    mood_txt = ""
    if moods:
        import map_mood
        mood_txt = map_mood.gsc_for(moods[0], GKEY)
        # map_mood's bank number is level.gp_<key>_mn, the loader's mapname is the same name: renamed here
        mood_txt = re.sub(r"(gp_%s)_mn\b" % GKEY, r"\1_mbank", mood_txt)
        hook += ("        if (isdefined(%s_want) && isdefined(%s_vmood))\n        {\n"
                 '            %s_moodon = int("0");\n'
                 "            if (%s_want == 1 && %s_vmood == 1)\n            {\n"
                 '                %s_moodon = int("1");\n            }\n'
                 "            %s_mood(%s_moodon);\n        }\n") % (L, L, L, L, L, L, K, L)
    old = "    for (;;)\n    {\n        wait 1;\n        if (!isdefined(%s_ok)" % L
    if sk_out.count(old) != 1:
        raise SystemExit("merge: main loop not found once")
    sk_out = sk_out.replace(old, hook + "        if (!isdefined(%s_ok)" % L)
    head = ("// zm_blackwing_import_%s (merged by tools/startroom/make_startroom.py from %d importer builds, one per\n"
            "// (our map, host)). ONE copy of the importer loader; the variant is dvar bw_startroom_key (set by the\n"
            "// Starting Room hook), switched on by dvar geo_%s 1. Variants: %s\n"
            % (GKEY, len(datas), GKEY, ", ".join(k for k, _h, _d in datas)))
    if mood_txt:
        import map_mood
        uses = "".join("#using %s;\n" % u for u in map_mood.gsc_usings(moods[0]))
        head += uses
        sk_out = sk_out.rstrip("\n") + "\n\n" + mood_txt.rstrip("\n")
    text = head + sk_out.rstrip("\n") + "\n\n" + "\n".join(load) + "\n" + "\n".join(vfn)
    with open(out_text_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return text


# 12-01 round 2 CLEAR HOST CLUTTER (owner: "remove all ... so it has a blank map"; in game 12-01: hide() / show() on host
# script_models works on Totenreich, no crash). At script start (before any pack of ours spawns anything) the loader
# lists every plain host script_model: no targetname, no script_noteworthy, no bw_ours field, model not in the gameplay
# blocklist. Once a variant with "clear" is live and anchored, the ones inside the cut's rooms rectangle (+ margin,
# turned by geo_imp_startroom_yaw) are hidden (reversible: dvar bw_clear_host "0" shows them again). Houses / terrain
# are world geometry: not entities, they stay. Status: dvar bw_clear_host_st + geo_imp_startroom_dbg "clear".
CLEAR_BLOCK = ["mystery_box", "ammo_crate", "perk", "pap", "packapunch", "crafting", "wunderfizz", "exfil", "armor",
               "wallbuy", "weapon", "spawner", "door", "gate", "trap", "quest", "power", "elevator", "zipline",
               "teleport"]
CLEAR_MARGIN = 256.0
CLEAR_BLOCK = RH.KEEP_WORDS     # one keep list for start room + packs (superset of the 12-01 list above)
# 12-01 claude-remove-hide: the GSC now lives in tools\map_remove_hide.py (RH_GSC, shared with every import pack:
# modes near / all / pick, bw_clear_mode / bw_clear_margin / bw_clear_delete dvars, same keep list KEEP_WORDS)
CLEAR_GSC = None


def clear_extra(map_name, work_proj_path):
    """12-01 claude-remove-hide: this variant's Remove / Hide settings: the SOURCE project's remove_hide (Map Maker
    panel) when it has one, else MAPS clear_host / clear_margin -> {"s", "rect", "host"} or None"""
    info = MAPS.get(map_name, {})
    try:
        src = load(os.path.join(MAPS_DIR, info["src"] + ".json"))
    except (KeyError, OSError, ValueError):
        src = None
    return RH.startroom_clear(src, info, load(work_proj_path))


def clear_box(proj_path, margin=CLEAR_MARGIN):
    """the cut's rooms rectangle relative to its player start (BO3 frame offsets = the loader's dx / dy) + margin"""
    pj = load(proj_path)
    a3 = pj["anchor_bo3"]
    b = [r["bounds"] for r in pj["rooms"]]
    return [min(v["x0"] for v in b) - a3[0] - margin, min(v["y0"] for v in b) - a3[1] - margin,
            max(v["x1"] for v in b) - a3[0] + margin, max(v["y1"] for v in b) - a3[1] + margin]


# ===================================================================================================== bundle
USING_RE = re.compile(r"^\s*#using\s+([^;]+?)\s*;\s*(//.*)?$")


def bundle(sections, out_path):
    """gsc_bundle.py's layout: #using lines merged at the top, one '#namespace <stem>;' section per source"""
    usings, body = [], []
    for stem, text in sections:
        rest = []
        for line in text.replace("\r\n", "\n").split("\n"):
            m = USING_RE.match(line)
            if m:
                u = m.group(1).strip()
                if u.lower() not in [x.lower() for x in usings]:
                    usings.append(u)
                rest.append("// (#using %s; moved to the top)" % u)
            else:
                rest.append(line)
        body.append("// ======== source: %s.gsc ========\n#namespace %s;\n\n%s\n" % (stem, stem, "\n".join(rest)))
    head = ("// %s.gsc - GENERATED by tools\\startroom\\make_startroom.py. DO NOT EDIT.\n"
            "// STARTING ROOM: our maps' start rooms on BO7's start areas: ONE importer loader holding every (map, host)\n"
            "// variant. OFF until zm_blackwing_startroom_mode.gsc (mod blackwing_startroom_mode) sets bw_startroom_key\n"
            "// and geo_imp_startroom 1 in a Starting Room match.\n"
            "// Sections (%d): %s\n") % (os.path.splitext(os.path.basename(out_path))[0], len(sections),
                                         ", ".join(s for s, _t in sections))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + "".join("#using %s;\n" % u for u in usings) + "\n" + "\n".join(body))


def compile_check(path, kronos_name=None):
    """acts compile (bo7_19 pc) + GetZero 0 + the Kronos-style compile (its .gscc goes into scripts/compiled/ so the
    match load does not compile it) - gsc_bundle.check_gsc, read only"""
    try:
        import gsc_bundle as GB
    except ImportError:
        return {"ok": False, "detail": "gsc_bundle.py not importable"}
    work = os.path.join(WORK, "_compile")
    return GB.check_gsc(path, work, kronos_name=kronos_name)


# ===================================================================================================== mode hook
HOOK_HEAD = r'''// zm_blackwing_startroom_mode.gsc - GENERATED by tools\startroom\make_startroom.py. DO NOT EDIT.
// STARTING ROOM hook (owner 11-30: "get the starting room on each map and then put it in the starting room game mode").
// When the match is BO7's Starting Room mode (gametype zm_rb_startroom_sat: level.gametype / g_gametype / ui_gametype
// contain "startroom"), it switches on the start-room loader of zm_blackwing_startroom_rooms.gsc (mod
// blackwing_startroom) with the variant for our map picked by dvar bw_startroom_pick on the current host map. Any other
// mode: off. One variant per match.
// Dvars (this script creates them; Lua cannot):
//   bw_startroom_pick   blackwing | mustafar | harvest | giant | random | off   (saved in kronos\blackwing_startroom\settings.json)
//   kronos_bo6_var bwsr=<pick>  12-01: set by the Select Match MUSTAFAR row; wins over bw_startroom_pick for that match
//                               and switches the start room on in ANY gametype (the row now starts Standard Paradox)
//   bw_startroom_force  1 = act as if the match were Starting Room (test in Standard), 0 = normal [default 0]
//   bw_startroom_st     status line ("on imp_blackwing_start_zm_sat_firefly (Starting Room on zm_sat_firefly)" ...)
// It sets (read by the loader): bw_startroom_key = the variant (imp_<map>_start_<host map>), geo_imp_startroom 1.
// The loader's own status: geo_imp_startroom_dbg / geo_imp_startroom_st (self-test: geo_imp_startroom_selftest 1).
// Kronos rules: no literal 0, level fields only.
#using scripts\common\utility;
#using scripts\mp\zm\zm_utility;
#using script_1ade2fa7cae9593d;
#using script_2dc447b1dd033a26;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\mp\outofbounds;

autoexec bw_sr_autoexec()
{
    level thread bw_sr_main();
}

bw_sr_is_mode()
{
    level.bw_sr_mode = int("0");
    level.bw_sr_gt = "";
    if (isdefined(level.gametype))
    {
        level.bw_sr_gt = "" + level.gametype;
    }
    level.bw_sr_g1 = getdvar(@"g_gametype", "");
    level.bw_sr_g2 = getdvar(@"ui_gametype", "");
    if (issubstr(level.bw_sr_gt, "startroom") || issubstr(level.bw_sr_g1, "startroom") || issubstr(level.bw_sr_g2, "startroom"))
    {
        level.bw_sr_mode = int("1");
    }
    if (getdvarint(@"bw_startroom_force", int("0")) == 1)
    {
        level.bw_sr_mode = int("1");
    }
    // 12-01 claude-mus-standard: the MUSTAFAR row now starts Paradox Junction in the NORMAL round-based gametype
    // (Standard), because BO7's Starting Room gametype puts players back into the host start room even with
    // out-of-bounds immunity (live test 19:04). The lobby handoff bwsr=<pick> (only that row writes a pick, "-" for
    // every other start) therefore switches the start room on in ANY gametype.
    if (isdefined(level.bw_sr_hpick) && level.bw_sr_hpick != "")
    {
        level.bw_sr_mode = int("1");
        level.bw_sr_bymap = int("1");
    }
}

bw_sr_host()
{
    level.bw_sr_mn = getdvar(@"mapname", "");
    if (isdefined(level.script) && level.bw_sr_mn == "")
    {
        level.bw_sr_mn = "" + level.script;
    }
}

bw_sr_main()
{
    level.bw_sr_wt = int("0");
    while (!isdefined(level.gamemodebundle) && level.bw_sr_wt < 400)
    {
        wait 0.05;
        level.bw_sr_wt = level.bw_sr_wt + 1;
    }
    // the pick dvar: kept if set, else the saved pick, else blackwing
    level.bw_sr_loaded = nengine_store_load("blackwing_startroom", "settings");
    level.bw_sr_pick = getdvar(@"bw_startroom_pick", "");
    if (level.bw_sr_pick == "" && isdefined(level.bw_sr_loaded) && level.bw_sr_loaded)
    {
        level.bw_sr_sv = nengine_store_get("blackwing_startroom", "bw_startroom_pick");
        if (isdefined(level.bw_sr_sv))
        {
            level.bw_sr_pick = "" + level.bw_sr_sv;
        }
    }
    if (level.bw_sr_pick == "")
    {
        level.bw_sr_pick = "blackwing";
    }
    setdvar(@"bw_startroom_pick", level.bw_sr_pick);
    level.bw_sr_lastpick = level.bw_sr_pick;
    // 12-01 MUSTAFAR map row (mod blackwing_menu, blackwing_native_modes_post.lua v1.6): the lobby handoff
    // kronos_bo6_var entry bwsr=<pick> (written on every Select Match start, "-" for any other row) picks the start
    // room of THIS match only; dvar bw_startroom_pick and the saved pick stay as they are. Not consumed: a restart
    // keeps the same start room.
    level.bw_sr_hpick = "";
    level.bw_sr_hp = strtok(getdvar(@"kronos_bo6_var", ""), ";");
    for (level.bw_sr_hi = int("0"); level.bw_sr_hi < level.bw_sr_hp.size; level.bw_sr_hi++)
    {
        level.bw_sr_hkv = strtok(level.bw_sr_hp[level.bw_sr_hi], "=");
        if (level.bw_sr_hkv.size == 2 && level.bw_sr_hkv[int("0")] == "bwsr" && level.bw_sr_hkv[1] != "-")
        {
            level.bw_sr_hpick = level.bw_sr_hkv[1];
        }
    }
    if (getdvar(@"bw_startroom_force", "") == "")
    {
        setdvar(@"bw_startroom_force", "0");
    }
    level.bw_sr_cur = "";
    level.bw_sr_rand = "";
    for (;;)
    {
        wait 1;
        level.bw_sr_pick = getdvar(@"bw_startroom_pick", "blackwing");
        if (level.bw_sr_pick != "" && level.bw_sr_pick != level.bw_sr_lastpick)
        {
            level.bw_sr_lastpick = level.bw_sr_pick;
            nengine_store_set("blackwing_startroom", "bw_startroom_pick", level.bw_sr_pick);
            nengine_store_set("blackwing_startroom", "status", "ok");
            nengine_store_save("blackwing_startroom", "settings");
        }
        bw_sr_is_mode();
        bw_sr_host();
        level.bw_sr_map = level.bw_sr_pick;
        if (level.bw_sr_hpick != "")
        {
            level.bw_sr_map = level.bw_sr_hpick;
        }
        if (level.bw_sr_map == "random")
        {
            if (level.bw_sr_rand == "")
            {
                level.bw_sr_ri = randomint(@MAPCOUNT@);
@RANDOM@
            }
            level.bw_sr_map = level.bw_sr_rand;
        }
        level.bw_sr_want = "";
        level.bw_sr_why = "";
        if (level.bw_sr_mode != 1)
        {
            level.bw_sr_why = "off: not a Starting Room match (gametype '" + level.bw_sr_gt + "' / '" + level.bw_sr_g1 + "')";
        }
        else if (level.bw_sr_map == "off")
        {
            level.bw_sr_why = "off: bw_startroom_pick off";
        }
        else
        {
            level.bw_sr_want = "imp_" + level.bw_sr_map + "_start_" + level.bw_sr_mn;
            level.bw_sr_why = "on " + level.bw_sr_want + " (Starting Room on " + level.bw_sr_mn + ")";
            if (isdefined(level.bw_sr_bymap) && level.bw_sr_bymap == 1)
            {
                level.bw_sr_why = "on " + level.bw_sr_want + " (map row bwsr=" + level.bw_sr_hpick + ", gametype '" + level.bw_sr_gt + "' on " + level.bw_sr_mn + ")";
            }
        }
        bw_sr_known();
        if (level.bw_sr_want != "" && level.bw_sr_ok != 1)
        {
            level.bw_sr_why = "off: no start room of " + level.bw_sr_map + " built for " + level.bw_sr_mn + "@NOTE@";
            level.bw_sr_want = "";
        }
        // one variant per match (the loader is built once); a new pick applies from the next match
        if (level.bw_sr_cur != "" && level.bw_sr_mode != 1)
        {
            setdvar(@"geo_imp_startroom", "0");
            setdvar(@"bw_startroom_key", "");
            level.bw_sr_cur = "";
        }
        if (level.bw_sr_cur == "" && level.bw_sr_want != "")
        {
            setdvar(@"bw_startroom_key", level.bw_sr_want);
            setdvar(@"geo_imp_startroom", "1");
            level.bw_sr_cur = level.bw_sr_want;
        }
        if (level.bw_sr_cur != "" && level.bw_sr_want != level.bw_sr_cur)
        {
            level.bw_sr_why = "on " + level.bw_sr_cur + " (the new pick " + level.bw_sr_map + " applies next match)";
        }
        setdvar(@"bw_startroom_st", level.bw_sr_why);
        bw_sr_gp();
    }
}
'''


def gen_hook(keys, maps, hosts):
    """keys: every built start-room loader key (imp_<map>_start_<hostmap>)"""
    keys = sorted(set(keys))
    rnd = []
    for i, m in enumerate(maps):
        rnd.append('                %sif (level.bw_sr_ri == %s)\n                {\n                    level.bw_sr_rand = "%s";\n'
                   '                }\n' % ("" if i == 0 else "else ", 'int("0")' if i == 0 else str(i), m))
    s = HOOK_HEAD.replace("@MAPCOUNT@", str(len(maps))).replace("@RANDOM@", "".join(rnd).rstrip("\n"))
    note = ""
    if "mantis" not in hosts:
        note = " (Paradox Junction: its start area is a host dead zone, walls would not block)"
    s = s.replace("@NOTE@", note)
    known = ['bw_sr_known()\n{\n    level.bw_sr_ok = int("0");']
    for k in keys:
        known.append('    if (level.bw_sr_want == "%s")\n    {\n        level.bw_sr_ok = int("1");\n    }' % k)
    return s + "\n" + "\n".join(known) + "\n}\n" + gen_gameplay(keys)


GP_TAIL = r'''
// 12-01 GAMEPLAY EXTRAS (claude-mus-gameplay) per start-room variant (make_startroom MAPS "gameplay"): BO3 start points,
// BO3 round-1 zombie health, a Star Wars zombie mix (zm_blackwing_enemies.gsc: dvars bw_sw_zombies / bw_sw_zombies_pct
// + its class weights level.bw_swz_cw, read live by bw_swz_dress), dvar bw_sr_hud (HUD theme name for the Lua side).
// Dvars changed here survive the match, so the old values go into bw_sr_gp_prev ("swz;pct") and come back in the first
// match that is not such a variant. Status: bw_sr_gp_st. Zero entities.
bw_sr_gp()
{
    if (!isdefined(level.bw_sr_gp_init))
    {
        level.bw_sr_gp_init = int("1");
        level.bw_sr_gp_on = int("0");
        level.bw_sr_gp_cwset = int("0");
        level.bw_sr_gp_st = "";
    }
    bw_sr_gp_set();
    if (level.bw_sr_gp_on != 1 && level.bw_sr_gp_pts < 1 && level.bw_sr_gp_r1h < 1 && level.bw_sr_gp_swz == "" && level.bw_sr_gp_nooob < 1)
    {
        // not ours: put back what an earlier start-room match changed
        level.bw_sr_gp_pv = getdvar(@"bw_sr_gp_prev", "");
        if (level.bw_sr_gp_pv != "")
        {
            level.bw_sr_gp_pvt = strtok(level.bw_sr_gp_pv, ";");
            if (level.bw_sr_gp_pvt.size == 2)
            {
                setdvar(@"bw_sw_zombies", level.bw_sr_gp_pvt[int("0")]);
                setdvar(@"bw_sw_zombies_pct", level.bw_sr_gp_pvt[1]);
            }
            setdvar(@"bw_sr_gp_prev", "");
            setdvar(@"bw_sr_hud", "");
            setdvar(@"bw_sr_gp_st", "restored " + level.bw_sr_gp_pv);
        }
        return;
    }
    if (level.bw_sr_gp_on != 1)
    {
        level.bw_sr_gp_on = int("1");
        if (level.bw_sr_gp_swz != "")
        {
            if (getdvar(@"bw_sr_gp_prev", "") == "")
            {
                setdvar(@"bw_sr_gp_prev", getdvar(@"bw_sw_zombies", "0") + ";" + getdvar(@"bw_sw_zombies_pct", "-1"));
            }
            setdvar(@"bw_sw_zombies", "1");
            setdvar(@"bw_sw_zombies_pct", "60");
        }
        setdvar(@"bw_sr_hud", level.bw_sr_gp_hud);
        level.bw_sr_gp_st = "on " + level.bw_sr_cur + ": points " + level.bw_sr_gp_pts + ", round-1 health " + level.bw_sr_gp_r1h + ", sw mix " + level.bw_sr_gp_swz + ", hud " + level.bw_sr_gp_hud;
        setdvar(@"bw_sr_gp_st", level.bw_sr_gp_st);
    }
    // Star Wars mix: once the enemies script has built its class table (its own "ready" count)
    if (level.bw_sr_gp_swz != "" && level.bw_sr_gp_cwset != 1 && isdefined(level.bw_swz_ready) && isdefined(level.bw_swz_cid) && isdefined(level.bw_swz_cw) && isdefined(level.bw_swz_cb))
    {
        level.bw_sr_gp_cwset = int("1");
        level.bw_sr_gp_mix = strtok(level.bw_sr_gp_swz, ",");
        level.bw_sr_gp_set_n = int("0");
        for (level.bw_sr_gp_i = int("0"); level.bw_sr_gp_i < level.bw_swz_cid.size; level.bw_sr_gp_i++)
        {
            level.bw_sr_gp_w = int("0");
            for (level.bw_sr_gp_j = int("0"); level.bw_sr_gp_j < level.bw_sr_gp_mix.size; level.bw_sr_gp_j++)
            {
                level.bw_sr_gp_kv = strtok(level.bw_sr_gp_mix[level.bw_sr_gp_j], ":");
                if (level.bw_sr_gp_kv.size == 2 && level.bw_sr_gp_kv[int("0")] == level.bw_swz_cid[level.bw_sr_gp_i])
                {
                    level.bw_sr_gp_w = int(level.bw_sr_gp_kv[1]);
                }
            }
            if (level.bw_swz_cb[level.bw_sr_gp_i].size < 1)
            {
                level.bw_sr_gp_w = int("0");
            }
            level.bw_swz_cw[level.bw_sr_gp_i] = level.bw_sr_gp_w;
            if (level.bw_sr_gp_w >= 1)
            {
                level.bw_sr_gp_set_n++;
            }
        }
        setdvar(@"bw_sr_gp_st", level.bw_sr_gp_st + " | sw looks set: " + level.bw_sr_gp_set_n + " of " + level.bw_swz_cid.size);
    }
    if (!isdefined(level.players))
    {
        return;
    }
    // 12-01 claude-sr-bounds OUT OF BOUNDS: BO7's Starting Room keeps players in the HOST start room (its out-of-bounds
    // system: red chromatic screen, then put back). Our start room sits outside it (Mustafar pad ~1421 from Paradox's
    // Cul-de-sac), so for a "nooob" variant every live player gets out-of-bounds immunity, checked every second (a
    // new life / a reset gives it again). Same call + guard as BO7 World Builder's "nooob" rule (p.oob = the player's
    // out-of-bounds state; p.oobimmunity = the immunity count). Status: dvar bw_sr_oob_st.
    if (level.bw_sr_gp_nooob >= 1)
    {
        if (!isdefined(level.bw_sr_gp_ont))
        {
            level.bw_sr_gp_ont = int("0");
        }
        for (level.bw_sr_gp_i = int("0"); level.bw_sr_gp_i < level.players.size; level.bw_sr_gp_i++)
        {
            level.bw_sr_gp_p = level.players[level.bw_sr_gp_i];
            if (!isdefined(level.bw_sr_gp_p) || !isalive(level.bw_sr_gp_p))
            {
                continue;
            }
            // 12-06 live (mustafar_oob_full 09:07): the red out-of-bounds screen came and the player was put back, but
            // bw_sr_oob_st never appeared: p.oob was not defined in this mode, so the old "isdefined(p.oob)" guard
            // skipped every player. The immunity count alone prevents repeats. bw_sr_oob_watch = the state seen.
            level.bw_sr_gp_ws = "player " + level.bw_sr_gp_i + " oob " + isdefined(level.bw_sr_gp_p.oob) + ", immunity ";
            if (isdefined(level.bw_sr_gp_p.oobimmunity))
            {
                level.bw_sr_gp_ws = level.bw_sr_gp_ws + level.bw_sr_gp_p.oobimmunity;
            }
            else
            {
                level.bw_sr_gp_ws = level.bw_sr_gp_ws + "none";
            }
            if (!isdefined(level.bw_sr_gp_wl) || level.bw_sr_gp_wl != level.bw_sr_gp_ws)
            {
                level.bw_sr_gp_wl = level.bw_sr_gp_ws;
                setdvar(@"bw_sr_oob_watch", level.bw_sr_gp_ws + " (" + int(gettime() / 1000) + " s)");
            }
            // 12-06 10:49 live: oob stayed 0 with immunity 1 and the player was STILL put back (jumped 1421 in 96 ms, 17 s in):
            // that is BO7's playable-area check, not out-of-bounds. Its own off switch is the player field
            // b_ignore_playable_area_check (BO7 jump pads / spectating set it; our relic trials use it live).
            if (!isdefined(level.bw_sr_gp_p.b_ignore_playable_area_check) || !level.bw_sr_gp_p.b_ignore_playable_area_check)
            {
                level.bw_sr_gp_p.b_ignore_playable_area_check = 1;
                setdvar(@"bw_sr_pa_st", "playable-area check off for player " + level.bw_sr_gp_i + " (" + level.bw_sr_cur + ", " + int(gettime() / 1000) + " s)");
            }
            if (!isdefined(level.bw_sr_gp_p.oobimmunity) || level.bw_sr_gp_p.oobimmunity < 1)
            {
                outofbounds::enableoobimmunity(level.bw_sr_gp_p);
                level.bw_sr_gp_ont = level.bw_sr_gp_ont + 1;
                setdvar(@"bw_sr_oob_st", "out-of-bounds immunity given " + level.bw_sr_gp_ont + " times (player " + level.bw_sr_gp_i + " last, " + level.bw_sr_cur + ")");
            }
        }
    }
    // 12-07 MUSTAFAR-BOUNDARY-002 (opt-in / Mustafar-only): cloned start-room walls have 0 collision, so keep players
    // inside the room's layout-frame box around level.bwl_mustafar_start_zm_sat_mantis_base (disable with bw_sr_bound_off 1).
    if (level.bw_sr_gp_bound >= 1 && getdvar(@"bw_sr_bound_off", "") != "1" && isdefined(level.bwl_mustafar_start_zm_sat_mantis_base))
    {
        if (!isdefined(level.bw_sr_gp_bnt))
        {
            level.bw_sr_gp_bnt = int("0");
        }
        level.bw_sr_gp_ry = float(getdvar(@"geo_imp_startroom_yaw", "0"));
        level.bw_sr_gp_rc = cos(level.bw_sr_gp_ry);
        level.bw_sr_gp_rs = sin(level.bw_sr_gp_ry);
        for (level.bw_sr_gp_i = int("0"); level.bw_sr_gp_i < level.players.size; level.bw_sr_gp_i++)
        {
            level.bw_sr_gp_p = level.players[level.bw_sr_gp_i];
            if (!isdefined(level.bw_sr_gp_p) || !isalive(level.bw_sr_gp_p))
            {
                continue;
            }
            level.bw_sr_gp_pv = level.bw_sr_gp_p.origin - level.bwl_mustafar_start_zm_sat_mantis_base;
            level.bw_sr_gp_lx = level.bw_sr_gp_pv[int("0")] * level.bw_sr_gp_rc + level.bw_sr_gp_pv[1] * level.bw_sr_gp_rs;
            level.bw_sr_gp_ly = level.bw_sr_gp_pv[1] * level.bw_sr_gp_rc - level.bw_sr_gp_pv[int("0")] * level.bw_sr_gp_rs;
            if (level.bw_sr_gp_lx >= level.bw_sr_gp_bx0 && level.bw_sr_gp_lx <= level.bw_sr_gp_bx1 && level.bw_sr_gp_ly >= level.bw_sr_gp_by0 && level.bw_sr_gp_ly <= level.bw_sr_gp_by1)
            {
                level.bw_sr_gp_p.bw_sr_gp_ok = level.bw_sr_gp_p.origin;
                level.bw_sr_gp_p.bw_sr_gp_left = undefined;
            }
            else if (isdefined(level.bw_sr_gp_p.bw_sr_gp_ok))
            {
                // 12-07 MUSTAFAR-BOUNDARY-002b (after VERIFY-MUSTAFAR-BOUND-002): release ONLY on explicit exit/teleport
                // flags (never on distance alone, because bw_sr_gp runs at 1 Hz and a sprint/slide/fall covers >250 u/s).
                if (isdefined(level.bw_sr_gp_p.bw_x_out) || isdefined(level.bw_sr_gp_p.bw_sr_out) || isdefined(level.bw_sr_exit_open) || isdefined(level.bw_sr_gp_p.bw_sr_gp_left))
                {
                    level.bw_sr_gp_p.bw_sr_gp_left = 1;
                    level.bw_sr_gp_p.bw_sr_gp_ok = undefined;
                    setdvar(@"bw_sr_bound_st", "released player " + level.bw_sr_gp_i + " (explicit exit flag, " + level.bw_sr_cur + ")");
                }
                else
                {
                    level.bw_sr_gp_p setorigin(level.bw_sr_gp_p.bw_sr_gp_ok);
                    level.bw_sr_gp_p setvelocity((int("0"), int("0"), int("0")));
                    level.bw_sr_gp_bnt = level.bw_sr_gp_bnt + 1;
                    setdvar(@"bw_sr_bound_st", "pushed back " + level.bw_sr_gp_bnt + " times (player " + level.bw_sr_gp_i + ", " + level.bw_sr_cur + ")");
                }
            }
        }
    }
    level.bw_sr_gp_rn = zm_utility::get_round_number();
    if (!isdefined(level.bw_sr_gp_rn))
    {
        level.bw_sr_gp_rn = 1;
    }
    // BO3 start points: once per player, 4 s after first seen alive (after the menu's bw_start_points add)
    if (level.bw_sr_gp_pts >= 1)
    {
        for (level.bw_sr_gp_i = int("0"); level.bw_sr_gp_i < level.players.size; level.bw_sr_gp_i++)
        {
            level.bw_sr_gp_p = level.players[level.bw_sr_gp_i];
            if (!isdefined(level.bw_sr_gp_p) || isdefined(level.bw_sr_gp_p.bw_sr_gp_done) || !isalive(level.bw_sr_gp_p))
            {
                continue;
            }
            if (!isdefined(level.bw_sr_gp_p.bw_sr_gp_t))
            {
                level.bw_sr_gp_p.bw_sr_gp_t = gettime();
                continue;
            }
            if (gettime() - level.bw_sr_gp_p.bw_sr_gp_t < 4000)
            {
                continue;
            }
            level.bw_sr_gp_p.bw_sr_gp_done = int("1");
            if (level.bw_sr_gp_rn <= 1)
            {
                level.bw_sr_gp_p namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bw_sr_gp_pts);
            }
        }
    }
    // BO3 round 1: zombie health capped (only lowers)
    if (level.bw_sr_gp_r1h >= 1 && level.bw_sr_gp_rn <= 1)
    {
        level.bw_sr_gp_ai = getaiarray(zm_utility::get_zombie_team());
        for (level.bw_sr_gp_i = int("0"); isdefined(level.bw_sr_gp_ai) && level.bw_sr_gp_i < level.bw_sr_gp_ai.size; level.bw_sr_gp_i++)
        {
            level.bw_sr_gp_z = level.bw_sr_gp_ai[level.bw_sr_gp_i];
            if (!isdefined(level.bw_sr_gp_z) || !isalive(level.bw_sr_gp_z) || isdefined(level.bw_sr_gp_z.bw_sr_gp_h) || !(level.bw_sr_gp_z.aicategory === "normal"))
            {
                continue;
            }
            level.bw_sr_gp_z.bw_sr_gp_h = int("1");
            if (isdefined(level.bw_sr_gp_z.maxhealth) && level.bw_sr_gp_z.maxhealth > level.bw_sr_gp_r1h)
            {
                level.bw_sr_gp_z.maxhealth = level.bw_sr_gp_r1h;
            }
            if (isdefined(level.bw_sr_gp_z.health) && level.bw_sr_gp_z.health > level.bw_sr_gp_r1h)
            {
                level.bw_sr_gp_z.health = level.bw_sr_gp_r1h;
            }
        }
    }
}
'''


def gen_gameplay(keys):
    """12-01 claude-mus-gameplay: bw_sr_gp_set() (the per-variant values) + GP_TAIL"""
    rows = ['bw_sr_gp_set()\n{\n    level.bw_sr_gp_pts = int("0");\n    level.bw_sr_gp_r1h = int("0");\n'
            '    level.bw_sr_gp_swz = "";\n    level.bw_sr_gp_hud = "";\n    level.bw_sr_gp_nooob = int("0");\n'
            '    level.bw_sr_gp_bound = int("0");\n'
            '    if (!isdefined(level.bw_sr_cur))\n    {\n'
            '        return;\n    }']
    for m, info in MAPS.items():
        for h, g in (info.get("gameplay") or {}).items():
            key = "imp_%s_start_%s" % (m, HOSTS[h][0])
            if key not in keys:
                continue
            body = []
            if int(g.get("pts") or 0) >= 1:
                body.append("        level.bw_sr_gp_pts = %d;" % int(g["pts"]))
            if int(g.get("r1h") or 0) >= 1:
                body.append("        level.bw_sr_gp_r1h = %d;" % int(g["r1h"]))
            if g.get("swz"):
                body.append('        level.bw_sr_gp_swz = "%s";' % re.sub(r"[^a-z0-9_:,]", "", g["swz"]))
            if g.get("hud"):
                body.append('        level.bw_sr_gp_hud = "%s";' % re.sub(r"[^A-Za-z0-9_ ]", "", g["hud"]))
            if int(g.get("nooob") or 0) >= 1:
                body.append("        level.bw_sr_gp_nooob = 1;")
            if g.get("bound") and len(g["bound"]) == 4:
                bx0, bx1, by0, by1 = [int(v) for v in g["bound"]]
                body.append("        level.bw_sr_gp_bound = 1;")
                body.append("        level.bw_sr_gp_bx0 = %d;" % bx0)
                body.append("        level.bw_sr_gp_bx1 = %d;" % bx1)
                body.append("        level.bw_sr_gp_by0 = %d;" % by0)
                body.append("        level.bw_sr_gp_by1 = %d;" % by1)
            if body:
                rows.append('    if (level.bw_sr_cur == "%s")\n    {\n%s\n    }' % (key, "\n".join(body)))
    return "\n" + "\n".join(rows) + "\n}\n" + GP_TAIL


def write_hook(keys, maps, hosts, compile_it=True):
    sp = os.path.join(HOOK_MOD, "scripts", HOOK_NAME + ".gsc")
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    with open(sp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gen_hook(keys, maps, hosts))
    with open(os.path.join(HOOK_MOD, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Starting Room hook", "author": "Blackwing Station", "version": "0.1",
                   "type": "script",
                   "description": "Starting Room mode: switches on our map's start room (blackwing_startroom) for this "
                                  "host. Dvar bw_startroom_pick blackwing|mustafar|harvest|giant|random|off; "
                                  "bw_startroom_force 1 tests it in Standard."}, f, indent=4)
    res = compile_check(sp, HOOK_NAME) if compile_it else {"ok": None, "detail": "not compiled"}
    if res.get("gscc"):
        import shutil
        os.makedirs(os.path.join(HOOK_MOD, "scripts", "compiled"), exist_ok=True)
        shutil.copyfile(res["gscc"], os.path.join(HOOK_MOD, "scripts", "compiled", HOOK_NAME + ".gscc"))
    log("hook  %s: %s" % (sp, res.get("detail")))
    return sp, res


# ===================================================================================================== main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["projects", "build", "hook"])
    ap.add_argument("--maps", default=",".join(MAPS))
    ap.add_argument("--hosts", default=",".join(DEFAULT_HOSTS))
    ap.add_argument("--tiles", type=int, default=TILE_CAP)
    ap.add_argument("--half", type=float, default=None, help="default: the map's own 'half' (MAPS), else %g" % HALF)
    ap.add_argument("--yaws", default=None, help="layout turns tried, e.g. 0,90,180,270 (default: the map's 'yaws', else 0)")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--out", default=None,
                    help="12-01: build into <out>\\mods\\... (+ <out>\\startroom_work, <out>\\startroom_report.json) "
                         "instead of D:\\zm_bo7_staging\\mods; --keep-built reads the last report / work projects from "
                         "the default places when <out> has none")
    ap.add_argument("--keep-built", action="store_true",
                    help="12-01: build only --maps / --hosts but keep every OTHER variant of the last report in the bundle "
                         "(re-built from its saved work project with the current importer, same anchor / rooms)")
    a = ap.parse_args()
    global STAGING, WORK, BUNDLE_MOD, HOOK_MOD
    report_path = os.path.join(MAPS_DIR, "startroom_report.json")
    old_report_path, old_work = report_path, WORK
    if a.out:
        STAGING = os.path.join(a.out, "mods")
        WORK = os.path.join(a.out, "startroom_work")
        BUNDLE_MOD = os.path.join(STAGING, "blackwing_startroom")
        HOOK_MOD = os.path.join(STAGING, "blackwing_startroom_mode")
        report_path = os.path.join(a.out, "startroom_report.json")
        if os.path.isfile(report_path):
            old_report_path, old_work = report_path, WORK
    maps = [m for m in a.maps.split(",") if m]
    hosts = [h for h in a.hosts.split(",") if h]
    for h in hosts:
        if h in EXCLUDED or h not in HOSTS:
            raise SystemExit("host %s: %s" % (h, EXCLUDED.get(h, "unknown")))
    if a.cmd == "hook":
        rep = load(old_report_path)
        write_hook([p["key"] for p in rep["packs"] if p.get("built")], rep["maps"], rep["hosts"], not a.no_compile)
        return 0
    t0 = time.time()
    old_report = None
    if a.keep_built:
        try:
            old_report = load(old_report_path)
        except (OSError, ValueError):
            old_report = None
    report = {"made": M.now(), "maps": maps, "hosts": hosts, "tile_cap": a.tiles, "half": a.half or HALF, "packs": [],
              "base": []}
    sections = []
    extras = {}             # 12-01: key -> {"yaw", "mood"} for the merged loader
    for m in maps:
        info = MAPS[m]
        half = a.half if a.half is not None else float(info.get("half", HALF))
        yaws = [int(v) for v in a.yaws.split(",")] if a.yaws else list(info.get("yaws", [0]))
        mhosts = [h for h in hosts if h in info.get("hosts", hosts)]
        src = M.load_project(os.path.join(MAPS_DIR, info["src"] + ".json"))
        # the host-free start room project (selection on the source's own host): imp_<map>_start
        ents0 = int((src.get("budget") or {}).get("base", 500))
        base, tiles0, cap0 = select(src, "imp_%s_start" % m, "%s start room" % info["title"], src["bo7map"],
                                    src.get("bo7_title", ""), ents0, a.tiles, half, True)
        base["anchor_bo7"] = list(src["anchor_bo7"])
        base_alignment = attach_coordinate_contract(base)
        bp = M.save_project(base, os.path.join(MAPS_DIR, base["map"] + ".json"))
        report["base"].append({"map": m, "project": bp, "rooms": len(base["rooms"]), "tiles": tiles0,
                               "coordinate_transform": base_alignment["coordinate_transform"],
                               "alignment_audit": base_alignment["alignment_audit"]})
        log("%s: start room project %s (%d rooms, %d tiles on %s; half %g, yaws %s, hosts %s)" % (
            m, bp, len(base["rooms"]), tiles0, src["bo7map"], half, yaws, ",".join(mhosts)))
        for h in mhosts:
            host, htitle = HOSTS[h]
            _st, ents = host_start(h)
            key = "imp_%s_start_%s" % (m, host)
            proj, tiles, cap = select(src, key, "%s start room on %s" % (info["title"], htitle), host, htitle, ents,
                                      a.tiles, half, host == src["bo7map"])
            b3 = apply_bo3(proj, info.get("bo3"), log)
            ar = info.get("anchor_r", ANCHOR_R)
            ar = float(ar.get(h, ANCHOR_R) if isinstance(ar, dict) else ar)
            pl = place(proj, h, yaws, float(info.get("dist_w", 0.0003)), ar, info.get("flat_tol"))
            zsp = add_room_spawns(proj, int(info.get("zsp", 0)), log) if pl else None
            coordinate_preview = attach_coordinate_contract(proj) if pl else None
            plift = pad_lift_of(info, h)
            if pl and plift:      # 12-01: machines now ground-snap in the loader + level..._floorlift (set per variant)
                proj["pad_lift"] = plift
                proj["import"]["startroom"]["pad_lift"] = plift
            rec = {"key": key, "map": m, "host": host, "host_title": htitle, "rooms": [r["id"] for r in proj["rooms"]],
                   "bo3": b3, "room_spawns": zsp, "half": half, "yaws": yaws,
                   "room_names": sorted(set(r["name"] for r in proj["rooms"])), "zones": proj["import"]["startroom"]["zones"],
                   "tiles_est": tiles, "tile_cap": cap, "walls": len(proj["walls"]),
                   "fences": proj["import"]["startroom"]["fences"], "doors": [d["id"] for d in proj["doors"]],
                   "door_prices": [d["price"] for d in proj["doors"]],
                   "sealed_doors": proj["import"]["startroom"]["sealed_doors"],
                   "perks": [p.get("name") or p.get("perk") for p in proj["perks"]],
                   "buys": ["%s %s" % (b.get("kind"), b.get("what", "")) for b in proj["buys"]],
                   "zombie_spawns": len(proj["zombie_spawns"]), "props": len(proj["props"]), "placement": pl}
            if coordinate_preview:
                rec["coordinate_transform"] = coordinate_preview["coordinate_transform"]
                rec["alignment_audit"] = coordinate_preview["alignment_audit"]
                rec["alignment_status"] = coordinate_preview["status"]
            else:
                rec["alignment_status"] = "unknown_no_host_anchor"
                rec["runtime_verified"] = False
            if pl is None:
                rec["error"] = "no clear anchor within %d of the host start (dead zone / no navmesh)" % ar
                log("  %s: SKIPPED - %s" % (key, rec["error"]))
                report["packs"].append(rec)
                continue
            pp = M.save_project(proj, os.path.join(MAPS_DIR, key + ".json"))
            rec["project"] = pp
            try:
                ck = M.run_checks(proj)
                rec["checks"] = ["%s: %s" % (lv, tx) for lv, tx in ck["lines"] if lv in ("bad", "warn")]
            except Exception as e:  # noqa: BLE001
                rec["checks"] = ["check error: %s" % e]
            if a.cmd == "build":
                # the importer CLI builds a copy whose project key is GKEY (so every variant's code is the same)
                md = os.path.join(WORK, key)
                os.makedirs(md, exist_ok=True)
                gproj = dict(proj, map=GKEY)
                gproj.pop("remove_hide", None)   # 12-01: the merge adds the shared Remove / Hide code once
                tp = os.path.join(md, "project_%s.json" % GKEY)
                dump(gproj, tp)
                ok, out = run_build(tp, os.path.join(md, "mod"), False)
                pl_src = os.path.join(MAPS_DIR, GKEY + "_plan.json")       # written by the build; kept per variant
                if os.path.isfile(pl_src):
                    import shutil
                    shutil.move(pl_src, os.path.join(md, "plan.json"))
                rec["built"] = ok
                mt = re.search(r"plan\s+.*?: (\d+) tiles in (\d+) rooms \(largest (\d+)\), free per room (-?\d+)", out)
                if mt:
                    rec["tiles"], rec["plan_rooms"], rec["largest"], rec["free_per_room"] = [int(g) for g in mt.groups()]
                rec["build_warnings"] = [l.strip() for l in out.splitlines() if "WARNING" in l]
                if not ok:
                    rec["build_log"] = out[-1500:]
                else:
                    gp = os.path.join(md, "mod", "scripts", "zm_blackwing_import_%s.gsc" % GKEY)
                    with open(gp, encoding="utf-8") as f:
                        sections.append((key, host, f.read()))
                    extras[key] = {"yaw": int(pl.get("yaw", 0) or 0), "mood": info.get("mood"), "padz": plift,
                                   "clear": clear_extra(m, tp)}
            log("  %s: %d rooms, %s tiles (cap %d), %d doors (+%d sealed), %d perks, %d buys, anchor %s (spawn %.0f / middle %.0f "
                "from host start, fit %.0f%%)%s" % (key, len(proj["rooms"]), rec.get("tiles", tiles), cap, len(proj["doors"]),
                                              len(rec["sealed_doors"]), len(proj["perks"]), len(proj["buys"]),
                                              "%s yaw %d" % (pl["anchor"], pl.get("yaw", 0)), pl["dist"],
                                              pl["centre_dist"], 100 * pl["fit"],
                                              "" if rec.get("built", True) else "  BUILD FAILED"))
            report["packs"].append(rec)
    # 12-01 --keep-built: every other variant of the last report stays in the bundle (its saved work project re-built
    # with the current importer, so the merged loader code is the same for all; anchors / rooms unchanged)
    if a.cmd == "build" and old_report:
        done = {p["key"] for p in report["packs"]}
        for p in old_report.get("packs", []):
            if p["key"] in done or not p.get("built"):
                continue
            md = os.path.join(WORK, p["key"])
            tp = os.path.join(md, "project_%s.json" % GKEY)
            otp = os.path.join(old_work, p["key"], "project_%s.json" % GKEY)
            if not os.path.isfile(tp) and os.path.isfile(otp):      # --out: copy the saved work project over
                import shutil
                os.makedirs(md, exist_ok=True)
                shutil.copyfile(otp, tp)
            if not os.path.isfile(tp):
                log("  keep %s: no saved work project - left out" % p["key"])
                continue
            ok, out = run_build(tp, os.path.join(md, "mod"), False)
            pl_src = os.path.join(MAPS_DIR, GKEY + "_plan.json")
            if os.path.isfile(pl_src):
                import shutil
                shutil.move(pl_src, os.path.join(md, "plan.json"))
            rec = dict(p, kept_from=old_report.get("made"), built=ok)
            if ok:
                gp = os.path.join(md, "mod", "scripts", "zm_blackwing_import_%s.gsc" % GKEY)
                with open(gp, encoding="utf-8") as f:
                    sections.append((p["key"], p["host"], f.read()))
                extras[p["key"]] = {"yaw": int((p.get("placement") or {}).get("yaw", 0) or 0),
                                    "padz": pad_lift_of(MAPS.get(p["map"], {}), next((h for h, v in HOSTS.items() if v[0] == p["host"]), "")),
                                    "mood": MAPS.get(p["map"], {}).get("mood"),
                                    "clear": clear_extra(p["map"], tp)}
            else:
                rec["build_log"] = out[-1500:]
            report["packs"].append(rec)
            log("  kept %s (re-built %s)" % (p["key"], "OK" if ok else "FAILED"))
        report["maps"] = [m for m in MAPS if m in set(maps) | set(old_report.get("maps", []))]
        report["hosts"] = [h for h in HOSTS if h in set(hosts) | set(old_report.get("hosts", []))]
        report["base"] += [b for b in old_report.get("base", []) if b["map"] not in maps]
    if a.cmd == "build" and sections:
        os.makedirs(os.path.join(BUNDLE_MOD, "scripts"), exist_ok=True)
        merged = os.path.join(WORK, "zm_blackwing_import_%s.gsc" % GKEY)
        merge(sections, merged, extras)
        gp = os.path.join(BUNDLE_MOD, "scripts", BUNDLE_NAME + ".gsc")
        with open(merged, encoding="utf-8") as f:
            bundle([("zm_blackwing_import_" + GKEY, f.read())], gp)
        with open(os.path.join(BUNDLE_MOD, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"name": "Blackwing Starting Room maps", "author": "Blackwing Station", "version": "0.1",
                       "type": "script",
                       "description": "Our maps' start rooms (%s) on BO7's start areas (%s): one script, one loader with "
                                      "%d variants. OFF unless blackwing_startroom_mode switches it on in a Starting "
                                      "Room match (dvars bw_startroom_key + geo_%s 1)." % (
                                          ", ".join(maps), ", ".join(HOSTS[h][1] for h in hosts), len(sections), GKEY)},
                      f, indent=4)
        res = {"ok": None, "detail": "not compiled"} if a.no_compile else compile_check(gp, BUNDLE_NAME)
        if res.get("gscc"):
            cd = os.path.join(BUNDLE_MOD, "scripts", "compiled")
            os.makedirs(cd, exist_ok=True)
            import shutil
            shutil.copyfile(res["gscc"], os.path.join(cd, BUNDLE_NAME + ".gscc"))   # after the .gsc: newer cache
        report["bundle"] = {"path": gp, "bytes": os.path.getsize(gp), "variants": len(sections),
                            "compile": {k: v for k, v in res.items() if k != "gscc"}}
        log("bundle %s: %d variants, %d bytes: %s" % (gp, len(sections), os.path.getsize(gp), res.get("detail")))
        try:  # 12-01 Test Everything WATCH: queue the start-room test (MUSTAFAR row 7); never raises
            import test_everything_core
            test_everything_core.enqueue("startroom", "mustafar", source="make_startroom build")
        except Exception:  # noqa: BLE001
            pass
        hp, hres = write_hook([p["key"] for p in report["packs"] if p.get("built")], report["maps"], report["hosts"],
                              not a.no_compile)
        report["hook"] = {"path": hp, "compile": {k: v for k, v in hres.items() if k != "gscc"}}
    report["seconds"] = round(time.time() - t0)
    dump(report, report_path)
    log("report %s (%d s)" % (report_path, report["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
