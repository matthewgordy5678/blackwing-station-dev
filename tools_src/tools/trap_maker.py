"""trap_maker.py - electric, fire and spin traps for Blackwing Station map projects.

A placement / price / cooldown editor for traps on imported maps, plus the GSC
rows / patch text that wires a trap use-point into the import pack using ONLY
constructs the dev repo already proves. Standalone, stdlib only, Python 3.12.

AUDIT (read-only, repo matthewgordy5678/blackwing-station-dev @ b4b3578, see AUDIT.md):
- TRAPS: zero hits for "trap" in tools_src/tools/map_import.py (6,702 lines),
  tools_src/tools/map_maker_core.py, tools_src/tools/map_maker.pyw,
  tools_src/tools/bo3_map_to_bo7.py, tools_src/tools/export_to_bo3.py and
  tools_src/data/maps/imp_blackwing.json. No trap data, no trap GSC, no trap
  model, no trap damage/effect call anywhere in the repo. The only "trap" hits
  in the whole repo are two perk NAMES in mods/blackwing_menu/gsc_src/
  zm_blackwing_perks.gsc (:78 "Trap Master", :128 "Spike Trap") - perk
  registrations (bw_p_reg), not trap mechanics - and four perk icon PNGs.
- The trap DATA layer this module edits is the "traps" top-level project key
  introduced (unmerged at b4b3578) by gameplay_features.py: a trap record is
  {id, kind, pos, yaw, room, cost, model, requires_power, cooldown_s,
  duration_s, affects_room, label}. This module is compatible with that layer
  record-for-record and emits byte-identical machine rows and the identical
  trap GSC branch (see test_trap_maker.py TestGameplayFeaturesParity).
  A full sweep of all 344 .gsc files in the repo finds no trap mechanics at
  all: the remaining "trap" substrings are two perk names, perk-augment names,
  bot hazard-avoidance comments, field-upgrade FX asset names, a "Kronos
  traps" compiler comment, one asset name, and "strap" false positives
  (see AUDIT.md).
- What this module ADDS over gameplay_features: the kind is restricted to the
  three trap types this maker owns (electric / fire / spin - a free-form kind
  is refused), cooldown_s / duration_s have defaults (30 s / 10 s, stored only),
  and validation adds the use-point crowding check (the proven proximity use
  loop serves the nearer trap first inside 80 units).

What this module does, and what it deliberately does NOT do:
- Adds/edits/lists/removes/validates traps on a project dict (top-level key
  "traps"), with checks that each one is in a real room, at a sane height, not
  inside a wall, reachable from the player start through doors / pads / open
  room edges (reachability mirrors map_import._room_doors() :4627 @ 700d62e,
  self-contained here so the module has no repo import), that a trap which
  requires power has a power switch on the map, and that price / cooldown /
  duration are sane numbers.
- Emits machine rows for traps in the import path's machine-row format
  ("kind,what,cost,dx,dy,dz,yaw,model,label", map_import.py machine_rows()
  :5055 @ b4b3578), which the existing gp_<key>_ip_machnear() proximity use
  loop (map_import.py :2323-2372 @ b4b3578) already serves generically. The
  matching gp_<key>_ip_muse() trap branch is supplied as a patch (see
  gsc_patch() and patches/map_import_trap_maker.patch) - it sets level state
  only: level.gp_<key>_trap_on[<trap id>] = 1.
- Does NOT invent trap damage/effects: the repo proves no damage call, no
  trigger/radius check and no FX/sound hook for traps, so there is no effect
  thread to port. The missing construct is named exactly in EFFECT_THREAD_GAP
  below and in OPEN_ITEMS.md. A bought trap today only arms a flag.
- BO3: data + validation ONLY. No BO3 trap format is proven anywhere in the
  repo (export_to_bo3.py has zero "trap" hits; BO3 GSC/CSC/Lua trap syntax,
  GDT trap entries and Radiant trap entities are all proposed-not-verified),
  so --target bo3 refuses to emit rows or GSC patch text (exit 2). The
  --target flag follows the bw_target.py convention (default bo7, byte-identical
  BO7 behaviour unless --target bo3 is passed).
- Never decides game design (which traps, what they cost, how long they last):
  those fields are owner input; the module only validates them.

No BO7 launch, no game assets, nothing here loads models into BO7.
"""

import copy
import json
import math
import os
import re

# ---------------------------------------------------------------------------
# schema
# ---------------------------------------------------------------------------

TRAPS = "traps"

# The three trap types this maker owns. A kind outside this set is refused at
# add/edit time and flagged bad by validation - the repo proves no trap of any
# kind, so a catalogue beyond these three would be invented, not grounded.
TRAP_KINDS = ("electric", "fire", "spin")

