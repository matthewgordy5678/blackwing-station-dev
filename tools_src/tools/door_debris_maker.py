#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""door_debris_maker.py - Door & Debris Maker for Blackwing Station (12-01).

One list of every door and debris pile of a map: price, which rooms / zones it
opens, kind (door vs debris), depth from the start. Headless, offline,
stdlib-only (Python 3.12). Edits always write a COPY, never the source.

    py -3.12 tools\door_debris_maker.py list data\maps\harvest.json
    py -3.12 tools\door_debris_maker.py validate data\maps\harvest.json
    py -3.12 tools\door_debris_maker.py set-price data\maps\harvest.json door_chapel 1250
    py -3.12 tools\door_debris_maker.py set-opens data\maps\harvest.json door_chapel square chapel
    py -3.12 tools\door_debris_maker.py add --kind debris data\maps\harvest.json --x 0 --y -1024 --opens square docks --price 1000
    py -3.12 tools\door_debris_maker.py remove data\maps\harvest.json door_chapel
    py -3.12 tools\door_debris_maker.py reprice data\maps\harvest.json [--write]

What "door" and "debris" mean here (grounded in the repo at HEAD b4b3578; see
AUDIT.md for file+line citations):

* A DOOR is one row of a map project's ``doors`` list:
  ``{id, price, zone_a, zone_b, opens:[room ids], flag, trigger:{center, half}}``
  (map_maker_core.py ``add_door`` / ``set_door_opens``). map_import.py turns
  every row into one buyable GSC door row ``"id,x,y,z,price,slab_room,axis"``
  and the game buys it with USE for Essence, like a BO3 door.
* DEBRIS is the same door row carrying ``marker_kind: "zombie_debris"``
  (a BO3 ``trigger_use`` with targetname ``zombie_debris``). There is NO
  separate debris system in map_import.py or in the emitted GSC: debris is a
  door with a debris label, a debris price tier (1000 / 1250 instead of
  750 / 1000 / 1250 / 1500) and debris look-alike fill (lookalike.py
  ``DOOR_FILL["debris"]``). This maker never claims otherwise: ``kind`` is
  derived from the marker fields, and a debris row is validated and emitted
  exactly like a door row.

Relationship to map_doors_auto.py (the existing auto tool): that tool FINDS
doorways and SETS prices automatically. This maker is the LIST + EDIT front
end for the doors it (and the importer) produced: see them all, fix one price
or one ``opens`` pair by hand, add or remove one row, check the whole list.
It re-implements that tool's small classification rules (``is_debris``,
``price_locked``) with citations instead of importing it, so it stays
standalone and stdlib-only.

