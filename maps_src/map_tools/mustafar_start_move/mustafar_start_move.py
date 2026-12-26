"""mustafar_start_move.py - move the Mustafar starting room to a more open spot.

Why this exists
---------------
The Mustafar start pack (``tools_src/data/maps/imp_mustafar_start.json``,
"Mustafar start room", cut from ``imp_mustafar_m_lf`` by
``tools/startroom/make_startroom.py``, 2026-11-30 05:33) loads in BO7, but
the player spawns hugging a wall: ps1 is (-944, -3504, 126) in room r09
(bounds x -1024..0, y -4096..-3072), only **80 units from the room's west
edge**. Clear radius 80, edge-limited (nearest wall is 432 away).

The same ps1 is in all six Mustafar files (the mantis start pack, the
firefly / hornet / locust / ruby host variants, and the full 135-room
``imp_mustafar.json``), and none of them carries an
``import.start_offset`` -- so the in-game spawn today is exactly the
anchor, 80 clear.

``map_import.py`` already has a helper for cramped starts,
``clear_start()`` (L5126, 11-30: "the player start sat next to a wall
tile every time"), but it only guarantees **24+ clear** and picks the
**nearest** such point to the anchor. At 80 clear the anchor passes its
bar, so it returns (0, 0) -- it would not have fixed this. This tool
maximises openness instead of minimising distance from the anchor.

What the move is
----------------
Stay in r09 (the room the player already starts in) and move the spawn
to the most open point in the start area:

  today:    r09 (-944, -3504, 126)  clear radius 80
  proposed: r09 (-576, -3520, 126)  clear radius 435.2  (5.4x)

Offset from the anchor: start_offset [368.0, -16.0]. The mystery box
stays 237 away, the nearest zombie spawn 308 away, the nearest perk
286 away. No doors or pads exist in the start packs, so nothing else
has to be rewired.

Two things move together, and one thing must NOT move:
  * ``player_spawns`` ps1 -> [-576.0, -3520.0, 126.0] (z = floor_z 118 + 8,
    the same +8 ``map_import.py`` L1410 uses when it creates a spawn).
  * ``import.start_offset`` -> [368.0, -16.0]. The generated gate GSC
    spawns the player at anchor + start_offset (``@SPAWNX@`` / ``@SPAWNY@``,
    ``map_import.py`` L4888), so this is what actually moves the spawn
    in game. Moving ps1 alone would leave the game spawning at the anchor.
  * ``anchor_bo3`` stays [-944.0, -3504.0, 118.0]. It is the map
    placement origin (``to_cell``: ``a7 + x - a3``); moving it would shift
    the WHOLE map on the host. ``anchor_bo7`` and ``yaw`` also stay.

A second, small patch (``mustafar_start_move.patch``, for ``map_import.py``)
makes ``clear_start()`` respect a hand-set start_offset: today
``build_pack`` L5168 overwrites it unconditionally with
``list(clear_start(proj))``, so a rebuild would silently undo this move.
With the patch, a set offset that still validates (in a room, 24+ clear
of every tile) is kept; an unset offset behaves exactly as before.

Ranked alternatives (same measurement, full table in README.md):
  1. r09 (-576, -3520) clear 435.2  <- proposed, clearly best
  2. r08 (-512, -4512) clear 416  -- r08 is NOT in the firefly / hornet /
     ruby packs, so the start room would be missing there
  3. r05 (-1408, -3712) clear 358 -- smaller room
  4. r10 (-640, -2304) clear 231  -- cluttered, centre clear only 32
  5. r06 (-1312, -2848) clear 224 -- cluttered, 31% wall footprint

Openness measurement
--------------------
Clear radius at a point = min(distance to the nearest wall footprint,
distance to the nearest room edge). Wall footprints are the wall boxes
(``center`` / ``half``) -- the same boxes the derived tile footprints are
built from, and the same predicate ``map_maker_core._in_rects`` /
``spawn_pad_placement`` use. When ``map_maker_core`` is importable
(on the PC, with the repo tools on the path) the module uses the real
derived tile rects instead; otherwise it falls back to the wall boxes
and says so in the report. Best point per room is a 32-unit grid scan
(the project's own grid), matching ``map_import.pads_off_tiles``.

Validation (same rules as ``map_maker_spawn_pad_placement`` section 6b)
------------------------------------------------------------------------
A move is refused unless the new spot is inside a named room, is not
inside a wall tile, and clears every wall by at least 24 units
(``clear_start``'s own bar). Zombie spawns, doors, pads, buys and perks
are checked for anything the move would break: the start packs have
0 doors and 0 pads, and the move keeps every zombie spawn, buy and perk
in its room. ``apply_move()`` works on a DEEP COPY and never mutates the
project passed in; ``apply_to_file()`` writes a new file, never
overwrites the original.

This does NOT make BO7 load new BO3 models. It only moves where the
player spawns. Loading BO3 models into BO7 still waits for a supported
loader (Kronos, Hina, or official tools).

Stdlib only. Offline only. No game, launcher, or file access beyond the
project files named on the command line.
"""

