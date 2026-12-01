"""spawn_pad_placement.py - spawn + pad placement checks for the Map Maker Validate tab.

Why this exists
---------------
``map_maker_core.validate()`` section 3 counts zombie spawns per *named* room, but
never checks that a spawn's POSITION is actually inside the room it names. And
the build uses a spawn's NAMED room (``map_import`` spawn checks:
``z.get("room") or M.room_at(...)``), so a named room that disagrees with the
position makes the spawn belong to a room it is not in (Claude merge 12-01:
Muse's note said the build derives the room from the position - it does that
only when importing markers; rooms are matched z-aware here because stacked
levels share x / y). Pads were never validated at all, even though
``pads_of_room()`` assumes ``pd["a"]`` / ``pd["b"]`` exist and reachability
joins cells through pad ends.

What it checks (``placement_rows(proj, plan=None, rects=None)``)
---------------------------------------------------------------
Spawns (zombie + player), in project order:
  * zombie spawn whose named room != the room containing its pos ........ warn
  * spawn pos outside every room (zombie or player) ...................... bad
  * spawn pos inside a wall tile ......................................... warn
Pads, in project order, end ``a`` then ``b``:
  * pad end outside every room ........................................... bad
  * pad end inside a wall tile ........................................... warn
  * both pad ends in the same room (stairs to nowhere / to itself) ....... warn
  * pad missing an end (``a`` / ``b`` absent or unusable) ................ bad

Every row is Validate-shaped -- ``{level, kind, text, layer, id, fix}`` --
so the Validate tab can click-select it (``layer`` + ``id``), and every row
that can be fixed safely carries a ``fix`` key. A clean project returns
``[]`` (no summary row: Validate lists problems).

Fixes (``apply_placement_fix(proj, fix, log=None)``)
----------------------------------------------------
Fix keys are per-object: ``<base>:<layer>:<id>`` for spawns,
``<base>:<pad id>:<end>`` for pads. Each fix runs on a DEEP COPY and returns
``(fixed copy, one-line note)``; the project passed in is never mutated --
the same contract as ``map_maker_core.apply_fix()``. A fix that cannot be
done safely raises ``ValueError`` (no silent no-op), exactly like
``apply_fix()`` does for its own failures.

  * ``spawn_room:<layer>:<id>`` .... reassign the spawn's room to the room
    its position is in. Only offered when the position IS inside a room.
  * ``spawn_to_room:<layer>:<id>`` .. move the spawn into its named room
    (clamped inside the room bounds, z = the room's floor_z); when the
    named room does not exist, the nearest room instead, and the room
    field is set to that room.
  * ``spawn_off_wall:<layer>:<id>`` . move the spawn to the nearest open
    spot in the room it stands in (32-unit grid scan, same idea as
    ``map_import.pads_off_tiles``); raises when the room has no open spot.
  * ``pad_to_room:<pad id>:<end>`` .. move the pad end into the nearest
    room (clamped inside, z = floor_z, ``level_a`` / ``level_b`` updated
    from that room). There is no "right" room to pick, so nearest wins
    and the note says so.
  * ``pad_off_wall:<pad id>:<end>`` . move the pad end to the nearest open
    spot in the room it stands in; raises when there is none.

Deliberately NOT fixed automatically:
  * a pad whose ends are in the same room -- which end should move, and
    to which room, is a human choice; the row says so (``fix`` is None).
  * a pad missing an end -- there is no position to move; place the end
    by hand (``fix`` is None).

Wall check: how it reuses the run_checks logic
----------------------------------------------
``run_checks()`` section 4 tests spawns with ``_in_rects(rects, pos)``,
where ``rects`` are the derived tile footprints from ``_tile_rects(plan,
catfull)`` and the predicate is: within the rect (plus ``FLOOR_PAD`` =
12.0) in x/y, and ``pos z + 30`` inside the tile's z band (plus 30).
``placement_rows()`` must run inside ``validate()`` on every edit, where
no derived plan / tile rects exist, so it builds the same-shaped rects
from the wall boxes themselves (``center`` / ``half`` / ``yaw`` / ``band``,
via the same ``_wall_aabb`` / ``_wall_band`` maths ``overlapping_walls``
uses) and runs the identical ``_in_rects`` predicate over them. The wall
tiles are built from these boxes, so a point inside a tile is inside a
box. Two deliberate differences from ``run_checks()``:
  * door slabs (``purpose == "door"``) are skipped -- they sit in a
    doorway on purpose, and standing in one is not being stuck in a wall
    (same rationale as ``overlapping_walls`` skipping them).
  * if the caller passes tile ``rects`` (``_tile_rects`` format), those
    are used verbatim instead of the wall boxes, i.e. exactly the
    ``run_checks()`` check.
``plan`` is accepted for forward compatibility with ``run_checks``-style
callers and is otherwise unused.

Scope notes
-----------
  * Only zombie spawns get the named-room-vs-position check. Player
    spawns do carry a ``room`` field, but the build keys player starts
    off the START flag + spawn positions, so a wrong player room name is
    display-only; the START-flag section of ``validate()`` already covers
    start-room consistency. (Easy follow-up if the owner wants it.)
  * A zombie spawn that names a room that does not exist AND stands in a
    real room gets a row here (fix: reassign); ``validate()`` section 6
    also flags the dangling room ref. Both are true; this row is the one
    with a fix.
  * A spawn outside every room gets only the "outside" row, not also an
    "in wall" row -- moving it into its room resolves both.

This does NOT make BO7 load new BO3 models. It only catches spawns and
pads standing in the wrong place before the build does. Loading BO3
models into BO7 still waits for a supported loader (Kronos, Hina, or
official tools).

Stdlib only. Offline only. No game, launcher, or file access at all.
"""

