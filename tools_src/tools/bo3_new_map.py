#!/usr/bin/env python3
r"""bo3_new_map.py - a brand-new Black Ops III Zombies map from nothing (no host map), the way BO3's own Mod Tools make one.

A small JSON plan (rooms, doors, windows, machines) becomes a complete usermap project:

  <out>\<name>\map_source\zm\<name>.map                     the Radiant map: rooms, sky, lights, spawns, zones, doors, machines
  <out>\<name>\usermaps\<name>\scripts\zm\<name>.gsc / .csc  the map's scripts (stock zm_usermap template + our zone links)
  <out>\<name>\usermaps\<name>\zone_source\<name>.zone      what the linker packs
  <out>\<name>\usermaps\<name>\sound\zoneconfig\<name>.szc  the sound bank
  <out>\<name>\usermaps\<name>\zone\*.png                   loading / preview picture (a plan drawing of the map)

Names, keys and offsets come from the Mod Tools' own "ZM Mod Level" template (rex\templates) and its stock prefabs
(map_source\_prefabs\zm\zm_core). The brush / entity writer and the .map parser are the ones of export_to_bo3.py.

CLI:
  py -3.12 tools\bo3_new_map.py new zm_my_map               write an example plan (4 rooms, everything in it)
  py -3.12 tools\bo3_new_map.py new zm_my_map --blank       write the smallest plan: one empty room
  py -3.12 tools\bo3_new_map.py build-project zm_my_map.json   plan -> project folder. Also takes a Map Maker project
                                                            (its key or .json): layout, doors, zones, spawns, stock machines
  py -3.12 tools\bo3_new_map.py check <project folder>      read only: geometry, wiring, a walk through the whole map (every
                                                            zone reached, no holes), names against the Mod Tools
  py -3.12 tools\bo3_new_map.py compile <project folder>    copy into the Mod Tools under its NEW name and run cod2map64 +
                                                            the linker. Never opens a game. Refuses a name this tool did not
                                                            make. --light also bakes the lights (Radiant opens a window).

The plan (units = BO3 units, a player is 72 high):
  {"format": "bw_bo3_new_map", "name": "zm_my_map", "title": "My Map", "sky": "day", "theme": "concrete",
   "rooms":   [{"id": "start", "size": [768, 768], "height": 256},
               {"id": "hall", "size": [512, 1024], "height": 256, "next_to": {"room": "start", "side": "north"}}],
   "doors":   [{"between": ["start", "hall"], "cost": 750}],
   "windows": [{"room": "start", "wall": "west"}],
   "machines":[{"kind": "quick_revive", "room": "start", "wall": "south", "at": 128}, {"kind": "wallbuy", "weapon": "smg_standard", "room": "hall"}]}
  room:    at [x, y, z] (middle of the floor) or next_to {room, side, gap, shift}; ceiling false = open sky; materials {wall, floor,
           ceiling}; stairs {"side": "north", "rise": 128} = steps up to that side; zombies N; light {color, stops, radius} or false
  door:    between [a, b]; cost 0 = an open doorway; power true = opens with the power; width, height, at (along the wall), opens sink|rise
  machine: kind = quick_revive jugg speed_cola double_tap stamin_up deadshot mule_kick | wallbuy (weapon) | box | power | pap | gum;
           wall / at may be left out (a free spot is found)
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import export_to_bo3 as X  # noqa: E402

FORMAT = "bw_bo3_new_map"
MARKER = "bw_new_map.json"          # inside usermaps\<name>: says this tool made it, so compile may replace it
OUT_ROOT = os.environ.get("BW_BO3_NEW_MAP_OUT") or (
    r"E:\zm_bo7_custom_ff\_bo3_new_map" if os.path.isdir(r"E:\zm_bo7_custom_ff") else r"D:\zm_bo7_staging\bo3_new_map")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

WALL = 8            # each room brings its own 8-unit shell; two neighbours = 16 (the template's window wall is 8 too)
SLAB = 16           # floor / ceiling thickness
GAP = 2 * WALL      # smallest distance between two rooms
GRID = 8
STEP = 8            # stair step height (the navmesh allows 18)
SIDES = {"east": (1, 0), "north": (0, 1), "west": (-1, 0), "south": (0, -1)}
ANGLE = {"east": 0, "north": 90, "west": 180, "south": 270}
OPPOSITE = {"east": "west", "west": "east", "north": "south", "south": "north"}

# all of these are in the Mod Tools' stock GDTs (check compares them with the install)
THEMES = {
    "dev": {"wall": "script_wall", "floor": "script_floor_ceiling", "ceiling": "script_floor_ceiling", "door": "t7_wood_planks_rustic"},
    "concrete": {"wall": "t7_concrete_wall_poured_thick_01", "floor": "t7_concrete_floor_sealed_01",
                 "ceiling": "t7_concrete_interior_ceiling", "door": "t7_metal_worn_iron_dark"},
    "brick": {"wall": "t7_brick_worn_dirty_red", "floor": "t7_wood_planks_worn", "ceiling": "t7_wood_planks_rustic", "door": "t7_wood_planks_damaged_teak"},
    "metal": {"wall": "t7_metal_painted_wall_dirty_grey", "floor": "t7_metal_diamond_plate_panel_worn_wet", "ceiling": "t7_metal_aged_ceiling_01",
              "door": "t7_metal_worn_iron_dark"},
    "wood": {"wall": "t7_wood_planks_rustic", "floor": "t7_wood_planks_worn", "ceiling": "t7_wood_planks_rustic", "door": "t7_wood_beam_worn_oak"},
}
SKIES = {"day": ("skybox_default_day", "default_day"), "night": ("skybox_default_night", "default_night")}

PERK_STRING = "zclassic_perks_start_room"
PERKS = {"quick_revive": "vending_revive_struct", "jugg": "vending_juggernaut_struct", "speed_cola": "vending_sleight_struct",
         "double_tap": "vending_doubletap_struct", "stamin_up": "vending_marathon_struct", "deadshot": "vending_deadshot_struct",
         "mule_kick": "vending_additionalprimaryweapon_struct"}
# kind -> (prefab, direction of its BACK at yaw 0, distance from the wall face, width on the wall, height offset)
# read off the stock template: perks 416 436 0 at the north wall y=448; power 953.13 39.87 yaw 270 at the east wall x=960;
# box yaw 180 at the north wall; wall gun yaw 270 on a west wall; Pack-a-Punch yaw 0 at an east wall
FIXTURE = {"power": ("power_switch", 90, 7, 48, 1), "box": (None, 270, 20, 128, 0),
           "wallbuy": (None, 270, 1.5, 56, 0), "pap": ("vending_weapon_upgrade_spawnable", 0, 24, 144, 0),
           "gum": ("vending_bgb_struct", 90, 20, 56, 0)}
for _k, _p in PERKS.items():
    FIXTURE[_k] = (_p, 90, 18, 72, 0)
MAGIC_BOX_KEYS = [("barrieranimtime", "0"), ("showalternatemodel", "0"), ("showupgradedmodel", "0"), ("type", "zmcore_MagicBox"),
                  ("zbarrierboardanim1", "o_zombie_magic_box_fake_idle_twitch_a"), ("zbarrierboardanim2", "o_zombie_magic_box_leave"),
                  ("zbarrierboardanim3", "o_zombie_magic_box_close"), ("zbarrierboardanim4", "o_zombie_magic_box_teddy_rise"),
                  ("zbarrierboardanim5", "o_zombie_magic_box_teddy_rise"), ("zbarrierboardmodel1", "p6_anim_zm_magic_box_fake"),
                  ("zbarrierboardmodel2", "p6_anim_zm_magic_box"), ("zbarrierboardmodel3", "p6_anim_zm_magic_box"),
                  ("zbarrierboardmodel4", "tag_origin"), ("zbarrierboardmodel5", "tag_origin"), ("zbarriernumboards", "5"),
                  ("zbarriertearanim1", "o_zombie_magic_box_fake_idle_twitch_b"), ("zbarriertearanim2", "o_zombie_magic_box_arrive"),
                  ("zbarriertearanim3", "o_zombie_magic_box_open"), ("zbarriertearanim4", "o_zombie_magic_box_weapon_rise"),
                  ("zbarriertearanim5", "o_zombie_magic_box_weapon_dual_rise")]
# the barricade prefab (boards, clip, zombie goal) fits a hole 64 wide, 35..106 high, in an 8-unit wall whose inner face is 4 past its origin
WIN_HALF, WIN_LO, WIN_HI, WIN_ORIGIN = 32, 35, 106, 4
ALCOVE_HALF, ALCOVE_DEEP, ALCOVE_HIGH = 80, 192, 128


class PlanError(ValueError):
    """the plan cannot be built; .problems = every reason, in plain words"""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


def snap(v, g=GRID):
    return int(round(float(v) / g)) * g


def valid_name(name):
    return bool(re.fullmatch(r"zm_[a-z0-9_]{1,28}", name or ""))


# ------------------------------------------------------------------------------------------------ plans
def blank_plan(name="zm_my_map"):
    return {"format": FORMAT, "version": 1, "name": name, "title": name[3:].replace("_", " ").title(), "sky": "day", "theme": "dev",
            "rooms": [{"id": "start", "size": [1024, 1024], "height": 256}], "doors": [], "windows": [], "machines": []}


def example_plan(name="zm_my_map"):
    p = blank_plan(name)
    p.update(theme="concrete", rooms=[
        {"id": "start", "size": [896, 768], "height": 256},
        {"id": "hall", "size": [512, 1024], "height": 256, "next_to": {"room": "start", "side": "north"}},
        {"id": "stairs", "size": [512, 256], "height": 384, "next_to": {"room": "hall", "side": "east"}, "stairs": {"side": "east", "rise": 128}},
        {"id": "power", "size": [768, 768], "height": 256, "next_to": {"room": "stairs", "side": "east"}, "materials": {"wall": "t7_brick_worn_dirty_red"}},
        {"id": "yard", "size": [1024, 1024], "height": 320, "ceiling": False, "next_to": {"room": "start", "side": "west"},
         "materials": {"floor": "t7_concrete_slabs_3point"}},
    ], doors=[
        {"between": ["start", "hall"], "cost": 750},
        {"between": ["hall", "stairs"], "cost": 1000},
        {"between": ["stairs", "power"], "cost": 0},
        {"between": ["start", "yard"], "cost": 1250},
    ], windows=[{"room": "start", "wall": "south", "at": -256}, {"room": "start", "wall": "east"}, {"room": "hall", "wall": "west"}],
        machines=[
        {"kind": "quick_revive", "room": "start", "wall": "south", "at": 96}, {"kind": "wallbuy", "weapon": "pistol_burst", "room": "start", "wall": "west", "at": -256},
        {"kind": "wallbuy", "weapon": "shotgun_pump", "room": "hall", "wall": "west", "at": -320}, {"kind": "jugg", "room": "hall", "wall": "north"},
        {"kind": "box", "room": "yard"}, {"kind": "speed_cola", "room": "yard"}, {"kind": "wallbuy", "weapon": "ar_standard", "room": "yard"},
        {"kind": "power", "room": "power", "wall": "north"}, {"kind": "double_tap", "room": "power", "wall": "south"}, {"kind": "pap", "room": "power", "wall": "east"},
        {"kind": "box", "room": "power", "wall": "west", "at": 256}])
    return p


class Room:
    def __init__(self, r, theme):
        self.d = r
        self.id = r["id"]
        w, d = r["size"]
        self.w, self.l, self.h = snap(w), snap(d), snap(r.get("height", 256))
        self.x0 = self.y0 = self.z = 0
        self.open = r.get("ceiling") is False
        self.zone = r.get("zone") or self.id + "_zone"
        self.mat = dict(theme, **(r.get("materials") or {}))
        st = r.get("stairs")
        self.rise = snap(st["rise"], STEP) if st else 0
        self.rise_side = st.get("side", "north") if st else None
        self.holes = {s: [] for s in SIDES}       # (lo, hi, zlo, zhi) along the wall, world coordinates
        self.used = {s: [] for s in SIDES}        # (lo, hi, what) kept free of machines

    x1 = property(lambda s: s.x0 + s.w)
    y1 = property(lambda s: s.y0 + s.l)
    top = property(lambda s: s.z + s.h)
    mid = property(lambda s: (s.x0 + s.w / 2, s.y0 + s.l / 2))

    def span(self, side):      # the wall's own direction
        return (self.y0, self.y1) if side in ("east", "west") else (self.x0, self.x1)

    def face(self, side):
        return {"east": self.x1, "west": self.x0, "north": self.y1, "south": self.y0}[side]

    def floor_at(self, side):
        return self.z + (self.rise if self.rise and side == self.rise_side else 0)

    def spot(self, side, along, inset):
        f, (nx, ny) = self.face(side), SIDES[side]
        return (f - nx * inset, along) if nx else (along, f - ny * inset)


def normalise(plan):
    """-> (rooms {id: Room}, doors, windows, machines, info); raises PlanError with every problem found"""
    bad = []
    if plan.get("format") != FORMAT:
        raise PlanError(f"not a new-map plan (format must be \"{FORMAT}\")")
    if not valid_name(plan.get("name")):
        bad.append("name must look like zm_my_map (small letters, digits, _; 31 characters at most)")
    if plan.get("sky", "day") not in SKIES:
        bad.append("sky must be one of: " + ", ".join(SKIES))
    theme = THEMES.get(plan.get("theme", "dev"))
    if theme is None:
        bad.append("theme must be one of: " + ", ".join(THEMES))
        theme = THEMES["dev"]
    theme = dict(theme, **(plan.get("materials") or {}))
    rooms, prev = {}, None
    for i, r in enumerate(plan.get("rooms") or []):
        rid = str(r.get("id") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", rid) or rid in rooms:
            bad.append(f"room {i + 1}: id {rid!r} must be new, small letters / digits / _")
            continue
        try:
            R = Room(r, theme)
        except (KeyError, TypeError, ValueError) as e:
            bad.append(f"room {rid}: needs size [width, length] and numbers only ({type(e).__name__}: {e})")
            continue
        if min(R.w, R.l) < 192 or max(R.w, R.l) > 8192:
            bad.append(f"room {rid}: width and length must be 192 to 8192 units")
        if R.h < 128 + R.rise or R.h > 4096:
            bad.append(f"room {rid}: height must be at least {128 + R.rise}" + (" (the stairs' rise + 128)" if R.rise else "") + " and at most 4096")
        if R.rise_side and R.rise_side not in SIDES:
            bad.append(f"room {rid}: stairs side must be north, east, south or west")
            R.rise, R.rise_side = 0, None
        if R.rise < 0:
            bad.append(f"room {rid}: stairs rise must be more than 0 (turn the side around instead)")
            R.rise, R.rise_side = 0, None
        if R.rise:
            run = (R.w if R.rise_side in ("east", "west") else R.l) - 128
            if run < R.rise:
                bad.append(f"room {rid}: too short for stairs that rise {R.rise}; make it at least {R.rise + 128} long that way")
        # position
        nx = r.get("next_to")
        if r.get("at") is not None:
            at = list(r["at"]) + [0]
            R.x0, R.y0, R.z = snap(at[0] - R.w / 2), snap(at[1] - R.l / 2), snap(at[2])
        elif nx or prev:
            nx = nx or {"room": prev.id, "side": "east"}
            O, side = rooms.get(nx.get("room")), nx.get("side", "east")
            if O is None or side not in SIDES:
                bad.append(f"room {rid}: next_to needs a room written before it and a side (north, east, south, west)")
            else:
                gap, shift = max(GAP, snap(nx.get("gap", GAP))), snap(nx.get("shift", 0))
                dx, dy = SIDES[side]
                cx, cy = O.mid
                R.x0 = snap(cx - R.w / 2 + shift) if dx == 0 else (O.x1 + gap if dx > 0 else O.x0 - gap - R.w)
                R.y0 = snap(cy - R.l / 2 + shift) if dy == 0 else (O.y1 + gap if dy > 0 else O.y0 - gap - R.l)
                R.z = O.floor_at(side) - (R.rise if R.rise and R.rise_side == OPPOSITE[side] else 0)
        else:
            R.x0, R.y0 = snap(-R.w / 2), snap(-R.l / 2)
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", R.zone):
            bad.append(f"room {rid}: zone name {R.zone!r} must be small letters / digits / _")
        rooms[rid] = R
        prev = R
    if not rooms:
        bad.append("the plan has no rooms")
        raise PlanError(bad)
    start = plan.get("start_room") or next(iter(rooms))
    if start not in rooms:
        bad.append(f"start_room {start!r} is not a room")
        start = next(iter(rooms))
    if rooms[start].rise:
        bad.append(f"the start room {start} cannot be a stairs room")
    if min(rooms[start].w, rooms[start].l) < 320:
        bad.append(f"the start room {start} must be at least 320 x 320 (eight player spots)")
    solids = [(f"room {R.id}", R.x0 - WALL, R.y0 - WALL, R.z - SLAB, R.x1 + WALL, R.y1 + WALL, R.top + SLAB) for R in rooms.values()]

    # ---- doors
    doors = []
    for i, d in enumerate(plan.get("doors") or []):
        ids = list(d.get("between") or [])
        did = str(d.get("id") or ("door_" + "_".join(map(str, ids))))
        if len(ids) != 2 or any(k not in rooms for k in ids) or ids[0] == ids[1]:
            bad.append(f"door {i + 1}: between needs two room ids that exist")
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,48}", did) or any(o["id"] == did for o in doors):
            bad.append(f"door {did!r}: id must be new, small letters / digits / _ (two doors between the same rooms need their own id)")
            continue
        A, B = rooms[ids[0]], rooms[ids[1]]
        side = next((s for s, (dx, dy) in SIDES.items() if (dx and (B.x0 - A.x1 if dx > 0 else A.x0 - B.x1) >= GAP) or
                     (dy and (B.y0 - A.y1 if dy > 0 else A.y0 - B.y1) >= GAP)), None)
        if side is None:
            bad.append(f"door {did}: rooms {A.id} and {B.id} do not stand side by side")
            continue
        back = OPPOSITE[side]
        lo, hi = max(A.span(side)[0], B.span(back)[0]), min(A.span(side)[1], B.span(back)[1])
        width, height = snap(d.get("width", 128)), snap(d.get("height", 128))
        if width < 64 or height < 88:
            bad.append(f"door {did}: must be at least 64 wide and 88 high")
        c = (lo + hi) / 2 + float(d.get("at", 0))
        c = snap(c)
        if hi - lo < width + 16 or c - width / 2 < lo + 8 or c + width / 2 > hi - 8:
            bad.append(f"door {did}: does not fit the shared wall of {A.id} and {B.id} ({max(0, hi - lo):g} units wide there)")
            continue
        za, zb = A.floor_at(side), B.floor_at(back)
        if za != zb:
            bad.append(f"door {did}: the floor is {za} in {A.id} and {zb} in {B.id}; put a stairs room between them")
            continue
        if any(R.rise and s not in (R.rise_side, OPPOSITE[R.rise_side]) for R, s in ((A, side), (B, back))):
            bad.append(f"door {did}: a stairs room only has doors at the bottom and at the top of its stairs")
            continue
        if za + height > min(A.top, B.top):
            bad.append(f"door {did}: {height} is higher than the room")
            continue
        dist = abs(B.face(back) - A.face(side))
        if dist > 1024:
            bad.append(f"door {did}: {A.id} and {B.id} are {dist} apart (1024 at most)")
            continue
        cost, power = int(d.get("cost", 0) or 0), bool(d.get("power"))
        if cost < 0:
            bad.append(f"door {did}: cost must be 0 or more")
        opens = d.get("opens", "sink")
        if opens not in ("sink", "rise"):
            bad.append(f"door {did}: opens must be sink or rise")
        for R, s in ((A, side), (B, back)):
            R.holes[s].append((c - width / 2, c + width / 2, za, za + height, did))
            R.used[s].append((c - width / 2 - 24, c + width / 2 + 24, "door " + did))
        doors.append({"id": did, "a": A, "b": B, "side": side, "c": c, "w": width, "h": height, "z": za, "dist": dist, "cost": cost, "power": power,
                      "opens": opens, "flag": ("enter_" + did) if (cost or power) else "always_on"})
        if dist > GAP:
            fa, fb = sorted((A.face(side), B.face(back)))
            a0, a1 = c - width / 2 - WALL, c + width / 2 + WALL
            bx = (fa + WALL, a0, fb - WALL, a1) if SIDES[side][0] else (a0, fa + WALL, a1, fb - WALL)
            solids.append((f"the passage of {did}", bx[0], bx[1], za - SLAB, bx[2], bx[3], za + height + SLAB))

    # ---- windows
    windows = []
    for i, w in enumerate(plan.get("windows") or []):
        R, side = rooms.get(w.get("room")), w.get("wall")
        if R is None or side not in SIDES:
            bad.append(f"window {i + 1}: needs a room and a wall (north, east, south, west)")
            continue
        if R.rise:
            bad.append(f"window {i + 1}: not in the stairs room {R.id}")
            continue
        lo, hi = R.span(side)
        c = snap((lo + hi) / 2 + float(w.get("at", 0)))
        if c - ALCOVE_HALF - WALL < lo or c + ALCOVE_HALF + WALL > hi:
            bad.append(f"window {i + 1}: too close to the corner of {R.id}")
            continue
        wid = str(w.get("id") or f"window_{R.id}_{i + 1}")
        R.holes[side].append((c - WIN_HALF, c + WIN_HALF, R.z + WIN_LO, R.z + WIN_HI, wid))
        R.used[side].append((c - 56, c + 56, wid))
        f, (dx, dy) = R.face(side), SIDES[side]
        near, far = f + (dx + dy) * WALL, f + (dx + dy) * (WALL + ALCOVE_DEEP)
        n0, n1 = min(near, far), max(near, far)
        box = (n0, c - ALCOVE_HALF, n1, c + ALCOVE_HALF) if dx else (c - ALCOVE_HALF, n0, c + ALCOVE_HALF, n1)
        windows.append({"id": wid, "room": R, "side": side, "c": c, "box": box})
        # 1 unit off the room's own wall, which it touches on purpose
        s = [box[0] - WALL, box[1] - WALL, box[2] + WALL, box[3] + WALL]
        k = {"east": 0, "north": 1, "west": 2, "south": 3}[side]
        s[k] = box[k]
        solids.append((wid + "'s zombie corner", s[0], s[1], R.z - SLAB, s[2], s[3], R.z + ALCOVE_HIGH + SLAB))

    for R in rooms.values():
        for s in SIDES:
            u = sorted(R.used[s])
            for p, q in zip(u, u[1:]):
                if q[0] < p[1]:
                    bad.append(f"room {R.id}, {s} wall: {p[2]} and {q[2]} overlap")
    for i, p in enumerate(solids):
        for q in solids[i + 1:]:
            if all(p[k] < q[k + 3] and q[k] < p[k + 3] for k in (1, 2, 3)):
                bad.append(f"{p[0]} and {q[0]} stand in each other")

    # ---- machines
    machines, boxes = [], 0
    for i, m in enumerate(plan.get("machines") or []):
        kind = str(m.get("kind", "")).lower()
        R = rooms.get(m.get("room"))
        label = f"machine {i + 1} ({kind or '?'})"
        if kind == "perk":
            kind = str(m.get("what", "")).lower()
        if kind not in FIXTURE:
            bad.append(f"{label}: kind must be one of " + ", ".join(sorted(FIXTURE)))
            continue
        if R is None:
            bad.append(f"{label}: room {m.get('room')!r} does not exist")
            continue
        if R.rise:
            bad.append(f"{label}: not in the stairs room {R.id}")
            continue
        prefab, back, inset, width, dz = FIXTURE[kind]
        gun = None
        if kind == "wallbuy":
            gun = str(m.get("weapon") or m.get("what") or "")
            if gun not in X.STOCK_WALLBUY:
                bad.append(f"{label}: weapon must be one of " + ", ".join(sorted(X.STOCK_WALLBUY)))
                continue
            prefab = "spawnable_weapon_" + gun
        sides = [m["wall"]] if m.get("wall") else ["north", "east", "west", "south"]
        if any(s not in SIDES for s in sides):
            bad.append(f"{label}: wall must be north, east, south or west")
            continue
        found = None
        for s in sides:
            lo, hi = R.span(s)
            mid = (lo + hi) / 2
            tries = [float(m["at"])] if m.get("at") is not None else sorted(range(-int((hi - lo) / 2), int((hi - lo) / 2) + 1, 16), key=lambda v: (abs(v), v))
            for t in tries:
                c = mid + t
                if c - width / 2 < lo + 4 or c + width / 2 > hi - 4:
                    continue
                if any(c - width / 2 < u[1] and c + width / 2 > u[0] for u in R.used[s]):
                    continue
                if any(_corner_clash(R, s, c, width, inset, o) for o in machines if o["room"] is R and o["wall"] != s):
                    continue
                found = (s, c)
                break
            if found:
                break
        if not found:
            bad.append(f"{label}: no free place for it in {R.id}" + (f" on the {m['wall']} wall" if m.get("wall") else "") +
                       (f" at {m['at']}" if m.get("at") is not None else ""))
            continue
        s, c = found
        R.used[s].append((c - width / 2, c + width / 2, label))
        x, y = R.spot(s, c, inset)
        if kind == "box":
            boxes += 1
        machines.append({"kind": kind, "prefab": prefab, "room": R, "wall": s, "c": c, "pos": (x, y, R.z + dz), "yaw": (ANGLE[s] - back) % 360,
                         "width": width, "depth": inset * 2, "weapon": gun, "n": boxes})
    kinds = [m["kind"] for m in machines]
    for k in ("power", "pap"):
        if kinds.count(k) > 1:
            bad.append(f"only one {k} is allowed")
    if bad:
        raise PlanError(bad)
    # ---- rooms that can be reached
    warn, seen, todo = [], {start}, [start]
    while todo:
        k = todo.pop()
        for d in doors:
            for p, q in ((d["a"].id, d["b"].id), (d["b"].id, d["a"].id)):
                if p == k and q not in seen:
                    seen.add(q)
                    todo.append(q)
    for k in rooms:
        if k not in seen:
            warn.append(f"room {k} has no door to the rest of the map")
    if "power" not in kinds and (any(k in PERKS and k != "quick_revive" for k in kinds) or "pap" in kinds or any(d["power"] for d in doors)):
        warn.append("there are machines or doors that need power, but no power switch")
    if "gum" in kinds:
        warn.append("gum machine: the linker does not know its stock asset (zmcore_bgb_machine); it must come from the game's own files, not tested in game")
    return rooms, doors, windows, machines, {"start": start, "warnings": warn, "reachable": sorted(seen)}


def _corner_clash(R, side, c, width, inset, o):
    """two machines on different walls of one room that would stand in each other at a corner"""
    def rect(s, c, w, dep):
        a, b = R.spot(s, c - w / 2, 0), R.spot(s, c + w / 2, dep)
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
    p, q = rect(side, c, width, max(8, inset * 2) + 32), rect(o["wall"], o["c"], o["width"], max(8, o["depth"]) + 32)
    return p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]


# ------------------------------------------------------------------------------------------------ the .map
class MapWriter(X.Writer):
    """export_to_bo3's writer + this map's own sky + hidden outside faces"""

    def __init__(self, key, sky):
        super().__init__(key)
        self.sky = sky

    def solid(self, x0, y0, z0, x1, y1, z1, mat, hide=(), scale=128):
        if x1 - x0 <= 0 or y1 - y0 <= 0 or z1 - z0 <= 0:
            return
        b = self.aabb(x0, y0, z0, x1, y1, z1, mat, scale)
        order = ("bottom", "top", "south", "east", "north", "west")       # the face order of Writer.box
        for k in hide:
            i = 2 + order.index(k)
            b[i] = b[i].replace(f") {mat} ", ") caulk ", 1)
        self.world.append(b)

    def light(self, name, origin, color, radius, stops):
        self.entity([("classname", "light"), ("PRIMARY_NOSHADOWMAP", "0"), ("_color", color), ("animmode", "loop"), ("animscale", "1"),
                     ("bulbRadius", "0.01"), ("culling_cutoff", "200"), ("culling_falloff", "300"), ("def", "white_light"), ("dirSpan", "100 100 100"),
                     ("exploderFade", "1"), ("name", name), ("origin", X.fvec(origin)), ("radius", X.fmt(radius)), ("shadowUpdate", "Never"), ("stops", X.fmt(stops)),
                     ("ENABLE_FALLOFF", "1"), ("PRIMARY_TYPE", "PRIMARY_OMNI"), ("client_server", "ClientSide"), ("def_tile", "1 1"),
                     ("excludeDedicated", "Off"), ("falloffdistance", "12"), ("far_edge", "0.95"), ("fov_outer", "90"), ("lightingstate1", "1"),
                     ("lightingstate2", "1"), ("lightingstate3", "1"), ("lightingstate4", "1"), ("penumbraRadius", "1.5"), ("roundness", "0.5"),
                     ("shadowmapScale", "1"), ("superellipse", "0.75 1 0.75 1"), ("volumetricSampleCount", "8"), ("spawnflags", "66")], layer="000_Global/Lights")
        self.count("lights")

    def text(self):
        box, ssi = SKIES[self.sky]
        want = {"skyboxmodel": box, "ssi": ssi, "wsi": ssi}
        lines = super().text().split("\n")
        for i, ln in enumerate(lines):
            m = re.match(r'^"(skyboxmodel|ssi|wsi)" ', ln)
            if m:
                lines[i] = '"%s" "%s"' % (m.group(1), want[m.group(1)])
            if ln.startswith("// entity 1"):
                break
        return "\n".join(lines)


def wall_strips(lo, hi, z0, z1, holes):
    """the rectangles that are left of a wall after its doors and windows are cut out"""
    out, at = [], lo
    for a, b, h0, h1, *_ in sorted(holes):
        out.append((at, a, z0, z1))
        out.append((a, b, z0, h0))
        out.append((a, b, h1, z1))
        at = b
    out.append((at, hi, z0, z1))
    return [r for r in out if r[1] - r[0] > 0 and r[3] - r[2] > 0]


def spread(points, n, avoid):
    """n of the points, each as far as it can be from the ones before and from what to avoid"""
    got, pts = [], list(points)
    while pts and len(got) < n:
        best = max(pts, key=lambda p: (min([math.dist(p, q) for q in got + avoid] or [0]), p))
        got.append(best)
        pts.remove(best)
    return got


def sky_and_volumes(W, box, sky):
    """the closed sky hull + sun / umbra / fps / exposure volumes; box = everything solid of the map"""
    x0, y0, z0, x1, y1, z1 = box
    x0, y0, z0, x1, y1, z1 = x0 - 512, y0 - 512, z0 - 128, x1 + 512, y1 + 512, z1 + 768
    T = 32
    W.solid(x0 - T, y0 - T, z0 - T, x1 + T, y1 + T, z0, "sky", scale=16)
    W.solid(x0 - T, y0 - T, z1, x1 + T, y1 + T, z1 + T, "sky", scale=16)
    W.solid(x0 - T, y0 - T, z0, x1 + T, y0, z1, "sky", scale=16)
    W.solid(x0 - T, y1, z0, x1 + T, y1 + T, z1, "sky", scale=16)
    W.solid(x0 - T, y0, z0, x0, y1, z1, "sky", scale=16)
    W.solid(x1, y0, z0, x1 + T, y1, z1, "sky", scale=16)
    W.count("sky_brushes", 6)
    ssi = SKIES[sky][1]
    for cls, mat, keys, layer in (
            ("volume_sun", "sun_volume", [("ssi", ssi), ("grid_density", "32"), ("shadowBiasScale", "1"), ("shadowSplitDistance", "2000"), ("ssi1", ssi),
                                          ("ssi2", ssi), ("streamLighting", "1")], None),
            ("umbra_volume", "umbra_volume", [], None),
            ("volume_fpstool", "volume_fpstool", [], None),
            ("volume_exposure", "exposure_volume", [("blend_maxs", "0 0 0"), ("blend_mins", "0 0 0"), ("ev", "8"), ("evmax", "8.5"), ("evmin", "7.5"),
                                                    ("secondsLerpToDarker", "1"), ("secondsLerpToLighter", "1"), ("AUTO_PRIORITY", "1"), ("BANK_1", "1"),
                                                    ("priority", "1"), ("spawnflags", "2049")], "000_Global/Lights")):
        W.entity([("classname", cls)] + keys, [W.aabb(x0 + 64, y0 + 64, z0 + 32, x1 - 64, y1 - 64, z1 - 64, mat, 32)], layer=layer)
    return x0, y0, z0, x1, y1, z1


def probe(W, name, pos):
    W.entity([("classname", "reflection_probe"), ("origin", X.fvec(pos)), ("radius", "1024"), ("ao_power", "2"), ("ao_range", "16"), ("ao_strength", "1"),
              ("blend_maxs", "3 3 3"), ("blend_mins", "3 3 3"), ("box", "1"), ("client_server", "ClientSide"), ("debugColor", "1 1 1"),
              ("debug_render_index_x", "64"), ("exploderFade", "1"), ("grid_density", "16"), ("high_detail", "1"), ("in_play_space", "1"),
              ("name", "probe_" + name), ("placement_offset", "72"), ("size_max", "72 72 72"), ("size_min", "72 72 72")])
    W.count("probes")


def room_lights(W, rid, x0, y0, x1, y1, z, top, spec=None):
    spec = spec or {}
    nx, ny = max(1, round((x1 - x0) / 448)), max(1, round((y1 - y0) / 448))
    z = min(top - 32, z + 224)
    for i in range(nx):
        for j in range(ny):
            W.light(f"light_{rid}_{i}_{j}", (x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny, z),
                    spec.get("color", "1 0.85 0.68"), spec.get("radius", 520), spec.get("stops", 12.8))


def build_map(plan):
    """-> (map text, info). Raises PlanError."""
    rooms, doors, windows, machines, info = normalise(plan)
    W = MapWriter("new_map/" + plan["name"], plan.get("sky", "day"))
    theme_door = dict(THEMES[plan.get("theme", "dev")], **(plan.get("materials") or {}))["door"]
    closed = not any(R.open for R in rooms.values())       # no open sky anywhere: nobody sees the outside of a wall
    ext = []

    def hide(*faces):
        return faces if closed else ()

    for R in rooms.values():
        x0, y0, x1, y1, z, top, m = R.x0, R.y0, R.x1, R.y1, R.z, R.top, R.mat
        ext.append((x0 - WALL, y0 - WALL, z - SLAB, x1 + WALL, y1 + WALL, top + SLAB))
        W.solid(x0 - WALL, y0 - WALL, z - SLAB, x1 + WALL, y1 + WALL, z, m["floor"], hide("bottom", "south", "east", "north", "west"))
        if not R.open:
            W.solid(x0 - WALL, y0 - WALL, top, x1 + WALL, y1 + WALL, top + SLAB, m["ceiling"], hide("top", "south", "east", "north", "west"))
        for s in SIDES:
            lo, hi = R.span(s)
            if s in ("north", "south"):      # the long walls take the corners
                lo, hi = lo - WALL, hi + WALL
            f = R.face(s)
            t0, t1 = (f, f + WALL) if s in ("east", "north") else (f - WALL, f)
            for a, b, h0, h1 in wall_strips(lo, hi, z, top, R.holes[s]):
                if s in ("east", "west"):
                    W.solid(t0, a, h0, t1, b, h1, m["wall"], hide(s))
                else:
                    W.solid(a, t0, h0, b, t1, h1, m["wall"], hide(s))
                W.count("wall_brushes")
        if R.rise:
            n = R.rise // STEP
            dx, dy = SIDES[R.rise_side]
            length = R.w if dx else R.l
            run = (length - 128) / n          # 64 flat at the bottom and at the top
            for i in range(n):                # step i is a block from its front edge to the far wall
                a = 64 + run * i
                if dx > 0:
                    b = (x0 + a, y0, x1, y1)
                elif dx < 0:
                    b = (x0, y0, x1 - a, y1)
                elif dy > 0:
                    b = (x0, y0 + a, x1, y1)
                else:
                    b = (x0, y0, x1, y1 - a)
                W.solid(b[0], b[1], z + i * STEP, b[2], b[3], z + (i + 1) * STEP, m["floor"])
            W.count("stair_steps", n)

    # ---- doors: passage, trigger, slab
    passages = {}
    for d in doors:
        A, B, s, c, w, h, z = d["a"], d["b"], d["side"], d["c"], d["w"], d["h"], d["z"]
        ew = s in ("east", "west")
        fa, fb = sorted((A.face(s), B.face(OPPOSITE[s])))
        lo, hi = c - w / 2, c + w / 2

        def flat(n0, n1, a0, a1):          # (across, along) -> (x0, y0, x1, y1)
            return (n0, a0, n1, a1) if ew else (a0, n0, a1, n1)
        if d["dist"] > GAP:
            m, p0, p1 = A.mat, fa + WALL, fb - WALL
            b = flat(p0, p1, lo - WALL, hi + WALL)
            W.solid(b[0], b[1], z - SLAB, b[2], b[3], z, m["floor"])
            W.solid(b[0], b[1], z + h, b[2], b[3], z + h + SLAB, m["ceiling"])
            for a0, a1 in ((lo - WALL, lo), (hi, hi + WALL)):
                b = flat(p0, p1, a0, a1)
                W.solid(b[0], b[1], z, b[2], b[3], z + h, m["wall"])
            passages.setdefault(A.id, []).append(flat(fa - 16, fb + 16, lo, hi) + (z, z + h))
            if d["dist"] > 160:
                b = flat(p0, p1, lo, hi)
                room_lights(W, d["id"], *b, z, z + h)
        if not (d["cost"] or d["power"]):
            W.count("open_doorways")
            continue
        mid = A.face(s) + (SIDES[s][0] + SIDES[s][1]) * WALL          # the middle of a 16-unit wall; A's side of a passage
        t = flat(mid - 60, mid + 60, lo, hi)
        keys = [("classname", "trigger_use"), ("script_flag", d["flag"]), ("target", d["id"]), ("targetname", "zombie_door"),
                ("zombie_cost", str(d["cost"] or 10000)), ("cursorhint", "HINT_ACTIVATE")]
        if d["power"]:
            keys.insert(1, ("script_noteworthy", "electric_door"))
        W.entity(keys, [W.aabb(t[0], t[1], z, t[2], t[3], z + 96, "trigger", 64)])
        b = flat(mid - 4, mid + 4, lo, hi)
        W.entity([("classname", "script_brushmodel"), ("DYNAMICPATH", "1"), ("script_string", "move"),
                  ("script_vector", X.fvec((0, 0, -(h + 8) if d["opens"] == "sink" else h + 8))), ("script_transition_time", "1.6"), ("targetname", d["id"]),
                  ("shadow_casting", "1"), ("spawnflags", "1")], [W.aabb(b[0], b[1], z, b[2], b[3], z + h, d["a"].mat.get("door", theme_door))])
        W.count("doors")

    # ---- windows: the stock wooden barricade + a closed corner outside where the zombies rise
    for w in windows:
        R, s, c, (bx0, by0, bx1, by1) = w["room"], w["side"], w["c"], w["box"]
        z, m, T = R.z, R.mat, WALL
        ex0, ey0, ex1, ey1 = bx0 - T * (s != "east"), by0 - T * (s != "north"), bx1 + T * (s != "west"), by1 + T * (s != "south")
        ext.append((ex0, ey0, z - SLAB, ex1, ey1, z + ALCOVE_HIGH + SLAB))
        W.solid(ex0, ey0, z - SLAB, ex1, ey1, z, m["floor"], hide("bottom"))
        W.solid(ex0, ey0, z + ALCOVE_HIGH, ex1, ey1, z + ALCOVE_HIGH + SLAB, m["ceiling"], hide("top"))
        if s != "west":
            W.solid(bx1, ey0, z, bx1 + T, ey1, z + ALCOVE_HIGH, m["wall"], hide("east"))
        if s != "east":
            W.solid(bx0 - T, ey0, z, bx0, ey1, z + ALCOVE_HIGH, m["wall"], hide("west"))
        if s != "south":
            W.solid(bx0, by1, z, bx1, by1 + T, z + ALCOVE_HIGH, m["wall"], hide("north"))
        if s != "north":
            W.solid(bx0, by0 - T, z, bx1, by0, z + ALCOVE_HIGH, m["wall"], hide("south"))
        yaw = (ANGLE[s] - 90) % 360
        x, y = R.spot(s, c, WIN_ORIGIN)
        W.prefab("barricade_reciever_wood", (x, y, z), yaw, extra=[("script_string", w["id"])])
        for k in (-36, 36):
            px, py = R.spot(s, c + k, -(WALL + 128))
            W.struct([("angles", "0 %d 0" % ((ANGLE[s] + 180) % 360)), ("origin", X.fvec((px, py, z))), ("script_noteworthy", "riser_location"),
                      ("script_string", w["id"]), ("targetname", X.spawners_name(R.zone)), ("_color", "1 0 0")])
            W.count("zombie_risers_window")
        px, py = R.spot(s, c, -(WALL + 96))
        W.light("light_" + w["id"], (px, py, z + ALCOVE_HIGH - 16), "1 0.5 0.3", 220, 10)
        W.count("windows")

    # ---- zones
    zones = []
    for R in rooms.values():
        if R.zone not in zones:
            zones.append(R.zone)
    for zn in zones:
        br = []
        for R in rooms.values():
            if R.zone != zn:
                continue
            br.append(W.aabb(R.x0 - WALL, R.y0 - WALL, R.z - 64, R.x1 + WALL, R.y1 + WALL, R.top + 64, "volume", 64))
            for p in passages.get(R.id, ()):
                br.append(W.aabb(p[0], p[1], p[4] - 16, p[2], p[3], p[5] + 16, "volume", 64))
        W.entity([("classname", "info_volume"), ("script_noteworthy", "player_volume"), ("target", X.spawners_name(zn)), ("targetname", zn)], br)
        W.count("zones")

    # ---- players
    S = rooms[info["start"]]
    cx, cy = S.mid
    yaw = int(plan.get("start_yaw", 90))
    W.entity([("classname", "info_player_start"), ("angles", f"0 {yaw} 0"), ("origin", X.fvec((cx, cy - 64, S.z + 40)))])
    sx = min(128, (S.w - 96) / 3)
    taken = []
    for i in range(4):
        for j in range(2):
            p = (cx + (i - 1.5) * sx, cy + (j - 0.5) * 64, S.z + 28)
            taken.append(p[:2])
            W.entity([("classname", "script_struct"), ("_color", "1 1 0" if j else "1 0 1"), ("angles", f"0 {yaw} 0"), ("origin", X.fvec(p)), ("radius", "32"),
                      ("script_int", "2" if j else "1"), ("script_noteworthy", "initial_spawn"), ("script_string", "zcleansed_start_room"),
                      ("targetname", "initial_spawn_points")])
            W.count("player_spawns")
    W.struct([("angles", f"0 {yaw} 0"), ("origin", X.fvec((cx, cy, S.z + 28))), ("radius", "2000"), ("script_int", "2000"), ("script_noteworthy", "start_room"),
              ("script_string", X.START_STRING), ("target", "initial_spawn_points"), ("targetname", "player_respawn_point"), ("_color", "1 0 0")])
    W.struct([("angles", f"0 {yaw} 0"), ("origin", X.fvec((cx, S.y0 + 64, S.z + 104))), ("target", "intermission_b"), ("targetname", "intermission"), ("_color", "1 0 0")])
    W.struct([("angles", f"0 {yaw} 0"), ("origin", X.fvec((cx + 96, S.y0 + 96, S.z + 104))), ("targetname", "intermission_b"), ("_color", "1 0 0")])
    for zn in zones:
        R = max((r for r in rooms.values() if r.zone == zn), key=lambda r: (not r.rise, r.w * r.l))
        (x, y), z = R.mid, R.z + 28
        if R.rise:          # the flat strip at the bottom of the stairs
            x, y = R.spot(OPPOSITE[R.rise_side], x if SIDES[R.rise_side][1] else y, 32)
        W.struct([("angles", f"0 {yaw} 0"), ("origin", X.fvec((x, y, z))), ("radius", "1000"), ("script_int", "1000"), ("script_noteworthy", zn),
                  ("script_string", X.START_STRING), ("target", zn + "_respawn_spots"), ("targetname", "player_respawn_point"), ("_color", "1 0 0")])
        along_x = not R.rise or SIDES[R.rise_side][1] != 0
        for k in ((-72, -24, 24, 72) if min(R.w, R.l) >= 256 else (-48, -16, 16, 48)):
            p = (x + k, y, z) if along_x else (x, y + k, z)
            W.struct([("angles", f"0 {yaw} 0"), ("origin", X.fvec(p)), ("radius", "32"), ("script_string", "x"), ("targetname", zn + "_respawn_spots"), ("_color", "1 1 0")])
        W.count("respawn_groups")

    # ---- zombies and dogs inside the rooms
    for R in rooms.values():
        if R.rise:
            continue
        n = R.d.get("zombies")
        n = max(2, min(8, round(R.w * R.l / 160000))) if n is None else int(n)
        if R is S and n < 1 and not any(w["room"] is S for w in windows):
            n = 1           # a start zone with no spawner at all never starts a round
            info["warnings"].append(f"room {R.id}: one zombie spawn was added, the first round needs it")
        grid = [(x, y) for x in range(int(R.x0) + 96, int(R.x1) - 95, 64) for y in range(int(R.y0) + 96, int(R.y1) - 95, 64)] or [R.mid]
        avoid = [mc["pos"][:2] for mc in machines if mc["room"] is R] + (taken if R is S else [])
        for x, y in spread(grid, n, avoid):
            W.struct([("angles", "0 %d 0" % round(math.degrees(math.atan2(R.mid[1] - y, R.mid[0] - x)) % 360)), ("origin", X.fvec((x, y, R.z))),
                      ("script_noteworthy", "riser_location"), ("script_string", "find_flesh"), ("targetname", X.spawners_name(R.zone)), ("_color", "1 0 0")])
            W.count("zombie_risers_room")
        for x, y in spread(grid, 2, avoid):
            W.struct([("origin", X.fvec((x, y, R.z + 8))), ("script_noteworthy", "dog_location"), ("targetname", X.spawners_name(R.zone)), ("_color", "1 0 0")])
            W.count("dog_spots")

    # ---- machines
    for mc in machines:
        W.count("machine_" + mc["kind"])
        if mc["kind"] == "box":       # the stock prefab buyable_magic_box_start is only the rubble under it: the box itself is written here, as in zm_giant
            name = "start_chest" if mc["n"] == 1 else f"bw_chest_{mc['n']}"
            ang = [("angles", "0 %d 0" % mc["yaw"]), ("origin", X.fvec(mc["pos"]))]
            W.entity([("classname", "zbarrier_zmcore_MagicBox")] + ang + [("script_noteworthy", name + "_zbarrier")] + MAGIC_BOX_KEYS)
            W.struct(ang + [("script_noteworthy", name), ("targetname", "treasure_chest_use"), ("zombie_cost", "950")])
            R, (bx, by, bz) = mc["room"], mc["pos"]
            hx, hy = (51, 17) if mc["wall"] in ("north", "south") else (17, 51)
            W.solid(bx - hx, by - hy, bz, bx + hx, by + hy, bz + 40, "clip", scale=64)       # so zombies walk around it
            continue
        extra = [("script_string", PERK_STRING)] if mc["kind"] in PERKS or mc["kind"] == "pap" else []
        if mc["kind"] == "gum":
            extra = [("script_noteworthy", "start_bgb_machine")]
        W.prefab(mc["prefab"], mc["pos"], mc["yaw"], extra=extra)

    # ---- light
    for R in rooms.values():
        spec = R.d.get("light")
        if spec is not False and (not R.open or spec):
            room_lights(W, R.id, R.x0, R.y0, R.x1, R.y1, R.z + R.rise / 2, R.top, spec if isinstance(spec, dict) else None)
        probe(W, R.id, (*R.mid, min(R.top - 24, R.z + R.rise + 80)))

    box = tuple(min(e[k] for e in ext) for k in range(3)) + tuple(max(e[k] for e in ext) for k in range(3, 6))
    hull = sky_and_volumes(W, box, plan.get("sky", "day"))
    spawner_actors(W, (hull[0] + hull[3]) / 2, hull[1] + 160, hull[5] - 320)

    links = [(d["a"].zone, d["b"].zone, d["flag"], d["id"]) for d in doors if d["a"].zone != d["b"].zone]
    info.update(stats=W.stats, zones=zones, start_zone=S.zone, links=links, box=box, rooms=[(R.id, R.x0, R.y0, R.x1, R.y1) for R in rooms.values()])
    return W.text(), info


def spawner_actors(W, x, y, z):
    """the stock zombie and dog spawner actors; they stand in the air outside the rooms, the round code copies them to the spawn spots"""
    W.entity([("classname", "actor_spawner_zm_factory_zombie"), ("ALERTONSPAWN", "0"), ("MAKEROOM", "1"), ("SCRIPT_FORCESPAWN", "1"), ("angles", "0 270 0"),
              ("count", "9999"), ("export", "1"), ("origin", X.fvec((x, y, z))), ("script_disable_bleeder", "1"), ("script_forcespawn", "1"),
              ("script_noteworthy", "zombie_spawner"), ("SPAWNER", "1"), ("_color", "1 0.25 0"), ("engageMaxDist", "700"), ("engageMinDist", "250"),
              ("model", "c_zom_test_body1"), ("script_dropammo", "1"), ("sm_active_count_max", "3"), ("sm_active_count_min", "3"), ("spawnflags", "19")])
    W.entity([("classname", "actor_spawner_zm_factory_zombie_dog"), ("ALERTONSPAWN", "0"), ("MAKEROOM", "1"), ("angles", "0 90 0"), ("export", "3"),
              ("origin", X.fvec((x - 128, y, z))), ("script_forcespawn", "1"), ("script_noteworthy", "zombie_dog_spawner"),
              ("targetname", "special_dog_spawner"), ("SPAWNER", "1"), ("_color", "1 0.25 0"), ("count", "1"), ("engageMaxDist", "768"),
              ("engageMinDist", "256"), ("model", "zombie_wolf"), ("script_dropammo", "1"), ("sm_active_count_max", "3"), ("sm_active_count_min", "3"),
              ("spawnflags", "3")])


# ------------------------------------------------------------------------------------------------ Map Maker projects
def build_from_map_maker(proj, key, name, sky="day", theme="concrete", props=False):
    """a Blackwing Map Maker project -> the same kind of new map (export_to_bo3 does the layout; sky, lights and scripts come from here)"""
    t = THEMES[theme]
    argv = [key, "--ceilings", "--wall-mat", t["wall"], "--floor-mat", t["floor"], "--ceiling-mat", t["ceiling"], "--door-mat", t["door"]]
    args = X.build_parser().parse_args(argv + ([] if props else ["--no-props"]))
    src, notes, side, _gsc, box, _ = X.export(proj, name, args)
    W = MapWriter("new_map/" + name, sky)
    W.n, W.world, W.stats = src.n + 100000, src.world, src.stats
    drop = set()
    warn = list(notes)
    guns = stock_weapons()
    kept = []
    for e in src.ents:
        kv = ent_keys(e)
        if kv.get("classname") in ("volume_sun", "umbra_volume", "volume_fpstool", "volume_exposure"):
            continue                                  # written again below, inside the new sky hull
        gun = kv.get("zombie_weapon_upgrade")
        if gun and gun not in guns:
            drop.add(kv.get("target"))
            warn.append(f"wall gun {gun} left out: it is not a stock BO3 Zombies weapon")
            continue
        if "/zm_core/vending_" in kv.get("model", "") and "script_string" not in kv and "bgb" not in kv["model"]:
            e = e[:-1] + ['"script_string" "%s"' % PERK_STRING, "}"]
        if kv.get("targetname") == "bw_perk_spot":
            warn.append(f"perk {kv.get('script_string')}: no stock BO3 machine, only a marker was written")
        kept.append(e)
    W.ents = [e for e in kept if not (ent_keys(e).get("targetname") in drop and drop)]
    have = {os.path.basename(ent_keys(e).get("model", "")) for e in W.ents}
    if "vending_weapon_upgrade_spawnable.map" in have and "power_switch.map" not in have:
        warn.append("the project has no power switch: Pack-a-Punch and the perks stay off until you add one")
    rooms = proj.get("rooms", [])
    warn += _fill_gaps(W, proj, t, box)
    for r in rooms:
        b = r["bounds"]
        z = float(b.get("floor_z", 0))
        room_lights(W, r["id"], b["x0"], b["y0"], b["x1"], b["y1"], z, float(b.get("ceiling_z") or z + 256))
    sky_and_volumes(W, box, sky)
    W.struct([("angles", "0 0 0"), ("origin", X.fvec(_first_spawn(W.ents))), ("targetname", "intermission"), ("_color", "1 0 0")])
    info = {"start": side["start_zone"], "start_zone": side["start_zone"], "zones": side["zones"], "stats": W.stats, "warnings": warn, "box": box,
            "links": [(z["a"], z["b"], z["flag"], z["why"]) for z in side["zone_links"]],
            "rooms": [(r["id"], r["bounds"]["x0"], r["bounds"]["y0"], r["bounds"]["x1"], r["bounds"]["y1"]) for r in rooms]}
    return W.text(), info


def _fill_gaps(W, proj, theme, box):
    """floor, ceiling and zone volume between two rooms a door joins: in a BO7 pack the host map's floor is there, here is nothing"""
    by_id, notes = {r["id"]: r for r in proj.get("rooms", [])}, []
    for d in proj.get("doors", []):
        ab = [by_id.get(k) for k in (d.get("opens") or [])][:2]
        tc, th = (d.get("trigger") or {}).get("center"), (d.get("trigger") or {}).get("half")
        if len(ab) < 2 or None in ab or not tc or not th:
            notes.append(f"door {d.get('id')}: its two rooms are not known, look for a missing floor there")
            continue
        A, B = ab[0]["bounds"], ab[1]["bounds"]
        z, zb = float(A.get("floor_z", 0)), float(B.get("floor_z", 0))
        if abs(z - zb) > 18:
            notes.append(f"door {d['id']}: floors {z:g} and {zb:g}, needs stairs in Radiant")
        for k, c in (("x", 1), ("y", 0)):
            lo, hi = min(A[k + "1"], B[k + "1"]), max(A[k + "0"], B[k + "0"])
            if hi <= lo:
                continue
            a0, a1 = tc[c] - th[c] - 32, tc[c] + th[c] + 32
            o = "xy"[c]
            a0, a1 = max(a0, min(A[o + "0"], B[o + "0"])), min(a1, max(A[o + "1"], B[o + "1"]))
            q = (lo, a0, hi, a1) if k == "x" else (a0, lo, a1, hi)
            mx, my = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
            if any(o["bounds"]["x0"] <= mx <= o["bounds"]["x1"] and o["bounds"]["y0"] <= my <= o["bounds"]["y1"] and
                   abs(float(o["bounds"].get("floor_z", 0)) - max(z, zb)) < 64 for o in by_id.values()):
                continue            # the project has a room there already (way_... rooms of generated maps)
            fz, top = max(z, zb), min(float(A.get("ceiling_z") or z + 256), float(B.get("ceiling_z") or zb + 256))
            W.solid(q[0], q[1], fz - SLAB, q[2], q[3], fz, theme["floor"])
            W.solid(q[0], q[1], top, q[2], q[3], top + SLAB, theme["ceiling"])
            for e in W.ents:
                kv = ent_keys(e)
                if kv.get("classname") == "info_volume" and kv.get("targetname") == ab[0]["zone"]:
                    n = sum(1 for ln in e if ln.startswith("// brush"))
                    e[-1:] = [f"// brush {n}"] + W.aabb(q[0] - 16, q[1] - 16, fz - 64, q[2] + 16, q[3] + 16, top + 64, "volume", 64) + ["}"]
            W.count("passage_floors")
    return notes