import copy
import json
import math
import os
import sys

__all__ = ["openness", "rank_spots", "current_start", "validate_move",
           "apply_move", "apply_to_file", "room_at", "PROPOSAL"]

# The proposal, grounded in tools_src/data/maps/imp_mustafar_start.json
# (main @ c2f86e7 / 700d62e). Same values in all six Mustafar files.
PROPOSAL = {
    "map": "imp_mustafar_start",
    "old": {"room": "r09", "pos": [-944.0, -3504.0, 126.0], "clear": 80.0},
    "new": {"room": "r09", "pos": [-576.0, -3520.0, 126.0], "clear": 435.2},
    "start_offset": [368.0, -16.0],
    "anchor_bo3": [-944.0, -3504.0, 118.0],  # UNCHANGED - map placement origin
}

_MIN_CLEAR = 24.0    # clear_start's own bar (map_import.py L5126)
_GRID_STEP = 32.0     # project grid (imp_mustafar_start import.grid)
_SPAWN_Z_LIFT = 8.0   # ps1 z = floor_z + 8 (map_import.py L1410)


# ---------------------------------------------------------------- rooms

def room_at(rooms, x, y):
    """Room id containing (x, y), or None. Same rule as map_maker_core."""
    for r in rooms:
        b = r.get("bounds") or {}
        if b.get("x0", 0) <= x < b.get("x1", 0) and b.get("y0", 0) <= y < b.get("y1", 0):
            return r["id"]
    return None


def _wall_rects(proj, room_id=None):
    """Wall footprints as (x0, y0, x1, y1, id). Door slabs excluded: a
    doorway is meant to be stood in (same rationale as overlapping_walls
    and spawn_pad_placement)."""
    out = []
    for w in proj.get("walls", []):
        if w.get("purpose") == "door":
            continue
        if room_id is not None and w.get("room") != room_id:
            continue
        c = w["center"]
        h = w["half"]
        out.append((c[0] - h[0], c[1] - h[1], c[0] + h[0], c[1] + h[1], w["id"]))
    return out


def _tile_rects(proj):
    """Real derived tile rects when map_maker_core is importable, else None.
    Same rects run_checks() section 4 and clear_start() use."""
    try:
        import map_maker_core as M
    except Exception:  # noqa: BLE001 - core not on path here; proxy below
        return None
    try:
        plan, cf = M.derive_plan(proj)
        return list(M._tile_rects(plan, cf))
    except Exception:  # noqa: BLE001 - fall back to the wall-box proxy
        return None


def _dist_to_rect(px, py, r):
    x0, y0, x1, y1 = r[0], r[1], r[2], r[3]
    dx = max(x0 - px, 0.0, px - x1)
    dy = max(y0 - py, 0.0, py - y1)
    if dx == 0.0 and dy == 0.0:
        return 0.0  # inside the footprint
    return math.hypot(dx, dy)


def _clear_vs_rects(px, py, rects, z=None):
    """Min distance to any rect, honouring the z band when present.
    Tile rects are (cx, cy, ex, ey, zlo, zhi, is_door, room); wall rects
    are (x0, y0, x1, y1, id)."""
    best = None
    for r in rects:
        if len(r) >= 8:  # tile rect: centre/half form + z band
            if z is not None and not (r[4] <= z + 30 and r[5] >= z + 30):
                continue
            if r[6]:  # door slab: standable, like the wall-box path
                continue
            d = _dist_to_rect(px, py, (r[0] - r[2], r[1] - r[3],
                                       r[0] + r[2], r[1] + r[3]))
        else:
            d = _dist_to_rect(px, py, r)
        if best is None or d < best:
            best = d
    return best if best is not None else float("inf")