Safety rules (team rules, see README.md): writes go to a ``<stem>_ddm.json``
COPY next to the source unless ``--out`` names another file; the source is
never overwritten; ``--in-place`` does not exist on purpose. No game files,
no network, no BO7 launch.
"""

import argparse
import copy
import json
import os
import sys
from collections import Counter, deque

VERSION = "1.0.0"

DEPTH_PRICES = [750, 1000, 1250, 1500]   # BO3 doors by depth from the start
DEBRIS_PRICES = [1000, 1250]             # BO3 debris piles
# map_doors_auto.py:35 DEBRIS_PRICES / :34 DEPTH_PRICES (same tiers, cited).
PRICE_STEPS = (750, 1000, 1250, 1500, 2000, 2500)  # prices BO3 actually uses

MARKER_KIND_FIELDS = ("marker_kind", "kind", "id", "why", "marker_name")


# ===================================================================================================== loading
class MakerError(Exception):
    """A user-facing error: bad file, bad id, bad value. CLI prints it, exits 2."""


def load_project(path):
    """JSON -> project dict. Refuses marker/source files, which are not projects.

    Marker files (``*_markers.json``) carry ``doors`` rows shaped
    ``{name, flag, pos, along, width, cost, zones, slabs}`` - source data for
    the importer, not editable project rows. Editing one as if it were a
    project would silently destroy it, so it is an error, not a warning.
    """
    with open(path, "r", encoding="utf-8") as fh:
        proj = json.load(fh)
    if not isinstance(proj, dict):
        raise MakerError("%s: project JSON must be an object, got %s"
                         % (path, type(proj).__name__))
    if "rooms" not in proj or "doors" not in proj:
        raise MakerError("%s: not a map project (needs 'rooms' and 'doors' keys)"
                         % path)
    if not isinstance(proj["rooms"], list) or not isinstance(proj["doors"], list):
        raise MakerError("%s: 'rooms' and 'doors' must be lists" % path)
    if _looks_like_marker_file(proj):
        raise MakerError(
            "%s: this is a MARKER file (doors are {name, pos, cost, zones} source "
            "rows), not an editable map project - run the importer / "
            "map_doors_auto.py on it instead" % path)
    return proj


def _looks_like_marker_file(proj):
    doors = proj.get("doors") or []
    if not doors:
        return False
    markerish = 0
    for d in doors:
        if isinstance(d, dict) and "id" not in d and "name" in d and "cost" in d:
            markerish += 1
    return markerish > 0 and markerish == len(doors)


def save_copy(proj, src_path, out=None, suffix="_ddm"):
    """Write proj to a COPY next to the source (never the source). -> out path."""
    if out is None:
        stem, ext = os.path.splitext(os.path.abspath(src_path))
        out = stem + suffix + (ext or ".json")
    if os.path.abspath(out) == os.path.abspath(src_path):
        raise MakerError("refusing to overwrite the source project %s "
                         "(edits always go to a copy)" % src_path)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(proj, fh, indent=1, sort_keys=False)
        fh.write("\n")
    return out


# ===================================================================================================== classification
def is_debris(door):
    """'debris' when a marker field says so - same rule as
    map_doors_auto.py:64-66 is_debris (marker_kind / kind / id / why /
    marker_name containing 'debris' or 'junk'). Anything else is a 'door'."""
    text = " ".join(str(door.get(k, "")) for k in MARKER_KIND_FIELDS).lower()
    return "debris" in text or "junk" in text


def kind_of(door):
    return "debris" if is_debris(door) else "door"


def price_locked(door):
    """True = the owner / BO3 set this price: reprice keeps it unless forced.
    Same rule as map_doors_auto.py:69-75 price_locked (price_owner /
    price_from set, or a hand-made / BO3-sheet door carrying no 'why')."""
    if door.get("price_owner") or door.get("price_from"):
        return True
    return not str(door.get("why", ""))


def room_by_id(proj, room_id):
    for room in proj.get("rooms", []):
        if isinstance(room, dict) and room.get("id") == room_id:
            return room
    return None


def room_zones(proj):
    """{room id: zone} for every room that has one."""
    return {r["id"]: r.get("zone", "") for r in proj.get("rooms", [])
            if isinstance(r, dict) and r.get("id")}


def start_room_id(proj):
    """The start room: the room of the first player spawn, else rooms[0]."""
    for spawn in proj.get("player_spawns", []) or []:
        room = spawn.get("room") if isinstance(spawn, dict) else None
        if room and room_by_id(proj, room):
            return room
    rooms = proj.get("rooms", [])
    return rooms[0]["id"] if rooms and isinstance(rooms[0], dict) else None


def _touch(ba, bb, gap=8.0):
    """Shared edge of two room bounds -> (axis, coord, lo, hi) or None.
    Same shape as map_import._touch (gap=8.0): axis 0 = the rooms share an
    x edge (side by side in x), coord is that x, lo/hi the overlap in y;
    axis 1 = they share a y edge. A corner touch (zero overlap) is None."""
    if abs(ba["x1"] - bb["x0"]) <= gap or abs(bb["x1"] - ba["x0"]) <= gap:
        lo, hi = max(ba["y0"], bb["y0"]), min(ba["y1"], bb["y1"])
        if hi - lo > 0:
            # the shared line is the touching edge itself, not the midpoint
            coord = ba["x1"] if abs(ba["x1"] - bb["x0"]) <= gap else bb["x1"]
            return 0, coord, lo, hi
    if abs(ba["y1"] - bb["y0"]) <= gap or abs(bb["y1"] - ba["y0"]) <= gap:
        lo, hi = max(ba["x0"], bb["x0"]), min(ba["x1"], bb["x1"])
        if hi - lo > 0:
            coord = ba["y1"] if abs(ba["y1"] - bb["y0"]) <= gap else bb["y1"]
            return 1, coord, lo, hi
    return None


def _wall_aabb(wall):
    """2D axis-aligned footprint of a (possibly turned) wall box.
    Same maths as map_maker_core._wall_aabb."""
    import math
    cx, cy = wall["center"][0], wall["center"][1]
    hx, hy = wall["half"][0], wall["half"][1]
    a = math.radians(float(wall.get("yaw", 0) or 0))
    ex = abs(math.cos(a)) * hx + abs(math.sin(a)) * hy
    ey = abs(math.sin(a)) * hx + abs(math.cos(a)) * hy
    return cx - ex, cy - ey, cx + ex, cy + ey


def _point_aabb_dist(x, y, box):
    x0, y0, x1, y1 = box
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return (dx * dx + dy * dy) ** 0.5


def _border_open(proj, ra, rb):
    """True = players can walk between these touching rooms without a door:
    some sample point on their shared edge is > 24 from every solid wall.
    Same test as map_import._room_doors (WALL_CLEAR 24, 32-unit samples):
    a door's own slab (purpose 'door') does NOT close the border - it is the
    door link, not a wall."""
    t = _touch(ra["bounds"], rb["bounds"])
    if not t:
        return False
    axis, coord, lo, hi = t
    fz = float(ra["bounds"].get("floor_z", 0.0))
    bb = {"x0": min(ra["bounds"]["x0"], rb["bounds"]["x0"]),
          "x1": max(ra["bounds"]["x1"], rb["bounds"]["x1"]),
          "y0": min(ra["bounds"]["y0"], rb["bounds"]["y0"]),
          "y1": max(ra["bounds"]["y1"], rb["bounds"]["y1"])}
    solid = []
    for wall in proj.get("walls", []) or []:
        if not isinstance(wall, dict) or wall.get("purpose") == "door":
            continue
        try:
            cx, cy, cz = wall["center"]
            hx, hy, hz = wall["half"]
        except (KeyError, TypeError, ValueError):
            continue
        if not (bb["x0"] - 64 <= cx <= bb["x1"] + 64
                and bb["y0"] - 64 <= cy <= bb["y1"] + 64
                and cz - hz <= fz + 192 and cz + hz >= fz):
            continue
        solid.append(wall)
    n = max(1, int((hi - lo) / 32.0))
    for k in range(n + 1):
        s = lo + (hi - lo) * k / n
        x, y = (coord, s) if axis == 0 else (s, coord)
        if all(_point_aabb_dist(x, y, _wall_aabb(w)) > 24.0 for w in solid):
            return True
    return False


def room_distances(proj):
    """{room id: fewest doors to reach it from the start} - 0-1 BFS over:
    rooms of one level whose boxes touch along an edge no wall closes
    (free), door 'opens' pairs (that door). This mirrors
    map_import._room_doors (same touch gap, same 24-unit wall clearance,
    same door-slab rule) EXCEPT pads are not modelled: a room reachable
    only by pad reads as unreachable here. Rooms missing = unreachable."""
    rooms = [r for r in proj.get("rooms", []) if isinstance(r, dict) and r.get("id")]
    by_id = {r["id"]: r for r in rooms}
    edges = {r["id"]: [] for r in rooms}   # room -> [(other room, door id or None)]
    door_pair = set()
    for door in proj.get("doors", []) or []:
        opens = [r for r in (door.get("opens") or []) if r in by_id]
        if len(opens) >= 2 and opens[0] != opens[1]:
            door_pair.add(frozenset(opens[:2]))
            edges[opens[0]].append((opens[1], door.get("id")))
            edges[opens[1]].append((opens[0], door.get("id")))
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if ra.get("level", 0) != rb.get("level", 0):
                continue
            if frozenset((ra["id"], rb["id"])) in door_pair:
                continue
            if _border_open(proj, ra, rb):
                edges[ra["id"]].append((rb["id"], None))
                edges[rb["id"]].append((ra["id"], None))
    start = start_room_id(proj)
    dist = {}
    if start in by_id:
        dist[start] = 0
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for nxt, did in edges[cur]:
                cost = dist[cur] + (1 if did else 0)
                if nxt not in dist or cost < dist[nxt]:
                    dist[nxt] = cost
                    if did:
                        queue.append(nxt)
                    else:
                        queue.appendleft(nxt)
    return dist


def door_depths(proj):
    """{door id: depth} - 1 + the fewest doors to reach the nearer of its
    rooms from the start, over the room graph (free walk-through edges +
    door pairs). None = neither room is reachable from the start.
    Mirrors map_import._room_doors except pads are not modelled (see
    room_distances); map_doors_auto (door_depths over _room_doors) is the
    authority for pricing."""
    dist = room_distances(proj)
    out = {}
    for door in proj.get("doors", []) or []:
        best = None
        for room in (door.get("opens") or []):
            if room in dist:
                n = dist[room] + 1
                best = n if best is None else min(best, n)
        out[door.get("id")] = best
    return out


def depth_price(depth, debris=False):
    """BO3 price tier for a door depth (map_doors_auto.py:77-79 depth_price)."""
    tiers = DEBRIS_PRICES if debris else DEPTH_PRICES
    if depth is None:
        return tiers[-1]
    return tiers[max(0, min(depth - 1, len(tiers) - 1))]


def door_slabs(proj, door_id):
    """Slab walls blocking this door (map_maker_core.py door_slabs: walls with
    purpose 'door' and targetname == the door id)."""
    return [w for w in proj.get("walls", []) or []
            if isinstance(w, dict) and w.get("purpose") == "door"
            and w.get("targetname") == door_id]


# ===================================================================================================== list view
def list_rows(proj):
    """One normalized row per door, in project order: the list view."""
    depths = door_depths(proj)
    zones = room_zones(proj)
    rows = []
    for door in proj.get("doors", []) or []:
        opens = list(door.get("opens") or [])
        rows.append({
            "id": door.get("id", "?"),
            "kind": kind_of(door),
            "price": door.get("price"),
            "opens": opens,
            "opens_zones": [zones.get(r, "?") for r in opens],
            "zone_a": door.get("zone_a", ""),
            "zone_b": door.get("zone_b", ""),
            "flag": door.get("flag", ""),
            "depth": depths.get(door.get("id")),
            "slabs": len(door_slabs(proj, door.get("id"))),
            "locked": price_locked(door),
            "trigger": (door.get("trigger") or {}).get("center"),
        })
    return rows


def format_list(proj, kind=None, sort="id"):
    """The one-list view as text lines (header + one line per door + totals)."""
    rows = [r for r in list_rows(proj) if kind in (None, "all") or r["kind"] == kind]
    if sort == "price":
        rows.sort(key=lambda r: (r["price"] is None, r["price"] or 0, r["id"]))
    elif sort == "depth":
        rows.sort(key=lambda r: (r["depth"] is None, r["depth"] or 0, r["id"]))
    else:
        rows.sort(key=lambda r: str(r["id"]))
    lines = []
    lines.append("%-22s %-7s %6s  %-28s %-28s %5s %5s" % (
        "ID", "KIND", "PRICE", "OPENS (rooms)", "ZONES (zone_a -> zone_b)",
        "DEPTH", "SLABS"))
    lines.append("-" * 112)
    for r in rows:
        opens = " -> ".join(r["opens"]) if r["opens"] else "-"
        zones = "%s -> %s" % (r["zone_a"] or "?", r["zone_b"] or "?")
        price = "-" if r["price"] is None else str(r["price"])
        lines.append("%-22s %-7s %6s  %-28s %-28s %5s %5s" % (
            str(r["id"])[:22], r["kind"], price, opens[:28], zones[:28],
            "-" if r["depth"] is None else r["depth"], r["slabs"]))
    n_door = sum(1 for r in rows if r["kind"] == "door")
    n_deb = sum(1 for r in rows if r["kind"] == "debris")
    total = sum(r["price"] for r in rows if isinstance(r["price"], (int, float)))
    lines.append("-" * 112)
    lines.append("%d doors + %d debris = %d rows | total price of all listed: %d Essence"
                 % (n_door, n_deb, len(rows), total))
    return "\n".join(lines) + "\n"


# ===================================================================================================== validation
def validate(proj):
    """-> {"errors": [...], "warnings": [...]}; each item is
    {"code", "door", "message"}. Errors block a build; warnings need a look.

    Checks (all grounded in real repo data - see AUDIT.md):
      DUP_ID / NO_ID      every door needs one unique id
      PRICE_MISSING / PRICE_NON_INT / PRICE_NEGATIVE   price must be an int >= 0
      PRICE_ZERO        free door: allowed (Survival arena) but confirm it
      OPENS_TOO_FEW     a door needs two rooms (the common real-data case is
                        ONE room: the importer / map_doors_auto link-fix has
                        not run yet - see AUDIT.md section 5)
      OPENS_DUP_ROOM / OPENS_UNKNOWN_ROOM   duplicate / dangling room refs
      ZONE_MISMATCH     zone_a/zone_b drifted from the opens rooms' zones
                        (83 rows in real repo data, e.g. imp_giant_fb
                        door_new8: zone_a 'zone_r01' vs room zone 'zone_l0_z0')
      FLAG_MISSING / FLAG_DUP   the GSC buy path keys off the flag
      NO_TRIGGER        no trigger block = no USE prompt in game
      NO_SLAB           no slab wall: nothing blocks the doorway before the
                        door is bought (map_import.py warns the same way)
      UNREACHABLE       neither opens room reachable from the start (doors
                        graph) - the zone behind it can never open
      DEBRIS_PRICE_OFF_TIER  debris price outside the BO3 debris tiers
                        (1000 / 1250) with no owner/BO3 price lock
    """
    errors, warnings = [], []

    def err(code, door, msg):
        errors.append({"code": code, "door": door, "message": msg})

    def warn(code, door, msg):
        warnings.append({"code": code, "door": door, "message": msg})

    doors = proj.get("doors", []) or []
    rooms = room_by_id_map(proj)
    depths = door_depths(proj)
    ids = Counter(d.get("id") for d in doors if isinstance(d, dict))
    flags = Counter(d.get("flag") for d in doors
                    if isinstance(d, dict) and d.get("flag"))

    for door in doors:
        if not isinstance(door, dict):
            err("NOT_A_ROW", "?", "door row is not an object: %r" % (door,))
            continue
        did = door.get("id") or "?"
        if not door.get("id"):
            err("NO_ID", did, "door row has no 'id'")
        elif ids[door["id"]] > 1:
            err("DUP_ID", did, "door id %r appears %d times"
                % (door["id"], ids[door["id"]]))
        price = door.get("price")
        if price is None:
            err("PRICE_MISSING", did, "no 'price'")
        elif isinstance(price, bool) or not isinstance(price, (int, float)):
            err("PRICE_NON_INT", did, "price %r is not a number" % (price,))
        elif price < 0:
            err("PRICE_NEGATIVE", did, "price %s is negative" % (price,))
        elif price == 0:
            warn("PRICE_ZERO", did, "price 0: free door - confirm it is meant "
                 "to be free (Survival arena doors are free)")
        if not door.get("flag"):
            warn("FLAG_MISSING", did, "no 'flag' (GSC buy path keys off it)")
        elif flags[door["flag"]] > 1:
            err("FLAG_DUP", did, "flag %r is used by %d doors"
                % (door["flag"], flags[door["flag"]]))
        trigger = door.get("trigger")
        if not isinstance(trigger, dict) or not trigger.get("center"):
            err("NO_TRIGGER", did, "no trigger.center - no USE prompt in game")
        opens = door.get("opens") or []
        if not isinstance(opens, list):
            err("OPENS_NOT_LIST", did, "'opens' is not a list: %r" % (opens,))
            opens = []
        if len(opens) < 2:
            err("OPENS_TOO_FEW", did, "opens %s: a door needs two rooms "
                "(run map_doors_auto.py's link-fix, or set-opens by hand)"
                % (opens,))
        if len(set(opens)) != len(opens):
            err("OPENS_DUP_ROOM", did, "opens lists a room twice: %s" % (opens,))
        for room in opens:
            if room not in rooms:
                err("OPENS_UNKNOWN_ROOM", did, "opens names unknown room %r" % (room,))
        zones = [rooms[r].get("zone", "") for r in opens if r in rooms]
        if len(zones) >= 2:
            if door.get("zone_a", "") != zones[0] or door.get("zone_b", "") != zones[1]:
                warn("ZONE_MISMATCH", did, "zone_a/zone_b %r/%r do not match the "
                     "opens rooms' zones %r/%r - refresh with set-opens"
                     % (door.get("zone_a"), door.get("zone_b"), zones[0], zones[1]))
        elif len(zones) == 1 and door.get("zone_a", "") != zones[0]:
            warn("ZONE_MISMATCH", did, "zone_a %r does not match the opens "
                 "room's zone %r" % (door.get("zone_a"), zones[0]))
        if door.get("id") and not door_slabs(proj, door["id"]):
            warn("NO_SLAB", did, "no slab wall (purpose 'door', targetname = id): "
                 "nothing blocks the doorway before the door is bought")
        if depths.get(door.get("id")) is None and len(opens) >= 1:
            warn("UNREACHABLE", did, "neither opens room is reachable from the "
                 "start (no door chain and no open walk-through edge; rooms "
                 "reached only by pad also read as unreachable here - see README)")
        if is_debris(door) and isinstance(price, (int, float)) and not price_locked(door):
            if price not in DEBRIS_PRICES:
                warn("DEBRIS_PRICE_OFF_TIER", did, "debris price %s is outside "
                     "the BO3 debris tiers %s" % (price, DEBRIS_PRICES))
    return {"errors": errors, "warnings": warnings}


def room_by_id_map(proj):
    return {r["id"]: r for r in proj.get("rooms", [])
            if isinstance(r, dict) and r.get("id")}


def format_report(report):
    lines = []
    for item in report["errors"]:
        lines.append("ERROR   [%s] %s: %s" % (item["code"], item["door"], item["message"]))
    for item in report["warnings"]:
        lines.append("WARNING [%s] %s: %s" % (item["code"], item["door"], item["message"]))
    lines.append("%d errors, %d warnings" % (len(report["errors"]), len(report["warnings"])))
    return "\n".join(lines) + "\n"


# ===================================================================================================== edits
def _find_door(proj, door_id):
    for door in proj.get("doors", []) or []:
        if isinstance(door, dict) and door.get("id") == door_id:
            return door
    raise MakerError("no door with id %r in this project" % door_id)


def _new_id(proj, prefix):
    """Next free id in the map_maker_core.new_id shape: prefix + number."""
    used = {d.get("id") for d in proj.get("doors", []) or []}
    used |= {w.get("id") for w in proj.get("walls", []) or []}
    n = 1
    while "%s%d" % (prefix, n) in used:
        n += 1
    return "%s%d" % (prefix, n)


def set_price(proj, door_id, price):
    """Set one door's price. price must be an int >= 0."""
    if isinstance(price, bool) or not isinstance(price, int):
        raise MakerError("price must be a whole number, got %r" % (price,))
    if price < 0:
        raise MakerError("price must be >= 0, got %d" % price)
    door = _find_door(proj, door_id)
    old = door.get("price")
    door["price"] = price
    return old