import copy
import math

__all__ = ["placement_rows", "apply_placement_fix", "fix_label", "FIX_LABELS",
           "room_at", "nearest_room"]

FLOOR_PAD = 12.0        # same capsule radius-ish pad map_maker_core._in_rects uses
_WALL_CLEAR = 40.0      # "open spot" must clear a wall by this much (map_import.pads_off_tiles)
_GRID_STEP = 32.0       # open-spot scan step (map_import.pads_off_tiles)
_ROOM_INSET = 64.0      # a moved spawn / pad end is clamped this far inside its room

FIX_LABELS = {"spawn_room": "Reassign spawn room",
              "spawn_to_room": "Move spawn into room",
              "spawn_off_wall": "Move spawn off wall",
              "pad_to_room": "Move pad end into room",
              "pad_off_wall": "Move pad end off wall"}

_SPAWN_FIXES = ("spawn_room", "spawn_to_room", "spawn_off_wall")
_PAD_FIXES = ("pad_to_room", "pad_off_wall")


def fix_label(fix):
    """Label for a placement fix key, mirroring map_maker_core.fix_label()."""
    if not fix:
        return ""
    if ":" in fix:
        base = fix.split(":", 1)[0]
        if base in FIX_LABELS:
            return FIX_LABELS[base]
    return FIX_LABELS.get(fix, fix)


# ------------------------------------------------------------------ geometry
# Mirrors of map_maker_core.room_at (L110), nearest_room (L122), room_by_id
# (L133), _wall_aabb (L1716), _wall_band (L1726), _in_rects (L1524), kept
# here so this module stays stdlib-only and importable without the core.

def room_at(rooms, x, y, z=None):
    """The room whose floor rectangle holds (x, y); corridors (way_*) win over
    big rooms because the smallest containing room wins; None outside.

    Claude merge 12-01: stacked levels share x / y, so when ``z`` is given the
    rooms whose floor_z..ceiling_z band holds it (floor_z - 64 tolerance, a
    spawn sits ~8 above the floor) are preferred; when no candidate matches
    the height the plain x / y answer is kept (old behaviour)."""
    cands = []
    for r in rooms or []:
        b = r.get("bounds") if isinstance(r, dict) else None
        if not b:
            continue
        try:
            if b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]:
                area = (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])
                cands.append((area, r["id"], b))
        except (KeyError, TypeError):
            continue
    if not cands:
        return None
    if z is not None:
        at_z = []
        for c in cands:
            try:
                if float(c[2]["floor_z"]) - 64.0 <= z <= float(c[2]["ceiling_z"]):
                    at_z.append(c)
            except (KeyError, TypeError, ValueError):
                continue
        if at_z:
            cands = at_z
    return min(cands, key=lambda c: c[0])[1]