# ---------------------------------------------------------------- measure

def openness(proj, room_id, x, y, rects=None):
    """Clear radius at (x, y) in room_id: min(distance to nearest wall /
    tile footprint, distance to nearest room edge). Returns
    (clear, edge_dist, wall_dist, method) where method is "tiles" when
    the real derived tile rects were used, else "wall-boxes"."""
    rooms = {r["id"]: r for r in proj.get("rooms", [])}
    room = rooms.get(room_id)
    if room is None:
        raise ValueError("no room %r in project" % room_id)
    b = room["bounds"]
    edge = min(x - b["x0"], b["x1"] - x, y - b["y0"], b["y1"] - y)
    if rects is None:
        rects = _tile_rects(proj)
    if rects is not None:
        wall = _clear_vs_rects(x, y, rects, z=b.get("floor_z"))
        method = "tiles"
    else:
        wall = _clear_vs_rects(x, y, _wall_rects(proj, room_id))
        method = "wall-boxes"
    return min(edge, wall), edge, wall, method


def _room_area(room):
    b = room["bounds"]
    return (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])


def rank_spots(proj, room_ids=None, step=_GRID_STEP):
    """Best (most open) spawn point per room, ranked by clear radius.
    Returns a list of dicts: room, pos, clear, edge, wall, area,
    wall_footprint_pct, method. Grid step 32 = the project grid.
    Wall rects are built once per room (a full 135-room project scans
    ~20 s uncached; ~1 s cached). Rooms narrower than the 32-unit grid
    step (32-wide slivers) have no grid point to sample and are skipped --
    they cannot hold a spawn anyway."""
    rects = _tile_rects(proj)
    rooms = proj.get("rooms", [])
    if room_ids is not None:
        rooms = [r for r in rooms if r["id"] in room_ids]
    out = []
    for room in rooms:
        b = room["bounds"]
        wr = _wall_rects(proj, room["id"])
        wf = sum((r[2] - r[0]) * (r[3] - r[1]) for r in wr)
        area = _room_area(room)
        best = None
        x = b["x0"] + step
        while x < b["x1"]:
            y = b["y0"] + step
            while y < b["y1"]:
                edge = min(x - b["x0"], b["x1"] - x, y - b["y0"], b["y1"] - y)
                if rects is not None:
                    wall = _clear_vs_rects(x, y, rects, z=b.get("floor_z"))
                    method = "tiles"
                else:
                    wall = _clear_vs_rects(x, y, wr)
                    method = "wall-boxes"
                c = min(edge, wall)
                if best is None or c > best[0]:
                    best = (c, x, y, edge, wall, method)
                y += step
            x += step
        if best is None:
            continue
        out.append({"room": room["id"], "pos": [best[1], best[2]],
                    "clear": best[0], "edge": best[3], "wall": best[4],
                    "area": area, "wall_footprint_pct": 100.0 * wf / area,
                    "walls": len(wr), "method": best[5]})
    out.sort(key=lambda d: -d["clear"])
    return out


def current_start(proj):
    """The spawn the game actually uses: anchor_bo3 + start_offset.
    Returns (room_id, [x, y, z], clear, method)."""
    a3 = proj["anchor_bo3"]
    so = (proj.get("import", {}) or {}).get("start_offset") or [0.0, 0.0]
    x, y = a3[0] + so[0], a3[1] + so[1]
    rid = room_at(proj.get("rooms", []), x, y)
    if rid is None:
        return None, [x, y, a3[2]], 0.0, "wall-boxes"
    c, _e, _w, method = openness(proj, rid, x, y)
    return rid, [x, y, a3[2] + _SPAWN_Z_LIFT], c, method


# ---------------------------------------------------------------- validate