def set_opens(proj, door_id, room_a, room_b):
    """Set a door's two rooms and refresh zone_a/zone_b from the rooms' zones.
    Same shape as map_maker_core.py set_door_opens (cited in AUDIT.md)."""
    if room_a == room_b:
        raise MakerError("a door needs two DIFFERENT rooms, got %r twice" % room_a)
    for room in (room_a, room_b):
        if not room_by_id(proj, room):
            raise MakerError("unknown room %r (not in this project)" % room)
    door = _find_door(proj, door_id)
    old = list(door.get("opens") or [])
    door["opens"] = [room_a, room_b]
    zones = [room_by_id(proj, r).get("zone", "") for r in (room_a, room_b)]
    door["zone_a"] = zones[0]
    door["zone_b"] = zones[1] if len(zones) > 1 else ""
    return old


def add_door(proj, x, y, along="x", width=256.0, price=1000, opens=(),
             kind="door", door_id=None):
    """Add one door (or debris) row + its slab wall, in the shape
    map_maker_core.py:1724 add_door builds: the door row carries
    {id, price, zone_a, zone_b, opens, flag, trigger{center, half}} and the
    slab is a wall with purpose 'door' and targetname = the door id.
    Debris rows additionally carry marker_kind 'zombie_debris' so the
    look-alike / auto-pricing tools recognise them (see AUDIT.md)."""
    if along not in ("x", "y"):
        raise MakerError("along must be 'x' or 'y', got %r" % along)
    if width < 64.0:
        raise MakerError("width must be >= 64, got %s" % (width,))
    if isinstance(price, bool) or not isinstance(price, int) or price < 0:
        raise MakerError("price must be a whole number >= 0, got %r" % (price,))
    if kind not in ("door", "debris"):
        raise MakerError("kind must be 'door' or 'debris', got %r" % kind)
    opens = list(opens)
    if len(opens) not in (0, 2):
        raise MakerError("opens must be two room ids (or none), got %s" % (opens,))
    for room in opens:
        if not room_by_id(proj, room):
            raise MakerError("unknown room %r (not in this project)" % room)
    if door_id is None:
        door_id = _new_id(proj, "door_new")
    elif any(isinstance(d, dict) and d.get("id") == door_id
             for d in proj.get("doors", []) or []):
        raise MakerError("door id %r already exists" % door_id)
    # Nearest room + floor, as map_maker_core.add_door does.
    rid = _nearest_room(proj, x, y)
    fz = 0.0
    if rid:
        room = room_by_id(proj, rid)
        fz = float((room.get("bounds") or {}).get("floor_z", 0.0))
    zones = [room_by_id(proj, r).get("zone", "") for r in opens]
    hx, hy = (width / 2.0, 8.0) if along == "x" else (8.0, width / 2.0)
    tx, ty = (width / 2.0, 64.0) if along == "x" else (64.0, width / 2.0)
    door = {"id": door_id, "price": price,
            "zone_a": zones[0] if zones else (room_by_id(proj, rid).get("zone", "")
                                              if rid else ""),
            "zone_b": zones[1] if len(zones) > 1 else "",
            "opens": opens or ([rid] if rid else []),
            "flag": "enter_" + door_id,
            "trigger": {"center": [round(float(x), 2), round(float(y), 2),
                                   round(fz + 48, 2)],
                        "half": [round(tx, 2), round(ty, 2), 48.0]}}
    if kind == "debris":
        door["marker_kind"] = "zombie_debris"
        door["why"] = "door_debris_maker: hand-placed debris"
    proj.setdefault("doors", []).append(door)
    wall = {"id": _new_id(proj, "mm_w"), "room": rid, "purpose": "door",
            "targetname": door_id,
            "center": [round(float(x), 2), round(float(y), 2), round(fz + 96, 2)],
            "half": [round(hx, 2), round(hy, 2), 96.0], "yaw": 0.0,
            "band": [round(fz - 8, 2), round(fz + 192, 2)],
            "src": "door_debris_maker", "kind": "drawn"}
    proj.setdefault("walls", []).append(wall)
    return door, wall