def ent_keys(lines):
    out = {}
    for ln in lines:
        if ln.startswith("// brush"):
            break
        m = re.match(r'^"([^"]*)" "([^"]*)"$', ln)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _first_spawn(ents):
    for e in ents:
        k = ent_keys(e)
        if k.get("classname") == "info_player_start":
            x, y, z = map(float, k["origin"].split())
            return x, y, z + 64
    return 0, 0, 104


def stock_weapons(root=None):
    root = root or tools_root()
    p = os.path.join(root or "", "share", "raw", "gamedata", "weapons", "zm", "zm_levelcommon_weapons.csv")
    if root and os.path.isfile(p):
        with open(p, encoding="latin1") as f:
            return {ln.split(",")[0].strip() for ln in f if ln.strip()} | X.STOCK_WALLBUY
    return set(X.STOCK_WALLBUY)


# ------------------------------------------------------------------------------------------------ the other files
PERK_SCRIPTS = ["additionalprimaryweapon", "doubletap2", "deadshot", "juggernaut", "quick_revive", "sleight_of_hand", "staminup"]
POWERUPS = ["double_points", "carpenter", "fire_sale", "free_perk", "full_ammo", "insta_kill", "nuke"]


def _using(names):
    return "\n".join(f"#using {n};" for n in names)