def _room_holds(room, x, y, z=None):
    """True when ``room`` (a room dict or None) holds (x, y) - and z, when its floor_z / ceiling_z are known."""
    b = room.get("bounds") if isinstance(room, dict) else None
    if not isinstance(b, dict):
        return False
    try:
        if not (b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]):
            return False
        if z is not None and "floor_z" in b and "ceiling_z" in b:
            return float(b["floor_z"]) - 64.0 <= z <= float(b["ceiling_z"])
    except (KeyError, TypeError, ValueError):
        return False
    return True


def nearest_room(rooms, x, y, z=None):
    """room_at(), else the room whose bounds are closest to (x, y)."""
    rid = room_at(rooms, x, y, z)
    if rid:
        return rid

    def d(r):
        b = r.get("bounds") or {}
        try:
            return math.hypot(max(b["x0"] - x, 0, x - b["x1"]),
                              max(b["y0"] - y, 0, y - b["y1"]))
        except KeyError:
            return float("inf")

    good = [r for r in (rooms or []) if r.get("bounds")]
    return min(good, key=d)["id"] if good else None


def _room_by_id(proj, rid):
    for r in proj.get("rooms", []) or []:
        if r.get("id") == rid:
            return r
    return None


def _pos(obj):
    """(x, y, z) for a spawn (dict with "pos") or a bare [x, y, z] pad end,
    or None when it has no usable pos."""
    if isinstance(obj, dict):
        p = obj.get("pos")
    else:
        p = obj
    try:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            return None
        x, y = float(p[0]), float(p[1])
        z = float(p[2]) if len(p) > 2 else 0.0
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        return None
    return (x, y, z)


def _end_pos(pd, end):
    """(x, y, z) for pad end "a"/"b", or None when it is missing/unusable."""
    if not isinstance(pd, dict):
        return None
    return _pos(pd.get(end))


def _wall_aabb(w):
    """2D axis-aligned footprint of a (possibly turned) wall box."""
    cx, cy = w["center"][0], w["center"][1]
    hx, hy = w["half"][0], w["half"][1]
    a = math.radians(float(w.get("yaw", 0) or 0))
    ex = abs(math.cos(a)) * hx + abs(math.sin(a)) * hy
    ey = abs(math.sin(a)) * hx + abs(math.cos(a)) * hy
    return cx - ex, cy - ey, cx + ex, cy + ey


def _wall_band(w):
    b = w.get("band")
    if isinstance(b, (list, tuple)) and len(b) == 2:
        return float(b[0]), float(b[1])
    return w["center"][2] - w["half"][2], w["center"][2] + w["half"][2]


def _wall_rects(proj):
    """Wall boxes as _tile_rects-shaped rects: (cx, cy, ex, ey, zlo, zhi,
    is_door, room). Door slabs are skipped (they sit in doorways)."""
    out = []
    for w in proj.get("walls", []) or []:
        if not isinstance(w, dict) or w.get("purpose") == "door":
            continue
        try:
            x0, y0, x1, y1 = _wall_aabb(w)
            zlo, zhi = _wall_band(w)
        except (KeyError, TypeError, ValueError):
            continue
        out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0,
                    (x1 - x0) / 2.0, (y1 - y0) / 2.0,
                    zlo, zhi, False, w.get("room")))
    return out


def _in_rects(rects, p, pad=FLOOR_PAD):
    """map_maker_core._in_rects, verbatim: is (x, y, z + 30) inside any rect
    (plus pad in x/y, plus 30 above the z band)?"""
    x, y = p[0], p[1]
    z = (p[2] if len(p) > 2 else 0.0) + 30.0
    for cx, cy, ex, ey, zlo, zhi, _d, _r in rects:
        if abs(x - cx) <= ex + pad and abs(y - cy) <= ey + pad and zlo <= z <= zhi + 30:
            return True
    return False


