r"""map_generate.py - STARTER LAYOUT GENERATOR for the Blackwing Map Maker (12-01). Headless, offline (py -3.12, no BO7).

A new zombies map starts from a sensible playable layout instead of an empty canvas:

  generate(style="classic", size="medium", seed=None, host=None, name=None, title=None, save=False, kits=None,
           log=print) -> project dict (format blackwing_map_maker, the import-project shape map_import.py builds)

Styles
  classic      spawn room + a ring of rooms behind buyable doors (two ways round), Pack-a-Punch room last (deepest)
  linear       a corridor chain of rooms (snakes after 4), PaP at the far end
  hub          a central hub (the spawn) with branches; large: open arches inside the long branches
  multi_level  2-3 levels (floor_z steps of LEVEL_DZ, laid side by side) joined by stair pads (teleport pads)
  kit_mix      the classic ring with some rooms taken from the saved ROOM KITS (tools\room_kits.py; seeds the three
               starter kits when the library is empty), the rest generated
Sizes small / medium / large = room count (about 5 / 7-8 / 10-12) and room sizes. Every room is a rectangle on a grid,
ROOM_GAP apart, closed by its own wall boxes (import style: src/kind "imported", 64 thick, outside the floor, with
floor_side + back_free so the thin-wall tiler puts tiles flush); a connection = a short "way_" corridor room through
openings cut in both rooms' walls, a door slab (purpose door, targetname = door id) at the deeper room's side, and a
door record (trigger, opens [shallow, deep], zones). Rooms are shrunk (64 per step) until every room fits the per-room
tile budget (Map Maker settings tile_budget 50 and map_import.unit_cap) on the host.

Then, calling the Map Maker helpers (never copies of them):
  host            host given, else host_wizard.recommend on the layout (first host whose tiles fit), else SIZING_HOST
                  with map_maker_core.auto_anchor (map_import.set_host)
  doors / prices  map_doors_auto.propose(reprice=True): BO3 prices by depth 750 / 1000 / 1250 / 1500
  player spawns   map_coop_check.fix_spawns (4, spread, start area), own 2 x 2 group when the navmesh says no
  zombie spawns   spawn_placer.place (per room, door side, host navmesh), own door-side spots where it skips a room
  buyables        map_buyables.auto_place (PaP deepest, box spots, wall-buys, perks spread, armor, Wunderfizz, crafting)
  checks          map_reach.reach_map (every room reachable), budget_heatmap.compute (no red), map_coop_check.check,
                  map_maker_core.validate, dedupe_room_ids.duplicates, room overlaps
  host navmesh    (12-01 h3) nav_check: rooms under half on the host navmesh (map_maker_core.fit_score, the probe /
                  nav survey grid); when the PaP or spawn room is off it, the host's own auto anchor and then the next
                  recommended host are tried; report in project["generate"]["host_navmesh"]
The report goes into project["generate"]. save=True writes data\maps\<key>.json and NEVER overwrites (the key gets
_2, _3 ... when the file exists). Building: py -3.12 tools\map_import.py build data\maps\<key>.json (staging only).

CLI
  py -3.12 tools\map_generate.py <style> <size> [--seed N] [--host zm_sat_firefly] [--name N] [--save]
                                 [--out file.json] [--preview out.png] [--kits a,b]
  py -3.12 tools\map_generate.py styles
"""
import argparse
import contextlib
import copy
import io
import json
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import map_maker_core as M  # noqa: E402

STYLES = ("classic", "linear", "hub", "multi_level", "kit_mix")
SIZES = ("small", "medium", "large")
SIZING_HOST = "zm_sat_firefly"   # densest wall tiles of the probed hosts (Ashes: ~1 tile per 100 units of wall)
GRID = 32.0             # room edges snap to the import grid
ROOM_GAP = 192.0        # between two rooms: 64 wall + 64 corridor + 64 wall
WALL_T = 64.0           # generated wall thickness (outside the room floor)
WALL_H = 256.0          # wall height above the floor (map_maker_core CAP)
SINK = 8.0
DOOR_W = 192.0          # doorway / corridor width
DOOR_MIN_W = 128.0
JAMB = 32.0             # wall kept each side of an opening
LEVEL_DZ = 96.0         # multi_level: floor step per level (inside the navmesh / spawn tolerances of the tools)
LEVEL_GAP = 1024.0      # multi_level: levels sit side by side on x, this far apart
MIN_SIDE = 448.0        # rooms never shrink below this
SHRINK = 64.0
TILE_BUDGET = 50        # Map Maker settings default (map_maker_core.MM_DEFAULTS tile_budget)
MACHINES_MAX = 30       # map_import.MACHINE_MODELS: worst case for the per-room cap before buyables exist

# room sizes per map size: (min side, max side) of a normal room, the spawn room, the hub
DIMS = {"small": {"room": (576, 768), "spawn": (768, 768), "hub": (896, 896)},
        "medium": {"room": (640, 960), "spawn": (832, 768), "hub": (960, 896)},
        "large": {"room": (640, 1024), "spawn": (896, 768), "hub": (1024, 896)}}
BUY_COUNTS = {"small": {"perks": 8, "wallbuys": 4, "box": 2},
              "medium": {"perks": 12, "wallbuys": 6, "box": 3},
              "large": {"perks": 16, "wallbuys": 8, "box": 3}}
NAMES = ["Courtyard", "Workshop", "Storage Bay", "Laboratory", "Great Hall", "Offices", "Armory", "Generator Room",
         "Archives", "Barracks", "Control Room", "Vault", "Mess Hall", "Infirmary", "Chapel", "Garage", "Library",
         "Boiler Room", "Observatory", "Docks"]
ZS_PER_ROOM = 2


def _q(log):
    return log if log else (lambda *a, **k: None)