# Stored-only defaults. cooldown_s = seconds after the effect ends before the
# trap can be armed again; duration_s = seconds the armed effect lasts. NEITHER
# is enforced in GSC yet (see EFFECT_THREAD_GAP): they are data for the
# follow-up effect thread to read, with sane BO3-style defaults.
DEFAULT_COOLDOWN_S = 30.0
DEFAULT_DURATION_S = 10.0
DEFAULT_COST = 1000

# Machine rows in the import path carry no entity unless a model is given;
# wall-buys get "-" ("a use point needs no entity", map_import.py
# machine_rows() :5055 @ b4b3578). Traps default to the same: a use point with
# no spawned model until the owner picks one.
NO_MODEL = "-"

# GSC-safe id: letters, digits, underscore, must not start with a digit.
_ID_OK = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# The proven proximity use loop serves the nearest machine row within 80 units
# (map_import.py gp_<key>_ip_machnear() :2323 @ b4b3578: distance2d < 80).
USE_RADIUS = 80.0

EFFECT_THREAD_GAP = (
    "EFFECT THREAD GAP (documented follow-up, not built here): no GSC in the "
    "repo reads level.gp_<key>_trap_on[<trap id>]. The missing construct is a "
    "thread, started once per armed trap, that (1) waits for the flag, "
    "(2) for duration_s seconds damages zombies inside the trap's room "
    "(affects_room, or the trap's own room) - the repo proves no zombie-damage "
    "call, trigger-volume check or trap FX/sound hook to port, so the damage "
    "numbers, the radius/volume test and the visual/audio cue all need a "
    "follow-up GSC build + in-game test - (3) then clears the flag and waits "
    "cooldown_s seconds before the trap can be armed again. Until that thread "
    "exists, buying a trap only sets the flag and prints \"Trap armed\". "
    "Sound memory is FULL (~2 s free), so any trap sound needs the audio "
    "decision too."
)

BO3_STATUS = (
    "BO3: data + validation only. No BO3 trap format is proven in the repo: "
    "export_to_bo3.py, bo3_map_to_bo7.py and every other BO3 tool have zero "
    "\"trap\" hits @ b4b3578, and BO3 GSC/CSC trap syntax, GDT trap entries "
    "and Radiant trap entities are proposed-not-verified. This module refuses "
    "to emit BO3 trap rows or BO3 GSC (exit 2) rather than invent a format."
)


# ---------------------------------------------------------------------------
# build target (--target bo7|bo3, default bo7)
# 12-01 merge (main PC): the project's ONE target list is data\game_targets.json
# (tools\game_targets.py). Muse's vendored bw_target.py is not merged; key_of()
# refuses unknown games and games with online anti-cheat, and this maker only
# handles bo7 / bo3 (other games: ValueError, never a silent fallback).
# ---------------------------------------------------------------------------

TOOL_ID = "trap_maker"
OWN_TARGETS = ("bo7", "bo3")