def validate_move(proj, room_id, x, y):
    """Section-6b-style checks for a proposed spawn point. Returns a list
    of (level, text) rows; [] means the move is safe. Levels: bad / warn.
    Checks: inside a named room, not inside a wall tile, clears every
    wall by >= 24, and nothing the move touches (doors / pads / zombie
    spawns / buys / perks) is left dangling -- the move only relocates
    ps1, so those just have to still be in their rooms."""
    rows = []
    rooms = {r["id"]: r for r in proj.get("rooms", [])}
    room = rooms.get(room_id)
    if room is None:
        return [("bad", "room %r does not exist in this project" % room_id)]
    b = room["bounds"]
    if not (b["x0"] <= x < b["x1"] and b["y0"] <= y < b["y1"]):
        return [("bad", "proposed spawn (%.0f, %.0f) is outside room %s "
                        "(bounds %.0f..%.0f, %.0f..%.0f)"
                        % (x, y, room_id, b["x0"], b["x1"], b["y0"], b["y1"]))]
    c, edge, wall, method = openness(proj, room_id, x, y)
    if wall <= 0.0:
        rows.append(("bad", "proposed spawn (%.0f, %.0f) is inside a wall "
                           "footprint in %s" % (x, y, room_id)))
    elif c < _MIN_CLEAR:
        rows.append(("bad", "proposed spawn (%.0f, %.0f) clears the nearest "
                           "wall by only %.0f (need >= %.0f, %s)"
                           % (x, y, c, _MIN_CLEAR, method)))
    if edge < _MIN_CLEAR:
        rows.append(("bad", "proposed spawn (%.0f, %.0f) is only %.0f from "
                           "the %s room edge (need >= %.0f)"
                           % (x, y, edge, room_id, _MIN_CLEAR)))
    # Everything else in the project must still be where it was: the move
    # relocates ps1 only, so any object outside its named room is a
    # pre-existing problem, reported as a warning, not a blocker.
    for layer in ("zombie_spawns", "buys", "perks"):
        for o in proj.get(layer, []) or []:
            if room_at(proj.get("rooms", []), o["pos"][0], o["pos"][1]) != o.get("room"):
                rows.append(("warn", "%s %s names room %s but stands in %s "
                                   "(pre-existing, the move does not touch it)"
                                   % (layer, o.get("id"), o.get("room"),
                                      room_at(proj.get("rooms", []),
                                              o["pos"][0], o["pos"][1]))))
    for pd in proj.get("pads", []) or []:
        for end in ("a", "b"):
            p = pd.get(end)
            if p and room_at(proj.get("rooms", []), p[0], p[1]) is None:
                rows.append(("warn", "pad %s end %s is outside every room "
                                   "(pre-existing, the move does not touch it)"
                                   % (pd.get("id"), end)))
    return rows


# ---------------------------------------------------------------- apply

def apply_move(proj, room_id, x, y, log=None):
    """Return a DEEP COPY of proj with the player spawn moved to (x, y)
    in room_id: ps1 relocated AND import.start_offset set, anchor_bo3 /
    anchor_bo7 / yaw / rooms / walls / doors / zombie spawns untouched.
    Raises ValueError when validate_move() reports a bad row."""
    rows = validate_move(proj, room_id, x, y)
    bad = [t for lvl, t in rows if lvl == "bad"]
    if bad:
        raise ValueError("refusing move to %s (%.0f, %.0f): %s"
                         % (room_id, x, y, "; ".join(bad)))
    new = copy.deepcopy(proj)
    rooms = {r["id"]: r for r in new.get("rooms", [])}
    floor_z = rooms[room_id]["bounds"].get("floor_z", 0.0)
    a3 = new["anchor_bo3"]
    # ps1: relocate (z = floor_z + 8, map_import.py L1410). Keep the id
    # and yaw; if a project somehow has no player spawn, add one.
    ps = new.get("player_spawns") or []
    if ps:
        ps[0]["pos"] = [float(x), float(y), float(floor_z) + _SPAWN_Z_LIFT]
        ps[0]["room"] = room_id
    else:
        new["player_spawns"] = [{"id": "ps1", "pos": [float(x), float(y),
                                 float(floor_z) + _SPAWN_Z_LIFT],
                                 "yaw": 0.0, "room": room_id}]
    # start_offset: what the generated gate GSC actually spawns at.
    new.setdefault("import", {})["start_offset"] = [round(float(x) - a3[0], 1),
                                                    round(float(y) - a3[1], 1)]
    old = PROPOSAL["old"]["pos"]
    new.setdefault("log", []).append(
        "start moved %s (%.0f, %.0f) clear %.0f -> %s (%.0f, %.0f) clear %.0f "
        "(mustafar_start_move.py; anchor_bo3 unchanged)"
        % (PROPOSAL["old"]["room"], old[0], old[1], PROPOSAL["old"]["clear"],
           room_id, x, y, openness(new, room_id, x, y)[0]))
    if log is not None:
        log("start moved to %s (%.0f, %.0f), start_offset %s"
            % (room_id, x, y, new["import"]["start_offset"]))
    return new