def _nearest_room(proj, x, y):
    """Room id whose bounds contain (x, y), else the nearest by centre."""
    best, best_d = None, None
    for room in proj.get("rooms", []) or []:
        if not isinstance(room, dict) or not room.get("id"):
            continue
        b = room.get("bounds") or {}
        try:
            x0, y0, x1, y1 = float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])
        except (KeyError, TypeError, ValueError):
            continue
        if x0 <= x <= x1 and y0 <= y <= y1:
            return room["id"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        d = (x - cx) ** 2 + (y - cy) ** 2
        if best_d is None or d < best_d:
            best, best_d = room["id"], d
    return best


def remove_door(proj, door_id):
    """Remove a door row and its slab walls (map_maker_core.delete_obj shape)."""
    door = _find_door(proj, door_id)
    slabs = door_slabs(proj, door_id)
    proj["doors"].remove(door)
    for wall in slabs:
        proj["walls"].remove(wall)
    return len(slabs)


def reprice_plan(proj):
    """{door id: (old price, new price)} for every UNLOCKED door, by depth.
    Locked doors (owner / BO3 price) are skipped - same rule as
    map_doors_auto.py. Debris uses the debris tiers. Dry-run only: the
    caller applies it with set_price and writes the copy."""
    depths = door_depths(proj)
    plan = {}
    for door in proj.get("doors", []) or []:
        if not isinstance(door, dict) or not door.get("id"):
            continue
        if price_locked(door):
            continue
        old = door.get("price")
        if not isinstance(old, (int, float)) or isinstance(old, bool):
            continue
        new = depth_price(depths.get(door["id"]), is_debris(door))
        if new != old:
            plan[door["id"]] = (old, new)
    return plan


# ===================================================================================================== CLI
def _out_arg(args):
    return getattr(args, "out", None)


def _write_copy(proj, path, args, log):
    out = save_copy(proj, path, _out_arg(args))
    log("wrote copy: %s" % out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="door_debris_maker",
        description="Door & Debris Maker: one list of every door and debris "
                    "pile of a map - price, which rooms/zones it opens. "
                    "Edits always write a COPY, never the source.")
    ap.add_argument("--version", action="version", version="%(prog)s " + VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="list every door and debris pile")
    p.add_argument("project", help="map project JSON (data\\maps\\<key>.json)")
    p.add_argument("--kind", choices=["all", "door", "debris"], default="all")
    p.add_argument("--sort", choices=["id", "price", "depth"], default="id")

    p = sub.add_parser("validate", help="check every door/debris row")
    p.add_argument("project")

    p = sub.add_parser("set-price", help="set one door's price (writes a copy)")
    p.add_argument("project")
    p.add_argument("door_id")
    p.add_argument("price", type=int)
    p.add_argument("--out", help="copy to write (default <stem>_ddm.json)")

    p = sub.add_parser("set-opens", help="set the two rooms a door opens (writes a copy)")
    p.add_argument("project")
    p.add_argument("door_id")
    p.add_argument("room_a")
    p.add_argument("room_b")
    p.add_argument("--out", help="copy to write (default <stem>_ddm.json)")

    p = sub.add_parser("add", help="add one door or debris pile (writes a copy)")
    p.add_argument("project")
    p.add_argument("--kind", choices=["door", "debris"], default="door")
    p.add_argument("--id", dest="door_id", default=None)
    p.add_argument("--x", type=float, required=True)
    p.add_argument("--y", type=float, required=True)
    p.add_argument("--along", choices=["x", "y"], default="x")
    p.add_argument("--width", type=float, default=256.0)
    p.add_argument("--price", type=int, default=1000)
    p.add_argument("--opens", nargs=2, metavar=("ROOM_A", "ROOM_B"), default=())
    p.add_argument("--out", help="copy to write (default <stem>_ddm.json)")

    p = sub.add_parser("remove", help="remove one door and its slabs (writes a copy)")
    p.add_argument("project")
    p.add_argument("door_id")
    p.add_argument("--out", help="copy to write (default <stem>_ddm.json)")

    p = sub.add_parser("reprice", help="BO3 depth prices for unlocked doors (dry run unless --write)")
    p.add_argument("project")
    p.add_argument("--write", action="store_true", help="write the plan to a copy")
    p.add_argument("--out", help="copy to write (default <stem>_ddm.json)")

    args = ap.parse_args(argv)
    log = print
    try:
        proj = load_project(args.project)
    except (OSError, json.JSONDecodeError) as exc:
        print("door_debris_maker: cannot read %s: %s" % (args.project, exc), file=sys.stderr)
        return 2
    except MakerError as exc:
        print("door_debris_maker: %s" % exc, file=sys.stderr)
        return 2

    if args.cmd == "list":
        sys.stdout.write(format_list(proj, kind=args.kind, sort=args.sort))
        return 0
    if args.cmd == "validate":
        report = validate(proj)
        sys.stdout.write(format_report(report))
        return 1 if report["errors"] else 0
    if args.cmd == "reprice":
        plan = reprice_plan(proj)
        if not plan:
            log("reprice: nothing to change (all prices already at tier, or locked)")
            return 0
        for did in sorted(plan):
            old, new = plan[did]
            log("  %-22s %d -> %d" % (did, old, new))
        if not args.write:
            log("dry run: add --write to write a copy")
            return 0
        for did, (_old, new) in plan.items():
            set_price(proj, did, new)
        _write_copy(proj, args.project, args, log)
        return 0
    try:
        if args.cmd == "set-price":
            old = set_price(proj, args.door_id, args.price)
            log("price: %s %s -> %d" % (args.door_id, old, args.price))
        elif args.cmd == "set-opens":
            old = set_opens(proj, args.door_id, args.room_a, args.room_b)
            log("opens: %s %s -> [%s, %s] (zones %s/%s)" % (
                args.door_id, old, args.room_a, args.room_b,
                _find_door(proj, args.door_id)["zone_a"],
                _find_door(proj, args.door_id)["zone_b"]))
        elif args.cmd == "add":
            door, _wall = add_door(proj, args.x, args.y, along=args.along,
                                   width=args.width, price=args.price,
                                   opens=args.opens, kind=args.kind,
                                   door_id=args.door_id)
            log("added %s %s (%d Essence, opens %s)" % (
                args.kind, door["id"], door["price"], door["opens"]))
        elif args.cmd == "remove":
            n = remove_door(proj, args.door_id)
            log("removed %s (and %d slab wall%s)" % (args.door_id, n, "" if n == 1 else "s"))
    except MakerError as exc:
        print("door_debris_maker: %s" % exc, file=sys.stderr)
        return 2
    _write_copy(proj, args.project, args, log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