def gsc_text(name, info):
    """the stock template's server script (same #using list, same start) + the zone links of this map"""
    links = "".join(f'\tzm_zonemgr::add_adjacent_zone( "{a}", "{b}", "{flag}" );\t// {why}\n' for a, b, flag, why in info["links"])
    zm = r"scripts\zm" + "\\"
    sh = r"scripts\shared" + "\\"
    head = [_using([r"scripts\codescripts\struct"] + [sh + n for n in ("array_shared", "callbacks_shared", "clientfield_shared", "compass", "exploder_shared",
                                                                       "flag_shared", "laststand_shared", "math_shared", "scene_shared", "util_shared")]),
            "#insert scripts\\shared\\shared.gsh;\n#insert scripts\\shared\\version.gsh;\n#insert scripts\\zm\\_zm_utility.gsh;",
            _using([zm + n for n in ("_load", "_zm", "_zm_audio", "_zm_powerups", "_zm_utility", "_zm_weapons", "_zm_zonemgr")] + [sh + r"ai\zombie_utility"]),
            _using([zm + "_zm_pack_a_punch", zm + "_zm_pack_a_punch_util"] + [zm + "_zm_perk_" + n for n in PERK_SCRIPTS]),
            _using([zm + "_zm_powerup_" + n for n in POWERUPS] + [zm + "_zm_trap_electric", zm + "zm_usermap"])]
    return f"// {name}.gsc - written by Blackwing bo3_new_map.py from the Mod Tools' ZM Mod Level layout\n" + "\n\n".join(head) + f"""

function main()
{{
	zm_usermap::main();

	level._zombie_custom_add_weapons = &custom_add_weapons;

	level.zones = [];
	level.zone_manager_init_func = &bw_zone_init;
	init_zones[0] = "{info['start_zone']}";
	level thread zm_zonemgr::manage_zones( init_zones );

	level.pathdist_type = PATHDIST_ORIGINAL;
}}

function bw_zone_init()
{{
	level flag::init( "always_on" );
	level flag::set( "always_on" );
{links}}}

function custom_add_weapons()
{{
	zm_weapons::load_weapon_spec_from_table( "gamedata/weapons/zm/zm_levelcommon_weapons.csv", 1 );
}}
"""