def apply_to_file(in_path, out_path, room_id, x, y):
    """Apply the move to a project file, writing a COPY. Never overwrites
    the input: out_path must differ from in_path. Returns the new project
    dict."""
    if os.path.abspath(in_path) == os.path.abspath(out_path):
        raise ValueError("out_path must differ from in_path (never overwrite "
                         "the original project in place)")
    with open(in_path, "r", encoding="utf-8") as f:
        proj = json.load(f)
    new = apply_move(proj, room_id, x, y)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(new, f, indent=1)
        f.write("\n")
    return new


# ---------------------------------------------------------------- CLI

def _load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _report(proj, name):
    rid, pos, clear, method = current_start(proj)
    print("%s: in-game start now %s (%.0f, %.0f) clear %.0f (%s)"
          % (name, rid, pos[0], pos[1], clear, method))
    print("  anchor_bo3 %s (unchanged by any move)  start_offset %s"
          % (proj.get("anchor_bo3"),
             (proj.get("import", {}) or {}).get("start_offset")))
    ranked = rank_spots(proj)
    print("  ranked open spots (best point per room):")
    for i, s in enumerate(ranked, 1):
        mark = "  <- proposed" if (s["room"] == PROPOSAL["new"]["room"]
                                   and s["pos"] == PROPOSAL["new"]["pos"][:2]) else ""
        print("    %d. %s (%.0f, %.0f) clear %.0f  area %.0f  walls %d "
              "(%.1f%% footprint)%s"
              % (i, s["room"], s["pos"][0], s["pos"][1], s["clear"],
                 s["area"], s["walls"], s["wall_footprint_pct"], mark))
    rows = validate_move(proj, PROPOSAL["new"]["room"],
                         PROPOSAL["new"]["pos"][0], PROPOSAL["new"]["pos"][1])
    print("  proposed move validation: %s"
          % ("OK" if not rows else "; ".join("%s: %s" % r for r in rows)))
    return ranked


def main(argv):
    if len(argv) < 2 or argv[1] not in ("report", "propose", "apply"):
        print("usage: mustafar_start_move.py report <project.json...>\n"
              "       mustafar_start_move.py propose <project.json>\n"
              "       mustafar_start_move.py apply <project.json> --out <copy.json>\n"
              "              [--room r09] [--pos -576,-3520]")
        return 2
    cmd = argv[1]
    if cmd in ("report", "propose"):
        for path in argv[2:]:
            _report(_load(path), os.path.basename(path))
        return 0
    # apply
    if len(argv) < 3:
        print("apply needs a project file")
        return 2
    path = argv[2]
    out = None
    room = PROPOSAL["new"]["room"]
    pos = PROPOSAL["new"]["pos"][:2]
    i = 3
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
            i += 2
        elif argv[i] == "--room" and i + 1 < len(argv):
            room = argv[i + 1]
            i += 2
        elif argv[i] == "--pos" and i + 1 < len(argv):
            pos = [float(v) for v in argv[i + 1].split(",")]
            i += 2
        else:
            print("unknown argument: %s" % argv[i])
            return 2
    if out is None:
        print("apply needs --out <copy.json> (never overwrites the original)")
        return 2
    new = apply_to_file(path, out, room, pos[0], pos[1])
    rid, spos, clear, method = current_start(new)
    print("wrote %s: start now %s (%.0f, %.0f) clear %.0f (%s); "
          "anchor_bo3 %s unchanged"
          % (out, rid, spos[0], spos[1], clear, method, new["anchor_bo3"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