def _clamp_into_room(room, x, y, inset=_ROOM_INSET):
    """(x, y) pulled inside room bounds, `inset` from each edge; the room
    centre when the room is too small for the inset on a side."""
    b = room["bounds"]
    if b["x1"] - b["x0"] > 2 * inset:
        x = min(max(x, b["x0"] + inset), b["x1"] - inset)
    else:
        x = (b["x0"] + b["x1"]) / 2.0
    if b["y1"] - b["y0"] > 2 * inset:
        y = min(max(y, b["y0"] + inset), b["y1"] - inset)
    else:
        y = (b["y0"] + b["y1"]) / 2.0
    return x, y


def _nearest_open_spot(room, rects, px, py, clear=_WALL_CLEAR):
    """Nearest point in `room` (32-unit grid, like map_import.pads_off_tiles)
    that is not inside any wall rect (with `clear` clearance), or None."""
    b = room["bounds"]
    fz = float(b.get("floor_z", 0.0))
    best = None
    x = b["x0"] + 16.0
    while x < b["x1"]:
        y = b["y0"] + 16.0
        while y < b["y1"]:
            if not _in_rects(rects, (x, y, fz), pad=clear):
                d = (x - px) ** 2 + (y - py) ** 2
                if best is None or d < best[0]:
                    best = (d, x, y)
            y += _GRID_STEP
        x += _GRID_STEP
    return (best[1], best[2]) if best else None


def _room_pos(room, x, y):
    """New [x, y, z] for something moved into `room`: clamped inside, z = floor."""
    cx, cy = _clamp_into_room(room, x, y)
    return [round(cx, 1), round(cy, 1), round(float(room["bounds"].get("floor_z", 0.0)), 1)]


# ------------------------------------------------------------------ rows