@contextlib.contextmanager
def _quiet():
    """the helper modules print progress; keep it out of the generator's own log"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield buf


def _snap(v, g=GRID):
    return round(v / g) * g


# ===================================================================================================== layout graphs
def _node(nid, gx, gy, role="room", level=0, kit=None):
    return {"id": nid, "grid": (gx, gy), "role": role, "level": level, "kit": kit}


def graph(style, size, rng=None):
    """-> {"nodes": [...], "edges": [{"a", "b", "kind": door|arch|pad}], "start": node id}. Grid neighbours only
    (|dx| + |dy| == 1, same level) for door / arch edges; pads join levels."""
    if style not in STYLES:
        raise ValueError("style %r: one of %s" % (style, ", ".join(STYLES)))
    if size not in SIZES:
        raise ValueError("size %r: one of %s" % (size, ", ".join(SIZES)))
    n, e = [], []

    def door(a, b, kind="door"):
        e.append({"a": a, "b": b, "kind": kind})

    if style in ("classic", "kit_mix"):
        n.append(_node("spawn", 0, 0, "spawn"))
        if size == "small":
            ring = [(1, 0), (1, 1), (0, 1)]
            for i, g in enumerate(ring):
                n.append(_node("r%d" % (i + 1), *g))
            door("spawn", "r1")
            door("r1", "r2")
            door("r2", "r3")
            door("r3", "spawn")
            n.append(_node("pap", 2, 1, "pap"))
            door("r2", "pap")
        else:
            ring = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
            if size == "large":
                ring = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
            ids = ["r%d" % (i + 1) for i in range(len(ring))]
            for nid, g in zip(ids, ring):
                n.append(_node(nid, *g))
            door("spawn", ids[0])
            door("spawn", ids[4])
            if size == "large":
                for a, b in zip(ids, ids[1:] + ids[:1]):
                    door(a, b)
                n.append(_node("s1", 2, 0))
                door(ids[0], "s1")
                n.append(_node("s2", -2, 0))
                door(ids[4], "s2")
            else:
                for a, b in zip(ids[:4], ids[1:5]):
                    door(a, b)
                n.append(_node("s1", 1, -1))
                door(ids[0], "s1")
            n.append(_node("pap", 0, 2, "pap"))
            door(ids[2], "pap")
    elif style == "linear":
        cnt = {"small": 5, "medium": 7, "large": 10}[size]
        prev = None
        for k in range(cnt):
            row, col = k // 4, k % 4
            if row % 2:
                col = 3 - col
            nid = "spawn" if k == 0 else ("pap" if k == cnt - 1 else "r%d" % k)
            n.append(_node(nid, col, row, "spawn" if k == 0 else ("pap" if k == cnt - 1 else "room")))
            if prev:
                door(prev, nid)
            prev = nid
    elif style == "hub":
        n.append(_node("spawn", 0, 0, "hub"))
        # the north arm (PaP at its end) is one room longer than the rest: PaP stays the deepest room
        arms = {"small": {"e": 1, "w": 1, "n": 2, "s": 0}, "medium": {"e": 2, "w": 2, "n": 3, "s": 1},
                "large": {"e": 3, "w": 3, "n": 4, "s": 2}}[size]
        vec = {"e": (1, 0), "w": (-1, 0), "n": (0, 1), "s": (0, -1)}
        for arm, ln in arms.items():
            prev = "spawn"
            for k in range(1, ln + 1):
                last = arm == "n" and k == ln
                nid = "pap" if last else "%s%d" % (arm, k)
                n.append(_node(nid, vec[arm][0] * k, vec[arm][1] * k, "pap" if last else "room"))
                # large: the 2nd room of a long branch is an open arch off the 1st (one zone, BO3 style)
                door(prev, nid, "arch" if (size == "large" and k == 2 and not last) else "door")
                prev = nid
    elif style == "multi_level":
        levels = {"small": 2, "medium": 2, "large": 3}[size]
        per = {"small": [3, 3], "medium": [4, 4], "large": [4, 4, 4]}[size]
        cells = [(0, 0), (1, 0), (1, 1), (0, 1)]
        prev_last = None
        for L in range(levels):
            ids = []
            for k in range(per[L]):
                if L == 0 and k == 0:
                    nid, role = "spawn", "spawn"
                elif k == 0:
                    nid, role = "l%d_landing" % L, "landing"
                elif L == levels - 1 and k == per[L] - 1:
                    nid, role = "pap", "pap"
                else:
                    nid, role = "l%d_r%d" % (L, k), "room"
                n.append(_node(nid, cells[k][0], cells[k][1], role, L))
                ids.append(nid)
            for a, b in zip(ids, ids[1:]):
                door(a, b)
            if len(ids) == 4 and L == 0:
                door(ids[3], ids[0])      # level 0 is a small ring: two ways round
            if prev_last:
                door(prev_last, ids[0], "pad")
            prev_last = ids[2] if len(ids) > 3 else ids[-1]
    return {"style": style, "size": size, "nodes": n, "edges": e, "start": "spawn"}


def depths(g):
    """doors from the start per node (0-1 BFS: arches and pads are free)"""
    adj = {nd["id"]: [] for nd in g["nodes"]}
    for ed in g["edges"]:
        w = 1 if ed["kind"] == "door" else 0
        adj[ed["a"]].append((ed["b"], w))
        adj[ed["b"]].append((ed["a"], w))
    best = {g["start"]: 0}
    import collections
    dq = collections.deque([g["start"]])
    while dq:
        u = dq.popleft()
        for v, w in adj[u]:
            if v not in best or best[u] + w < best[v]:
                best[v] = best[u] + w
                (dq.appendleft if w == 0 else dq.append)(v)
    return best


# ===================================================================================================== geometry
def _pick_dims(g, size, rng, kits):
    """node id -> [w, h] (multiples of 64); kit nodes get their kit's size (turned when taller than wide)"""
    d = DIMS[size]
    out = {}
    for nd in g["nodes"]:
        if nd.get("kit"):
            k = kits[nd["kit"]]
            w, h = float(k["size"][0]), float(k["size"][1])
            out[nd["id"]] = [w, h]
            continue
        if nd["role"] in ("spawn",):
            w, h = d["spawn"]
        elif nd["role"] == "hub":
            w, h = d["hub"]
        else:
            lo, hi = d["room"]
            w = lo + 64 * rng.randint(0, int((hi - lo) // 64))
            h = lo + 64 * rng.randint(0, int((hi - lo) // 64))
            if nd["role"] == "landing":
                w, h = min(w, 640), min(h, 640)
        out[nd["id"]] = [float(w), float(h)]
    return out


def _layout(g, dims):
    """node id -> room bounds (x0, y0, x1, y1, floor_z): columns / rows as wide as their widest room + ROOM_GAP,
    levels side by side on x"""
    out = {}
    x_off = 0.0
    for L in sorted({nd["level"] for nd in g["nodes"]}):
        nodes = [nd for nd in g["nodes"] if nd["level"] == L]
        gx = sorted({nd["grid"][0] for nd in nodes})
        gy = sorted({nd["grid"][1] for nd in nodes})
        colw = {i: max([dims[nd["id"]][0] for nd in nodes if nd["grid"][0] == i] or [MIN_SIDE]) for i in range(gx[0], gx[-1] + 1)}
        rowh = {j: max([dims[nd["id"]][1] for nd in nodes if nd["grid"][1] == j] or [MIN_SIDE]) for j in range(gy[0], gy[-1] + 1)}
        xc, x = {}, x_off
        for i in range(gx[0], gx[-1] + 1):
            xc[i] = x + colw[i] / 2.0
            x += colw[i] + ROOM_GAP
        yc, y = {}, 0.0
        for j in range(gy[0], gy[-1] + 1):
            yc[j] = y + rowh[j] / 2.0
            y += rowh[j] + ROOM_GAP
        for nd in nodes:
            w, h = dims[nd["id"]]
            cx, cy = _snap(xc[nd["grid"][0]]), _snap(yc[nd["grid"][1]])
            out[nd["id"]] = (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0, L * LEVEL_DZ)
        x_off = x + LEVEL_GAP
    # centre the whole layout on the spawn room (the BO3 anchor sits there)
    s = out[g["start"]]
    ox, oy = _snap((s[0] + s[2]) / 2.0), _snap((s[1] + s[3]) / 2.0)
    return {k: (v[0] - ox, v[1] - oy, v[2] - ox, v[3] - oy, v[4]) for k, v in out.items()}


def _skeleton(name, title, host, style, size, seed):
    import map_import as MI
    return {"format": "blackwing_map_maker", "version": 1, "map": name, "title": title, "bo7map": host,
            "bo7_title": MI.HOST_TITLES.get(host, host), "builder": None, "base_plan": None, "made": M.now(), "saved": "",
            "import": {"source": "tools/map_generate.py", "generator": {"style": style, "size": size, "seed": seed},
                       "note": "starter layout made by map_generate.py; edit it in the Map Maker"},
            "anchor_bo3": [0.0, 0.0, 0.0], "anchor_bo7": [0.0, 0.0, 0.0], "yaw": 0,
            "anchor_note": "set by the host pick", "budget": {"cap": 820, "base": 515, "visible": 0, "radius": 600,
                                                               "layers": "play"},
            "rooms": [], "walls": [], "doors": [], "pads": [], "buys": [], "perks": [], "zombie_spawns": [],
            "player_spawns": [], "props": [], "asset_overrides": {}, "log": []}


def _wall(proj, rid, x0, y0, x1, y1, fz, floor_side=None, purpose="wall", targetname="", src="imported",
          kind="imported", height=WALL_H, back_free=96.0):
    """axis-aligned wall box from its floor rectangle"""
    w = {"id": M.new_id(proj, "gw"), "room": rid, "purpose": purpose, "targetname": targetname,
         "center": M.rd([(x0 + x1) / 2.0, (y0 + y1) / 2.0, fz + (height - SINK) / 2.0]),
         "half": M.rd([(x1 - x0) / 2.0, (y1 - y0) / 2.0, (height + SINK) / 2.0]), "yaw": 0.0,
         "band": M.rd([fz - SINK, fz + height]), "src": src, "kind": kind}
    if floor_side:
        w["floor_side"], w["back_free"] = list(floor_side), back_free
    proj["walls"].append(w)
    return w


def _room_walls(proj, rid, b, fz):
    """four walls outside the floor rectangle; corners belong to the two x-running walls"""
    x0, y0, x1, y1 = b
    t = WALL_T
    _wall(proj, rid, x0 - t, y0 - t, x1 + t, y0, fz, [1, 1])       # south, floor on +y
    _wall(proj, rid, x0 - t, y1, x1 + t, y1 + t, fz, [1, -1])      # north
    _wall(proj, rid, x0 - t, y0, x0, y1, fz, [0, 1])               # west, floor on +x
    _wall(proj, rid, x1, y0, x1 + t, y1, fz, [0, -1])              # east


def _side_depth(proj, rid, b, side):
    """how far the room's own walls reach out past side 'x0' / 'x1' / 'y0' / 'y1' (kits: thin BO3 walls)"""
    x0, y0, x1, y1 = b
    best = 0.0
    for w in proj["walls"]:
        if w["room"] != rid or w["purpose"] == "door":
            continue
        cx, cy = w["center"][0], w["center"][1]
        hx, hy = w["half"][0], w["half"][1]
        if side == "x1" and cx + hx > x1 - 1 and cx - hx < x1 + 160:
            best = max(best, cx + hx - x1)
        elif side == "x0" and cx - hx < x0 + 1 and cx + hx > x0 - 160:
            best = max(best, x0 - (cx - hx))
        elif side == "y1" and cy + hy > y1 - 1 and cy - hy < y1 + 160:
            best = max(best, cy + hy - y1)
        elif side == "y0" and cy - hy < y0 + 1 and cy + hy > y0 - 160:
            best = max(best, y0 - (cy - hy))
    return min(best, ROOM_GAP / 2.0)


def _cut(proj, ax, lo, hi, a0, a1, z0, z1):
    """cut an opening: every non-door wall box crossing the box (along-axis lo..hi, across-axis a0..a1, z0..z1) is
    split into the pieces left of lo and right of hi (ax = the axis the opening runs along: 0 x, 1 y)"""
    cut = 0
    for w in list(proj["walls"]):
        if w["purpose"] == "door" or abs(float(w.get("yaw", 0.0) or 0.0)) > 0.01:
            continue
        c, h = w["center"], w["half"]
        oth = 1 - ax
        if c[ax] + h[ax] <= lo or c[ax] - h[ax] >= hi:
            continue
        if c[oth] + h[oth] <= a0 or c[oth] - h[oth] >= a1:
            continue
        if w["band"][1] <= z0 or w["band"][0] >= z1:
            continue
        w_lo, w_hi = c[ax] - h[ax], c[ax] + h[ax]
        proj["walls"].remove(w)
        cut += 1
        for p0, p1 in ((w_lo, lo), (hi, w_hi)):
            if p1 - p0 < 8.0:
                continue
            nw = copy.deepcopy(w)
            nw["id"] = M.new_id(proj, w["id"] + "_c")
            nc, nh = list(nw["center"]), list(nw["half"])
            nc[ax], nh[ax] = (p0 + p1) / 2.0, (p1 - p0) / 2.0
            nw["center"], nw["half"] = M.rd(nc), M.rd(nh)
            proj["walls"].append(nw)
    return cut


def _connect(proj, ed, rooms, zone_of, depth_of):
    """corridor room + openings + (door) between grid neighbours a, b (node ids; rooms / zone_of / depth_of keyed by
    node id) -> door record or None"""
    a, b = ed["a"], ed["b"]
    ra, rb = rooms[a], rooms[b]
    ba, bb = ra["_b"], rb["_b"]
    fz = ra["bounds"]["floor_z"]
    # order: lo = the room on the low side of the gap
    if ba[2] <= bb[0] + 1:
        ax_gap, lo_r, hi_r = 0, ra, rb
    elif bb[2] <= ba[0] + 1:
        ax_gap, lo_r, hi_r = 0, rb, ra
    elif ba[3] <= bb[1] + 1:
        ax_gap, lo_r, hi_r = 1, ra, rb
    else:
        ax_gap, lo_r, hi_r = 1, rb, ra
    lb, hb = lo_r["_b"], hi_r["_b"]
    along = 1 - ax_gap
    o0 = max(lb[along], hb[along])
    o1 = min(lb[along + 2], hb[along + 2])
    width = min(DOOR_W, math.floor((o1 - o0 - 2 * JAMB) / GRID) * GRID)
    if width < DOOR_MIN_W:
        raise ValueError("rooms %s / %s overlap only %d along the shared side" % (a, b, o1 - o0))
    c = _snap((o0 + o1) / 2.0)
    c = min(max(c, o0 + JAMB + width / 2.0), o1 - JAMB - width / 2.0)
    g0, g1 = lb[ax_gap + 2], hb[ax_gap]            # the gap between the rooms on the gap axis
    s_lo = "x1" if ax_gap == 0 else "y1"
    s_hi = "x0" if ax_gap == 0 else "y0"
    d_lo = _side_depth(proj, lo_r["id"], lb, s_lo)
    d_hi = _side_depth(proj, hi_r["id"], hb, s_hi)
    # openings in both rooms' walls (and in anything else crossing the passage)
    _cut(proj, along, c - width / 2.0, c + width / 2.0, g0 - 48.0, g1 + 48.0, fz - SINK, fz + WALL_H)
    deep, shallow = (b, a) if depth_of.get(b, 0) >= depth_of.get(a, 0) else (a, b)
    if ed["kind"] == "arch":
        deep, shallow = b, a
    rd_, rs_ = rooms[deep], rooms[shallow]
    cid = M.new_id(proj, "way_%s_" % rd_["id"])
    if ax_gap == 0:
        cb = (g0, c - width / 2.0, g1, c + width / 2.0)
    else:
        cb = (c - width / 2.0, g0, c + width / 2.0, g1)
    corr = {"id": cid, "name": "%s door" % rd_["name"] if ed["kind"] == "door" else "%s arch" % rd_["name"],
            "zone": zone_of[shallow], "level": rs_.get("level", 0),
            "bounds": {"x0": cb[0], "y0": cb[1], "x1": cb[2], "y1": cb[3], "floor_z": fz, "ceiling_z": WALL_H}}
    proj["rooms"].append(corr)
    # both corridor mouths: buyables keep clear of them (populate: map_buyables avoids door triggers)
    for gg in (g0, g1):
        proj.setdefault("_mouths", []).append([gg, c, fz] if ax_gap == 0 else [c, gg, fz])
    # corridor side walls: only the free middle of the gap (the rooms' own walls hold the jambs)
    m0, m1 = g0 + d_lo, g1 - d_hi
    if m1 - m0 >= 8.0:
        if ax_gap == 0:
            _wall(proj, cid, m0, cb[1] - WALL_T, m1, cb[1], fz, [1, 1])
            _wall(proj, cid, m0, cb[3], m1, cb[3] + WALL_T, fz, [1, -1])
        else:
            _wall(proj, cid, cb[0] - WALL_T, m0, cb[0], m1, fz, [0, 1])
            _wall(proj, cid, cb[2], m0, cb[2] + WALL_T, m1, fz, [0, -1])
    if ed["kind"] == "arch":
        return None
    # the slab closes the corridor end at the deeper room
    deep_is_hi = rooms[deep] is hi_r
    sx = (g1 - 16.0) if deep_is_hi else (g0 + 16.0)
    did = M.new_id(proj, "door_%s_" % rd_["id"])
    if ax_gap == 0:
        slab = _wall(proj, cid, sx - 8.0, c - width / 2.0, sx + 8.0, c + width / 2.0, fz, None, "door", did,
                     "drawn", "drawn", 192.0)
        trig = {"center": M.rd([sx, c, fz + 48.0]), "half": M.rd([64.0, width / 2.0, 48.0])}
    else:
        slab = _wall(proj, cid, c - width / 2.0, sx - 8.0, c + width / 2.0, sx + 8.0, fz, None, "door", did,
                     "drawn", "drawn", 192.0)
        trig = {"center": M.rd([c, sx, fz + 48.0]), "half": M.rd([width / 2.0, 64.0, 48.0])}
    slab.pop("floor_side", None)
    d = {"id": did, "price": 1000, "zone_a": zone_of[shallow], "zone_b": zone_of[deep], "opens": [rs_["id"], rd_["id"]],
         "flag": "enter_" + did, "trigger": trig, "why": "map_generate: %s -> %s" % (rs_["name"], rd_["name"])}
    proj["doors"].append(d)
    return d


def _free_point(proj, room, near=None, clear=64.0):
    """a floor point of the room at least `clear` from every wall, nearest `near` (default the centre)"""
    b = room["bounds"]
    cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
    near = near or (cx, cy)
    import map_import as MI
    walls = [w for w in proj["walls"] if abs(w["band"][0] - b["floor_z"]) < 200]
    p = MI._free_spot(b, walls, [near[0], near[1], b["floor_z"]], clear=clear)
    return [round(p[0], 1), round(p[1], 1), b["floor_z"]]


def build_geometry(g, dims, name, title, host, seed, kits=None, log=None):
    """rooms + walls + corridors + doors + pads of a layout graph (no spawns / buyables yet) -> (proj, node->room id)"""
    log = _q(log)
    proj = _skeleton(name, title, host, g["style"], g["size"], seed)
    bounds = _layout(g, dims)
    dep = depths(g)
    rooms, zone_of = {}, {}
    names = list(NAMES)
    random.Random(seed).shuffle(names)
    order = sorted(g["nodes"], key=lambda nd: (dep.get(nd["id"], 99), nd["id"] != g["start"], nd["id"]))
    k_name = 0
    # kit rooms first (room_kits.place_kit pastes them with their walls / props / buyables)
    if kits:
        import room_kits as RK
        for nd in order:
            if not nd.get("kit"):
                continue
            x0, y0, x1, y1, fz = bounds[nd["id"]]
            with _quiet():
                draft, rep = RK.place_kit(proj, kits[nd["kit"]]["path"], at=((x0 + x1) / 2.0, (y0 + y1) / 2.0, fz), yaw=0)
            new_id = rep["rooms"][0][1]
            draft["map"], draft["title"] = name, title
            draft["log"] = [ln for ln in draft.get("log", []) if "room kit" not in ln] + [
                "%s map_generate: kit %s placed as %s" % (M.now(), nd["kit"], new_id)]
            proj = draft
            r = M.room_by_id(proj, new_id)
            r["level"] = nd["level"]
            r["kit"] = nd["kit"]
            r["name"] = "%s (kit)" % nd["kit"].replace("_", " ").title()
            b = r["bounds"]
            r["_b"] = (b["x0"], b["y0"], b["x1"], b["y1"])
            rooms[nd["id"]] = r
    for nd in order:
        if nd["id"] in rooms:
            continue
        x0, y0, x1, y1, fz = bounds[nd["id"]]
        if nd["role"] == "spawn" or nd["role"] == "hub":
            rid, nm = "spawn", "Spawn Room"
        elif nd["role"] == "pap":
            rid, nm = "pap_room", "Pack-a-Punch Room"
        elif nd["role"] == "landing":
            rid, nm = nd["id"], "Level %d Landing" % nd["level"]
        else:
            nm = names[k_name % len(names)]
            k_name += 1
            rid = nd["id"]
        if M.room_by_id(proj, rid):
            rid = M.new_id(proj, rid + "_")
        r = {"id": rid, "name": nm, "zone": "", "level": nd["level"],
             "bounds": {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "floor_z": fz, "ceiling_z": fz + WALL_H}}
        r["_b"] = (x0, y0, x1, y1)
        proj["rooms"].append(r)
        rooms[nd["id"]] = r
        _room_walls(proj, rid, (x0, y0, x1, y1), fz)
    # zones: start_zone for the spawn, one per room; an arch joins the deeper room to the shallower one's zone
    for nd in order:
        r = rooms[nd["id"]]
        zone_of[nd["id"]] = "start_zone" if nd["id"] == g["start"] else "zone_" + r["id"]
    for ed in sorted(g["edges"], key=lambda ed: max(dep.get(ed["a"], 0), dep.get(ed["b"], 0))):
        if ed["kind"] == "arch":
            zone_of[ed["b"]] = zone_of[ed["a"]]
    for nid, r in rooms.items():
        r["zone"] = zone_of[nid]
    # connections (pads after)
    for ed in g["edges"]:
        if ed["kind"] == "pad":
            continue
        _connect(proj, ed, rooms, zone_of, dep)
    for ed in g["edges"]:
        if ed["kind"] != "pad":
            continue
        ra, rb = rooms[ed["a"]], rooms[ed["b"]]
        pa = _free_point(proj, ra, clear=96.0)
        pb = _free_point(proj, rb, clear=96.0)
        proj["pads"].append({"id": M.new_id(proj, "pad"), "a": [pa[0], pa[1], pa[2] + 1.0], "b": [pb[0], pb[1], pb[2] + 1.0],
                             "level_a": ra.get("level", 0), "level_b": rb.get("level", 0),
                             "why": "stairs (map_generate: %s -> %s)" % (ra["name"], rb["name"])})
    for r in proj["rooms"]:
        r.pop("_b", None)
        r.setdefault("level", 0)
    s = rooms[g["start"]]["bounds"]
    proj["anchor_bo3"] = [_snap((s["x0"] + s["x1"]) / 2.0), _snap((s["y0"] + s["y1"]) / 2.0), s["floor_z"]]
    node_room = {k: v["id"] for k, v in rooms.items()}
    return proj, node_room


# ===================================================================================================== budget
def room_tiles(proj):
    with _quiet():
        plan = M.derive_plan(proj)[0]
    out = {}
    for r in plan["rooms"]:
        out[r["room"]] = out.get(r["room"], 0) + len(r.get("tiles") or [])
    return out


def tile_limit(proj, machines=None):
    """per-room tiles: the Map Maker tile budget and the loader's third of the free entities (map_import.unit_cap
    with the machine models the map will have; MACHINES_MAX before the buyables exist)"""
    import map_import as MI
    try:
        tb = int(M.mm_settings().get("tile_budget", TILE_BUDGET))
    except Exception:  # noqa: BLE001
        tb = TILE_BUDGET
    mach = MACHINES_MAX if machines is None else machines
    free = proj["budget"]["cap"] - MI.WORK_MARGIN - MI.host_base(proj) - mach
    return min(tb, free // MI.ROOM_SHARE)


def _set_budget_base(proj):
    vals = M.probe_values(proj["bo7map"]) or {}
    try:
        ents = int(vals.get("entities"))
        proj["budget"]["base"] = 520 if ents > 650 else ents   # map_import.set_host's inflated-probe rule
    except (TypeError, ValueError):
        pass


def fit_rooms(g, dims, name, title, host, seed, kits, log, rounds=12):
    """build, shrink rooms over the tile limit (kit rooms over it turn into generated rooms), repeat"""
    for _r in range(rounds):
        proj, node_room = build_geometry(g, dims, name, title, host, seed, kits, log)
        _set_budget_base(proj)
        tiles = room_tiles(proj)
        lim = tile_limit(proj)
        over = [nid for nid, rid in node_room.items() if tiles.get(rid, 0) > lim]
        # a corridor over the limit is impossible (2 short walls + a slab)
        if not over:
            return proj, node_room, tiles, lim
        changed = False
        for nid in over:
            nd = next(n for n in g["nodes"] if n["id"] == nid)
            if nd.get("kit"):
                log("kit %s room has %d tiles > %d on %s: generated room instead" % (nd["kit"], tiles[node_room[nid]],
                                                                                   lim, host))
                nd["kit"] = None
                dims[nid] = list(DIMS[g["size"]]["room"][1:]) * 2
                changed = True
                continue
            w, h = dims[nid]
            if max(w, h) - SHRINK >= MIN_SIDE:
                if w >= h:
                    dims[nid][0] = w - SHRINK
                else:
                    dims[nid][1] = h - SHRINK
                changed = True
        if not changed:
            raise RuntimeError("rooms %s stay over %d tiles on %s even at %d units" % (over, lim, host, MIN_SIDE))
    raise RuntimeError("room sizes did not settle under the tile limit")


# ===================================================================================================== host
def _apply_host(proj, h, anchor=None, log=None):
    """host h + its auto anchor (map_import.set_host); a recommended anchor replaces it"""
    import map_import as MI
    q = copy.deepcopy(proj)
    q["bo7map"] = h
    with _quiet():
        res = M.auto_anchor(q, flat_tol=MI.IMPORT_FLAT_TOL)
    if res is None:
        return None
    with _quiet():
        MI.set_host(q, h, res, log=lambda *a: None)
    if anchor:
        q["anchor_bo7"] = [round(float(v), 1) for v in anchor]
        q["anchor_note"] = "host_wizard.recommend anchor (map_generate %s)" % M.now()
    return q


def pick_host(proj, g, dims, name, title, seed, kits, log, host=None, skip=()):
    """-> (proj on the host with its anchor, host pick report). host given: rebuild sized for it. skip = hosts
    already refused (host navmesh check): recommend's next fitting host is taken instead."""
    rep = {"asked": host or "auto", "tried": []}
    if host and host != "auto":
        if host != proj["bo7map"]:
            proj, _nr, _t, _l = fit_rooms(g, dims, name, title, host, seed, kits, log)
        q = _apply_host(proj, host)
        rep.update(host=host, how="given")
        return (q or proj), rep
    recs = []
    try:
        import host_wizard as HW
        with _quiet():
            recs = HW.recommend(proj, modes=("solo",), log=lambda *a: None)
    except Exception as e:  # noqa: BLE001
        rep["recommend_error"] = str(e)
    for r in recs:
        if not r.get("host") or not r.get("usable") or r["host"] in skip:
            continue
        q = _apply_host(proj, r["host"], r.get("anchor_bo7"))
        if q is None:
            continue
        tiles = room_tiles(q)
        lim = tile_limit(q)
        worst = max(tiles.values() or [0])
        rep["tried"].append({"host": r["host"], "score": r.get("score"), "max_room_tiles": worst, "limit": lim})
        if worst <= lim:
            rep.update(host=r["host"], how="host_wizard.recommend", score=r.get("score"), rank=r.get("rank"))
            return q, rep
    if skip:
        return None, dict(rep, how="no other host fits")
    q = _apply_host(proj, proj["bo7map"])
    rep.update(host=proj["bo7map"], how="fallback (recommend: no host fits the room tiles)" if recs else
               "fallback (host_wizard.recommend unavailable)")
    return (q or proj), rep


# ===================================================================================================== spawns / buyables
def _own_player_spawns(proj, n=4):
    """2 x 2 group round the start point, 160 apart (map_coop_check.SPREAD_PICK)"""
    import map_coop_check as CC
    sp = CC.start_point(proj)
    rid = M.room_at(proj["rooms"], sp[0], sp[1])
    out = []
    for k, (dx, dy) in enumerate(((-80, -80), (80, -80), (-80, 80), (80, 80))[:n]):
        out.append({"id": M.new_id(proj, "ps"), "pos": [sp[0] + dx, sp[1] + dy, sp[2] + 8.0],
                    "yaw": 90.0, "room": rid, "why": "map_generate (no navmesh for fix_spawns)"})
        proj["player_spawns"].append(out[-1])
    return out


def _own_zombie_spawns(proj, rid, need):
    """door-side spots inside the room (64 in from the walls, 200 from player spawns) where spawn_placer skipped it"""
    r = M.room_by_id(proj, rid)
    b = r["bounds"]
    pts = []
    for d in proj["doors"]:
        c = d["trigger"]["center"]
        if b["x0"] - 200 <= c[0] <= b["x1"] + 200 and b["y0"] - 200 <= c[1] <= b["y1"] + 200:
            pts.append((min(max(c[0], b["x0"] + 96), b["x1"] - 96), min(max(c[1], b["y0"] + 96), b["y1"] - 96)))
    pts += [(b["x0"] + 96, b["y0"] + 96), (b["x1"] - 96, b["y1"] - 96), (b["x1"] - 96, b["y0"] + 96),
            (b["x0"] + 96, b["y1"] - 96)]
    ps = [p["pos"] for p in proj["player_spawns"]]
    taken = [z["pos"] for z in proj["zombie_spawns"] if z.get("room") == rid]
    added = []
    for x, y in pts:
        if len(added) >= need:
            break
        if any(math.hypot(x - p[0], y - p[1]) < 200 for p in ps) or any(math.hypot(x - t[0], y - t[1]) < 160 for t in taken):
            continue
        z = {"id": M.new_id(proj, "zsg"), "pos": [round(x, 1), round(y, 1), b["floor_z"]], "room": rid,
             "kind": "map_generate", "near": "door side (navmesh unverified)"}
        proj["zombie_spawns"].append(z)
        taken.append(z["pos"])
        added.append(z)
    return added


def populate(proj, size, log=None):
    """doors + prices, player spawns, zombie spawns, buyables through the Map Maker helpers -> (proj, report)"""
    import map_buyables as MB
    import map_coop_check as CC
    import map_doors_auto as DA
    import spawn_placer as SP
    rep = {}
    with _quiet():
        res = DA.propose(proj, dry_run=True, reprice=True, log=lambda *a: None)
    proj = res["project"]
    rep["doors"] = {"added": len(res["added"]), "fixed": len(res["fixed"]), "repriced": len(res["repriced"]),
                    "prices": sorted({d["price"] for d in proj["doors"]}), "wide_gaps": len(res["wide_gaps"])}
    with _quiet():
        cs = CC.fix_spawns(proj, dry_run=True, players=4, log=lambda *a: None)
    proj = cs["project"]
    rep["player_spawns"] = {"added": len(cs["added"]), "short": cs["short"], "own": 0}
    if cs["short"]:
        proj["player_spawns"] = [s for s in proj["player_spawns"] if s.get("why") != "map_coop_check.fix_spawns"]
        rep["player_spawns"]["own"] = len(_own_player_spawns(proj))
    with _quiet():
        zr = SP.place(proj, per_room=ZS_PER_ROOM, dry_run=True, log=lambda *a: None)
    corr = {r["id"] for r in proj["rooms"] if r["id"].startswith("way_")}
    have = {}
    for z in zr["added"]:
        if z["room"] in corr:
            continue
        z = dict(z, id=M.new_id(proj, "zsp"))
        proj["zombie_spawns"].append(z)
        have[z["room"]] = have.get(z["room"], 0) + 1
    own = 0
    for r in proj["rooms"]:
        if r["id"] in corr:
            continue
        cur = sum(1 for z in proj["zombie_spawns"] if z.get("room") == r["id"])
        if cur < ZS_PER_ROOM:
            own += len(_own_zombie_spawns(proj, r["id"], ZS_PER_ROOM - cur))
    rep["zombie_spawns"] = {"spawn_placer": sum(have.values()), "own_unverified": own,
                            "skipped_by_spawn_placer": len(zr["skipped"])}
    bc = BUY_COUNTS[size]
    # corridor mouths as stand-in door triggers (opens nothing): auto_place keeps every machine DOOR_RADIUS + 48 from
    # a door trigger, so no perk / box ends up in a doorway; they are dropped again right after
    mouths = proj.pop("_mouths", [])
    tmp = [{"id": "_mouth%d" % i, "price": 0, "opens": [], "zone_a": "", "zone_b": "", "flag": "",
            "trigger": {"center": [m[0], m[1], m[2] + 48.0], "half": [64.0, 64.0, 48.0]}} for i, m in enumerate(mouths)]
    proj["doors"] += tmp
    with _quiet():
        br = MB.auto_place(proj, dry_run=True, perk_limit=bc["perks"], wallbuy_limit=bc["wallbuys"],
                           counts={"box": max(0, bc["box"] - sum(1 for b in proj["buys"] if b.get("kind") == "mystery box"))})
    proj = br["project"]
    proj["doors"] = [d for d in proj["doors"] if not str(d["id"]).startswith("_mouth")]
    for lay in ("buys", "perks"):
        for it in proj[lay]:
            it.pop("proposed", None)
    rep["buyables"] = {"placed": {k: sum(1 for p in br["proposals"] if p["key"] == k) for k in sorted({p["key"] for p in br["proposals"]})},
                       "skipped": br["skipped"],
                       "errors": [i["text"] for i in br["issues"] if i["level"] == "error"][:8]}
    return proj, rep


# ===================================================================================================== checks
def overlaps(proj):
    """room pairs whose floors overlap (touching edges are fine)"""
    out = []
    rs = proj["rooms"]
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            if a.get("level", 0) != b.get("level", 0) and abs(a["bounds"]["floor_z"] - b["bounds"]["floor_z"]) > 64:
                continue
            A, B = a["bounds"], b["bounds"]
            if min(A["x1"], B["x1"]) - max(A["x0"], B["x0"]) > 1 and min(A["y1"], B["y1"]) - max(A["y0"], B["y0"]) > 1:
                out.append((a["id"], b["id"]))
    return out


def duplicate_ids(proj):
    out = []
    for layer in M.ALL_ID_LAYERS:
        seen = set()
        for o in proj.get(layer, []) or []:
            if isinstance(o, dict) and o.get("id") is not None:
                if o["id"] in seen:
                    out.append("%s:%s" % (layer, o["id"]))
                seen.add(o["id"])
    return out


def check(proj, log=None):
    """-> {"ok", "reach", "budget", "coop", "overlaps", "duplicates", "validate_bad", "room_tiles", "tile_limit"}"""
    import budget_heatmap as BH
    import map_coop_check as CC
    import map_import as MI
    import map_reach as MR
    with _quiet():
        rm = MR.reach_map(proj)
        bh = BH.compute(proj)
        cc = CC.check(proj, players=4, log=lambda *a: None)
        vrows = [v for v in M.validate(proj) if v["level"] == "bad"]
        # navmesh rows are the host's walking area, not the layout: nav_check / project["generate"]["host_navmesh"]
        vb = [v["text"] for v in vrows if v.get("kind") != "navmesh"]
        nb = [v["text"] for v in vrows if v.get("kind") == "navmesh"]
        mach = MI.machine_models(proj)
    tiles = room_tiles(proj)
    lim = tile_limit(proj, mach)
    over = {k: v for k, v in tiles.items() if v > lim}
    res = {"reach": rm["counts"], "unreachable": [r for r, h in rm["how"].items() if h[0] == "unreachable"],
           "budget": {"counts": bh["counts"], "peak": bh["peak"], "limits": bh["limits"], "fixed": bh["fixed"],
                      "worst": [{"room": w["room"], "live": w["live"], "level": w["level"]} for w in bh["worst"][:5]]},
           "coop": {"ok": cc["ok"], "errors": [i["text"] for i in cc["issues"] if i["level"] == "error"][:6]},
           "overlaps": overlaps(proj), "duplicates": duplicate_ids(proj), "validate_bad": vb[:10], "navmesh_bad": nb[:10],
           "room_tiles": tiles, "tile_limit": lim, "machine_models": mach, "over_limit": over}
    res["ok"] = (not res["unreachable"] and bh["counts"]["red"] == 0 and not res["overlaps"] and not res["duplicates"]
                 and not over and not vb)
    return res


# ===================================================================================================== host navmesh
NAV_ROOM_MIN = 0.5      # a room with under half its floor on the host navmesh = zombies cannot walk most of it
NAV_DEAD = 0.2          # under this the Map Maker's Validate calls the room bad (map_maker_core.validate navmesh rows)
NAV_TRIES = 3           # host / anchor retries when the PaP or the spawn room (or any room: dead) is off the navmesh


def nav_check(proj):
    """rooms off the host navmesh (map_maker_core.fit_score = the probe / nav survey grid the auto anchor, spawn_placer
    and Validate use). -> {"fit", "per_room", "off": [rooms under NAV_ROOM_MIN, corridors left out], "pap_room",
    "start_room", "critical": [pap / spawn rooms among off], "ok"}; {"skipped": why} without host navmesh data"""
    with _quiet():
        fs = M.fit_score(proj, proj["anchor_bo7"], proj.get("yaw", 0))
    if fs is None:
        return {"skipped": "no probe navmesh for %s" % proj["bo7map"], "ok": True, "critical": [], "off": [], "dead": []}
    per = fs["per_room"]
    off = sorted((r for r, v in per.items() if v < NAV_ROOM_MIN and not r.startswith("way_")), key=lambda r: per[r])
    pap = next((b.get("room") for b in proj.get("buys", []) if b.get("kind") == "pap"), None)
    a = proj["anchor_bo3"]
    start = M.room_at(proj["rooms"], a[0], a[1])
    crit = [r for r in off if r in (pap, start)]
    dead = sorted(r for r, v in per.items() if v < NAV_DEAD)
    return {"dead": dead, "host": proj["bo7map"], "anchor_bo7": list(proj["anchor_bo7"]), "fit": fs["total"], "start": fs["start"],
            "per_room": per, "off": off, "pap_room": pap, "start_room": start, "critical": crit, "ok": not crit and not dead}


def _nav_rank(nc):
    return (len(nc.get("critical", [])), len(nc.get("dead", [])), len(nc.get("off", [])), -nc.get("fit", 0.0))


def _own_anchor(proj, log=None):
    """the host's own auto anchor (map_maker_core.auto_anchor) in place of the host_wizard.recommend one"""
    import map_import as MI
    q = copy.deepcopy(proj)
    with _quiet():
        res = M.auto_anchor(q, flat_tol=MI.IMPORT_FLAT_TOL)
    if res is None:
        return None
    a = res["best_yaw0"]["anchor_bo7"]
    if [round(v) for v in a] == [round(v) for v in proj["anchor_bo7"]]:
        return None
    q["anchor_bo7"], q["yaw"] = a, 0
    q["anchor_note"] = "map_generate host navmesh check: auto anchor %s" % M.now()
    return q


def _move_pap(proj, nc, g, node_room):
    """PaP into the deepest non-start room with NAV_ROOM_MIN+ of its floor on the host navmesh -> {from, to} or None"""
    import map_buyables as MB
    pap = next((b for b in proj["buys"] if b.get("kind") == "pap"), None)
    if pap is None:
        return None
    dep = depths(g)
    room_depth = {rid: dep.get(nid, 0) for nid, rid in node_room.items()}
    per = nc["per_room"]
    cands = [r for r in proj["rooms"] if not r["id"].startswith("way_") and r["id"] != nc["start_room"]
             and per.get(r["id"], 0) >= NAV_ROOM_MIN]
    cands.sort(key=lambda r: (-room_depth.get(r["id"], 0), -per.get(r["id"], 0)))
    others = [it["pos"] for it in MB.items(proj) if it["id"] != pap["id"]]
    for r in cands:
        b = r["bounds"]
        cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
        for near in ((cx, cy), (b["x0"] + 160, b["y0"] + 160), (b["x1"] - 160, b["y1"] - 160),
                     (b["x1"] - 160, b["y0"] + 160), (b["x0"] + 160, b["y1"] - 160)):
            pt = _free_point(proj, r, near, clear=96.0)
            if all(math.hypot(pt[0] - o[0], pt[1] - o[1]) >= 128 for o in others):
                frm = pap.get("room")
                MB.move_item(proj, pap["id"], pos=pt)
                pap["room"] = r["id"]
                return {"from": frm, "to": r["id"], "pos": pt}
    return None


# ===================================================================================================== generate
def _kits(names=None, log=None):
    import room_kits as RK
    with _quiet():
        lst = RK.list_kits()
        if not lst:
            RK.seed_kits(log=lambda *a: None)
            lst = RK.list_kits()
    out = {}
    for k in lst:
        if names and k["name"] not in names:
            continue
        if k.get("rooms") != 1:
            continue         # one-room kits: a slot is one room
        kk = RK.load_kit(k["path"])
        kk["path"] = k["path"]
        out[k["name"]] = kk
    return out


def default_name(style, size, seed):
    return "gen_%s_%s_%s" % (style, size, seed)


def unique_key(key):
    """a map key whose data\\maps\\<key>.json does not exist yet (never overwrite)"""
    k, n = key, 1
    while os.path.exists(os.path.join(M.MAPS_DIR, k + ".json")):
        n += 1
        k = "%s_%d" % (key[:36], n)
    return k


def generate(style="classic", size="medium", seed=None, host=None, name=None, title=None, save=False, out=None,
             kits=None, log=print, checks=True):
    """-> project dict (see the module doc). save=True: data\\maps\\<key>.json (never overwritten); out=path: there
    (refused when the file exists)."""
    import map_import as MI
    log = _q(log)
    t0 = time.time()
    seed = int(seed) if seed is not None else random.randint(1, 999999)
    rng = random.Random(seed)
    g = graph(style, size, rng)
    kit_lib = {}
    if style == "kit_mix":
        kit_lib = _kits(kits, log)
        if not kit_lib:
            log("no one-room kits in data\\room_kits: kit_mix falls back to generated rooms")
        slots = [nd for nd in g["nodes"] if nd["role"] == "room"]
        rng.shuffle(slots)
        want = {"small": 2, "medium": 3, "large": 4}[size]
        names = sorted(kit_lib)
        for i, nd in enumerate(slots[:want if names else 0]):
            nd["kit"] = names[i % len(names)]
    dims = _pick_dims(g, size, rng, kit_lib)
    key = MI.key_of(name or default_name(style, size, seed))
    ttl = title or "Generated %s map (%s, seed %d)" % (style.replace("_", " "), size, seed)
    sizing = host if host and host != "auto" else SIZING_HOST
    proj, node_room, tiles, lim = fit_rooms(g, dims, key, ttl, sizing, seed, kit_lib, log)
    log("%s %s seed %d: %d rooms (%d corridors), %d walls, %d doors, %d pads; tiles max %d / %d on %s" % (
        style, size, seed, len(proj["rooms"]), sum(1 for r in proj["rooms"] if r["id"].startswith("way_")),
        len(proj["walls"]), len(proj["doors"]), len(proj["pads"]), max(tiles.values() or [0]), lim, sizing))
    proj, hrep = pick_host(proj, g, dims, key, ttl, seed, kit_lib, log, host)
    log("host %s (%s), anchor %s" % (proj["bo7map"], hrep["how"], proj["anchor_bo7"]))
    proj, prep = populate(proj, size, log)
    proj["map"], proj["title"] = key, ttl
    report = {"style": style, "size": size, "seed": seed, "host": hrep, "populate": prep,
              "nodes": {nd["id"]: {"room": node_room.get(nd["id"]), "role": nd["role"], "level": nd["level"],
                                   "kit": nd.get("kit")} for nd in g["nodes"]}}
    if checks:
        ck = check(proj)
        # budget red: shrink the rooms of the worst spots and build again (at most twice)
        tries = 0
        while ck["budget"]["counts"]["red"] and tries < 2:
            tries += 1
            hot = {w["room"] for w in ck["budget"]["worst"] if w["level"] == "red"}
            for nid, rid in node_room.items():
                if rid in hot and max(dims[nid]) - SHRINK >= MIN_SIDE:
                    i = 0 if dims[nid][0] >= dims[nid][1] else 1
                    dims[nid][i] -= SHRINK
            log("budget red at %s: shrinking and rebuilding" % ", ".join(sorted(hot)))
            proj, node_room, tiles, lim = fit_rooms(g, dims, key, ttl, proj["bo7map"], seed, kit_lib, log)
            proj, hrep = pick_host(proj, g, dims, key, ttl, seed, kit_lib, log, proj["bo7map"])
            proj, prep = populate(proj, size, log)
            proj["map"], proj["title"] = key, ttl
            report.update(host=dict(hrep, how=hrep["how"] + " (after budget shrink)"), populate=prep)
            ck = check(proj)
        report["checks"] = ck
        # host navmesh: PaP / spawn room off the zombie walking area -> next host (auto) or the host's own anchor
        nc = nav_check(proj)
        tried = [dict(nc, per_room=None, how="first pick")]
        best = (proj, hrep, prep, ck, nc)
        skip = {proj["bo7map"]}
        anchor_tried = False
        for _t in range(NAV_TRIES):
            if nc["ok"]:
                break
            bad = nc["critical"] + [r for r in nc["dead"] if r not in nc["critical"]]
            log("host navmesh: %s off the %s navmesh (%s)" % (", ".join(bad), best[0]["bo7map"],
                                                              ", ".join("%s %.0f%%" % (r, 100 * nc["per_room"][r]) for r in bad)))
            cand, how = None, ""
            if not anchor_tried:
                anchor_tried = True
                q = _own_anchor(best[0])
                if q is not None:
                    cand, how = q, "own auto anchor on %s" % q["bo7map"]
                    q, p2 = populate(q, size, log)
                    q["map"], q["title"] = key, ttl
                    cand = (q, dict(best[1], how=best[1]["how"] + " + own auto anchor (host navmesh check)"), p2)
            if cand is None and not (host and host != "auto"):
                q, h2 = pick_host(best[0], g, dims, key, ttl, seed, kit_lib, log, None, skip=skip)
                if q is not None:
                    skip.add(q["bo7map"])
                    q, p2 = populate(q, size, log)
                    q["map"], q["title"] = key, ttl
                    cand, how = (q, dict(h2, how=h2["how"] + " (next host: host navmesh check)"), p2), "next host %s" % q["bo7map"]
            if cand is None:
                break
            ck2 = check(cand[0])
            nc2 = nav_check(cand[0])
            tried.append(dict(nc2, per_room=None, how=how, checks_ok=ck2["ok"]))
            log("  tried %s: critical %s, dead %s, %d rooms off, fit %.0f%%" % (how, nc2["critical"] or "none",
                                                                                nc2["dead"] or "none", len(nc2["off"]),
                                                                       100 * nc2.get("fit", 0)))
            if _nav_rank(nc2) < _nav_rank(best[4]):
                best = (cand[0], cand[1], cand[2], ck2, nc2)
            nc = best[4] if not nc2["ok"] else nc2
            if nc2["ok"] and ck2["ok"]:
                break
        proj, hrep, prep, ck, nc = best
        moved = None
        if nc.get("pap_room") in nc.get("critical", []):
            # last resort: the Pack-a-Punch moves to the deepest room that IS on the host navmesh
            moved = _move_pap(proj, nc, g, node_room)
            if moved:
                log("host navmesh: Pack-a-Punch moved %s -> %s (on navmesh)" % (moved["from"], moved["to"]))
                ck = check(proj)
                nc = nav_check(proj)
                tried.append(dict(nc, per_room=None, how="PaP moved to %s" % moved["to"], checks_ok=ck["ok"]))
        report.update(host=hrep, populate=prep, checks=ck)
        report["host_navmesh"] = {"ok": nc["ok"], "host": proj["bo7map"], "fit": nc.get("fit"),
                                  "off_rooms": nc.get("off", []), "critical": nc.get("critical", []),
                                  "dead_rooms": nc.get("dead", []),
                                  "pap_room": nc.get("pap_room"), "start_room": nc.get("start_room"),
                                  "skipped": nc.get("skipped"), "pap_moved": moved,
                                  "tried": [{k: v for k, v in t.items() if k != "per_room"} for t in tried]}
        if not nc["ok"]:
            log("host navmesh: still %s off after %d tries (kept the best)" % (nc["critical"] + nc["dead"], len(tried) - 1))
        log("checks: %s - unreachable %d, budget %s (peak %d), overlaps %d, duplicate ids %d, rooms over %d tiles: %d, "
            "co-op %s" % ("OK" if ck["ok"] else "PROBLEMS", len(ck["unreachable"]), ck["budget"]["counts"],
                          ck["budget"]["peak"], len(ck["overlaps"]), len(ck["duplicates"]), ck["tile_limit"],
                          len(ck["over_limit"]), "ok" if ck["coop"]["ok"] else ck["coop"]["errors"][:2]))
    report["seconds"] = round(time.time() - t0, 1)
    proj["generate"] = report
    proj["log"] = [ln for ln in proj.get("log", []) if "map_generate" in ln or "kit" in ln][-6:] + [
        "%s map_generate %s %s seed %d on %s" % (M.now(), style, size, seed, proj["bo7map"])]
    if save or out:
        if out:
            if os.path.exists(out):
                raise FileExistsError("%s exists: map_generate never overwrites" % out)
            path = out
        else:
            proj["map"] = unique_key(key)
            path = os.path.join(M.MAPS_DIR, proj["map"] + ".json")
        report["written"] = M.save_project(proj, path)
        log("written %s" % report["written"])
    return proj


def preview(proj, path):
    """top-down picture: tools\\minimap_preview.render (minimap v2 sheets) -> png path"""
    import minimap_preview as MP
    with _quiet():
        r = MP.render(proj, path)
    return r["png"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("style", help="|".join(STYLES) + " | styles")
    ap.add_argument("size", nargs="?", default="medium", choices=SIZES)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--host", help="BO7 host map (default: host_wizard.recommend)")
    ap.add_argument("--name", help="map key (imp_ is added)")
    ap.add_argument("--title")
    ap.add_argument("--save", action="store_true", help="write data\\maps\\<key>.json (never overwrites)")
    ap.add_argument("--out", help="write the project here instead (refused when it exists)")
    ap.add_argument("--preview", help="top-down PNG of the result")
    ap.add_argument("--kits", help="kit_mix: kit names to use (comma list)")
    a = ap.parse_args(argv)
    if a.style == "styles":
        for s in STYLES:
            print(s)
        return 0
    proj = generate(a.style, a.size, a.seed, a.host, a.name, a.title, a.save, a.out,
                    a.kits.split(",") if a.kits else None)
    if a.preview:
        print("preview %s" % preview(proj, a.preview))
    return 0 if proj["generate"].get("checks", {}).get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