def validate_target(name):
    """Return the validated target key ("bo7" or "bo3"). Raises ValueError on
    anything else (unknown, blocked, or a game this maker cannot write for).
    Case-insensitive: "BO3" -> "bo3"."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("target must be a non-empty string, got %r; valid targets: bo7, bo3" % (name,))
    try:
        import game_targets as _GT
        key = _GT.key_of(name)
    except ImportError:
        key = name.strip().lower()
    if key not in OWN_TARGETS:
        raise ValueError("unknown target %r for the trap maker; valid targets: bo7, bo3 (default: bo7)" % (name,))
    return key


def bo3_status():
    """The BO3 verdict for traps: what is proven, what is refused, and why."""
    return {
        "target": "bo3",
        "emits": "data + validation only",
        "rows": "refused (no proven BO3 trap row format)",
        "gsc": "refused (no proven BO3 trap GSC/CSC syntax)",
        "proven_in_repo": "none: zero 'trap' hits in export_to_bo3.py, "
                           "bo3_map_to_bo7.py and every other BO3 tool @ b4b3578",
        "detail": BO3_STATUS,
    }


# ---------------------------------------------------------------------------
# room / wall geometry (same semantics as map_maker_core.room_at :108 @ 700d62e,
# mirrored by gameplay_features.py; self-contained so there is no repo import)
# ---------------------------------------------------------------------------

def room_at(rooms, x, y):
    """The room whose floor rectangle holds (x, y); corridors (way_*) win over big
    rooms by smallest area; None outside every room."""
    best = None
    for r in rooms or []:
        b = r.get("bounds") or {}
        try:
            x0, y0, x1, y1 = float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])
        except (KeyError, TypeError, ValueError):
            continue
        if x0 <= x <= x1 and y0 <= y <= y1:
            area = (x1 - x0) * (y1 - y0)
            if best is None or area < best[0]:
                best = (area, r["id"])
    return best[1] if best else None


def room_by_id(proj, rid):
    for r in proj.get("rooms", []) or []:
        if r.get("id") == rid:
            return r
    return None


def nearest_room(rooms, x, y):
    rid = room_at(rooms, x, y)
    if rid:
        return rid

    def d(r):
        b = r.get("bounds") or {}
        try:
            return math.hypot(max(float(b["x0"]) - x, 0, x - float(b["x1"])),
                              max(float(b["y0"]) - y, 0, y - float(b["y1"])))
        except (KeyError, TypeError, ValueError):
            return float("inf")
    rooms = [r for r in (rooms or []) if r.get("bounds")]
    return min(rooms, key=d)["id"] if rooms else None


def _wall_box(w):
    """Wall record (imp_blackwing.json walls: center/half/yaw/band) -> (cx, cy, hx, hy,
    yaw_rad, zlo, zhi) or None if the record is unusable."""
    try:
        c = w["center"]
        h = w["half"]
        cx, cy = float(c[0]), float(c[1])
        hx, hy = float(h[0]), float(h[1])
        yaw = math.radians(float(w.get("yaw", 0.0) or 0.0))
        band = w.get("band") or [float(c[2]) - float(h[2]), float(c[2]) + float(h[2])]
        return cx, cy, hx, hy, yaw, float(band[0]), float(band[1])
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def wall_at(walls, x, y, z=None, margin=0.0):
    """The first wall whose box (with margin) contains (x, y[, z]); None if clear.
    Door-slab walls (purpose "door") count too: a trap inside a door slab is
    inside a wall until that door is bought."""
    for w in walls or []:
        box = _wall_box(w)
        if box is None:
            continue
        cx, cy, hx, hy, yaw, zlo, zhi = box
        if z is not None and not (zlo - margin <= z <= zhi + margin):
            continue
        dx, dy = x - cx, y - cy
        # rotate the point into the wall's frame
        lx = dx * math.cos(yaw) + dy * math.sin(yaw)
        ly = -dx * math.sin(yaw) + dy * math.cos(yaw)
        if abs(lx) <= hx + margin and abs(ly) <= hy + margin:
            return w
    return None


# ---------------------------------------------------------------------------
# reachability (mirrors map_import._room_doors() :4627 @ 700d62e, self-contained)
# ---------------------------------------------------------------------------

def _touch(a, b, gap=8.0):
    """Shared-edge test from map_import._touch: -> (axis, coord, lo, hi) or None.
    axis 0 = shared vertical edge (x = coord), 1 = shared horizontal edge (y = coord)."""
    A, B = a["bounds"], b["bounds"]
    try:
        ax0, ay0, ax1, ay1 = float(A["x0"]), float(A["y0"]), float(A["x1"]), float(A["y1"])
        bx0, by0, bx1, by1 = float(B["x0"]), float(B["y0"]), float(B["x1"]), float(B["y1"])
    except (KeyError, TypeError, ValueError):
        return None
    if abs(ax1 - bx0) <= gap or abs(bx1 - ax0) <= gap:
        lo, hi = max(ay0, by0), min(ay1, by1)
        if hi - lo > 0:
            return (0, (ax1 + bx0) / 2.0 if abs(ax1 - bx0) <= gap else (bx1 + ax0) / 2.0, lo, hi)
    if abs(ay1 - by0) <= gap or abs(by1 - ay0) <= gap:
        lo, hi = max(ax0, bx0), min(ax1, bx1)
        if hi - lo > 0:
            return (1, (ay1 + by0) / 2.0 if abs(ay1 - by0) <= gap else (by1 + ay0) / 2.0, lo, hi)
    return None


def _wall_dist_2d(w, x, y):
    """Distance from (x, y) to a wall box, in the wall's frame (0 inside)."""
    box = _wall_box(w)
    if box is None:
        return float("inf")
    cx, cy, hx, hy, yaw, _z0, _z1 = box
    dx, dy = x - cx, y - cy
    lx = dx * math.cos(yaw) + dy * math.sin(yaw)
    ly = -dx * math.sin(yaw) + dy * math.cos(yaw)
    return max(abs(lx) - hx, abs(ly) - hy, 0.0) if (abs(lx) > hx or abs(ly) > hy) else 0.0