def placement_rows(proj, plan=None, rects=None):
    """Validate-shaped rows for spawns / pads standing in the wrong place.

    ``plan`` is accepted for run_checks-style callers and otherwise unused.
    ``rects``: tile rects in ``_tile_rects`` format -- when given, the wall
    check is exactly ``run_checks()``'s ``_in_rects`` check; otherwise the
    wall boxes are used (see the module docstring). Never mutates ``proj``.
    A clean project returns ``[]``.
    """
    rooms = proj.get("rooms", []) or []
    wall_rects = list(rects) if rects is not None else _wall_rects(proj)
    rows = []

    def add(level, kind, text, layer=None, oid=None, fix=None):
        rows.append({"level": level, "kind": kind, "text": text,
                     "layer": layer, "id": oid, "fix": fix})

    # --- spawns -------------------------------------------------------
    for layer in ("zombie_spawns", "player_spawns"):
        for s in proj.get(layer, []) or []:
            if not isinstance(s, dict):
                continue
            sid = s.get("id")
            pos = _pos(s)
            if pos is None:
                continue  # no position to check; malformed rows are other checks' job
            actual = room_at(rooms, pos[0], pos[1], pos[2])
            if actual is None:
                named = s.get("room")
                add("bad", "spawn outside",
                    "%s %s stands outside every room (%g %g)%s -- Fix moves it into %s"
                    % (layer[:-1].replace("_", " "), sid, pos[0], pos[1],
                       (" (it names room %s)" % named) if named else "",
                       ("room %s" % named) if named else "the nearest room"),
                    layer, sid, "spawn_to_room:%s:%s" % (layer, sid))
                continue  # moving it into its room resolves a wall row too
            if layer == "zombie_spawns":
                named = s.get("room")
                # Claude merge 12-01: rooms overlap (a corridor inside a big room, room edges), so a named room
                # that ALSO holds the spawn is fine - only a name that does not hold it is a mismatch
                if named != actual and not _room_holds(_room_by_id(proj, named), pos[0], pos[1], pos[2]):
                    add("warn", "spawn room",
                        "zombie spawn %s names room %s but stands in room %s (%g %g) -- "
                        "the build uses the NAMED room (map_import: room or room_at), so the "
                        "spawn wakes with the wrong room; Fix reassigns it to %s"
                        % (sid, named if named else "(none)", actual, pos[0], pos[1], actual),
                        layer, sid, "spawn_room:%s:%s" % (layer, sid))
            if _in_rects(wall_rects, pos):
                add("warn", "spawn in wall",
                    "%s %s stands inside a wall tile (%g %g, room %s) -- Fix moves it to the "
                    "nearest open spot in the room"
                    % (layer[:-1].replace("_", " "), sid, pos[0], pos[1], actual),
                    layer, sid, "spawn_off_wall:%s:%s" % (layer, sid))

    # --- pads ---------------------------------------------------------
    for n, pd in enumerate(proj.get("pads", []) or []):
        if not isinstance(pd, dict):
            continue
        pid = pd.get("id")
        label = pid if pid is not None else "pad #%d" % (n + 1)
        ends = {e: _end_pos(pd, e) for e in ("a", "b")}
        missing = [e for e in ("a", "b") if ends[e] is None]
        if missing:
            add("bad", "pad missing end",
                "pad %s is missing its %s end%s -- place the end by hand (there is no "
                "position to move)"
                % (label, " and ".join(missing), "s" if len(missing) > 1 else ""),
                "pads", pid, None)
            continue
        rooms_of = {}
        for end in ("a", "b"):
            pos = ends[end]
            rid = room_at(rooms, pos[0], pos[1], pos[2])
            rooms_of[end] = rid
            if rid is None:
                add("bad", "pad end",
                    "pad %s end %s stands outside every room (%g %g) -- Fix moves it into "
                    "the nearest room" % (label, end, pos[0], pos[1]),
                    "pads", pid, "pad_to_room:%s:%s" % (pid, end))
            elif _in_rects(wall_rects, pos):
                add("warn", "pad in wall",
                    "pad %s end %s stands inside a wall tile (%g %g, room %s) -- Fix moves "
                    "it to the nearest open spot in the room"
                    % (label, end, pos[0], pos[1], rid),
                    "pads", pid, "pad_off_wall:%s:%s" % (pid, end))
        ra, rb = rooms_of["a"], rooms_of["b"]
        if ra is not None and ra == rb:
            add("warn", "pad same room",
                "pad %s has both ends in room %s -- stairs to nowhere (or to itself); "
                "move one end into the other room by hand" % (label, ra),
                "pads", pid, None)
    return rows


# ------------------------------------------------------------------ fixes

def _find_spawn(P, layer, oid):
    for s in P.get(layer, []) or []:
        if isinstance(s, dict) and s.get("id") == oid:
            return s
    raise ValueError("no %s called %r" % (layer, oid))


def _find_pad(P, pid):
    for pd in P.get("pads", []) or []:
        if isinstance(pd, dict) and pd.get("id") == pid:
            return pd
    raise ValueError("no pad called %r" % (pid,))