def csc_text(name):
    zm = r"scripts\zm" + "\\"
    sh = r"scripts\shared" + "\\"
    return f"// {name}.csc - written by Blackwing bo3_new_map.py from the Mod Tools' ZM Mod Level layout\n" + "\n\n".join([
        _using([r"scripts\codescripts\struct"] + [sh + n for n in ("audio_shared", "callbacks_shared", "clientfield_shared", "exploder_shared", "scene_shared", "util_shared")]),
        "#insert scripts\\shared\\shared.gsh;\n#insert scripts\\shared\\version.gsh;",
        _using([zm + "_load", zm + "_zm_weapons", zm + "_zm_pack_a_punch"] + [zm + "_zm_perk_" + n for n in PERK_SCRIPTS]),
        _using([zm + "_zm_powerup_" + n for n in POWERUPS] + [zm + "_zm_trap_electric", zm + "zm_usermap"])]) + """

function main()
{
	zm_usermap::main();

	include_weapons();

	util::waitforclient( 0 );
}

function include_weapons()
{
	zm_weapons::load_weapon_spec_from_table( "gamedata/weapons/zm/zm_levelcommon_weapons.csv", 1 );
}
"""


def zone_text(name, sky="day"):
    return f""">class,zm_mod_level
>group,modtools

xmodel,{SKIES[sky][0]}
material,luts_t7_default

// BSP
col_map,maps/zm/{name}.d3dbsp
gfx_map,maps/zm/{name}.d3dbsp

// Audio
sound,{name}

scriptparsetree,scripts/zm/{name}.gsc
scriptparsetree,scripts/zm/{name}.csc
"""