def reachable_rooms(proj):
    """{room id: [door ids that must be bought to reach it]} from the player start,
    [] = start area; rooms missing = unreachable. Same graph as
    map_import._room_doors(): free open edges, door 'opens' pairs, pads (free or
    their door). A door slab (wall purpose "door", targetname = door id) closes its
    border only until that door is bought."""
    rooms = proj.get("rooms", []) or []
    walls = proj.get("walls", []) or []
    by_id = {r["id"]: r for r in rooms if r.get("id")}
    edges = {r["id"]: [] for r in rooms if r.get("id")}
    door_ids = {d["id"] for d in proj.get("doors", []) or [] if d.get("id")}
    door_pair = set()
    for d in proj.get("doors", []) or []:
        o = [x for x in (d.get("opens") or []) if x in by_id]
        if len(o) >= 2 and o[0] != o[1]:
            door_pair.add(frozenset(o[:2]))
            edges[o[0]].append((o[1], d["id"]))
            edges[o[1]].append((o[0], d["id"]))
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if ra.get("id") not in by_id or rb.get("id") not in by_id:
                continue
            if ra.get("level", 0) != rb.get("level", 0):
                continue
            if frozenset((ra["id"], rb["id"])) in door_pair:
                continue
            t = _touch(ra, rb)
            if not t:
                continue
            ax, coord, lo, hi = t
            fz = float((ra.get("bounds") or {}).get("floor_z", 0.0))
            near = [w for w in walls if abs(float(w["center"][2]) - fz) <= 256.0 + 64.0]
            n = max(1, int((hi - lo) / 32.0))
            pts = [(coord, lo + (hi - lo) * k / n) if ax == 0
                   else (lo + (hi - lo) * k / n, coord) for k in range(n + 1)]
            solid = [w for w in near if w.get("purpose") != "door"]
            slabs = [w for w in near if w.get("purpose") == "door"
                     and w.get("targetname") in door_ids]
            via = None
            for x, y in pts:
                if any(_wall_dist_2d(w, x, y) <= 24.0 for w in solid):
                    continue
                hit = [w["targetname"] for w in slabs if _wall_dist_2d(w, x, y) <= 24.0]
                if not hit:
                    via = ""
                    break
                via = via or hit[0]
            if via is not None:
                edges[ra["id"]].append((rb["id"], via or None))
                edges[rb["id"]].append((ra["id"], via or None))
    for pd in proj.get("pads", []) or []:
        try:
            ra = room_at(rooms, float(pd["a"][0]), float(pd["a"][1]))
            rb = room_at(rooms, float(pd["b"][0]), float(pd["b"][1]))
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if ra and rb and ra != rb:
            dr = pd.get("door") or None
            edges[ra].append((rb, dr))
            edges[rb].append((ra, dr))
    a3 = proj.get("anchor_bo3") or [0.0, 0.0, 0.0]
    so = (proj.get("import") or {}).get("start_offset") or [0.0, 0.0]
    try:
        start = room_at(rooms, float(a3[0]) + float(so[0]), float(a3[1]) + float(so[1]))
    except (TypeError, ValueError, IndexError):
        start = None
    if not start:
        start = nearest_room(rooms, float(a3[0]), float(a3[1])) if a3 else None
    if not start:
        return {}
    import collections
    best = {start: []}
    dq = collections.deque([start])
    while dq:
        u = dq.popleft()
        for v, dr in edges.get(u, []):
            need = best[u] + ([dr] if dr and dr not in best[u] else [])
            if v not in best or len(need) < len(best[v]):
                best[v] = need
                if len(need) == len(best[u]):
                    dq.appendleft(v)
                else:
                    dq.append(v)
    return best


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

def _clean(t):
    return re.sub(r"[,|\"]", " ", str(t or "")).strip() or "-"


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pos_ok(pos):
    return (isinstance(pos, (list, tuple)) and len(pos) == 3
            and all(_is_num(v) for v in pos))