def apply_placement_fix(proj, fix, log=None):
    """Run one placement fix ON A COPY of ``proj`` -> (fixed copy, note).

    ``fix`` is ``<base>:<layer>:<id>`` for spawns or ``<base>:<pad id>:<end>``
    for pads (see the module docstring). The input project is never
    mutated. Raises ``ValueError`` for an unknown fix, a missing object, or
    a fix with nowhere safe to move to -- the caller reports the error
    instead of silently doing nothing.
    """
    parts = str(fix).split(":")
    base = parts[0]
    if base in _SPAWN_FIXES and len(parts) == 3:
        _layer, oid = parts[1], parts[2]
    elif base in _PAD_FIXES and len(parts) == 3:
        _layer, oid = None, parts[1]
    else:
        raise ValueError("no auto-fix called %r" % (fix,))
    P = copy.deepcopy(proj)
    rooms = P.get("rooms", []) or []
    wall_rects = _wall_rects(P)

    if base == "spawn_room":
        s = _find_spawn(P, _layer, oid)
        pos = _pos(s)
        actual = room_at(rooms, pos[0], pos[1], pos[2]) if pos else None
        if actual is None:
            raise ValueError("spawn %s stands outside every room: move it into a room first"
                             % oid)
        old = s.get("room")
        s["room"] = actual
        return P, "spawn %s: room %s -> %s (where it stands)" % (oid, old, actual)

    if base == "spawn_to_room":
        s = _find_spawn(P, _layer, oid)
        pos = _pos(s)
        if pos is None:
            raise ValueError("spawn %s has no position to move" % oid)
        target = _room_by_id(P, s.get("room")) if s.get("room") else None
        if target is None:
            rid = nearest_room(rooms, pos[0], pos[1], pos[2])
            target = _room_by_id(P, rid) if rid else None
        if target is None:
            raise ValueError("spawn %s: no room to move it into" % oid)
        s["pos"] = _room_pos(target, pos[0], pos[1])
        s["room"] = target["id"]
        return P, "spawn %s moved into room %s at %g %g" % (oid, target["id"],
                                                           s["pos"][0], s["pos"][1])

    if base == "spawn_off_wall":
        s = _find_spawn(P, _layer, oid)
        pos = _pos(s)
        if pos is None:
            raise ValueError("spawn %s has no position to move" % oid)
        rid = room_at(rooms, pos[0], pos[1], pos[2])
        room = _room_by_id(P, rid) if rid else None
        if room is None:
            raise ValueError("spawn %s stands outside every room: move it into a room first"
                             % oid)
        spot = _nearest_open_spot(room, wall_rects, pos[0], pos[1])
        if spot is None:
            raise ValueError("spawn %s: no open spot in room %s" % (oid, rid))
        s["pos"] = [round(spot[0], 1), round(spot[1], 1),
                    round(float(room["bounds"].get("floor_z", 0.0)), 1)]
        return P, "spawn %s moved off the wall to %g %g in room %s" % (oid, spot[0], spot[1], rid)

    if base == "pad_to_room":
        pd = _find_pad(P, oid)
        end = parts[2]
        if end not in ("a", "b"):
            raise ValueError("no auto-fix called %r" % (fix,))
        pos = _end_pos(pd, end)
        if pos is None:
            raise ValueError("pad %s end %s has no position to move" % (oid, end))
        rid = nearest_room(rooms, pos[0], pos[1], pos[2])
        room = _room_by_id(P, rid) if rid else None
        if room is None:
            raise ValueError("pad %s: no room to move end %s into" % (oid, end))
        pd[end] = _room_pos(room, pos[0], pos[1])
        pd["level_a" if end == "a" else "level_b"] = int(room.get("level", 0) or 0)
        return P, "pad %s end %s moved into room %s at %g %g" % (oid, end, rid,
                                                                pd[end][0], pd[end][1])

    if base == "pad_off_wall":
        pd = _find_pad(P, oid)
        end = parts[2]
        if end not in ("a", "b"):
            raise ValueError("no auto-fix called %r" % (fix,))
        pos = _end_pos(pd, end)
        if pos is None:
            raise ValueError("pad %s end %s has no position to move" % (oid, end))
        rid = room_at(rooms, pos[0], pos[1], pos[2])
        room = _room_by_id(P, rid) if rid else None
        if room is None:
            raise ValueError("pad %s end %s stands outside every room: move it into a room first"
                             % (oid, end))
        spot = _nearest_open_spot(room, wall_rects, pos[0], pos[1])
        if spot is None:
            raise ValueError("pad %s: no open spot in room %s" % (oid, rid))
        pd[end] = [round(spot[0], 1), round(spot[1], 1),
                   round(float(room["bounds"].get("floor_z", 0.0)), 1)]
        return P, "pad %s end %s moved off the wall to %g %g in room %s" % (oid, end, spot[0],
                                                                           spot[1], rid)

    raise ValueError("no auto-fix called %r" % (fix,))