def szc_text(name):
    return json.dumps({"Name": name, "GameMode": "mpl", "IsCommon": False, "Parent": "", "Overlay": "", "IsStandalone": True, "IsProduction": False,
                       "IsShipped": False, "DontDeploy": False, "NoStreamBank": False, "MapFile": "", "Standalone": True, "Builds": ["T7"],
                       "Sources": [{"Type": "ALIAS", "Name": "user_aliases", "Filename": "user_aliases.csv", "Specs": []},
                                   {"Type": "AMBIENT", "Name": "ambient_mod", "Filename": "ambient_mod.csv", "Specs": ["mpl_mod"]}]}, indent=1) + "\n"


def plan_png(rooms, w, h):
    """a top-down drawing of the rooms as a PNG (no Pillow needed)"""
    bg, fg, edge = b"\x12\x14\x18", b"\x4a\x52\x60", b"\xd0\x78\x28"
    x0, y0 = min(r[1] for r in rooms), min(r[2] for r in rooms)
    x1, y1 = max(r[3] for r in rooms), max(r[4] for r in rooms)
    k = min(w * 0.8 / max(1, x1 - x0), h * 0.8 / max(1, y1 - y0))
    ox, oy = (w - (x1 - x0) * k) / 2, (h - (y1 - y0) * k) / 2
    rows = [bytearray(bg * w) for _ in range(h)]
    t = max(2, h // 200)
    for _rid, a, b, c, d in rooms:
        px0, px1 = int(ox + (a - x0) * k), int(ox + (c - x0) * k)
        py0, py1 = int(h - oy - (d - y0) * k), int(h - oy - (b - y0) * k)
        for y in range(max(0, py0), min(h, py1)):
            if y < py0 + t or y >= py1 - t:
                rows[y][px0 * 3:px1 * 3] = edge * (px1 - px0)
            else:
                rows[y][px0 * 3:px1 * 3] = edge * min(t, px1 - px0) + fg * max(0, px1 - px0 - 2 * t) + edge * min(t, max(0, px1 - px0 - t))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"".join(b"\0" + bytes(r) for r in rows), 9)) + chunk(b"IEND", b""))