def _cost(v):
    """Store a cost as given: int when whole, float otherwise (validation warns
    on fractions instead of silently truncating them)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    f = float(v)
    return int(f) if f.is_integer() else f


def _kind_ok(kind):
    return isinstance(kind, str) and kind.strip() in TRAP_KINDS


def next_id(proj, layer, prefix):
    used = {o.get("id") for o in proj.get(layer, []) or [] if isinstance(o, dict)}
    i = 1
    while "%s%d" % (prefix, i) in used:
        i += 1
    return "%s%d" % (prefix, i)


def _room_for_pos(proj, pos):
    return room_at(proj.get("rooms", []) or [], float(pos[0]), float(pos[1]))


def add_trap(proj, pos, kind, room=None, cost=DEFAULT_COST, yaw=0.0, model=None,
             requires_power=False, cooldown_s=DEFAULT_COOLDOWN_S,
             duration_s=DEFAULT_DURATION_S, affects_room=None, label=None,
             fid=None, overwrite=False):
    """Add a trap. kind must be one of TRAP_KINDS ("electric", "fire", "spin") -
    this maker owns exactly those three; any other kind is refused (the repo
    proves no trap of any kind, so a wider catalogue would be invented).
    pos is the BO3-frame floor use-point [x, y, z], like buys/perks. cost is
    charged by the existing points code before the trap branch runs. cooldown_s
    / duration_s are STORED ONLY (see EFFECT_THREAD_GAP): nothing in GSC reads
    them yet. requires_power=True means the trap only arms after the power
    switch is on (validated, not assumed)."""
    if not _pos_ok(pos):
        raise ValueError("trap pos must be [x, y, z] numbers, got %r" % (pos,))
    if not _kind_ok(kind):
        raise ValueError("trap kind %r is not one of %s" % (kind, ", ".join(TRAP_KINDS)))
    kind = str(kind).strip()
    for f, v in (("cooldown_s", cooldown_s), ("duration_s", duration_s)):
        if v is not None and (not _is_num(v) or v < 0):
            raise ValueError("%s must be a number >= 0, got %r" % (f, v))
    fid = fid or next_id(proj, TRAPS, "trap")
    if not _ID_OK.match(fid):
        raise ValueError("trap id %r is not GSC-safe (letters/digits/_)" % fid)
    if any(o.get("id") == fid for o in proj.get(TRAPS, []) or []):
        if not overwrite:
            raise ValueError("trap %r already exists" % fid)
        proj[TRAPS] = [o for o in proj[TRAPS] if o.get("id") != fid]
    rec = {"id": fid, "kind": kind,
           "pos": [float(pos[0]), float(pos[1]), float(pos[2])],
           "yaw": float(yaw), "room": room or _room_for_pos(proj, pos),
           "cost": _cost(cost), "model": model or NO_MODEL,
           "requires_power": bool(requires_power),
           "cooldown_s": float(cooldown_s) if cooldown_s is not None else None,
           "duration_s": float(duration_s) if duration_s is not None else None,
           "label": label or ("%s trap" % kind)}
    if affects_room:
        rec["affects_room"] = affects_room
    proj.setdefault(TRAPS, []).append(rec)
    return rec


def edit_trap(proj, fid, **fields):
    """Edit one trap record in place; returns the record. Unknown fields are
    refused (typos must not silently become data). kind must stay in TRAP_KINDS."""
    allowed = {"kind", "pos", "yaw", "room", "cost", "model", "requires_power",
               "cooldown_s", "duration_s", "affects_room", "label"}
    rec = next((o for o in proj.get(TRAPS, []) or [] if o.get("id") == fid), None)
    if rec is None:
        raise ValueError("no trap %r" % fid)
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError("cannot edit traps.%s on %s" % (k, fid))
        if k == "kind" and not _kind_ok(v):
            raise ValueError("trap kind %r is not one of %s" % (v, ", ".join(TRAP_KINDS)))
        if k == "pos" and not _pos_ok(v):
            raise ValueError("pos must be [x, y, z] numbers")
        if k in ("cooldown_s", "duration_s") and v is not None and (not _is_num(v) or v < 0):
            raise ValueError("%s must be a number >= 0, got %r" % (k, v))
        rec[k] = list(v) if isinstance(v, (list, tuple)) else v
    return rec


def remove_trap(proj, fid):
    before = len(proj.get(TRAPS, []) or [])
    proj[TRAPS] = [o for o in proj.get(TRAPS, []) or [] if o.get("id") != fid]
    return before - len(proj[TRAPS])


def list_traps(proj):
    """Summary of every trap on the project: [{id, kind, room, pos, cost,
    cooldown_s, duration_s, requires_power, label}]."""
    out = []
    for t in proj.get(TRAPS, []) or []:
        out.append({"id": t.get("id"), "kind": t.get("kind"),
                    "room": t.get("room"), "pos": t.get("pos"),
                    "cost": t.get("cost", 0),
                    "cooldown_s": t.get("cooldown_s"),
                    "duration_s": t.get("duration_s"),
                    "requires_power": bool(t.get("requires_power")),
                    "label": t.get("label") or ("%s trap" % t.get("kind", "trap"))})
    return out


# ---------------------------------------------------------------------------
# validation (same row shape as map_maker_core.validate() :1832 @ b4b3578:
# {"level", "kind", "text", "layer", "id", "fix"})
# ---------------------------------------------------------------------------

def validate_traps(proj, reach=None):
    """-> [{"level": bad|warn|info, "kind", "text", "layer", "id", "fix"}].
    Every trap must be a supported kind, in a real room, at a sane height, not
    inside a wall, reachable from the player start, and wired to something that
    exists (a trap that requires power needs a switch on the map)."""
    out = []

    def add(level, kind, text, layer=None, oid=None):
        out.append({"level": level, "kind": kind, "text": text, "layer": layer,
                    "id": oid, "fix": None})

    rooms = proj.get("rooms", []) or []
    walls = proj.get("walls", []) or []
    room_ids = {r["id"] for r in rooms if r.get("id")}
    if reach is None:
        try:
            reach = reachable_rooms(proj)
        except Exception as e:  # noqa: BLE001 - validation must never crash the tab
            reach = {}
            add("warn", "reachability", "reachability not checked: %s" % e)

    # duplicate ids: inside "traps", and against every existing id layer
    # (map_maker_core.ALL_ID_LAYERS :1779 @ b4b3578 = rooms, walls, doors, buys,
    # perks, zombie_spawns, player_spawns, props, pads)
    existing = {}
    for layer in ("rooms", "walls", "doors", "buys", "perks", "zombie_spawns",
                  "player_spawns", "props", "pads"):
        for o in proj.get(layer, []) or []:
            if isinstance(o, dict) and o.get("id") is not None:
                existing.setdefault(str(o["id"]), layer)
    seen = {}
    for o in proj.get(TRAPS, []) or []:
        if not isinstance(o, dict):
            add("bad", "trap", "%s entry is not a record: %r" % (TRAPS, o), TRAPS)
            continue
        oid = o.get("id")
        if oid is None:
            add("bad", "trap", "%s entry has no id" % TRAPS, TRAPS)
            continue
        if oid in seen:
            add("bad", "duplicate id", "%s id %s used %d times" % (TRAPS, oid, seen[oid] + 1),
                TRAPS, oid)
        seen[oid] = seen.get(oid, 0) + 1
        if str(oid) in existing:
            add("bad", "duplicate id", "%s id %s is already a %s id" % (TRAPS, oid, existing[str(oid)]),
                TRAPS, oid)
        if not _ID_OK.match(str(oid)):
            add("bad", "trap", "%s id %r is not GSC-safe (letters/digits/_)" % (TRAPS, oid),
                TRAPS, oid)

    def check_pos(oid, pos, room_declared):
        """Room / height / wall checks for one position. Returns the room found."""
        if not _pos_ok(pos):
            add("bad", "trap", "trap %s: pos is not [x, y, z] numbers (%r)" % (oid, pos),
                TRAPS, oid)
            return None
        x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        found = room_at(rooms, x, y)
        if found is None:
            near = nearest_room(rooms, x, y)
            add("bad", "trap", "trap %s: pos is outside every room (nearest %s)" % (oid, near or "none"),
                TRAPS, oid)
            return None
        if room_declared and room_declared not in room_ids:
            add("bad", "trap", "trap %s: names unknown room %s (it stands in %s)" % (oid, room_declared, found),
                TRAPS, oid)
        elif room_declared and room_declared != found:
            add("bad", "trap", "trap %s: names room %s but stands in %s" % (oid, room_declared, found),
                TRAPS, oid)
        room = room_by_id(proj, found)
        b = (room or {}).get("bounds") or {}
        try:
            fz, cz = float(b.get("floor_z", 0.0)), float(b.get("ceiling_z", 256.0))
            if z < fz - 8 or z > cz + 8:
                add("bad", "trap", "trap %s: z %.1f is outside room %s height [%.1f, %.1f]" % (oid, z, found, fz, cz),
                    TRAPS, oid)
            elif z < fz or z > cz:
                add("warn", "trap", "trap %s: z %.1f is just outside room %s height [%.1f, %.1f]" % (oid, z, found, fz, cz),
                    TRAPS, oid)
        except (TypeError, ValueError):
            pass
        w = wall_at(walls, x, y, z, margin=24.0)
        if w is not None:
            add("bad", "trap", "trap %s: pos is inside wall %s (room %s)" % (oid, w.get("id"), w.get("room")),
                TRAPS, oid)
        if found not in reach:
            add("bad", "trap", "trap %s: room %s is unreachable (no door/pad route from the start)"
                % (oid, found), TRAPS, oid)
        return found

    traps = [t for t in proj.get(TRAPS, []) or [] if isinstance(t, dict)]
    has_power = bool(proj.get("power_switches", []) or [])

    for t in traps:
        oid = t.get("id")
        if not _kind_ok(t.get("kind")):
            add("bad", "trap", "trap %s: kind %r is not one of %s (this maker owns electric, fire, spin)"
                % (oid, t.get("kind"), ", ".join(TRAP_KINDS)), TRAPS, oid)
        check_pos(oid, t.get("pos"), t.get("room"))
        cost = t.get("cost", 0)
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            add("bad", "trap", "trap %s: cost %r is not a number" % (oid, cost), TRAPS, oid)
        elif cost < 0:
            add("bad", "trap", "trap %s: cost %s is negative" % (oid, cost), TRAPS, oid)
        elif int(cost) != cost:
            add("warn", "trap", "trap %s: cost %s is not a whole number (GSC uses int)" % (oid, cost),
                TRAPS, oid)
        if t.get("requires_power") and not has_power:
            add("bad", "trap", "trap %s requires power but the map has no power switch" % oid,
                TRAPS, oid)
        for f in ("cooldown_s", "duration_s"):
            if f in t and t[f] is not None:
                if not _is_num(t[f]) or t[f] < 0:
                    add("bad", "trap", "trap %s: %s %r must be a number >= 0" % (oid, f, t[f]),
                        TRAPS, oid)
        ar = t.get("affects_room")
        if ar and ar not in room_ids:
            add("bad", "trap", "trap %s affects unknown room %s" % (oid, ar), TRAPS, oid)
        if not (t.get("model") or "").strip() or t.get("model") == NO_MODEL:
            add("info", "trap", "trap %s has no model (use point only, no spawned prop)" % oid,
                TRAPS, oid)

    # use-point crowding: the proximity use loop serves the NEAREST machine row
    # within 80 units (map_import.py gp_<key>_ip_machnear() :2323 @ b4b3578), so
    # two traps closer than that fight over one use-point.
    for i, a in enumerate(traps):
        if not _pos_ok(a.get("pos")):
            continue
        for b in traps[i + 1:]:
            if not _pos_ok(b.get("pos")):
                continue
            d = math.hypot(float(a["pos"][0]) - float(b["pos"][0]),
                           float(a["pos"][1]) - float(b["pos"][1]))
            if d < USE_RADIUS:
                add("warn", "trap",
                    "traps %s and %s are %.0f units apart (< %d): the use loop serves the nearer one first"
                    % (a.get("id"), b.get("id"), d, int(USE_RADIUS)), TRAPS, a.get("id"))
    return out


# ---------------------------------------------------------------------------
# GSC rows (import-path machine-row format) + patch text
# ---------------------------------------------------------------------------

def machine_rows_for_traps(proj, target="bo7"):
    """Traps -> import-path machine rows
    "kind,what,cost,dx,dy,dz,yaw,model,label" (offsets from anchor_bo3), the format
    map_import.machine_rows() :5055 @ b4b3578 emits and gp_<key>_ip_machnear()
    :2323 serves. The trap id is `what`, so the GSC flag
    level.gp_<key>_trap_on[<id>] names the trap. Byte-identical to the trap rows
    gameplay_features.machine_rows_for_features() emits for the same project.
    target="bo3" raises ValueError: no BO3 trap row format is proven (see
    bo3_status()); BO3 is data + validation only."""
    target = validate_target(target)   # 12-01 merge: normalise first ("BO3" used to slip through)
    if target == "bo3":
        raise ValueError("refusing to emit trap rows for target bo3: " + BO3_STATUS)
    a3 = proj.get("anchor_bo3") or [0.0, 0.0, 0.0]

    def off(p):
        return "%.1f,%.1f,%.1f" % (float(p[0]) - float(a3[0]), float(p[1]) - float(a3[1]),
                                   float(p[2]) - float(a3[2]))
    out = []
    for t in proj.get(TRAPS, []) or []:
        if not isinstance(t, dict) or not _pos_ok(t.get("pos")):
            continue
        out.append("trap,%s,%d,%s,%g,%s,%s" % (
            _clean(t.get("id")), int(t.get("cost") or 0), off(t["pos"]),
            float(t.get("yaw", 0.0)), _clean(t.get("model") or NO_MODEL),
            _clean(t.get("label") or ("%s trap" % t.get("kind", "trap")))))
    return out


def gsc_patch(target="bo7"):
    """The GSC + Python patch text for map_import.py (see
    patches/map_import_trap_maker.patch for the unified diff with anchors).
    Everything below uses only constructs the repo already proves: the proximity
    use loop, the points get/set namespace calls, iprintlnbold hints, level.<key>
    state, and the gp_<key>_log() call the import path already uses. No new
    builtins, no literal 0 in GSC (int("0") throughout). The "muse_trap" block
    is byte-identical to the trap branch in gameplay_features.gsc_patch().
    target="bo3" raises ValueError: no BO3 trap GSC syntax is proven."""
    target = validate_target(target)
    if target == "bo3":
        raise ValueError("refusing to emit trap GSC for target bo3: " + BO3_STATUS)
    return {
        "machine_rows_hook": (
            "    # trap maker: trap use-point rows\n"
            "    try:\n"
            "        import trap_maker as _TM\n"
            "        out.extend(_TM.machine_rows_for_traps(proj))\n"
            "    except Exception:\n"
            "        pass\n"),
        "trap_init": (
            "    // trap maker (trap_maker.py): per-trap armed flags, set by the trap\n"
            "    // branch in gp_<key>_ip_muse() and read by the effect thread\n"
            "    // (follow-up, not yet written - see trap_maker OPEN_ITEMS.md).\n"
            "    level.gp_@KEY@_trap_on = [];\n"),
        "muse_trap": (
            "    if (self.gp_@KEY@_mk == \"trap\")\n"
            "    {\n"
            "        if (!isdefined(level.gp_@KEY@_trap_on))\n"
            "        {\n"
            "            level.gp_@KEY@_trap_on = [];\n"
            "        }\n"
            "        level.gp_@KEY@_trap_on[self.gp_@KEY@_mf[1]] = int(\"1\");\n"
            "        self iprintlnbold(\"Trap armed: \" + self.gp_@KEY@_mf[8]);\n"
            "        gp_@KEY@_log(\"trap\", \"trap \" + self.gp_@KEY@_mf[1] + \" armed\");\n"
            "        wait 0.5;\n"
            "        self.gp_@KEY@_mbusy = undefined;\n"
            "        return;\n"
            "    }\n"),
    }


# ---------------------------------------------------------------------------
# project file helpers (copies only - never overwrite the input in place)
# ---------------------------------------------------------------------------

def load_project(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_project_copy(proj, path, src=None):
    """Write the edited project to a COPY. 12-01 merge: refuses to overwrite the source project."""
    if src and os.path.abspath(path) == os.path.abspath(src):
        raise ValueError("refusing to overwrite the source project %s: --out must be a copy" % src)
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(proj, f, indent=1, sort_keys=False)
        f.write("\n")
    return path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Blackwing trap maker (electric, fire, spin traps)")
    ap.add_argument("project", help="map project JSON (read; --out writes a copy, never the original)")
    ap.add_argument("--out", help="write the edited project copy here")
    ap.add_argument("--target", default="bo7", metavar="TARGET",
                    help="build target: bo7 (default) or bo3 (data\\game_targets.json). bo7 behaviour is unchanged unless --target bo3 is passed.")
    ap.add_argument("--list", action="store_true", help="list traps")
    ap.add_argument("--validate", action="store_true", help="validate traps, exit 1 on bad")
    ap.add_argument("--rows", action="store_true", help="print GSC machine rows for traps (bo7 only)")
    ap.add_argument("--gsc", action="store_true", help="print the GSC patch text for map_import.py (bo7 only)")
    ap.add_argument("--bo3-status", action="store_true", help="print the BO3 verdict for traps")
    ap.add_argument("--add-trap", nargs=4, metavar=("KIND", "X", "Y", "Z"),
                    help="add a trap of kind KIND (electric|fire|spin) at x y z")
    ap.add_argument("--trap-cost", type=int, default=DEFAULT_COST)
    ap.add_argument("--trap-cooldown", type=float, default=DEFAULT_COOLDOWN_S)
    ap.add_argument("--trap-duration", type=float, default=DEFAULT_DURATION_S)
    ap.add_argument("--requires-power", action="store_true")
    ap.add_argument("--affects-room", help="room the trap effect covers (data only for now)")
    ap.add_argument("--trap-label", help="hint label (default '<kind> trap')")
    ap.add_argument("--trap-model", help="BO7 stand-in model (default '-' = use point only)")
    ap.add_argument("--remove-trap", metavar="ID", help="remove trap ID")
    args = ap.parse_args(argv)
    try:
        target = validate_target(args.target)
    except ValueError as e:
        print("error: %s" % e)
        return 2
    proj = load_project(args.project)
    changed = False
    if args.add_trap is not None:
        kind, x, y, z = args.add_trap
        try:
            rec = add_trap(proj, [float(x), float(y), float(z)], kind,
                           cost=args.trap_cost, cooldown_s=args.trap_cooldown,
                           duration_s=args.trap_duration,
                           requires_power=args.requires_power,
                           affects_room=args.affects_room,
                           label=args.trap_label, model=args.trap_model)
        except ValueError as e:
            print("error: %s" % e)
            return 2
        print("added trap %s (%s) at %s room %s cost %s cooldown %ss duration %ss" % (
            rec["id"], rec["kind"], rec["pos"], rec["room"], rec["cost"],
            rec["cooldown_s"], rec["duration_s"]))
        if target == "bo3":
            print("note: target bo3 - data + validation only; no BO3 trap rows/GSC are emitted")
        changed = True
    if args.remove_trap:
        n = remove_trap(proj, args.remove_trap)
        print("removed %d trap(s) %s" % (n, args.remove_trap))
        changed = bool(changed or n)
    if args.list:
        for t in list_traps(proj):
            print("%-12s %-9s room=%-6s pos=%s cost=%-5s cooldown=%ss duration=%ss power=%s %s" % (
                t["id"], t["kind"], t["room"], t["pos"], t["cost"],
                t["cooldown_s"], t["duration_s"], t["requires_power"], t["label"]))
        if not list_traps(proj):
            print("no traps on this project")
    if args.rows:
        if target == "bo3":
            print("error: refusing to emit trap rows for target bo3: " + BO3_STATUS)
            return 2
        for r in machine_rows_for_traps(proj):
            print(r)
        if not machine_rows_for_traps(proj):
            print("(no trap rows)")
    if args.gsc:
        if target == "bo3":
            print("error: refusing to emit trap GSC for target bo3: " + BO3_STATUS)
            return 2
        for name, text in gsc_patch().items():
            print("--- %s ---" % name)
            print(text, end="")
    if args.bo3_status:
        for k, v in bo3_status().items():
            print("%s: %s" % (k, v))
    if args.validate:
        rows = validate_traps(proj)
        bad = [r for r in rows if r["level"] == "bad"]
        for r in rows:
            print("[%s] %s: %s" % (r["level"], r["kind"], r["text"]))
        print("%d checks: %d bad, %d warn, %d info" % (
            len(rows), len(bad), sum(1 for r in rows if r["level"] == "warn"),
            sum(1 for r in rows if r["level"] == "info")))
        if bad:
            return 1
    if changed:
        if not args.out:
            print("refusing to overwrite the original: pass --out <copy.json>")
            return 2
        try:
            save_project_copy(proj, args.out, src=args.project)
        except ValueError as e:
            print("error: %s" % e)
            return 2
        print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