def project_files(name, map_text, info, sky="day"):
    """{relative path: bytes} of the whole project"""
    u = f"usermaps/{name}/"
    files = {f"map_source/zm/{name}.map": map_text, u + f"scripts/zm/{name}.gsc": gsc_text(name, info), u + f"scripts/zm/{name}.csc": csc_text(name),
             u + f"zone_source/{name}.zone": zone_text(name, sky), u + f"sound/zoneconfig/{name}.szc": szc_text(name)}
    files = {k: v.encode("ascii", "replace") for k, v in files.items()}
    files[u + "zone/loadingimage.png"] = plan_png(info["rooms"], 1920, 1080)
    files[u + "zone/previewimage.png"] = plan_png(info["rooms"], 600, 340)
    return files


def load_source(arg):
    """-> ("plan", plan) or ("map_maker", project, key)"""
    path = arg
    if not os.path.isfile(path):
        path = os.path.join(X.MAPS_DIR, arg + ".json")
    if not os.path.isfile(path):
        raise PlanError(f"not found: {arg} (a plan .json, or the key of a Map Maker project)")
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except ValueError as e:
            raise PlanError(f"{path} is not valid JSON: {e}") from e
    if data.get("format") == "blackwing_map_maker":
        return "map_maker", data, os.path.splitext(os.path.basename(path))[0]
    return "plan", data, None


def build_project(source, out_root=None, name=None, sky=None, theme=None, props=False):
    """source = a plan dict, a Map Maker project dict, a .json path or a Map Maker key -> (project folder, info)"""
    key = None
    if isinstance(source, str):
        kind, data, key = load_source(source)
    else:
        data = source
        kind = "map_maker" if data.get("format") == "blackwing_map_maker" else "plan"
    if kind == "plan":
        data = dict(data, **{k: v for k, v in (("name", name), ("sky", sky), ("theme", theme)) if v})
        text, info = build_map(data)
        name, sky = data["name"], data.get("sky", "day")
    else:
        key = key or data.get("name") or "map"
        name = name or ("zm_bw_" + re.sub(r"[^a-z0-9_]", "_", key.lower()))[:31]
        sky = sky or "day"
        if not valid_name(name):
            raise PlanError("name must look like zm_my_map (small letters, digits, _; 31 characters at most)")
        text, info = build_from_map_maker(data, key, name, sky, theme or "concrete", props)
    root = os.path.join(out_root or OUT_ROOT, name)
    if os.path.isdir(root) and os.listdir(root) and not os.path.isfile(os.path.join(root, MARKER)):
        raise PlanError(f"{root} exists and was not made by this tool; choose another name or --out")
    files = project_files(name, text, info, sky)
    for rel, blob in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(blob)
    man = {"tool": "bo3_new_map", "name": name, "source": kind if kind == "plan" else "map_maker:" + key, "start_zone": info["start_zone"], "zones": info["zones"],
           "counts": info["stats"], "warnings": info["warnings"], "files": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}}
    with open(os.path.join(root, MARKER), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    if kind == "plan":
        with open(os.path.join(root, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
    info.update(name=name, folder=root)
    return root, info


# ------------------------------------------------------------------------------------------------ check
def tools_root(explicit=None):
    try:
        import bo3_map_checker
        return bo3_map_checker.find_tools_root(explicit)
    except ImportError:
        return explicit if explicit and os.path.isfile(os.path.join(explicit, "bin", "linker_modtools.exe")) else ""


def material_names(root):
    """every material in the Mod Tools' stock GDTs"""
    out = set()
    pat = re.compile(rb'^[ \t]*"([^"\r\n]+)"[ \t]*\([ \t]*"material\.gdf"', re.M)
    for base in ("texture_assets", os.path.join("art_assets", "t6_legacy", "texture_assets")):
        d = os.path.join(root, base)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
            if n.endswith(".gdt"):
                with open(os.path.join(d, n), "rb") as f:
                    out.update(m.decode("latin1") for m in pat.findall(f.read()))
    return out


def project_name(folder):
    with open(os.path.join(folder, MARKER), encoding="utf-8") as f:
        return json.load(f)["name"]


def walk_check(ents, step=16, limit=600000):
    """walk the map from the player start (doors count as open): which zones can be reached, and where could a player fall out.
    ents = export_to_bo3.parse_map(...)[1]. Brushes are boxes, turned or not, with flat tops."""
    cells, B = {}, []
    for e in ents[:1]:
        for b in e["brushes"]:
            pts = [q for f in b for q in f[:3]]
            lo, hi = [min(q[k] for q in pts) for k in range(3)], [max(q[k] for q in pts) for k in range(3)]
            mid = [(a + c) / 2 for a, c in zip(lo, hi)]
            planes = []
            for f in b:
                n = X._cross(X._sub(f[1], f[0]), X._sub(f[2], f[0]))
                if abs(n[2]) > 1e-6 * (abs(n[0]) + abs(n[1]) + abs(n[2])):
                    continue
                w = X._dot(n, f[0])
                sign = 1 if X._dot(n, mid) >= w else -1
                planes.append((n[0] * sign, n[1] * sign, w * sign))
            B.append((lo, hi, planes, b[0][3]))
    for i, (lo, hi, _p, mat) in enumerate(B):
        if mat == "sky":
            continue
        for cx in range(math.floor(lo[0] / 256), math.floor(hi[0] / 256) + 1):
            for cy in range(math.floor(lo[1] / 256), math.floor(hi[1] / 256) + 1):
                cells.setdefault((cx, cy), []).append(i)
    start = next((dict(e["keys"]) for e in ents if dict(e["keys"]).get("classname") == "info_player_start"), None)
    vols = {}
    for e in ents:
        k = dict(e["keys"])
        if k.get("classname") == "info_volume" and k.get("script_noteworthy") == "player_volume":
            for b in e["brushes"]:
                pts = [q for f in b for q in f[:3]]
                vols.setdefault(k["targetname"], []).append([min(q[i] for q in pts) for i in range(3)] + [max(q[i] for q in pts) for i in range(3)])
    if not start:
        return {"reached": [], "missed": sorted(vols), "holes": [], "outside_zones": [], "cells": 0}
    columns = {}

    def column(x, y):
        if (x, y) not in columns:
            columns[x, y] = [(B[i][0][2], B[i][1][2]) for i in cells.get((math.floor(x / 256), math.floor(y / 256)), ())
                             if all(a * x + c * y > w for a, c, w in B[i][2])]
        return columns[x, y]

    def stand(x, y, z):
        """where somebody at height z ends up when he steps on x, y: a floor height, "wall" or None = nothing below"""
        col = column(x, y)
        tops = [t for _b, t in col if t <= z + 18.01]
        if not tops:
            return "wall" if any(b < z + 72 and t > z + 18 for b, t in col) else None
        f = max(tops)
        return "wall" if any(b < max(f, z) + 70 and t > f + 0.01 for b, t in col) else f
    sx, sy, sz = map(float, start["origin"].split())
    sx, sy = sx + 0.37, sy + 0.41          # off the brush edges
    f = stand(sx, sy, sz)
    if not isinstance(f, float):
        return {"reached": [], "missed": sorted(vols), "holes": [[round(sx), round(sy), round(sz)]], "outside_zones": [], "cells": 0}
    todo, seen, holes, outside, reached = [(0, 0, f)], {(0, 0, round(f))}, [], [], set()
    while todo and len(seen) < limit:
        i, j, z = todo.pop()
        x, y = sx + i * step, sy + j * step
        inside = [n for n, bs in vols.items() if any(b[0] <= x <= b[3] and b[1] <= y <= b[4] and b[2] <= z + 1 <= b[5] for b in bs)]
        reached.update(inside)
        if not inside:
            outside.append([round(x), round(y), round(z)])
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            half = stand(x + di * step / 2, y + dj * step / 2, z)       # the walls are 8 thick: look every 8 units
            g = "wall" if half == "wall" else stand(x + di * step, y + dj * step, half if isinstance(half, float) else z)
            if g is None:
                holes.append([round(x + di * step), round(y + dj * step), round(z)])
            elif g != "wall" and (i + di, j + dj, round(g)) not in seen:
                seen.add((i + di, j + dj, round(g)))
                todo.append((i + di, j + dj, g))
    return {"reached": sorted(reached), "missed": sorted(set(vols) - reached), "holes": holes, "outside_zones": outside, "cells": len(seen), "finished": not todo}


def check_project(folder, root=None, materials=True):
    """read only -> {"ok", "problems", "warnings", "facts"}"""
    bad, warn, facts = [], [], {}
    name = project_name(folder)
    u = os.path.join(folder, "usermaps", name)
    paths = {"map": os.path.join(folder, "map_source", "zm", name + ".map"), "gsc": os.path.join(u, "scripts", "zm", name + ".gsc"),
             "csc": os.path.join(u, "scripts", "zm", name + ".csc"), "zone": os.path.join(u, "zone_source", name + ".zone"),
             "szc": os.path.join(u, "sound", "zoneconfig", name + ".szc")}
    text = {}
    for k, p in paths.items():
        if not os.path.isfile(p):
            bad.append(f"missing file: {p}")
        else:
            with open(p, encoding="latin1") as f:
                text[k] = f.read()
    if bad:
        return {"ok": False, "problems": bad, "warnings": warn, "facts": facts}
    rep = X.validate(text["map"], None, {})
    bad += rep["problems"]
    facts.update(brushes=rep["checks"]["brushes"], entities=rep["checks"]["entities"])
    _, ents = X.parse_map(text["map"])
    kv = [dict(e["keys"]) for e in ents]
    facts["classnames"] = rep["checks"]["classnames"]

    def names(**want):
        return [k for k in kv if all(k.get(a) == b for a, b in want.items())]
    zones = {k["targetname"] for k in names(classname="info_volume", script_noteworthy="player_volume")}
    facts["zones"] = sorted(zones)
    for cls in ("info_player_start", "volume_sun", "umbra_volume", "actor_spawner_zm_factory_zombie"):
        if len(names(classname=cls)) != 1:
            bad.append(f"the map needs exactly one {cls} (has {len(names(classname=cls))})")
    if len(names(targetname="initial_spawn_points")) < 4:
        bad.append("fewer than four player spawns")
    if not any(b[0][3] == "sky" for b in ents[0]["brushes"] if b):
        bad.append("no sky around the map")
    m = re.search(r'init_zones\[0\] = "([^"]+)"', text["gsc"])
    if not m or m.group(1) not in zones:
        bad.append("the script's first zone is not a zone volume of the map")
    else:
        tgt = next(k["target"] for k in kv if k.get("targetname") == m.group(1) and k.get("classname") == "info_volume")
        if not [k for k in names(targetname=tgt) if k.get("script_noteworthy") in ("riser_location", "spawn_location")]:
            bad.append("the first zone has no zombie spawn: round 1 would never start")
    links = re.findall(r'add_adjacent_zone\( "([^"]+)", "([^"]+)", "([^"]+)" \)', text["gsc"])
    for a, b, flag in links:
        for z in (a, b):
            if z not in zones:
                bad.append(f"the script links zone {z}, the map has no such volume")
        if flag != "always_on" and not [k for k in names(targetname="zombie_door") if flag in k.get("script_flag", "").split(",")]:
            bad.append(f"no door sets the flag {flag}")
    if m:
        seen, todo = {m.group(1)}, [m.group(1)]
        while todo:
            z = todo.pop()
            for a, b, _f in links:
                for p, q in ((a, b), (b, a)):
                    if p == z and q not in seen:
                        seen.add(q)
                        todo.append(q)
        if zones - seen:
            warn.append("zones never reached from the start: " + ", ".join(sorted(zones - seen)))
    for line in (f"col_map,maps/zm/{name}.d3dbsp", f"gfx_map,maps/zm/{name}.d3dbsp", f"sound,{name}", f"scriptparsetree,scripts/zm/{name}.gsc",
                 f"scriptparsetree,scripts/zm/{name}.csc"):
        if line not in text["zone"]:
            bad.append("the .zone has no line " + line)
    try:
        if json.loads(text["szc"])["Name"] != name:
            bad.append("the sound bank has another name")
    except ValueError as e:
        bad.append(f"the .szc is broken: {e}")
    for k in ("gsc", "csc"):
        if any(text[k].count(a) != text[k].count(b) for a, b in ("{}", "()", "[]")):
            bad.append(f"unbalanced brackets in the .{k}")
    w = walk_check(ents)
    facts["walk"] = {"cells": w["cells"], "zones_reached": len(w["reached"]), "holes": len(w["holes"]), "outside_zones": len(w["outside_zones"])}
    if w["missed"]:
        bad.append("you cannot walk to: " + ", ".join(w["missed"]))
    if w["holes"]:
        bad.append(f"a player can fall out of the map at {len(w['holes'])} spots, the first near {w['holes'][0]}")
    if w["outside_zones"]:
        bad.append(f"{len(w['outside_zones'])} walkable spots are outside every zone (the game kills players there), the first near {w['outside_zones'][0]}")
    # ---- against the installed Mod Tools
    r = tools_root(root)
    facts["mod_tools"] = r or "not found"
    if not r:
        warn.append("BO3 Mod Tools not found: names of prefabs, materials and scripts were NOT checked")
    else:
        for p in sorted({k["model"] for k in kv if k.get("classname") == "misc_prefab"}):
            if not os.path.isfile(os.path.join(r, "map_source", *p.split("/"))):
                bad.append("prefab not in the Mod Tools: " + p)
        for k in ("gsc", "csc"):
            for n in re.findall(r"^#(?:using|insert) ([^;]+);", text[k], re.M):
                f = n.strip().replace("\\", os.sep)
                f = f if f.endswith(".gsh") else f + "." + k
                if not os.path.isfile(os.path.join(r, "share", "raw", f)) and not os.path.isfile(os.path.join(u, f)):
                    bad.append(f"script not in the Mod Tools: {f}")
        if materials:
            have = material_names(r)
            used = {f[3] for e in ents for b in e["brushes"] for f in b}
            facts["materials"] = sorted(used)
            miss = sorted(used - have)
            if miss:
                bad.append("materials not in the Mod Tools: " + ", ".join(miss))
    return {"ok": not bad, "problems": bad, "warnings": warn, "facts": facts}


# ------------------------------------------------------------------------------------------------ compile
def bsp_entities(path):
    """the entity list inside a compiled .d3dbsp (prefabs expanded)"""
    with open(path, "rb") as f:
        t = f.read().decode("latin1")
    i = t.find('"worldspawn"')
    if i < 0:
        return []
    return [dict(re.findall(r'"([^"\n]*)" "([^"\n]*)"', m)) for m in re.findall(r"\{[^{}\0]*\}", t[t.rfind("{", 0, i):])]


def _run(cmd, cwd, env, log_path, timeout):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=timeout, creationflags=NOWIN)
    out = p.stdout.decode("utf-8", "replace")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(subprocess.list2cmdline(cmd) + "\n" + out + f"\nexit code {p.returncode}\n")
    return p.returncode, out


def install(folder, root):
    """copy the project into the Mod Tools under its new name; refuses anything this tool did not put there"""
    name = project_name(folder)
    um, mp = os.path.join(root, "usermaps", name), os.path.join(root, "map_source", "zm", name + ".map")
    mine = os.path.isfile(os.path.join(um, MARKER))
    if (os.path.exists(um) or os.path.exists(mp)) and not mine:
        raise PlanError(f"the Mod Tools already have a map called {name} that this tool did not make; choose another name")
    for rel in (f"usermaps/{name}", "map_source/zm"):
        src = os.path.join(folder, *rel.split("/"))
        for d, _ds, fs in os.walk(src):
            for n in fs:
                q = os.path.join(root, *rel.split("/"), os.path.relpath(os.path.join(d, n), src))
                os.makedirs(os.path.dirname(q), exist_ok=True)
                shutil.copyfile(os.path.join(d, n), q)
    shutil.copyfile(os.path.join(folder, MARKER), os.path.join(um, MARKER))
    return um


def compile_project(folder, root=None, light=False, link=True, log=print):
    """cod2map64 (geometry + navmesh), optional light bake, linker. -> {"ok", "steps", "problems", ...}; no game is opened"""
    r = tools_root(root)
    if not r:
        raise PlanError("BO3 Mod Tools not found. In Steam: Library > Tools > Call of Duty: Black Ops III - Mod Tools > Install")
    chk = check_project(folder, r)
    if not chk["ok"]:
        return {"ok": False, "steps": {}, "problems": ["check failed: " + p for p in chk["problems"]]}
    name = project_name(folder)
    um = install(folder, r)
    binp = os.path.join(r, "bin")
    env = dict(os.environ, TA_GAME_PATH=r + "\\", TA_TOOLS_PATH=r + "\\", TA_LOCAL_ASSET_CACHE=os.path.join(r, "share", "assetconvert") + "\\")
    logs = os.path.join(folder, "logs")
    os.makedirs(logs, exist_ok=True)
    mapf, bsp = os.path.join(r, "map_source", "zm", name + ".map"), os.path.join(r, "share", "raw", "maps", "zm", name)
    res = {"ok": False, "steps": {}, "problems": [], "name": name, "usermap": um, "logs": logs}
    log("1 geometry and navmesh (cod2map64)")
    rc, out = _run([os.path.join(binp, "cod2map64.exe"), "-platform", "pc", "-navmesh", "-navvolume", "-loadFrom", mapf, bsp], binp, env,
                   os.path.join(logs, "cod2map64.txt"), 1800)
    errs = [ln.strip() for ln in out.splitlines() if re.match(r"^\s*(ERROR|\*+ leaked|LEAK)", ln, re.I)]
    res["steps"]["bsp"] = {"exit": rc, "errors": errs, "warnings": sorted({ln.strip() for ln in out.splitlines() if ln.startswith("WARNING")})}
    if rc or errs or not os.path.isfile(bsp + ".d3dbsp"):
        res["problems"] += errs or [f"cod2map64 ended with {rc}"]
        return res
    ents = bsp_entities(bsp + ".d3dbsp")
    nav = bsp + "_navmesh.hkt"
    res["steps"]["bsp"].update(
        size=os.path.getsize(bsp + ".d3dbsp"), navmesh_bytes=os.path.getsize(nav) if os.path.isfile(nav) else 0, entities=len(ents),
        found={t: sum(1 for e in ents if e.get("targetname") == t) for t in ("zm_perk_machine", "weapon_upgrade", "treasure_chest_use", "use_elec_switch", "zm_pack_a_punch",
                                                                             "bgb_machine_use", "exterior_goal", "zombie_door", "initial_spawn_points")})
    if light:
        log("2 lights (Radiant, opens a window, closes by itself)")
        res["steps"]["light"] = _bake(binp, env, mapf, bsp + ".led")
        if not res["steps"]["light"]["ok"]:
            res["problems"].append("the light bake wrote no .led file")
            return res
    if not link:
        res["ok"] = True
        return res
    log("3 fast file (linker_modtools)")
    rc, out = _run([os.path.join(binp, "linker_modtools.exe"), "-language", "english", "-modsource", name], binp, env, os.path.join(logs, "linker.txt"), 3600)
    errs = sorted({re.sub(r"\^\d", "", ln).strip() for ln in out.splitlines() if re.search(r"\^1|ERR\(|UNRECOVERABLE|^ERROR", ln)})
    ff = os.path.join(um, "zone", name + ".ff")
    notices = sorted({re.sub(r"\^\d", "", ln).strip() for ln in out.splitlines() if ln.startswith("^3")})
    res["steps"]["link"] = {"exit": rc, "notices": notices, "done": "done: " in out, "errors": errs, "ff_bytes": os.path.getsize(ff) if os.path.isfile(ff) else 0}
    res["problems"] += errs
    if not res["steps"]["link"]["ff_bytes"]:
        res["problems"].append("the linker wrote no " + name + ".ff")
    res["ok"] = not res["problems"] and "done: " in out
    return res


def _bake(binp, env, mapf, led):
    import time
    start, ok = time.time(), False
    p = subprocess.Popen([os.path.join(binp, "radiant_modtools.exe"), "-ledSilent", "+low", "+localprobes", "+forceclean", mapf], cwd=binp, env=env)

    def fresh():
        return os.path.isfile(led) and os.path.getmtime(led) > start
    while time.time() - start < 900:
        if fresh() and time.time() - os.path.getmtime(led) > 30:
            ok = True
            break
        if p.poll() is not None:
            break
        time.sleep(5)
    if p.poll() is None:
        p.kill()          # Radiant does not always close itself after a bake
    return {"ok": ok or fresh(), "seconds": round(time.time() - start)}


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="A brand-new Black Ops III Zombies map from nothing (a usermap project for the BO3 Mod Tools)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new", help="write a plan (.json) to start from")
    p.add_argument("name", help="map name, like zm_my_map")
    p.add_argument("--blank", action="store_true", help="one empty room only")
    p.add_argument("--out", help="the .json file (default: <out folder>\\plans\\<name>.json)")
    p = sub.add_parser("build-project", help="a plan or a Map Maker project -> the usermap project folder")
    p.add_argument("source", nargs="?", help="plan .json, Map Maker .json or Map Maker key")
    p.add_argument("--blank", metavar="NAME", help="no plan at all: an empty room called NAME")
    p.add_argument("--name", help="another map name")
    p.add_argument("--sky", choices=sorted(SKIES))
    p.add_argument("--theme", choices=sorted(THEMES))
    p.add_argument("--props", action="store_true", help="Map Maker projects: also write the props (their models must be in your Mod Tools)")
    p.add_argument("--out", help=f"folder the project folder is made in (default {OUT_ROOT})")
    p = sub.add_parser("check", help="check a project folder (read only)")
    p.add_argument("folder")
    p.add_argument("--tools-root")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("compile", help="copy into the Mod Tools under the new name and compile (no game is opened)")
    p.add_argument("folder")
    p.add_argument("--tools-root")
    p.add_argument("--light", action="store_true", help="also bake the lights; Radiant opens a window for that")
    p.add_argument("--no-link", action="store_true", help="geometry and navmesh only")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "new":
            if not valid_name(a.name):
                raise PlanError("name must look like zm_my_map (small letters, digits, _; 31 characters at most)")
            out = a.out or os.path.join(OUT_ROOT, "plans", a.name + ".json")
            if os.path.exists(out):
                raise PlanError(f"{out} exists already")
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            with open(out, "w", encoding="utf-8") as f:
                json.dump((blank_plan if a.blank else example_plan)(a.name), f, indent=1)
            print(out)
            return 0
        if a.cmd == "build-project":
            if bool(a.source) == bool(a.blank):
                raise PlanError("give a plan / Map Maker project, or --blank NAME")
            folder, info = build_project(a.source or blank_plan(a.blank), a.out, a.name, a.sky, a.theme, a.props)
            print(folder)
            print("  " + ", ".join(f"{k} {v}" for k, v in sorted(info["stats"].items())))
            for w in info["warnings"]:
                print("  note: " + w)
            return 0
        if a.cmd == "check":
            rep = check_project(a.folder, a.tools_root)
            if a.json:
                print(json.dumps(rep, indent=1))
            else:
                print("OK" if rep["ok"] else "PROBLEMS")
                for k in ("problems", "warnings"):
                    for x in rep[k]:
                        print(f"  {k[:-1]}: {x}")
                print("  " + ", ".join(f"{k}: {v}" for k, v in rep["facts"].items() if k in ("brushes", "entities", "walk", "mod_tools")))
            return 0 if rep["ok"] else 2
        rep = compile_project(a.folder, a.tools_root, a.light, not a.no_link)
        print(json.dumps(rep, indent=1))
        if rep["ok"] and not a.no_link:
            print("COMPILED" + ("" if a.light else " (lights not baked: run again with --light, or 'Light' in the Mod Tools launcher)"))
        return 0 if rep["ok"] else 2
    except (PlanError, OSError) as e:
        for x in getattr(e, "problems", [str(e)]):
            print("ERROR: " + x, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
