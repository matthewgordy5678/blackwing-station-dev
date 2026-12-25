r"""mp_to_zm.py - turn a Multiplayer / Extinction map into a Zombies map, inside the normal import (12-22).

Not a second importer: import_sources.convert(..., mode="zm") reads the export (GrayWolf, Husky, C2M, Greyhound models)
and hands the meshes and entities to convert() here, before it writes the .obj and the markers. So the look-alike route
(Map Maker, map_import.import_mesh) and the real-rooms route (bo3_own_map.read) both take the result as they are.

  import_sources.py convert <export> --mode zm [--entities <map_ents>] [--name mp_strikezone]

What it does:
  1 names     mp_<x> / mp_alien_<x> -> zm_<x>, also inside the entity values
  2 strip     game-mode entities go (spawns, objectives, killstreaks, AI path nodes, hives, drill, alien spawners)
  3 plan      a 32-unit walk grid with walk / mantle / drop links; zones that meet at narrow places
  4 close     every zone border is closed: a buyable door or debris in the best gap, barricades in the rest
  5 fill      starts, zombie spawners (riser / floor / doorway / window), wall-buys, box, perks, power, Pack-a-Punch
  6 tour      the offline walk test; its report says PASS or FAIL per check

Files in <out>: <zm>.map_ents, entities.json + handoff bundle, <zm>_doors.obj, nav.json, tour_report.json / .md,
gw\bo3_map_<zm>\bo3\maps\<zm>.glb (+ .materials.json, .map_ents) for the real-rooms route.

Offline only: files in, files out. Nothing here starts, reads or changes a game. A PASS means the layout holds together
on the walk grid. It is not a test in BO7: BO7's own navmesh and its limits are not known to this file.
"""
import bisect
import copy
import types
import collections
import contextlib
import heapq
import io
import json
import math
import os
import re
import struct

import mp_joins

C = 32.0            # the grid of map_import
OFF, OFF_Z = 1, 5   # the cells start 1 unit further: map makers put walls on multiples of 8, and a wall exactly on the edge of a cell falls to one side or the other by
                    # rounding, so three walks saw three different maps. Whole numbers only, the converter rounds its box
STEP, HEAD = 24.0, 72.0   # step as in bo3_solid_map.walk: a 32-unit cell on a steep path rises more than 18
MANTLE = 64.0       # a player climbs this
DROP = 256.0        # and jumps down this
WALL_H = 128.0      # height of a barricade above the floor on its high side
ZONE_CELLS = 1200   # one zone per this many cells (35 x 35 cells = 1100 x 1100 units): MP lanes are wide
FENCE = "bw_fence_curtain_cloth"      # curtain_cloth: drawn, but one walks through it (bo3_solid_map.SKIP)
START_FAR = 8900.0  # bo3_own_map.py takes what lies within 9000 units of the start; a longer map says so with worldspawn "bw_reach"
START_ROOM = 60     # cells of open floor the start must lie on
USED_MIN = .5       # this part of the old spawn places and AI path points must be in the play area. Not more: Cryptids also ran on roofs and behind walls only players stop at
NET, NET_REACH = 200, 8   # a map with this many AI path points: only the floor up to 8 cells (256 units) from one of them belongs to it
ZONE_MAX, ZONE_SMALL = 12, 120
CUT_OFF = 40        # a piece of a zone this big, cut off by barricades, goes to the zone it is joined to
DOOR_CELLS = 5      # a gap in a wide border is this many cells (160 units)
DOOR_RUN = 8        # a border of at most this many cells is all door
SPAWN_PER = 70      # one zombie spawner per this many cells of a zone
SPAWN_MIN, SPAWN_MAX = 6, 24
SPAWN_WALK = 1600.0  # no floor is further than this from a spawner that can walk there
SIGHT = 3000.0      # a longer free line is named in the report
PRICES = (750, 1000, 1250, 1500, 2000)
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))

# BO3 names, which bo3_own_map.read and handoff_standard.classify know. (name, price)
WALLBUYS = (("pistol_burst", 500), ("shotgun_precision", 750), ("smg_standard", 1000), ("shotgun_pump", 1000), ("ar_marksman", 1200),
            ("smg_versatile", 1250), ("smg_fastfire", 1300), ("ar_standard", 1500), ("ar_cqb", 1500), ("ar_accurate", 1500), ("lmg_light", 1750))
PERKS = (("specialty_armorvest", "p7_zm_vending_jugg", 1), ("specialty_fastreload", "p7_zm_vending_sleight", 1),
         ("specialty_doubletap2", "p7_zm_vending_doubletap2", 2), ("specialty_staminup", "p7_zm_vending_marathon", 2),
         ("specialty_additionalprimaryweapon", "p7_zm_vending_three_gun", 3))
QUICK = ("specialty_quickrevive", "p7_zm_vending_revive")


class PlanError(Exception):
    pass


# ============================================================================================== 1 names
def zm_name(name):
    """mp_alien_town -> zm_town, mp_strikezone -> zm_strikezone, zm_x stays"""
    n = re.sub(r"[^a-z0-9_]+", "_", str(name).lower()).strip("_") or "map"
    n = re.sub(r"^(mp_alien_|mp_|zm_)", "", n) or "map"
    return "zm_" + n


def rename_refs(ents, old, new):
    """the map's own name inside every value (sky, light and sound names carry it), as a whole word part"""
    old = str(old).lower()
    if not re.match(r"mp_", old) or old == new:
        return ents, 0
    rx, n = re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(old), re.I), 0
    out = []
    for e in ents:
        q = {}
        for k, v in e.items():
            if isinstance(v, str):
                v, c = rx.subn(new, v)
                n += c
            q[k] = v
        out.append(q)
    return out, n


# ============================================================================================== 2 strip
PATH_CLASS = re.compile(r"^(node_|info_vehicle_node|script_vehicle|actor_|path_)", re.I)
MP_CLASS = re.compile(r"^(mp_|misc_turret$|script_struct_heli$|stage$)", re.I)
MP_SPAWN = re.compile(r"^mp_\w*spawn", re.I)
MP_NAME = re.compile(r"^(mp_\w*spawn|bombzone|bombtrigger|sd_|sab_|dem_|dom_|ctf_|hq_|koth_|sr_|blitz_|grnd_|siege_|cranked_|infect_|flag_(primary|secondary|"
                     r"descriptor|base)|hardpoint|escort_|uplink|ball_(goal|start)|airdrop|care_?package|airstrike|heli_|helicopter|remote_?missile|killstreak|uav_|"
                     r"sentry_|ims_|odin_|oscar_|sam_turret|ac130|osprey|a10_|cruise_missile|gryphon|juggernaut_)", re.I)
ALIEN_NAME = re.compile(r"^(alien_|spawn_zone|\w*hive_?|\w*_lung_|lung_|drill|pillage|\w*_pillage|\w*_crafting|locker_area|\w*leper_location|stronghold_|meteoroid|"
                        r"scripted_spawn|\w*scripted_spawn|\w*trap_node|respawn_edge|respawn_cortex|chopper_boss|boss_|mini_boss|bomber_spawner|cortex|item$|"
                        r"delete_on_load|ledgecrawl|fence_generator|kraken|ancestor|gargoyle|seeder|cargo_pillage|helicopter|crafting_)", re.I)
ALIEN_VALUE = re.compile(r"^(alien_|\w*alienspawn|so_chopper|weapon_iw6_alien)", re.I)
TRIGGER = re.compile(r"^trigger_", re.I)
KEEP_CLASS = ("worldspawn", "misc_model", "script_model", "script_brushmodel", "dyn_model", "info_volume", "script_struct", "script_origin",
              "info_player_start", "reflection_probe", "trigger_hurt", "minimap_corner")
START_NAME = re.compile(r"^start_point_", re.I)

# what an Extinction entity was for. Preservation keeps these rows in entities.json; the Zombies version drops them
ALIEN_KIND = (("hive", r"hive|lung|cortex|seeder"), ("drill", r"^drill|_drill|stronghold_bomb"), ("cryptid_spawn", r"alien_spawn|scripted_spawn|spawner|spawn_zone|leper_location|chopper_boss|mini_boss|boss_"),
              ("barrier", r"door|gate|blocker|barrier|fence|forcefield"))
MODEL_CLASS = ("script_model", "misc_model", "script_brushmodel", "dyn_model")


def alien_kind(e):
    """hive / drill / cryptid_spawn / barrier / ledge / checkpoint, None = nothing worth keeping"""
    c, t = e.get("classname", ""), e.get("targetname", "")
    if c in ("node_jump", "node_negotiation_begin", "node_negotiation_end"):
        return "ledge"
    if START_NAME.match(t):
        return "checkpoint"
    names = " ".join((t, e.get("script_noteworthy", "")))
    return next((k for k, rx in ALIEN_KIND if re.search(rx, names, re.I)), None) if c != "node_pathnode" and c != "node_jump_attack" else None


PROFILES = {
    "mp": "Multiplayer (any Call of Duty)",
    "iw6_mp": "Ghosts Multiplayer",
    "iw6_alien": "Ghosts Extinction",
}


def profile_of(name, ents):
    """which rules fit: by the name first, then by what is in the entities"""
    if re.match(r"mp_alien_", str(name), re.I) or sum(e.get("targetname") == "alien_spawn_struct" for e in ents) > 3:
        return "iw6_alien"
    return "iw6_mp" if any(e.get("_iw6") for e in ents) else "mp"


LUNG = re.compile(r"_lung(_\d+)?(_dead)?$", re.I)              # the tissue round a hive, and what is left when the hive is burnt


def reason_to_drop(e, profile, mode="preserve"):
    """None = stays, else the group it is counted under"""
    c, t, s = e.get("classname", ""), e.get("targetname", ""), e.get("script_noteworthy", "")
    if c == "worldspawn" or c == "info_player_start":
        return None
    if PATH_CLASS.match(c):
        return "AI path nodes"
    if MP_SPAWN.match(c) or MP_SPAWN.match(t):
        return "MP spawns"
    if MP_CLASS.match(c):
        return "MP logic"
    if e.get("script_gameobjectname") and e["script_gameobjectname"] != "[all_modes]":
        return "objectives"
    if MP_NAME.match(t) or MP_NAME.match(s):
        return "objectives and killstreaks"
    if profile == "iw6_alien":
        lung = LUNG.search(t) if c == "script_brushmodel" else None
        if lung and bool(lung[2]) == (mode == "preserve"):       # both lie at the same place, Ghosts shows one of them
            return "hive tissue of the other state"
        if t == "escape_zone_ring":
            return "shapes that Extinction only shows at the end"
        if c in MODEL_CLASS and t != "delete_on_load":           # Cryptid, drill and hive models stay in both versions
            return None
        if ALIEN_NAME.match(t) or ALIEN_VALUE.match(s) or ALIEN_VALUE.match(e.get("animscript", "")):
            return "Extinction hives, drill, loot and spawners"
        if START_NAME.match(t):
            return "Extinction checkpoints"
    if TRIGGER.match(c) and c != "trigger_hurt":
        return "MP triggers"
    if c in ("script_struct", "script_origin") and not (t.startswith("audio") or e.get("script_sound") or e.get("script_fxid")):
        return "script points of the old mode"
    return None


def num3(s):
    try:
        v = [float(x) for x in str(s).replace(",", " ").split()]
    except ValueError:
        return None
    return v if len(v) == 3 and all(map(math.isfinite, v)) else None


def spots_of(ents):
    """where the old mode put people: [(xyz, yaw, 'start' | 'spawn' | 'ai')]. They prove a floor you can stand on"""
    out = []
    for e in ents:
        o = num3(e.get("origin"))
        if o is None:
            continue
        c, t = e.get("classname", ""), e.get("targetname", "")
        yaw = (num3(e.get("angles")) or [0, 0, 0])[1]
        w = c if MP_SPAWN.match(c) else t if MP_SPAWN.match(t) else ""
        if c == "info_player_start" or START_NAME.match(t) or re.search(r"_start$", w, re.I) or t == "initial_spawn_points":
            out.append((o, yaw, "start"))
        elif w:
            out.append((o, yaw, "spawn"))
        elif t == "alien_spawn_struct" or c == "node_pathnode":
            out.append((o, yaw, "ai"))
    return out


def strip(ents, profile, mode="preserve"):
    """-> what stays, how many went and why"""
    keep, gone = [], collections.Counter()
    for e in ents:
        why = reason_to_drop(e, profile, mode)
        if not why and profile == "iw6_alien" and e.get("classname") in MODEL_CLASS and (ALIEN_NAME.match(e.get("targetname", "")) or alien_kind(e)):
            q = {k: v for k, v in e.items() if not k.startswith("_") and k not in ("targetname", "target", "script_noteworthy")}
            keep.append(dict(q, bw_asset=alien_kind(e) or "prop", bw_was=e.get("targetname", "")))      # the look stays, no old script name finds it
            continue
        if why:
            gone[why] += 1
        elif e.get("classname") == "info_player_start":
            gone["old player start (new ones are placed)"] += 1
        else:
            keep.append({k: v for k, v in e.items() if not k.startswith("_")})
    return keep, dict(gone)


# ============================================================================================== 3 the walk grid
def uniq(k):
    """np.unique by sorting: its hash table is very slow on packed cell numbers"""
    import numpy as np
    k = np.sort(k, axis=None)
    return k[np.r_[True, k[1:] != k[:-1]]] if len(k) else k


def samples(meshes, box=None):
    """what map_import.rasterize and walk_levels see, in numpy: a real map has millions of triangles.
    -> occ, up, down: {cell: [heights]}, heights rounded to 1 unit. up / down = faces that look up / down"""
    import numpy as np
    keys = [[], [], []]
    lim = 1 << 20
    for m in meshes:
        if not len(m.f):
            continue
        T = np.asarray(m.v, np.float64)[np.asarray(m.f, np.int64)]
        T = T[np.isfinite(T).all((1, 2))]
        if box is not None and len(T):
            T = T[((T[..., :2].max(1) >= box[:2]) & (T[..., :2].min(1) <= box[2:])).all(1)]
        if not len(T):
            continue
        nz = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        ln = np.linalg.norm(nz, axis=1)
        T, nz = T[ln > 1e-9], nz[ln > 1e-9, 2] / ln[ln > 1e-9]
        e = np.linalg.norm(T - np.roll(T, 1, axis=1), axis=2).max(1)
        rise = np.where(abs(nz) < .7, np.ptp(T[..., 2], axis=1), 0)      # a tall thin wall: a place where someone crouches looks at a window of 12 only, so its samples stand 10 apart at most
        cnt = np.maximum(1, np.maximum(np.ceil(e / (C / 2)), np.ceil(rise / 10))).astype(int)
        for n in np.unique(cnt):
            i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
            ok = i + j <= n
            u, v = (i[ok] / n)[None, :, None], (j[ok] / n)[None, :, None]
            q, z0 = T[cnt == n], nz[cnt == n]
            step = max(1, 2000000 // u.size)
            for a in range(0, len(q), step):
                t = q[a:a + step]
                for s in range(0, u.size, 1000000):          # a ground plane is one face with millions of points: in slices
                    us, vs = u[:, s:s + 1000000], v[:, s:s + 1000000]
                    P = t[:, None, 0] * (1 - us - vs) + t[:, None, 1] * us + t[:, None, 2] * vs
                    w0 = np.broadcast_to(z0[a:a + step, None], P.shape[:2])
                    if box is not None:
                        ok2 = ((P[..., :2] >= box[:2]) & (P[..., :2] <= box[2:])).all(-1)
                        P, w0 = P[ok2], w0[ok2]
                    k = ((np.floor((P[..., 0] - OFF) / C).astype(np.int64) + lim) << 42) + ((np.floor((P[..., 1] - OFF) / C).astype(np.int64) + lim) << 21) + np.rint(P[..., 2]).astype(np.int64) + lim
                    keys[0].append(uniq(k))
                    for d, w in ((1, w0 > .7), (2, w0 < -.7)):
                        if w.any():
                            keys[d].append(uniq(k[w]))
        for d in range(3):
            if len(keys[d]) > 400:
                keys[d] = [uniq(np.concatenate(keys[d]))]
    out = []
    for d in range(3):
        by = {}
        if keys[d]:
            k = uniq(np.concatenate(keys[d]))
            c, z = k >> 21, (k & ((1 << 21) - 1)) - lim
            at = np.flatnonzero(np.r_[True, c[1:] != c[:-1]])
            z = z.tolist()
            for a, b, q in zip(at.tolist(), at[1:].tolist() + [len(k)], c[at].tolist()):
                by[(q >> 21) - lim, (q & ((1 << 21) - 1)) - lim] = z[a:b]
        out.append(by)
    return out


def levels(floors, occ, low=10, high=HEAD):
    """the walk heights of map_import.walk_levels (no ground plane), out of sorted lists. A surface between low and high
    above a floor blocks it"""
    lv = {}
    for k, zs in floors.items():
        o, ok = occ[k], []
        for z in zs:
            i = bisect.bisect_right(o, z + low)
            if i < len(o) and o[i] < z + high or ok and z - ok[-1] < 24:
                continue
            ok.append(z)
        if ok:
            lv[k] = ok
    return lv


class Grid:
    """nodes = places to stand. walk[n] both ways; climb[n] up a ledge; fall[n] down one.
    Two ways to see a floor: every node can be crossed somehow (stepping over clutter up to 40, crouched under 52); the ones
    in `strict` also have nothing between 10 and 72. Doors, zones and things use strict, sealing uses all of them"""

    def __init__(self, meshes, spots, log=print):
        if not any(len(m.f) for m in meshes):
            raise PlanError("the export has no triangles")
        box = None
        if len(spots) >= 8:                          # far scenery cannot matter
            xs, ys = [s[0][0] for s in spots], [s[0][1] for s in spots]
            box = (min(xs) - 2048, min(ys) - 2048, max(xs) + 2048, max(ys) + 2048)
        self.occ, up, down = samples(meshes, box)
        near = lambda f: sum(any(-24 <= s[0][2] - z < 100 for z in f.get(self.cell(s[0]), ())) for s in spots)      # MP spawns float up to 96 above the floor
        self.hit, self.sign, floors = max((near(up), 1.0, up), (near(down), -1.0, down), key=lambda q: q[0])      # exporters disagree on which side of a face is up: the spots know
        good = levels(floors, self.occ)
        lv = {k: sorted(set(good.get(k, ())) | {z for z in zs if all(abs(z - q) >= 24 for q in good.get(k, ()))}) for k, zs in levels(floors, self.occ, 40, 52).items()}
        for k in good:
            lv.setdefault(k, good[k])
        self.node, self.at = {}, []
        for k, zs in lv.items():
            for z in zs:
                self.node[k, z] = len(self.at)
                self.at.append((k[0], k[1], float(z)))
        self.levels = lv
        self.strict = {self.node[k, z] for k, zs in good.items() for z in zs}

        def above(o, z):
            i = bisect.bisect_right(o, z + 51)
            return o[i] if i < len(o) else None
        self.roof = [above(self.occ.get((i, j), ()), z) for i, j, z in self.at]
        n = len(self.at)
        self.walk, self.climb, self.fall = [[] for _ in range(n)], [[] for _ in range(n)], [[] for _ in range(n)]
        for a, (i, j, z) in enumerate(self.at):
            for dx, dy in N4:
                for zn in lv.get((i + dx, j + dy), ()):
                    b, d = self.node[(i + dx, j + dy), zn], zn - z
                    if abs(d) <= STEP:
                        self.walk[a].append(b)
                    elif 0 < d <= DROP and (self.roof[a] is None or self.roof[a] > zn + 40):    # b is the higher one, free above a
                        self.fall[b].append(a)
                        if d <= MANTLE:
                            self.climb[a].append(b)
        self.foot = self.walk                        # level steps; Second.common puts the steps of the converter's walker here
        log("walk grid: %d places to stand, faces %s, %d of %d spawn spots have a floor" % (n, "up" if self.sign > 0 else "down", self.hit, len(spots)))

    @staticmethod
    def cell(p):
        return int(math.floor((p[0] - OFF) / C)), int(math.floor((p[1] - OFF) / C))

    def xyz(self, n):
        i, j, z = self.at[n]
        return [(i + .5) * C + OFF, (j + .5) * C + OFF, z]

    def near(self, p, reach=2, up=128, ok=None):
        i, j = self.cell(p)
        best = None
        for a in range(i - reach, i + reach + 1):
            for b in range(j - reach, j + reach + 1):
                for z in self.levels.get((a, b), ()):
                    n = self.node[(a, b), z]
                    if abs(z - p[2]) <= up and (ok is None or n in ok):
                        d = (a - i) ** 2 + (b - j) ** 2 + abs(z - p[2]) / 24
                        if best is None or d < best[0]:
                            best = (d, n)
        return best and best[1]

    def out(self, n):
        yield from self.walk[n]
        yield from self.climb[n]
        yield from self.fall[n]

    def both_ways(self, ok):
        """the floors you can leave AND come back to: groups of places, the biggest first"""
        ok, no, low, out, held, stack = set(ok), {}, {}, [], set(), []
        for root in sorted(ok):                      # Tarjan's method without recursion, so no scipy is needed
            if root in no:
                continue
            no[root] = low[root] = len(no)
            stack.append(root)
            held.add(root)
            work = [(root, self.out(root))]
            while work:
                n, steps = work[-1]
                for m in steps:
                    if m not in ok:
                        continue
                    if m not in no:
                        no[m] = low[m] = len(no)
                        stack.append(m)
                        held.add(m)
                        work.append((m, self.out(m)))
                        break
                    if m in held:
                        low[n] = min(low[n], no[m])
                else:
                    work.pop()
                    if work:
                        low[work[-1][0]] = min(low[work[-1][0]], low[n])
                    if low[n] == no[n]:
                        q = set()
                        while n not in q:
                            q.add(stack.pop())
                        held -= q
                        out.append(q)
        return sorted(out, key=lambda q: (-len(q), min(q)))

    def level_parts(self, ok):
        """floors joined without climbing, the biggest first"""
        left, out = set(ok), []
        for n in sorted(left):
            if n in left:
                q = self.flood([n], left, walk=True)
                left -= q
                out.append(q)
        return sorted(out, key=lambda q: (-len(q), min(q)))

    def flood(self, seeds, ok=None, walk=False):
        seen, todo = set(seeds), list(seeds)
        while todo:
            a = todo.pop()
            for b in (self.foot[a] if walk else self.out(a)):
                if b not in seen and (ok is None or b in ok):
                    seen.add(b)
                    todo.append(b)
        return seen


# ============================================================================================== 3b zones
class Plan:
    def __init__(self, g, spots, log=print, zones=0, outside=(), walked=False, no_door=(), doorways=()):
        self.g, self.log, self.warn, self.ban = g, log, [], set()
        self.ban |= {n for n in range(len(g.at)) if any(math.dist(g.xyz(n)[:2], q[:2]) < 80 and abs(g.xyz(n)[2] - q[2]) < 100 for q in no_door)}
        self.inside = {n for n in range(len(g.at)) if not any(all(b[i] <= c <= b[i + 3] for i, c in enumerate(g.xyz(n))) for b in outside)}
        self.walked, self.machines, self.flat, self.stops, self.landmarks = walked, (), None, None, ()
        self.net = self.ai_net(spots) or walked      # walked: no AI points, but what zombies cannot walk to is no play area either
        self.playable(spots)
        if self.net:                                 # the net also covers woods behind a fence, where only Cryptids jumped out
            total, own = [], {g.near(s[0]) for s in spots} if walked else set()                        # an island the old mode put people on is part of the map
            for _k in range(6):                      # without them another piece may be the best one
                off = [q for q in g.level_parts(self.play & g.strict) if len(q) >= ZONE_SMALL and q != self.level and not q & own]
                if not off:
                    break
                total += off
                self.inside -= set().union(*off)
                self.warn = [w for w in self.warn if not w.endswith("check them")]        # counted again for the smaller area
                self.playable(spots)
            if total:
                self.warn.append("%d parts (%d cells) that no zombie can walk to are closed off with an invisible wall" % (len(total), sum(map(len, total))))
        self.pick_start(spots)
        self.doorways = [] if zones else self.gates(doorways)
        self.lay_out(zones)

    def ai_net(self, spots):
        """Ghosts maps are open: hills and roofs behind the play area are floor too. Their AI path points cover exactly the ground that
        is played on, so they are the edge. -> True when the map has such a net"""
        at = [s for s in spots if s[2] == "ai"]
        if len(at) < NET:
            return False
        g, near = self.g, {}
        for s in at:
            n = g.near(s[0], up=64)
            if n is not None:
                near[n] = 0
        if len(near) < NET // 2:
            return False
        back = collections.defaultdict(list)
        for a in self.inside:
            for b in g.climb[a]:
                back[b].append(a)
        todo = collections.deque(near)
        while todo:
            a = todo.popleft()
            if near[a] < NET_REACH:
                for q in (g.walk[a], g.climb[a], back[a]):
                    for b in q:
                        if b not in near and b in self.inside:
                            near[b] = near[a] + 1
                            todo.append(b)
        free = set(self.inside)
        self.inside &= set(near)
        self.bridge(free, [n for n in near if near[n] == 0])
        self.log("%d AI path points mark the play area: %d places" % (len(at), len(self.inside)))
        return True

    def bridge(self, free, marks):
        """a stretch without AI points (a gate hall, a bridge) must not cut the play area: where zombies can walk from one piece to the
        other over floor the net leaves out, the shortest way comes back in, two cells wide on each side"""
        g = self.g
        strict, marks = g.strict & free, collections.Counter(marks)
        whole = max(g.level_parts(strict), key=lambda q: sum(marks[n] for n in q), default=set())
        for _k in range(40):
            parts = [q for q in g.level_parts(whole & self.inside) if sum(marks[n] for n in q) >= 3]
            if len(parts) < 2:
                return
            here = max(parts, key=lambda q: sum(marks[n] for n in q))
            other, back, todo, end = set().union(*parts) - here, dict.fromkeys(here), collections.deque(sorted(here)), None
            while todo and end is None:
                a = todo.popleft()
                for b in g.foot[a]:
                    if b in whole and b not in back:
                        back[b] = a
                        todo.append(b)
                        if b in other:
                            end = b
                            break
            if end is None:
                return
            way = {end}
            while back[end] is not None:
                end = back[end]
                way.add(end)
            for _w in range(2):
                way |= {b for a in way for b in g.foot[a] if b in whole}
            self.inside |= way

    def gates(self, boxes):
        """places inside the doorways the source names itself -> [set of places], empty when they do not part the map into 3 rooms or more"""
        out, g = [], self.g
        for b in boxes:
            q = {n for n in self.play if all(b[i] - m <= c <= b[i + 3] + m for i, (c, m) in enumerate(zip(g.xyz(n), (C / 2, C / 2, 48))))}
            if q:
                out.append(q)
        return out if out and len(self.rooms(out)) >= 3 else []

    def rooms(self, gates):
        """the floors between the doorways, the one with the start first"""
        q = [r for r in self.g.level_parts((self.play & self.g.strict) - set().union(*gates)) if len(r) >= ZONE_SMALL]
        first = next((r for r in q if self.start in r), None)
        if first is None:                                        # the start stands in a corner of its own: the room most ways lead to
            return []
        return ([first] + [r for r in q if r is not first])[:ZONE_MAX]

    def lay_out(self, want):
        """a cut that looks fine on the grid may leave no real doorway: several numbers of zones are tried, the most even one stays"""
        if self.doorways:                                        # rooms and doors of the source are better than any guess
            try:
                self.make_zones()
                self.close_borders()
                if self.nz >= 3:
                    self.log("zones: cut at %d doorways of the source" % len(self.doorways))
                    return
            except PlanError as e:
                self.log("the doorways of the source do not part this map (%s): zones are guessed" % e)
            self.doorways = []
        n = want or max(3, min(ZONE_MAX, round(len(self.play) / ZONE_CELLS)))
        best, why, out = None, None, self.log
        for k in [n] if want else [q for q in (n, n + 2, n + 4, n - 1, n + 6, n - 2) if q >= 3]:
            self.log = lambda *a: None
            try:
                self.make_zones(k)
                self.close_borders()
                size = [len(self.main[z]) for z in range(self.nz)]
                score = min(self.nz, n) / n - max(size) / max(1, sum(size)) - sum(map(len, self.cut_off().values())) / max(1, sum(size))
                if best is None or score > best[0] + .05:
                    best = (score, k)
            except PlanError as e:
                why = e
            finally:
                self.log = out
            if best and best[1] == n and best[0] > .4:         # the first try is good
                break
        if best is None:
            raise why
        self.make_zones(best[1])
        self.close_borders()

    # ---- which floor belongs to the game
    def playable(self, spots):
        g = self.g
        for kinds in (("start", "spawn"), ("start", "spawn", "ai")):
            seeds = {n for n in (g.near(s[0]) for s in spots if s[2] in kinds) if n is not None}
            if len(seeds) >= 4:
                break
        if len(seeds) < 4:
            left, big = set(range(len(g.at))), set()
            while left:
                q = g.flood([next(iter(left))], walk=True)
                left -= q
                big = max(big, q, key=len)
            seeds = big
            self.warn.append("under 4 usable spawn spots in the entities: the largest walkable floor is taken as the play area")
        reach = g.flood([n for n in seeds if n in self.inside], self.inside)
        seeds = set(seeds)
        parts = g.both_ways(reach)
        if self.net:
            # a start pit with one gate, a rooftop for a cutscene: the piece with most of the old places is the map, not the one with the start
            marks = collections.Counter(n for n in (g.near(s[0], up=64) for s in spots) if n in self.inside)
            parts += g.both_ways(g.flood(list(marks), self.inside))
            seeds = set(marks)
        # few old places and no AI net: three of them on a bed must not make the bed the map, so the size of the floor counts as well
        rank = (lambda d: len(d & seeds) / len(seeds) + len(d) / len(reach)) if getattr(self, "walked", False) and seeds and reach else lambda d: (len(d & seeds), len(d))
        decks = {} if not self.net else {id(q): max(g.level_parts(q & g.strict), key=rank, default=set()) for q in parts if q & seeds}
        self.play = max(parts, key=lambda q: (len(decks.get(id(q), q) & seeds), len(q)), default=set())         # with a net: where zombies can walk to most of them
        if len(self.play) < 200:
            raise PlanError("only %d connected floor cells: too small for a Zombies map (check units, up axis and the entity file)" % len(self.play))
        self.clear = self._clear(self.play & g.strict)
        self.level = decks.get(id(self.play)) or g.level_parts(self.play & g.strict)[0]         # the floor zombies share: start, doors and things belong here

    def _clear(self, ok):
        """cells to the nearest edge or wall"""
        g, d, todo = self.g, {}, collections.deque()
        for n in ok:
            if sum(b in ok for b in g.walk[n]) < 4:
                d[n] = 1
                todo.append(n)
        while todo:
            a = todo.popleft()
            for b in g.walk[a]:
                if b in ok and b not in d:
                    d[b] = d[a] + 1
                    todo.append(b)
        return collections.defaultdict(lambda: 1, d)

    def pick_start(self, spots):
        """the tightest group of old start spots (a team's round start, info_player_start, start_point_*)"""
        g = self.g
        wide = {n for n in self.level if self.clear[n] >= 2}
        wide = {n for c in g.level_parts(wide) if len(c) >= START_ROOM for n in c} or self.level            # floor for a whole team
        ends = [g.xyz(max(self.play, key=lambda n: g.at[n][0] * math.cos(a) + g.at[n][1] * math.sin(a))) for a in (math.pi * k / 8 for k in range(16))]
        mid = {n for n in wide if max(math.dist(g.xyz(n)[:2], e[:2]) for e in ends) < START_FAR}
        if mid:
            wide = mid
        else:
            self.warn.append("the play area is longer than any map that ever ran in the game: it is worth a test of its own")
        old = [s for s in spots if s[2] == "start"]
        for kinds in (("start",), ("start", "spawn"), ("start", "spawn", "ai")):
            q = [(s, g.near(s[0], ok=wide)) for s in spots if s[2] in kinds]
            q = [(s, n) for s, n in q if n is not None]
            if q or old and self.net:
                break
        if old and self.net and not q:                          # the old start lies in a closed-off corner: the nearest open floor of the map
            n = min(wide, key=lambda n: (min(math.dist(g.xyz(n), s[0]) for s in old), n))
            q = [((g.xyz(n), min(old, key=lambda s: math.dist(g.xyz(n), s[0]))[1]), n)]
            self.log("the old start is cut off from the map: the new one is %d units away, on its nearest open floor" % min(math.dist(g.xyz(n), s[0]) for s in old))
        if q:
            pt = [s[0] for s, _n in q]
            i = max(range(len(q)), key=lambda i: (sum(math.dist(pt[i], p) < 512 for p in pt), -i))
            self.start, self.start_yaw = q[i][1], q[i][0][1]
        else:
            self.start, self.start_yaw = max(self.level, key=lambda n: (self.clear[n], -n)), 0.0

    flip = frozenset()

    def make_zones(self, want=0):
        g, play = self.g, self.play
        self.flip = set()
        nz = want or max(3, min(ZONE_MAX, round(len(play) / ZONE_CELLS)))
        back = collections.defaultdict(list)
        for a in play:
            for b in g.out(a):
                if b in play:
                    back[a].append(b)
                    back[b].append(a)
        self.touch = back

        def far(seeds):
            d, todo = {s: 0 for s in seeds}, collections.deque(seeds)
            while todo:
                a = todo.popleft()
                for b in back[a]:
                    if b not in d:
                        d[b] = d[a] + 1
                        todo.append(b)
            return d
        rooms = self.rooms(self.doorways) if self.doorways else []
        seeds = [min(q) for q in rooms] or [self.start]
        while len(seeds) < nz and not rooms:
            d = far(seeds)
            s = max(d, key=lambda n: (min(self.clear[n], 3), d[n], -n) if d[n] > 8 and n in self.level else (0, 0, 0))
            if d[s] <= 8:
                break
            seeds.append(s)
        # grow the wide places first, the narrow ones last: two zones then meet in a doorway, not in the middle of a yard
        zone, heap = {}, [(-4, 0, s, z) for z, s in enumerate(seeds)] if not rooms else [(-5, 0, n, z) for z, q in enumerate(rooms) for n in q]
        heapq.heapify(heap)
        while heap:
            _c, d, n, z = heapq.heappop(heap)
            if n in zone:
                continue
            zone[n] = z
            for b in back[n]:
                if b not in zone:
                    heapq.heappush(heap, (-min(self.clear[b], 4) if b in g.foot[n] and b in g.strict and n in g.strict else 0, d + 1, b, z))      # ledges last
        self.zone = zone
        while True:                                   # too small, or no level way in: joins its neighbour
            size, link = collections.Counter(zone.values()), collections.defaultdict(collections.Counter)
            anyl = collections.defaultdict(collections.Counter)
            for a in zone:
                for b in back[a]:
                    if zone[a] != zone[b]:
                        anyl[zone[a]][zone[b]] += 1
                        if b in g.foot[a] and a in g.strict and b in g.strict:
                            link[zone[a]][zone[b]] += 1
            bad = [z for z in size if len(size) > 1 and (size[z] < ZONE_SMALL or not link[z]) and anyl[z]]
            if not bad:
                break
            z = min(bad, key=lambda z: size[z])
            to = (link[z] or anyl[z]).most_common(1)[0][0]
            for n in zone:
                if zone[n] == z:
                    zone[n] = to
        reach, todo = {zone[self.start]}, [zone[self.start]]           # a group of zones only a ledge leads to: joins as well
        while len(reach) < len(size):
            while todo:
                for z in link[todo.pop()]:
                    if z not in reach:
                        reach.add(z)
                        todo.append(z)
            rest = [(c, y, z) for y in reach for z, c in anyl[y].items() if z not in reach]
            if not rest:
                break
            _c, y, z = max(rest)
            for n in zone:
                if zone[n] == z:
                    zone[n] = y
            size[y] += size.pop(z)
            for q in (link, anyl):
                for o, c in q.pop(z, {}).items():
                    if o != y:
                        q[y][o] += c
                        q[o][y] += c
                    q[o].pop(z, None)
            todo.append(y)
        order, todo = {zone[self.start]: 0}, collections.deque([zone[self.start]])
        while todo:
            for z in sorted(link[todo[0]], key=lambda z: -link[todo[0]][z]):
                if z in size and z not in order:
                    order[z] = len(order)
                    todo.append(z)
            todo.popleft()
        self.zone = {n: order[z] for n, z in zone.items() if z in order}
        self.nz = len(order)
        self.log("zones: %d (%s cells)" % (self.nz, ", ".join(str(c) for _z, c in sorted(collections.Counter(self.zone.values()).items()))))
        if self.nz < 2:
            raise PlanError("the play area did not split into zones: it needs a start area and at least one area to unlock")

    # ---- 4 doors and barricades
    def close_borders(self):
        """doors and barricades for these zones. A barricade may cut its own zone in two (a neck along the border): no door leads to the far
        part and no zombie either. That part goes to the zone on the other side, or the boxes in the neck move to the other side of the border
        (flip: a way along the top of a ledge stays free, the box stands at its foot). Then the borders are drawn again; the best try stays"""
        best = None
        for _k in range(8):
            self._close()
            cut = self.cut_off()
            n = sum(map(len, cut.values()))
            if best is None or n < best[0]:
                best = (n, dict(self.zone), self.nz, set(self.flip))
            if not cut or not self._hand_over(cut):
                break
        if best[0] < n or cut:
            self.zone, self.nz, self.flip = best[1:]
            self._close()

    def cut_off(self):
        """{(zone, a place): floor of this zone that its own barricades part from its main floor}"""
        g, out = self.g, {}
        for z in range(self.nz):
            for q in g.level_parts({n for n in self.zone if self.zone[n] == z and n not in self.block and n in g.strict})[1:]:
                if len(q) >= CUT_OFF:
                    out[z, min(q)] = q
        return out

    def _hand_over(self, cut):
        g, zone, moved = self.g, self.zone, 0
        for (z, _n), q in sorted(cut.items()):
            if self.start in q:
                continue
            rim = {b for a in q for b in g.foot[a] if b in self.block and zone.get(b) == z}
            to = collections.Counter(zone[b] for a in q | rim for b in g.foot[a] if b in g.strict and zone.get(b, z) != z)
            if to:
                for a in q | rim:
                    zone[a] = to.most_common(1)[0][0]
                moved += 1
                continue
            back, todo, end = dict.fromkeys(q), collections.deque(sorted(q)), None      # the shortest way through the boxes to the rest of the zone
            while todo and end is None:
                a = todo.popleft()
                for b in g.foot[a]:
                    if b not in back and zone.get(b) == z and b in g.strict:
                        back[b] = a
                        if b not in self.block:
                            end = b
                            break
                        todo.append(b)
            if end is not None:
                way = set()
                while end is not None and end not in q:
                    way.add(end)
                    end = back[end]
                way |= {b for a in way for b in g.foot[a]}                                 # wide enough for a horde
                way = {b for b in way if b in self.block and zone.get(b) == z} - self.flip
                self.flip |= way
                moved += bool(way)
        return moved

    def _close(self):
        """a zone that gets no usable door joins the neighbour it touches most, until every zone has a way in"""
        while True:
            for _k in range(4):
                if not self.keep_together():
                    break
            self._borders()
            lost = [z for z in range(self.nz) if z not in self.depth]
            if not lost:
                return
            touch = collections.Counter((self.zone[a], self.zone[b]) for a in self.zone for b in self.touch[a] if self.zone[a] in lost and self.zone[b] not in lost)
            if not touch:
                raise PlanError("a part of the play area cannot be joined to the start")
            z, to = max(touch, key=lambda k: (touch[k], k))
            self.log("zone_%d has no usable doorway: it joins %s" % (z, self.zname(to)))
            self.zone = {n: (to if q == z else q) - ((to if q == z else q) > z) for n, q in self.zone.items()}
            self.nz -= 1
            if self.nz < 2:
                raise PlanError("no doorway found that could split this map into zones")

    def keep_together(self):
        """level parts of a zone that its barricades or its ledges cut off go to a zone they touch on the level"""
        g, zone, n = self.g, self.zone, 0
        for z in range(self.nz):
            for part in g.level_parts({q for q in zone if zone[q] == z and q in g.strict})[1:]:
                to = collections.Counter(zone[b] for a in part for b in g.foot[a] if b in g.strict and zone.get(b, z) != z)
                if to and len(part) >= 12:
                    for a in part:
                        zone[a] = to.most_common(1)[0][0]
                    n += 1
        return n

    def _borders(self):
        """top[n] = the height a box on this place reaches. doors = [{nodes, zones, ...}]"""
        g, zone = self.g, self.zone
        cross = collections.defaultdict(set)          # zones -> the places to block
        flat = collections.defaultdict(set)           # those with a level way through
        self.top, high = {}, {}
        for a in zone:
            for b in g.out(a):
                if b not in zone or zone[a] == zone[b]:
                    continue
                k = tuple(sorted((zone[a], zone[b])))
                w = b in g.walk[a]
                hi = (a if zone[a] == k[1] else b) if w else max(a, b, key=lambda n: g.at[n][2])
                if hi in self.flip:
                    up, hi = hi, b if hi == a else a
                    high[hi] = max(high.get(hi, -1e9), g.at[up][2])
                cross[k].add(hi)
                if b in g.foot[a] and a in g.strict and b in g.strict:
                    flat[k].add(hi)
        self.block = {n for s in cross.values() for n in s}
        # a kill trigger guarded these ways in the old mode. It is gone now, so they are closed
        self.edge = set()
        for a in zone:
            for b in g.out(a):
                if b not in zone:                      # also the floor under a ledge that nobody comes back from: the box reaches over the ledge
                    self.edge.add(b)
                    high[b] = max(high.get(b, -1e9), g.at[a][2])
        self.block |= self.edge
        for n in self.block:
            self.top[n] = self._top(n, max(g.at[n][2], high.get(n, -1e9)) + WALL_H)
        self.main = {}                                 # the big connected part of each zone: a door must lead there
        for z in range(self.nz):
            big = (g.level_parts({n for n in zone if zone[n] == z and n not in self.block and n in g.strict}) or [set()])[0]
            self.main[z] = big
        self.doors, taken = [], set()
        for k in sorted(flat):
            runs = sorted(self._runs(flat[k] - taken), key=len, reverse=True)
            made = 0
            for r in runs:
                if made == 2 or made and (len(r) < 3 or min(math.dist(g.xyz(a), d["pos"]) for d in self.doors[-1:] for a in r) < 768):
                    continue
                d = self._gap(k, r, taken)
                if d:
                    taken |= set(d["nodes"])
                    self.doors.append(d)
                    made += 1
        for d in [d for d in self.doors if d["width"] < 64]:          # a tight gap goes when there is another way in
            rest = [q for q in self.doors if q is not d]
            seen, todo = {0}, [0]
            while todo:
                a = todo.pop()
                for b in {z for q in rest if a in q["zones"] for z in q["zones"]} - seen:
                    seen.add(b)
                    todo.append(b)
            if len(seen) == self.nz:
                self.doors = rest
        self._seal()
        self._prices()

    def _runs(self, nodes):
        g, left, out = self.g, set(nodes), []
        by = collections.defaultdict(list)
        for n in nodes:
            by[g.at[n][:2]].append(n)
        while left:
            q, r = [left.pop()], []
            while q:
                a = q.pop()
                r.append(a)
                i, j, z = g.at[a]
                for x in (-1, 0, 1):
                    for y in (-1, 0, 1):
                        for b in by.get((i + x, j + y), ()):
                            if b in left and abs(g.at[b][2] - z) <= 2 * STEP:
                                left.discard(b)
                                q.append(b)
            out.append(r)
        return out

    def _gap(self, k, run, taken):
        """the part of a border that opens: it must really join the two zones once it is gone"""
        g, zone = self.g, self.zone
        mid = [sum(g.xyz(n)[i] for n in run) / len(run) for i in range(3)]
        rest = self.block - set(run)
        tried = []
        for c in sorted(set(run) - self.ban, key=lambda n: (-min(self.clear[n], 3), math.dist(g.xyz(n), mid), n)):
            r = DOOR_CELLS // 2
            i, j, z = g.at[c]
            if any(max(abs(i - x), abs(j - y)) < r and abs(z - h) <= STEP for x, y, h in tried):      # next to a place that failed
                continue
            if len(tried) == 24:
                break
            tried.append((i, j, z))
            part = set(run) if len(run) <= DOOR_RUN else {n for n in run if max(abs(g.at[n][0] - i), abs(g.at[n][1] - j)) <= r and abs(g.at[n][2] - z) <= 2 * STEP}
            if part & self.ban:
                continue
            free = {n for n in g.flood([c], {n for n in self._around(c, 14) if n in zone and n in g.strict and zone[n] in k and (n not in self.block or n in part) and n not in rest},
                                       walk=True)}
            sides = {q: len(free & self.main[q] - part) for q in k}
            if min(sides.values()) < 12:
                continue
            xs, ys, zs = zip(*(g.at[n] for n in part))
            al = "x" if max(xs) - min(xs) >= max(ys) - min(ys) else "y"
            w = (max(xs) - min(xs) + 1 if al == "x" else max(ys) - min(ys) + 1)
            walls = all(any(b not in self.play for b in self._next(n)) or n in part for n in (min(part, key=lambda n: g.at[n][al == "y"]), max(part, key=lambda n: g.at[n][al == "y"])))
            if w < 2:                                # 32 units: a player barely fits, a horde does not
                continue
            return {"zones": list(k), "nodes": sorted(part), "along": al, "width": int(w * C), "kind": "door" if len(run) <= DOOR_RUN and walls and w <= 6 else "debris",
                    "pos": [(min(xs) + max(xs) + 1) / 2 * C + OFF, (min(ys) + max(ys) + 1) / 2 * C + OFF, min(zs)]}
        return None

    def _next(self, n):
        i, j, z = self.g.at[n]
        for dx, dy in N4:
            q = [self.g.node[(i + dx, j + dy), v] for v in self.g.levels.get((i + dx, j + dy), ()) if abs(v - z) <= STEP]
            yield q[0] if q else -1

    def _around(self, n, r):
        i, j, z = self.g.at[n]
        return [self.g.node[(a, b), v] for a in range(i - r, i + r + 1) for b in range(j - r, j + r + 1) for v in self.g.levels.get((a, b), ()) if abs(v - z) < 160]

    def around_boxes(self, seeds, shut, gone=None):
        """what a player reaches when `shut` places hold a box; he can also stand on a box -> places, {box: height} he stands on.
        gone: a set that gets the places outside the map he comes to (he is not followed there)"""
        g, play = self.g, self.play
        seen, tops, todo = set(), set(), [(s, False) for s in seeds if s not in shut]
        boxes = self._boxes(shut)
        while todo:
            q = todo.pop()
            if q in (tops if q[1] else seen) or (not q[1] and q[0] in seen):
                continue
            n, on = q
            if on:
                tops.add(q)
            else:
                seen.add(n)
            i, j, z = g.at[n]
            h = self.top[n] if on else z
            if not on:
                for b in g.out(n):
                    if b in play and b not in shut:
                        todo.append((b, False))
                    elif gone is not None and b not in shut:
                        gone.add(b)
            for dx, dy in N4:
                c = (i + dx, j + dy)
                for b in boxes.get(c, ()):
                    if self.top[b] < self._cap(b) and -DROP <= self.top[b] - h <= MANTLE and (on or self.g.roof[n] is None or self.g.roof[n] > self.top[b] + 40) and \
                            (g.roof[b] is None or g.roof[b] >= self.top[b] + 40):
                        todo.append((b, True))
                if on:
                    for v in g.levels.get(c, ()):
                        b = g.node[c, v]
                        if b not in shut and -DROP <= v - h <= MANTLE:
                            if b in play:
                                todo.append((b, False))
                            elif gone is not None and v > g.at[n][2] - 24:            # beside the box, not a cellar under the map
                                gone.add(b)
        return seen, tops

    def _boxes(self, shut):
        by = collections.defaultdict(list)
        for n in shut:
            by[self.g.at[n][:2]].append(n)
        return by

    def leaks(self, shut=None):
        """[(from zone, to zone, place)] with every door closed"""
        shut, out = self.block if shut is None else shut, []
        for z in range(self.nz):
            gone = set()
            seen, tops = self.around_boxes([n for n in self.zone if self.zone[n] == z], shut, gone)
            bad = [n for n in seen if self.zone.get(n, z) != z] + sorted(gone)
            out += [(z, self.zone.get(n, -1), n, tops) for n in bad]              # -1 = out of the map
        return out

    def _top(self, n, h):
        """a box ends under the next floor of its column: it must not stand in the way up there"""
        return min(h, self._cap(n))

    def _cap(self, n):
        i, j, z = self.g.at[n]
        return min((v - 8 for v in self.g.levels[i, j] if v >= z + 24), default=1e9)

    def _seal(self):
        for _round in range(8):
            bad = self.leaks()
            if not bad:
                return
            up = set()
            for _z, _o, _n, tops in bad:                # someone climbs over: every box that was stood on grows
                up |= {n for n, _on in tops}
            grown = 0
            for n in up:
                t = self._top(n, self.top[n] + 96)
                grown += t > self.top[n]
                self.top[n] = t
            if not grown:
                break
        self.warn.append("a closed door can be walked around (%d places)" % len(self.leaks()))

    def _prices(self):
        depth, todo = {0: 0}, collections.deque([0])
        while todo:
            a = todo.popleft()
            for d in self.doors:
                if a in d["zones"]:
                    b = d["zones"][0] if d["zones"][1] == a else d["zones"][1]
                    if b not in depth:
                        depth[b] = depth[a] + 1
                        todo.append(b)
        self.depth = depth
        for i, d in enumerate(self.doors):
            deep = max(depth.get(z, 0) for z in d["zones"])
            d.update(id="bw_door_%d" % (i + 1), cost=PRICES[min(max(deep, 1) - 1, len(PRICES) - 1)], flag="enter_%s" % self.zname(max(d["zones"], key=lambda z: depth.get(z, 0))))

    def zname(self, z):
        return "start_zone" if z == 0 else "zone_%d" % z

    def door_nodes(self):
        return {n for d in self.doors for n in d["nodes"]}


# ============================================================================================== 5 fill
def wall_places(p, need=4):
    """places with a real wall behind and free floor in front: [(node, yaw to the room)]"""
    g, out = p.g, []
    walls = p.block
    for n, z in p.zone.items():
        if n in walls:
            continue
        i, j, h = g.at[n]
        for k, (dx, dy) in enumerate(N4):
            if not any(h + 24 < q < h + HEAD for q in g.occ.get((i - dx, j - dy), ())):
                continue
            a, ok = n, True
            for _s in range(need):
                a = next((b for b in g.walk[a] if b in g.strict and g.at[b][:2] == (g.at[a][0] + dx, g.at[a][1] + dy)), None)
                if a is None or p.zone.get(a) != z or a in walls:
                    ok = False
                    break
            if ok and all(any(g.at[b][:2] == (i + s * dy, j + s * dx) and b not in walls for b in g.walk[n]) for s in (1, -1)):
                out.append((n, (0.0, 180.0, 90.0, 270.0)[k]))
                break
    return out


def choose_windows(p):
    """before anything is placed: a window shuts a way for players, so it must not cut its zone in two"""
    g, home = p.g, p.g.xyz(p.start)
    p.windows, p.shut = [], set()
    for w in windows(p):
        z = {n for n in p.main[w["zone"]] if n not in p.shut and n != w["node"]}
        if math.dist(w["pos"], home) > 256 and len(g.level_parts(z)[0]) > .95 * len(z):
            p.windows.append(w)
            p.shut.add(w["node"])
            p.top[w["node"]] = g.at[w["node"]][2] + WALL_H


def spread(cands, used, gap, xyz):
    """the candidate furthest from everything that is there already, None when all are closer than gap"""
    best = max(cands, key=lambda c: (min((math.dist(xyz(c), u) for u in used), default=1e6), str(c)), default=None)
    return best if best is not None and min((math.dist(xyz(best), u) for u in used), default=1e6) >= gap else None


def windows(p, per=2):
    """low sills between a roofed and an open side: a boarded window. The barrier shuts that one way for players"""
    g, out, used = p.g, [], collections.Counter()
    for n, z in sorted(p.zone.items()):
        i, j, h = g.at[n]
        if n in p.block or used[z] >= per:
            continue
        for dx, dy in ((1, 0), (0, 1)):
            q = [next((b for b in g.fall[n] if g.at[b][:2] == (i + s * dx, j + s * dy) and 24 <= h - g.at[b][2] <= 56), None) for s in (1, -1)]
            if None in q or any(p.zone.get(b) != z or b in p.block or b not in p.main[z] for b in q):         # main: floor both walkers stand on
                continue
            side = [any(h + 24 < v < h + HEAD + 40 for v in g.occ.get((i + s * k * dy, j + s * k * dx), ())) for s in (1, -1) for k in (1, 2)]
            if not (any(side[:2]) and any(side[2:])):
                continue
            roof = [g.roof[b] is not None and g.roof[b] < h + 400 for b in q]
            if roof[0] == roof[1] or any(math.dist(g.xyz(n), w["pos"]) < 256 for w in out):
                continue
            inn, outs = (q[0], q[1]) if roof[0] else (q[1], q[0])
            s = 1 if roof[0] else -1
            a = outs                                                  # the zombie waits up to 128 units outside
            for _k in range(3):
                a = next((b for b in g.walk[a] if g.at[b][:2] == (g.at[a][0] - s * dx, g.at[a][1] - s * dy) and b not in p.block), a)
            out.append({"node": n, "pos": g.xyz(inn), "sill": g.xyz(n), "outside": a, "inside": inn, "zone": z, "yaw": math.degrees(math.atan2(s * dy, s * dx)) % 360})
            used[z] += 1
            break
    return out


def fill(p, spots, log=print):
    g = p.g
    xyz = lambda c: c[2] if isinstance(c, tuple) and len(c) > 2 else g.xyz(c[0] if isinstance(c, tuple) else c)
    r = {"starts": [], "spawners": [], "windows": [], "items": []}
    # players: 8 places around the start, on open floor of the start zone
    inside = [n for n in sorted(p.main[0] & p.agreed) if p.clear[n] >= 2]
    room = g.flood([p.start], set(inside) | {p.start}, walk=True) & set(inside) or set(inside)
    for n in sorted(room, key=lambda n: math.dist(g.xyz(n), g.xyz(p.start))):
        if all(math.dist(g.xyz(n), g.xyz(m)) >= 63 for m in r["starts"]):
            r["starts"].append(n)
            if len(r["starts"]) == 8:
                break
    if len(r["starts"]) < 4:
        raise PlanError("no room for 4 players at the start")
    home = [g.xyz(n) for n in r["starts"]]
    r["windows"], shut = p.windows, p.shut
    # things on walls
    used = home + [d["pos"] for d in p.doors] + [w["pos"] for w in r["windows"]]
    deep = wall_places(p, 4) or []
    by = collections.defaultdict(list)
    for c in deep:
        if c[0] in p.main[p.zone[c[0]]] and c[0] in p.agreed:
            by[p.zone[c[0]]].append(c)
    flat = {"perk": p.flat(24.0, 112.0), "power": p.flat(20.0, 80.0), "pap": p.flat(40.0, 96.0), "box": p.flat(48.0, 64.0), "stop": p.flat(22.0, 108.0), "wallbuy": p.flat(20.0, 72.0, True)} if p.flat else {}      # real walls, nothing in the way

    def put(kind, zones, gap=192, **kw):
        if kind in flat:
            for lim in (gap, gap / 2):
                for z in zones:
                    c = spread([c for c in flat[kind] if p.zone[c[0]] == z], used, lim, xyz)
                    if c:
                        used.append(xyz(c))
                        r["items"].append({"kind": kind, "node": c[0], "yaw": c[1], "zone": z, "pos": xyz(c), **kw})
                        return True
            p.warn.append("no flat free wall for %s, it takes any" % (kw.get("what") or kind))
        for lim in (gap, gap / 2):
            for z in zones:
                c = spread(by[z], used, lim, xyz)
                if c:
                    used.append(xyz(c))
                    r["items"].append({"kind": kind, "node": c[0], "yaw": c[1], "zone": z, "pos": xyz(c), **kw})
                    return True
        p.warn.append("no wall free for %s" % (kw.get("what") or kind))
        return False
    zs = sorted(p.depth, key=lambda z: (p.depth[z], z))
    far, later = zs[::-1], zs[1:] or zs
    put("power", far + zs)
    put("pap", [z for z in far if z != r["items"][-1]["zone"]] + far if r["items"] else far)
    first, more = (QUICK, PERKS) if not p.machines else (p.machines[0][:2], p.machines[1:])      # a map of another world can bring its own machines
    put("perk", zs, what=first[0], model=first[1])
    n = 0
    for name, model, d in more:
        put("perk", [z for z in later if p.depth[z] >= d][n % 2:] + later[n % max(1, len(later)):] + later + zs, what=name, model=model)
        n += 1
    if p.stops and len(zs) > 1:                                  # the fast travel of a map of another world: one stop in every area, named after what stands next to it
        names, model = list(p.landmarks), p.stops
        for z in zs:
            if put("stop", [z], 160, what="stop", model=model):
                i = r["items"][-1]
                near = min(names, key=lambda q: math.dist(q[:3], i["pos"]), default=None) if names else None
                if near is not None and math.dist(near[:3], i["pos"]) < 1400:
                    names.remove(near)
                i["name"] = near[3] if near is not None and math.dist(near[:3], i["pos"]) < 1400 else "Stop %d" % (z + 1)
                same = sum(q.get("name", "").rsplit(" #", 1)[0] == i["name"] for q in r["items"][:-1])
                i["name"] += " #%d" % (same + 1) if same else ""
    boxes = later[:1] + later[2::3][:3]
    for i, z in enumerate(boxes):
        put("box", [z] + later, what="start_chest" if i == 0 else "chest_%d" % (i + 1))
    guns = list(WALLBUYS)
    for z in zs:
        for _k in range(2 if z == 0 or sum(q == z for q in p.zone.values()) > 1.3 * ZONE_CELLS else 1):
            if guns and put("wallbuy", [z] + ([q for q in zs if q != z] if flat else []), 128, what=guns[0][0], cost=guns[0][1]):      # rather one area on than in the open air
                guns.pop(0)
    # zombies
    taken = {i["node"] for i in r["items"]}
    hint = {q for q in (g.near(s[0], ok=p.zone) for s in spots) if q is not None}
    wall = {(i + x, j + y) for i, j, _z in (g.at[n] for n in p.block) for x in (-2, -1, 0, 1, 2) for y in (-2, -1, 0, 1, 2)}      # not against a barricade: it could end up on the other side
    for z in range(p.nz):
        ok = {n for n in p.agreed if p.zone[n] == z and n not in p.block and n not in shut}
        quiet = [n for n in ok if n not in taken and g.at[n][:2] not in wall and min(math.dist(g.xyz(n), h) for h in home) > (320 if z == 0 else 0)] or list(ok)
        want = max(SPAWN_MIN, min(SPAWN_MAX, round(len(ok) / SPAWN_PER)))
        mine = []

        def add(n, how):
            mine.append(n)
            r["spawners"].append({"node": n, "zone": z, "how": how, "pos": g.xyz(n), "yaw": 0.0})
        for w in r["windows"]:
            if w["zone"] == z and w["outside"] in ok:
                add(w["outside"], "window")
        for d in p.doors:                              # behind the door frame, out of sight of who opens it
            if z in d["zones"] and len(mine) < want // 3 + 1:
                q = [n for n in quiet if 96 < math.dist(g.xyz(n), d["pos"]) < 288 and p.clear[n] <= 2]
                q = [n for n in q if all(math.dist(g.xyz(n), g.xyz(m)) > 128 for m in mine)]
                if q:
                    add(min(q, key=lambda n: (math.dist(g.xyz(n), d["pos"]), n)), "doorway")
        islands, left = [], set(ok)
        for first in sorted(ok):
            if first not in left:
                continue
            q = g.flood([first], left, walk=True)
            left -= q
            islands.append(q)
        for isl in sorted(islands, key=len, reverse=True):     # every floor the zombies cannot walk off needs its own spawner
            if len(isl) >= 20 and not isl & set(mine):
                q = [n for n in quiet if n in isl] or list(isl)
                add(max(q, key=lambda n: (n in hint, p.clear[n], -n)), "floor")
        tight = [n for n in ok if n not in taken and n not in quiet and all(b in ok for b in g.walk[n])]       # a small zone: nearer to its barricades, when nothing else is left
        for pool, gap in (([n for n in quiet if n in hint], 384), (quiet[::max(1, len(quiet) // 3000)], 96), (tight, 64)):
            if pool is tight and len(mine) >= SPAWN_MIN:
                break
            pt = {n: g.xyz(n) for n in pool}
            d = {n: min((math.dist(pt[n], g.xyz(m)) for m in mine), default=1e6) for n in pool}
            while len(mine) < want and pool:
                n = max(pool, key=lambda n: (d[n], -n))
                if d[n] < gap:
                    break
                add(n, "floor")
                for m in pool:
                    d[m] = min(d[m], math.dist(pt[m], pt[n]))
        for _k in range(SPAWN_MAX):                             # long lanes: more until every floor is near one
            d = walk_dist(g, mine, ok)
            f = max(d, key=lambda n: (d[n], n), default=None)
            if f is None or d[f] * C <= SPAWN_WALK or len(mine) >= 2 * SPAWN_MAX:
                break
            add(f, "floor")
        every = {n for n in p.zone if p.zone[n] == z and n in g.strict and n not in p.block and n not in shut}      # as the tour measures: also floor only this walker accepts
        for _k in range(SPAWN_MAX):
            d = walk_dist(g, mine, every)
            f = max(d, key=lambda n: (d[n], n), default=None)
            if f is None or d[f] * C <= SPAWN_WALK or len(mine) >= 3 * SPAWN_MAX:
                break
            back = walk_dist(g, [f], every)                    # the place next to it that both walkers accept
            q = [n for n in ok if n in back and n not in mine and n not in taken and back[n] < d[f]]
            if not q:
                break
            add(min(q, key=lambda n: (back[n], n)), "floor")
    for s in r["spawners"]:
        if s["how"] == "floor":
            roof = g.roof[s["node"]]
            s["how"] = "riser" if roof is None or roof > s["pos"][2] + 400 else "floor"
        near = min(home, key=lambda h: math.dist(h, s["pos"]))
        s["yaw"] = round(math.degrees(math.atan2(near[1] - s["pos"][1], near[0] - s["pos"][0])) % 360, 1)
    c = collections.Counter(i["kind"] for i in r["items"])
    log("placed: %d starts, %d doors, %d windows, %d spawners (%s), %s" % (
        len(r["starts"]), len(p.doors), len(r["windows"]), len(r["spawners"]),
        ", ".join("%s %d" % q for q in collections.Counter(s["how"] for s in r["spawners"]).items()), ", ".join("%s %d" % q for q in c.items())))
    return r


def walk_dist(g, seeds, ok):
    d, todo = {s: 0 for s in seeds}, collections.deque(seeds)
    while todo:
        a = todo.popleft()
        for b in g.walk[a]:
            if b in ok and b not in d:
                d[b] = d[a] + 1
                todo.append(b)
    return d


# ============================================================================================== 6 tour
def shape_of(e):
    """the name under which a moving thing stands in the .glb: brushmodel_<n>, or what import_sources wrote for a script_model"""
    m = e.get("model", "")
    return "brushmodel_" + m[1:] if m.startswith("*") else e.get("bw_mesh")


def barriers(meshes, ents, spots, log=print, still=None, second=None):
    """Doors, gates and force fields of the old mode. Its scripts opened them one after the other; here they stay shut and cut the map into
    pieces. Not by name (a bridge is a moving part too) but measured: with the thing the floor on its two sides belongs to different pieces,
    without it to one. What people walk on stays. second(grid, shapes that are out): the converter's walker takes part, it judges some
    gates harder. -> the shapes that must go"""
    import numpy as np
    of = {k: {"targetname": m} for k, m in (still or {}).items()}                    # models of the map that are called door, gate ...
    of.update({shape_of(e): e for e in ents if e.get("classname") in ("script_brushmodel", "script_model") and shape_of(e)})
    group = collections.defaultdict(list)
    for m in meshes:
        k = (m.name or "").split("/")[0]
        if k in of and len(m.v):
            group[k].append(m)
    if not group:
        return set()
    quiet = lambda *a, **k: None                                 # noqa: E731
    shut, free = Grid(meshes, spots, quiet), Grid([m for m in meshes if (m.name or "").split("/")[0] not in group], spots, quiet)
    marks = collections.Counter(n for n in (shut.near(s[0], up=64) for s in spots) if n is not None)
    tests = [(lambda g, ok: g.both_ways(ok), None)] + ([(lambda g, ok: g.both_ways(ok), 1), (lambda g, ok: g.level_parts(ok), 1)] if second else [])
    if second:                                                   # what both walkers accept; level = as zombies walk
        both = {id(shut): second(shut, set()), id(free): second(free, set(group))}
    pieces = []
    for cut, by in tests:
        ok = both[id(shut)] if by else set(range(len(shut.at)))
        near = marks if not by else {n for n in (shut.near(s[0], up=64, ok=ok) for s in spots) if n is not None}
        pieces.append({n: i for i, q in enumerate(cut(shut, ok)) if sum(n in near for n in q) >= 3 for n in q})
    piece = pieces[0]

    def piece_at(g, n, piece):
        i, j, z = g.at[n]
        return next((piece[b] for v in shut.levels.get((i, j), ()) if abs(v - z) <= 12 for b in [shut.node[(i, j), v]] if b in piece), None)
    out = set()
    for k, ms in sorted(group.items()):
        v = np.concatenate([m.v for m in ms])
        lo, hi = v.min(0), v.max(0)
        a, b = Grid.cell(lo - 64), Grid.cell(hi + 64)
        if (b[0] - a[0]) * (b[1] - a[1]) > 4096:
            continue                                             # as big as a building: no door
        on = sum(1 for i in range(a[0] + 2, b[0] - 1) for j in range(a[1] + 2, b[1] - 1) for z in shut.levels.get((i, j), ())
                 if lo[2] + 8 < z <= hi[2] + 8 and shut.node[(i, j), z] in piece and not any(-12 <= z - q <= 160 for q in free.levels.get((i, j), ())))
        if on >= 3:                                              # a bridge: nothing to stand on under it. The top of a wall has the ground under it
            continue
        here = {free.node[(i, j), z] for i in range(a[0], b[0] + 1) for j in range(a[1], b[1] + 1) for z in free.levels.get((i, j), ()) if lo[2] - 72 <= z <= hi[2] + 8}
        for piece_of, (cut, by) in zip(pieces, tests):
            parts = cut(free, here & both[id(free)] if by else here)
            if any(len({p for p in (piece_at(free, n, piece_of) for n in q) if p is not None}) > 1 for q in parts):
                out.add(k)
                break
    if out:
        log("%d doors, gates or barriers of the old mode cut the map into pieces, they are taken out: %s" % (len(out), ", ".join(sorted({of[k].get("targetname") or k for k in out})[:24])))
    return out


PLAYED_MIN = .8      # of the places where players of the old mode had something to do
RAMP, RAMP_MAX, RAMP_WAY = 17.0, 80.0, 90    # rise per cell of a new ramp, the most it may lie above the old floor, longest search
RAMP_THIN = 150      # a part with fewer old places than one per this many cells is a hill behind the map, no ramp leads there
LOW = 60.0           # a ramp may pass under this. The cell holds its highest step, so where the head is there is more room


def cell_box(x0, y0, x1, y1, z0, z1):
    """a box over these cells, 1 unit in: a face on the cell edge would fill the next cell too. It also stays inside the cells of map_import (OFF = 0)"""
    return [x0 * C + OFF + 1, y0 * C + OFF + 1, z0], [(x1 + 1) * C - 1, (y1 + 1) * C - 1, z1]


def ramps(g, spots, log=print, thin_out=RAMP_THIN, outside=()):
    """Steep stairs and ledges: Cryptids and players climbed them, zombies can not, so a map falls into decks no zombie leaves. Between the
    part with the most old places and each other part that has some, the easiest climb gets a ramp: every cell on it is raised until no step is
    higher than 17 (a player steps up 18). Only raised, never cut. It may also go over low clutter and under a beam at 60 (the head of a stair).
    -> (boxes on stairs that are never seen, boxes that are drawn as wood because the old floor lies more than 24 under them, the places under a low beam)"""
    ok, at, over = g.strict, g.at, {}
    if outside:                                                   # a floor that kills carries no ramp
        ok = {n for n in ok if not any(all(b[i] <= c <= b[i + 3] for i, c in enumerate(g.xyz(n))) for b in outside)}
    can = set(ok)

    def head(n, h):
        """the first thing above h, from 10 up"""
        o = g.occ.get(at[n][:2], ())
        i = bisect.bisect_right(o, h + 10)
        return o[i] if i < len(o) else 1e9
    for n in range(len(at)):
        if n not in ok:
            z = at[n][2]
            top = max([v for v in g.occ.get(at[n][:2], ()) if z + 10 < v <= z + 40], default=z)
            if head(n, top) - top >= LOW:
                over[n] = top
                can.add(n)

    def crest(n):
        """the highest surface of the old floor in this cell: a slope rises inside it"""
        h = high_of(n)
        return max([v for v in g.occ.get(at[n][:2], ()) if h <= v <= h + 10], default=h)
    high_of = lambda n: over.get(n, at[n][2])                    # noqa: E731
    marks = collections.Counter(n for n in (g.near(s[0], up=64, ok=ok) for s in spots) if n is not None)
    parts = g.level_parts(ok)
    of = {n: i for i, q in enumerate(parts) for n in q}
    worth = [sum(marks[n] for n in q) for q in parts]
    here = max(range(len(parts)), key=lambda i: (worth[i], len(parts[i])))
    main, lift, dead, thin, wood, low, won, count = set(parts[here]), {}, set(), {}, {}, set(), 0, 0
    goal = {i for i, q in enumerate(parts) if i != here and (worth[i] >= 3 or worth[i] and len(q) >= ZONE_SMALL) and worth[i] * thin_out >= len(q)}

    def ways(a):
        for b in g.walk[a] + g.climb[a] + g.fall[a]:
            if b in can and abs(high_of(b) - high_of(a)) <= MANTLE:
                yield b

    def onward(a, d):
        """the next place on the level in this direction, else to the side"""
        q = [b for b in g.walk[a] if b in ok]
        return next((b for e in (d, (d[1], d[0]), (-d[1], -d[0])) for b in q if (at[b][0] - at[a][0], at[b][1] - at[a][1]) == e), None)
    while goal - dead:
        cost, back, heap, end = {}, {}, [], None
        for a in main:
            for b in ways(a):
                if b not in main:
                    c = 1 + abs(high_of(b) - high_of(a)) / 8 + 4 * (b in over)
                    if c < cost.get(b, 1e9):
                        cost[b], back[b] = c, a
                        heapq.heappush(heap, (c, b))
        while heap:
            c, a = heapq.heappop(heap)
            if c > cost[a] or c > RAMP_WAY:
                continue
            if of.get(a) in goal and of[a] not in dead:
                end = a
                break
            for b in ways(a):
                q = c + 1 + abs(high_of(b) - high_of(a)) / 8 + 4 * (b in over)
                if b not in main and q < cost.get(b, 1e9):
                    cost[b], back[b] = q, a
                    heapq.heappush(heap, (q, b))
        if end is None:
            break
        path = [end]
        while path[-1] not in main:
            path.append(back[path[-1]])
        def raised():
            old = [max(high_of(n), lift.get(n, -1e9)) for n in path]
            new = list(old)
            for i in range(len(path) - 1):                        # as good as level, and still no zombie gets over: a rail or a sharp edge lies between. The step goes on top of it
                if path[i + 1] not in g.foot[path[i]] and abs(old[i] - old[i + 1]) <= RAMP:
                    h = max([v for n in path[i:i + 2] for v in g.occ.get(at[n][:2], ()) if v <= min(old[i:i + 2]) + 41], default=0)
                    new[i], new[i + 1] = max(new[i], h + 1), max(new[i + 1], h + 1)
            rise = [max(RAMP, abs(old[i] - old[i + 1])) if path[i + 1] in g.foot[path[i]] and path[i] in g.foot[path[i + 1]] else RAMP for i in range(len(path) - 1)]    # a stair zombies walk already stays
            for _k in range(3):
                for i in range(len(path) - 1):
                    new[i + 1] = max(new[i + 1], new[i] - rise[i])
                for i in range(len(path) - 2, -1, -1):
                    new[i] = max(new[i], new[i + 1] - rise[i])
                new = [max(h, crest(n) + 12) if h > o + 1 else o for n, o, h in zip(path, old, new)]       # lower, and the grid takes the old floor for the floor
            return old, new
        for _side in (0, 1):                                      # room for the foot of the ramp on both ends
            for _k in range(16):
                old, new = raised()
                if new[-1] <= old[-1]:
                    break
                a, b = path[-2], path[-1]
                n = onward(b, (at[b][0] - at[a][0], at[b][1] - at[a][1]))
                if n is None or n in path:
                    break
                path.append(n)
            path.reverse()
        old, new = raised()
        room = lambda n, h: head(n, h) >= h + LOW          # noqa: E731
        if max(h - at[n][2] for n, h in zip(path, new)) > RAMP_MAX or not all(room(n, h) for n, h in zip(path, new)) or new[0] > old[0] or new[-1] > old[-1]:
            dead.add(of[end])
            continue
        high = max(h - at[n][2] for n, h in zip(path, new)) > 24
        for i, n in enumerate(path):
            if new[i] <= at[n][2]:
                continue
            m = path[i - 1] if i else path[1]
            d = (at[n][0] - at[m][0], at[n][1] - at[m][1])
            side = [b for b in g.walk[n] if b in ok and b not in path and (at[b][0] - at[n][0], at[b][1] - at[n][1]) in ((d[1], d[0]), (-d[1], -d[0])) and at[b][2] < new[i] and room(b, new[i])]
            for b in [n] + side:                                  # three cells wide where there is room
                lift[b] = max(new[i], lift.get(b, -1e9))
                (wood if high else thin)[b] = lift[b]
        low.update((*at[n][:2], h) for n, h in zip(path, new) if head(n, h) < h + HEAD)
        main |= parts[of[end]] | set(path)
        goal.discard(of[end])
        won, count = won + worth[of[end]], count + 1
    if not lift:
        return [], [], low
    log("%d ramps: zombies can not climb, %d old places more are joined on foot (%d places raised, %d of them drawn as wooden steps)" % (count, won, len(lift), len(wood)))
    box = lambda q: [cell_box(*at[n][:2], *at[n][:2], at[n][2] - 16.0, h) for n, h in sorted(q.items())]          # noqa: E731
    return box({n: h for n, h in thin.items() if n not in wood}), box(wood), low


def fill_steps(g, boxes):
    """A step 9 to 24 over the old floor: the converter's walker still sees that floor inside the box as free, so it goes down such a step but not
    up again (30 of 36 test ramps, 12-23). A face 8 under the top hides the old floor. Only for the finished file: the grid here would take it
    for the floor. g = the grid without the boxes"""
    out = []
    for lo, hi in boxes:
        if any(hi[2] - 26 < z < hi[2] - 6 for z in g.occ.get(g.cell(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)), ())):
            out.append(([lo[0], lo[1], hi[2] - 16.0], [hi[0], hi[1], hi[2] - 8.0]))
    return out


def stand_brushes(doc, ents, gone=(), matrix=None, file_form=False):
    """moving parts (brushmodel_<n>) at the place of their entity. GrayWolf leaves them all at the zero point and the converter
    (bo3_own_map.place_brushes) moves them; map_port/mp_source.py has them at their place already. A walk test that takes the file as it is
    looks at the wrong map: the first real Ghosts map had its hive roots in one pile, PASS, and was cut in two after the converter.
    file_form=True: write them the way the converter wants them (it adds the place itself). gone: shapes whose entity was taken out"""
    import numpy as np
    from handoff_standard import euler_matrix
    by = {e["model"][1:]: e for e in ents if e.get("model", "").startswith("*")}
    for nd in doc["nodes"]:
        if "mesh" in nd and (nd.get("name") or "").split("/")[0] in gone:
            del nd["mesh"]
        m = re.match(r"brushmodel_(\d+)", nd.get("name") or "")
        if not m or "mesh" not in nd:
            continue
        o = num3(by.get(m[1], {}).get("origin"))
        if o is None:
            continue
        T, M = np.eye(4), matrix(nd)
        T[:3, :3] = euler_matrix(num3(by[m[1]].get("angles")) or (0, 0, 0))
        T[:3, 3] = o
        there = np.allclose(M, T, atol=.05)
        if there != file_form:
            continue                                             # it is right as it is
        M = np.linalg.inv(T) @ M if file_form else T @ M
        nd["matrix"] = [float(q) for q in M.T.reshape(-1)]
        for k in ("translation", "rotation", "scale"):
            nd.pop(k, None)


class Second:
    """the walker of the real-rooms converter (bo3_solid_map.grids + walk). That converter keeps only the floor this walker
    reaches, so nothing is planned where it disagrees with the grid above, and it judges the FINISHED .glb at the end"""

    def __init__(self, glb, lo, hi, doors=(), ents=(), gone=()):
        import bo3_solid_map as S
        import bo3_map_room_to_ff as R
        import numpy as np
        self.S, self.p, self.done, self.np = S, None, False, np
        self.lo = [math.floor((lo[0] - OFF) / C) * C + OFF, math.floor((lo[1] - OFF) / C) * C + OFF, math.floor((lo[2] - OFF_Z) / 8) * 8 + OFF_Z]
        self.hi = list(hi)
        mp = R.Map(glb)
        if doors:                                                # the finished file: the converter's own code puts the moving parts up
            import bo3_own_map as O
            with contextlib.redirect_stdout(io.StringIO()):
                O.place_brushes(mp, glb, {"doors": [{"brushes": ["*%d" % n for n in doors]}]}, R.matrix)
        else:
            stand_brushes(mp.j, ents, gone, R.matrix)
        self.fl, self.fu = S.grids(mp, self.lo, self.hi, skip=S.SKIP, log=lambda *a, **k: None)

    def cell(self, q):
        return int((q[0] - self.lo[0]) // C), int((q[1] - self.lo[1]) // C)

    def common(self, g):
        """the places of g.strict this walker accepts as well. Its steps between them become the level steps of g"""
        import numpy as np
        nz, H = self.fl.shape[2], 7
        c = np.concatenate([np.zeros((*self.fl.shape[:2], 1), np.int16), np.cumsum(self.fu, 2, dtype=np.int16)], 2)
        top, low = np.minimum(np.arange(nz) + H + 1, nz), np.minimum(np.arange(nz) + 3, nz)
        free = self.fl & (c[:, :, top] - c[:, :, low] <= 0)
        free[:, :, :-1] &= ~free[:, :, 1:]
        own = {}                                                 # floor of this walker -> the place of g that lies closest to it
        for n in sorted(g.strict):
            q = g.xyz(n)
            i, j = self.cell(q)
            k = int((q[2] - self.lo[2]) // 8)
            if 0 <= i < free.shape[0] and 0 <= j < free.shape[1] and 0 <= k < nz:
                ks = np.flatnonzero(free[i, j, max(0, k - 2):k + 4]) + max(0, k - 2)
                if len(ks):
                    v = min((abs(int(v) - k), int(v)) for v in ks)
                    own[i, j, v[1]] = min(own.get((i, j, v[1]), (99, n)), (v[0], n))
        at = {n: c for c, (_d, n) in own.items()}
        slot = {c: n for n, c in at.items()}
        for (i, j, k), n in list(slot.items()):                  # a stair or slope with two floors in one cell: the walker comes up over the lower one
            for d in (1, 2):
                if k >= d and free[i, j, k - d]:
                    x, y, z = g.at[n]
                    v = [z - 8 * d] + sorted(q for q in g.occ.get((x, y), ()) if z - 8 * d < q < z) + [z]
                    if max(p - q for q, p in zip(v, v[1:])) <= 8:          # solid all the way up. Air between them is a plate over a floor: no way up
                        slot.setdefault((i, j, k - d), n)
        S = list(slot)
        K, num, way = np.array(S, np.int64).reshape(-1, 3), {c: m for m, c in enumerate(S)}, [[] for _ in S]
        for dx, dy in N4:                                        # exactly the step of bo3_solid_map.walk: the nearest floor of the next cell, the lower one of two
            x, y, to = K[:, 0] + dx, K[:, 1] + dy, np.full(len(K), -1, np.int64)
            for d in (0, -1, 1, -2, 2, -3, 3):
                z = K[:, 2] + d
                w = np.flatnonzero((to < 0) & (x >= 0) & (x < free.shape[0]) & (y >= 0) & (y < free.shape[1]) & (z >= 0) & (z < nz))
                w = w[free[x[w], y[w], z[w]]]
                to[w] = z[w]
            for m, q in enumerate(zip(x.tolist(), y.tolist(), to.tolist())):
                if q in num:
                    way[m].append(num[q])
        # only steps between floors that go both ways: down a high step the walker takes the upper floor, on the way back the lower one of that
        # cell. One such step made 3,500 places of the first real map look joined that no zombie could come to
        ring = {}
        for r, q in enumerate(Grid.both_ways(types.SimpleNamespace(out=lambda m: way[m]), range(len(S)))):
            ring.update(dict.fromkeys(q, r))
        foot = [set() for _ in g.at]
        for m, c in enumerate(S):
            n = slot[c]
            for t in way[m]:
                b = slot[S[t]]
                if b in g.walk[n] and ring[num[at[n]]] == ring[num[at[b]]] == ring[m] == ring[t]:
                    foot[n].add(b)
                    foot[b].add(n)
        g.foot = [sorted(q) for q in foot]
        return set(at)

    def _fill(self, fl, fu, nodes):
        for n in nodes:
            q = self.p.g.xyz(n)
            i, j = self.cell(q)
            if 0 <= i < fl.shape[0] and 0 <= j < fl.shape[1]:
                a, b = int((q[2] - 16 - self.lo[2]) // 8), int((self.p.top[n] - self.lo[2]) // 8) + 1
                fl[i, j, max(0, a):max(0, b)], fu[i, j, max(0, a):max(0, b)] = False, True

    def reach(self, starts, opened, enough=200):
        """the places of my grid this walker comes to, with these doors bought. The finished file holds its barricades itself"""
        import bo3_own_map as O
        p, fl, fu = self.p, self.fl.copy(), self.fu.copy()
        shut = {n for d in p.doors if d["id"] not in opened for n in d["nodes"]}
        self._fill(fl, fu, shut if self.done else shut | (p.block - p.door_nodes()))
        O.fence(fl, fu, self.lo, {"props": [{"kind": "window", "pos": w["sill"], "yaw": w["yaw"]} for w in p.windows]})
        cols, got = collections.defaultdict(list), set()
        for n in starts:
            x, y, z = p.g.xyz(n)
            for dz in (2, 24, -24):
                try:
                    seen, _f = self.S.walk(fl, fu, self.lo, [x, y, z + dz])
                except (SystemExit, IndexError):
                    continue
                got |= seen
                break
            if len(got) > enough:
                break
        for i, j, k in got:
            cols[i, j].append(self.lo[2] + k * 8 + 4)
        return {n for n in p.zone for q in [p.g.xyz(n)] if any(abs(v - q[2]) < 28 for v in cols.get(self.cell(q), ()))}

    def bad_doors(self):
        """doors that do not lead this walker from one zone to the other"""
        p, out = self.p, []
        for d in p.doors:
            a, b = d["zones"]
            near = sorted(p.main[a], key=lambda n: (abs(math.dist(p.g.xyz(n), d["pos"]) - 128), n))[:40:5]
            got = self.reach(near, {d["id"]}, min(200, len(p.main[a]) // 2))
            if len(got & p.main[b]) < .8 * len(p.main[b]) or len(got & p.main[a]) < .8 * len(p.main[a]):
                out.append(d)
        return out

    def strays(self):
        """[(mins, maxs)]: with every door shut, boxes on floor only this walker knows (a corner beside a tree, the slope of a ramp) that leads
        from one zone into another. The barricades stand only on places both walkers know, so nothing closed these"""
        p, g, C2, out = self.p, self.p.g, 28, []
        fl, fu, H = self.fl.copy(), self.fu.copy(), 7
        self._fill(fl, fu, p.block)
        nz = fl.shape[2]
        c = self.np.concatenate([self.np.zeros((*fl.shape[:2], 1), self.np.int16), self.np.cumsum(fu, 2, dtype=self.np.int16)], 2)
        free = fl & (c[:, :, self.np.minimum(self.np.arange(nz) + H + 1, nz)] - c[:, :, self.np.minimum(self.np.arange(nz) + 3, nz)] <= 0)
        free[:, :, :-1] &= ~free[:, :, 1:]
        own, at = collections.defaultdict(list), lambda k: self.lo[2] + k * 8 + 4
        for n in p.zone:
            if n not in p.block:
                own[self.cell(g.xyz(n))].append((g.at[n][2], p.zone[n]))
        zone = lambda q: next((z for h, z in own.get(q[:2], ()) if abs(h - at(q[2])) < C2), None)

        def onward(q):
            i, j, k = q
            for dx, dy in N4:
                x, y = i + dx, j + dy
                if 0 <= x < free.shape[0] and 0 <= y < free.shape[1]:
                    ks = self.np.flatnonzero(free[x, y, max(0, k - 3):k + 4]) + max(0, k - 3)
                    if len(ks):
                        yield x, y, int(ks[self.np.argmin(abs(ks - k))])
        shut, seen = set(), set()
        for x, y in sorted(own):
            for h, z in own[x, y]:
                k = int((h - self.lo[2]) // 8)
                if not 0 <= x < free.shape[0] or not 0 <= y < free.shape[1]:
                    continue
                for q in ((x, y, int(v) + max(0, k - 3)) for v in self.np.flatnonzero(free[x, y, max(0, k - 3):k + 4])):
                    for s in onward(q):
                        if s in seen or zone(s) is not None:
                            continue
                        lump, todo, touch = {s}, [s], collections.defaultdict(set)      # floor no zone has, in one piece
                        while todo:
                            a = todo.pop()
                            for b in onward(a):
                                w = zone(b)
                                if w is not None:
                                    touch[w].add(a)
                                elif b not in lump:
                                    lump.add(b)
                                    todo.append(b)
                        seen |= lump
                        touch[z].add(s)
                        if len(touch) > 1:                       # shut toward every zone but the one it touches most
                            most = max(touch, key=lambda w: (len(touch[w]), -w))
                            shut |= {a for w, m in touch.items() if w != most for a in m}
        for i, j, k in sorted(shut):
            z = max([at(k)] + [h for x in (-1, 0, 1) for y in (-1, 0, 1) for h, _z in own.get((i + x, j + y), ()) if abs(h - at(k)) < MANTLE])
            x, y = self.lo[0] + i * C, self.lo[1] + j * C
            out.append(([x + 1, y + 1, at(k) - 16.0], [x + C - 1, y + C - 1, z + WALL_H]))
        return out

    def rows(self, r, order):
        p, bad = self.p, []
        opened, have, early = set(), {0}, set()
        for step in [None] + order:
            if step:
                opened.add(step["door"])
                have |= {int(z.split("_")[1]) for z in step["opens"] if z != "start_zone"}
            got = self.reach(r["starts"], opened)
            for z in range(p.nz):
                m = p.main[z]
                part = len(got & m) / max(1, len(m))
                if part > .02 and z not in have or part < .9 and z in have:
                    bad.append("%s %d%% with %d doors bought" % (p.zname(z), round(100 * part), len(opened)))
            early |= {(q["node"], q["zone"], len(opened)) for q in r["spawners"] + r["items"] if q["zone"] not in have and q["node"] in got}
        things = [i for i in r["items"] if i["node"] not in got]
        dead = [q for q in r["spawners"] if q["node"] not in got]
        return [{"check": "second walker: doors", "ok": not bad, "found": "each door opens its zone and nothing else" if not bad else "; ".join(bad[:6])},
                {"check": "second walker: nothing too early", "ok": not early, "found": "no thing or spawner of a closed zone is reached" if not early else "; ".join("%s at %d %d %d with %d doors" % (
                    p.zname(z), *p.g.xyz(n), k) for n, z, k in sorted(early)[:6])},
                {"check": "second walker: things", "ok": not things and not dead, "found": "%d of %d things and %d of %d spawners reached" % (
                    len(r["items"]) - len(things), len(r["items"]), len(r["spawners"]) - len(dead), len(r["spawners"]))}]


class Fine:
    """The two walkers know cells of 32 units. A rail through a doorway, a box beside it or a step of 24 is smaller than that: a player
    gets through or jumps, a zombie stands there. Here every bought doorway is measured again on cells of 2 units with the rules of the
    walkable net (bw_port/navmesh.py): width of the narrowest place, None = nobody walks through"""
    NEED = 32.0                                                  # a zombie is 30 wide

    def __init__(self, meshes, log=print, spots=()):
        """spots: places of the old mode. Only the floor round them is looked at: a map can stand on a sea of a million cells"""
        self.log, p = log, [s[0] for s in spots]
        self.area = ([min(q[i] for q in p) - (512, 512, 256)[i] for i in range(3)], [max(q[i] for q in p) + 512 for i in range(3)]) if len(p) >= 8 else None
        import numpy as np
        from bw_port import navmesh
        self.N = navmesh
        T = [np.asarray(m.v, float)[np.asarray(m.f, np.int64)] for m in meshes if len(m.f)]
        self.T = np.concatenate(T) if T else np.zeros((0, 3, 3))
        self.T = self.T[np.isfinite(self.T).all((1, 2))]
        self.lo, self.hi, self.known, self.raw = self.T.min(1), self.T.max(1), {}, None

    def pack(self):
        """solid pieces of a column that touch become one"""
        import numpy as np
        c, f, t, ok = self.N.merge(self.raw)
        low = np.where(np.r_[False, c[1:] == c[:-1]], np.r_[0, t[:-1]], f - 1) if len(c) else f
        self.raw = [(c, low.astype(np.float32), f.astype(np.float32), ok)]

    def tie(self, g, boxes=()):
        """takes the level steps (g.foot) away that no zombie makes. The fine floor of the whole map, a body's width away from walls, is cut along
        the cells of g; the biggest patch of floor in a cell is its place. A step of g stays if the two patches touch, or a small patch
        between them does it. A place too narrow to stand on is reached from one side only, so no way leads through it"""
        import numpy as np
        N, A, near = self.N, self.N.AGENT, sorted(g.strict)
        if self.area:                                            # further out no step counts
            near = [n for n in near if all(a <= v <= b for a, v, b in zip(self.area[0], g.xyz(n), self.area[1]))]
        if not near:
            return
        q = np.array([g.xyz(n) for n in near])
        if self.raw is None:
            lo, hi = q.min(0) - 96, q.max(0) + 96
            self.grid = N.Grid(lo, hi, 4.0)
            pick = np.flatnonzero(((self.hi > lo - [0, 0, 200]) & (self.lo < hi + [0, 0, 200])).all(1))
            self.raw = []
            for a in range(0, len(pick), 100000):
                H, hb = self.slabs(None, None, pick[a:a + 100000])
                rows = [r for r in N.columns(np.zeros((0, 6)), H, hb, self.grid, A["slope"]) if len(r[0])]
                if rows:
                    k = [np.concatenate([r[i] for r in rows]) for i in range(4)]
                    self.raw.append(k)
                if len(self.raw) > 8:                            # joined on the way: the pieces of a big map do not fit into memory
                    self.pack()
            self.pack()
        G = self.grid
        more = [r for r in N.columns(np.array([[*a, *b] for a, b in boxes], float), [], np.zeros((0, 6)), G, A["slope"])] if len(boxes) else []
        c, f, t, ok = N.merge(self.raw + more)
        ok = N.kerbs(c, f, t, ok, G, A["climb"], A["height"])
        k = np.flatnonzero(ok & (t - f >= A["height"]))
        c, f, t = c[k], f[k], t[k]
        con = N.joined(c, f, t, G, A["climb"], A["height"])
        bad = np.any([m < 0 for m in con], 0)
        for m in range(1, max(1, int(A["radius"] / G.cell + .3))):
            bad = N.shrink(con, bad, m)
        con = N.without(con, ~bad)
        x, y = G.xy(c)
        cell = (np.floor((x - OFF) / C).astype(np.int64) + (1 << 20)) * (1 << 21) + np.floor((y - OFF) / C).astype(np.int64) + (1 << 20)
        patch = np.unique(N.groups(con, cell), return_inverse=True)[1].reshape(-1)
        size = np.bincount(patch[~bad], minlength=patch.max() + 1 if len(patch) else 1)
        order = np.argsort(cell, kind="stable")
        c1 = cell[order]
        main = {}
        for n in near:
            i, j, z = g.at[n]
            w = (i + (1 << 20)) * (1 << 21) + j + (1 << 20)
            m = order[np.searchsorted(c1, w):np.searchsorted(c1, w, "right")]
            m = m[~bad[m] & (np.abs(f[m] - z) <= STEP)]
            if len(m):
                u, many = np.unique(patch[m], return_counts=True)
                main[n] = int(u[np.lexsort((u, -many))[0]])
        edges = {(int(a), int(b)) for m in con[:2] for w in [np.flatnonzero(m >= 0)] for a, b in np.unique(np.c_[patch[w], patch[m[w]]], axis=0) if a != b}
        big, up = set(main.values()), {}

        def top(a):
            while up.get(a, a) != a:
                a = up[a]
            return a
        touch = collections.defaultdict(set)
        for a, b in edges:
            if a not in big and b not in big:
                up[top(a)] = top(b)
        for a, b in edges:
            if a in big and b in big:
                touch[a].add(b)
                touch[b].add(a)
            elif a in big or b in big:
                a, b = (a, b) if a in big else (b, a)
                touch[a].add(-1 - top(b))
        was, foot = sum(map(len, g.foot)), [[] for _ in g.at]
        for n in main:
            for m in g.foot[n]:
                if m in main and (main[n] == main[m] or main[m] in touch[main[n]] or {k for k in touch[main[n]] if k < 0} & touch[main[m]]):
                    foot[n].append(m)
        for n in near:
            if n not in main:                                    # beside a wall, a post: they reach him from the next cell
                m = min((m for m in g.foot[n] if m in main), key=lambda m: (abs(g.at[m][2] - g.at[n][2]), m), default=None)
                if m is not None:
                    foot[n].append(m)
                    foot[m].append(n)
        g.foot = [sorted(set(q)) for q in foot]
        self.log("fine floor: %d of %d level steps are steps of a zombie; %d places are too narrow to walk through" % (sum(map(len, g.foot)), was, len(near) - len(main)))

    def leads(self, st, boxes):
        """st = steps of a new way [(i, j, height, is it new)]: the first one nobody comes to from the one before it, None = the way is good. Only the
        floor round the way is looked at. Two old places in a row were looked at by tie() already"""
        import numpy as np
        N, A, G = self.N, self.N.AGENT, self.grid
        (c, low, f, ok), r = self.raw[0], 2
        i, j = [q[0] for q in st], [q[1] for q in st]
        a = G.col([(min(i) - r) * C + OFF + 2], [(min(j) - r) * C + OFF + 2])[0]
        b = G.col([(max(i) + r + 1) * C + OFF - 2], [(max(j) + r + 1) * C + OFF - 2])[0]
        if a < 0 or b < 0:
            return None                                          # at the rim of the map: tie() has the last word
        x, w = (a % G.w, b % G.w), slice(*np.searchsorted(c, [a, b + 1]))
        q = np.flatnonzero((c[w] % G.w >= x[0]) & (c[w] % G.w <= x[1])) + w.start
        more = N.columns(np.array([[*p, *u] for p, u in boxes], float), [], np.zeros((0, 6)), G, A["slope"])
        c, f, t, ok = N.merge([(c[q], low[q], f[q], ok[q])] + [tuple(v[m] for v in row) for row in more for m in [(row[0] % G.w >= x[0]) & (row[0] % G.w <= x[1]) & (row[0] >= a) & (row[0] <= b)]])
        ok = N.kerbs(c, f, t, ok, G, A["climb"], A["height"])
        k = np.flatnonzero(ok & (t - f >= A["height"]))
        c, f, t = c[k], f[k], t[k]
        con = N.joined(c, f, t, G, A["climb"], A["height"])
        bad = np.any([m < 0 for m in con], 0)
        for m in range(1, max(1, int(A["radius"] / G.cell + .3))):
            bad = N.shrink(con, bad, m)
        con = N.without(con, ~bad)
        px, py = G.xy(c)
        ci, cj = np.floor((px - OFF) / C).astype(int), np.floor((py - OFF) / C).astype(int)
        patch, whole, here = N.groups(con, ci * 100003 + cj), N.groups(con), None
        for n, (i, j, h, new) in enumerate(st):
            m = np.flatnonzero((ci == i) & (cj == j) & ~bad & (np.abs(f - h) <= (4 if new else STEP)))
            if new:
                got = set(whole[m].tolist())
            else:
                u, many = np.unique(patch[m], return_counts=True)
                got = {int(whole[u[np.lexsort((u, -many))[0]]])} if len(m) else set()
            if here is None or n and not new and not st[n - 1][3]:
                here = got
            elif not here & got:
                return n
            else:
                here = here & got
        return None

    def slabs(self, lo, hi, pick=None):
        """the faces that touch this box as bodies 1 unit thick: rows nx, ny, nz, d -> (rows, axis boxes)"""
        import numpy as np
        T = self.T[((self.hi > lo) & (self.lo < hi)).all(1) if pick is None else pick]
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        size = np.linalg.norm(n, axis=1)
        T, n = T[size > 1e-6], n[size > 1e-6] / size[size > 1e-6, None]
        rows = [np.c_[s * n, (s * n * T[:, 0]).sum(1) + .5] for s in (1, -1)]
        for i in range(3):
            e = np.cross(T[:, (i + 1) % 3] - T[:, i], n)
            size = np.linalg.norm(e, axis=1)
            e = e * np.where(((T[:, (i + 2) % 3] - T[:, i]) * e).sum(1) > 0, -1, 1)[:, None] / np.maximum(size, 1e-9)[:, None]
            rows.append(np.c_[e, (e * T[:, i]).sum(1) + .01])
        t = np.array([.01, .01, .5])
        return np.stack(rows, 1), np.c_[T.min(1) - t, T.max(1) + t]

    def width(self, p, d):
        import numpy as np
        q = sorted(boxes_of(p, d["nodes"]))
        clip = [min(a[i] for a, _b in q) for i in range(3)] + [max(b[i] for _a, b in q) for i in range(3)]
        near = [n for n in p.block - p.door_nodes() if all(clip[i] - 240 < p.g.xyz(n)[i] < clip[i + 3] + 240 for i in range(3))]
        bars = [[*a, *b] for a, b in boxes_of(p, near)]
        key = str((clip, sorted(bars)))
        if key not in self.known:
            H, hb = self.slabs(np.array(clip[:3]) - 200, np.array(clip[3:]) + 200)
            net = types.SimpleNamespace(boxes=np.array(bars, float).reshape(-1, 6), hulls=H, hb=hb, agent=self.N.AGENT)
            self.known[key] = self.N.clearance(net, clip)
        return self.known[key]

    def narrow(self, p):
        return [d for d in p.doors if (self.width(p, d) or 0) < self.NEED]


def grid_marks(key, ents):
    """The converter starts its grid 700 units outside the outermost thing in use, wherever that is. Half a cell of shift closes a narrow way.
    Three empty points move that start onto the grid the doors were planned on"""
    import bo3_own_map as O
    pts, s = O.W.used_points(ents), O.read(key, ents)["start"]
    near = pts[((pts - s)[:, :2] ** 2).sum(1) ** .5 < O.reach(ents)]
    out = []
    for i, (cell, pad, off) in enumerate(((C, 700, OFF), (C, 700, OFF), (8, 350, OFF_Z))):
        at = list(s)
        at[i] = math.floor((near[:, i].min() - pad - off) / cell) * cell + pad + off
        out.append({"classname": "script_struct", "targetname": "bw_grid_player_volume_%s" % "xyz"[i], "origin": "%g %g %g" % tuple(at), "_new": True})
    return out


def converter_row(glb, key):
    """the finished files through the converter's own code only (bo3_own_map: read, place_brushes, fence, walk): does the player come to every thing?
    Nothing of this module's grid is used, so a mistake here can not hide itself"""
    import numpy as np
    import bo3_own_map as O
    import bo3_map_room_to_ff as R
    S, what = O.S, "converter's own walk reaches everything"
    try:
        ents = O.W.entities(os.path.splitext(glb)[0] + ".map_ents")
        r = O.read(key, ents)
        pts, s = O.W.used_points(ents), r["start"]
        near = pts[((pts - s)[:, :2] ** 2).sum(1) ** .5 < O.reach(ents)]
        box = [round(float(v)) for v in (*(near.min(0) - (700, 700, 350)), *(near.max(0) + (700, 700, 700)))]
        mp = R.Map(glb)
        with contextlib.redirect_stdout(io.StringIO()):
            O.place_brushes(mp, glb, r, R.matrix)
        lo = np.array(box[:3], float)
        fl, fu = S.grids(mp, lo, box[3:], skip=S.SKIP + O.UNSEEN[:1] + O.moving(r), log=lambda *a, **k: None)
        O.fence(fl, fu, lo, r)
        seen, _f = S.walk(fl, fu, lo, [s[0], s[1], s[2] + 2])
    except (SystemExit, OSError, LookupError, ValueError) as e:
        return {"check": what, "ok": False, "found": "it stopped: %s" % str(e)[:160]}
    cols = collections.defaultdict(list)
    for i, j, k in seen:
        cols[i, j].append(lo[2] + k * 8)
    far = []
    things = r["props"] + ([dict(r["power"], kind="power")] if r["power"] else [])
    for q in things:
        i, j = (int((q["pos"][a] - lo[a]) // C) for a in (0, 1))
        if not any(abs(z - q["pos"][2]) < 100 for a in range(-2, 3) for b in range(-2, 3) for z in cols.get((i + a, j + b), ())):
            far.append("%s at %d %d %d" % (q["kind"], *q["pos"]))
    return {"check": what, "ok": not far and bool(things), "found": "%d of %d things, %d places from the start%s" % (len(things) - len(far), len(things), len(seen), "; not: " + ", ".join(far[:8]) if far else "")}


def used_row(p, spots):
    """how much of the old play area is in the new one. A map that falls into parts passes every other row in its biggest part"""
    rows = [s for s in spots if p.g.near(s[0], up=64) is not None]
    used = sum(p.g.near(s[0], up=64, ok=p.zone) is not None for s in rows)
    part = used / max(1, len(rows))
    return {"check": "the whole map is used", "ok": part >= USED_MIN if len(rows) >= 8 else None, "found": "%d of %d places where the old mode put players, enemies or AI paths are in the play area (%.0f%%, at least %.0f%%)" % (
        used, len(rows), 100 * part, 100 * USED_MIN)}


def tour(p, r):
    """the walk test. Every row: (name, ok, what was measured). ok None = a note, not a fault"""
    g, zone, rows = p.g, p.zone, []
    shut = p.block
    openw = (p.block - p.door_nodes()) | p.shut

    def row(name, ok, text):
        rows.append({"check": name, "ok": ok, "found": text})
    row("starts", len(r["starts"]) >= 4 and all(zone.get(n) == 0 and n not in shut for n in r["starts"]), "%d player starts on the floor of the start zone" % len(r["starts"]))
    bad = [q for q in p.leaks(shut) if q[1] >= 0]
    row("closed doors hold", not bad, "%d ways around a closed door (walking, climbing 64, dropping 256, standing on barricades)" % len(bad))
    seen, _t = p.around_boxes(r["starts"], openw)
    gone = set()
    p.around_boxes(list(seen), openw, gone)
    row("nobody leaves the map", not gone, "%d places outside the play area can be reached (walking, climbing 64, dropping 256, standing on barricades), all doors open%s" % (
        len(gone), "; the first at " + ", ".join("%d %d %d" % g.xyz(n) for n in sorted(gone)[:4]) if gone else ""))
    zones = {zone[n] for n in seen if n in zone}
    miss = [p.zname(z) for z in range(p.nz) if z not in zones]
    row("all doors open", not miss, "%d of %d zones reached%s" % (len(zones), p.nz, "; not: " + ", ".join(miss) if miss else ""))
    legal = {n for n in zone if n not in openw and n in g.strict}
    on_foot = g.flood(r["starts"], legal, walk=True)
    miss = [p.zname(z) for z in range(p.nz) if len(on_foot & p.main[z]) < .9 * len(p.main[z])]
    row("every zone on foot", not miss, "%d of %d zones are joined through their doors without climbing%s" % (p.nz - len(miss), p.nz, "; not: " + ", ".join(miss) if miss else ""))
    lost = len(legal - seen)
    row("no cut-off floor", lost <= .05 * len(legal), "%.1f%% of the play area cannot be reached once every door is open" % (100 * lost / max(1, len(legal))))
    gaps = [d["id"] for d in p.doors if d["width"] < 64]
    row("door gaps", not gaps, "%d doors, narrowest %d units%s" % (len(p.doors), min((d["width"] for d in p.doors), default=0), "; under 64: " + ", ".join(gaps) if gaps else ""))
    # one door at a time: money must always lead somewhere
    order, opened, done = [], set(), {0}
    while True:
        d = next((d for d in sorted(p.doors, key=lambda d: d["cost"]) if d["id"] not in opened and (d["zones"][0] in done) != (d["zones"][1] in done)), None)
        if d is None:
            break
        opened.add(d["id"])
        s2, _t = p.around_boxes(r["starts"], (p.block - {n for q in p.doors if q["id"] in opened for n in q["nodes"]}) | p.shut)
        new = {zone[n] for n in s2 if n in zone} - done
        order.append({"door": d["id"], "cost": d["cost"], "opens": [p.zname(z) for z in sorted(new)]})
        if not new:
            break
        done |= new
    row("doors one by one", len(done) == p.nz and all(o["opens"] for o in order), "%d zones opened by %d purchases, %d points" % (len(done) - 1, len(order), sum(o["cost"] for o in order)))
    far = [i for i in r["items"] if i["node"] not in on_foot]
    kinds = collections.Counter(i["kind"] for i in r["items"])
    need = [k for k in ("power", "pap", "box", "perk", "wallbuy") if not kinds[k]]
    row("things can be used", not far and not need, "%d placed, %d out of reach%s" % (len(r["items"]), len(far), "; missing: " + ", ".join(need) if need else ""))
    block = [i for i in r["items"] if i["node"] in shut or i["node"] in p.shut]
    row("nothing stands in a doorway", not block, "%d in a door, barricade or window" % len(block))
    few, dead, longest, hidden, total = [], [], 0, set(), 0
    used = g.flood(r["starts"], legal)                 # where a player really gets to, climbing included
    for z in range(p.nz):
        ok = {n for n in zone if zone[n] == z and n not in shut and n not in p.shut and n in g.strict}
        mine = [s["node"] for s in r["spawners"] if s["zone"] == z]
        if len(mine) < SPAWN_MIN:
            few.append(p.zname(z))
        dead += [n for n in mine if n not in ok]
        d = walk_dist(g, [n for n in mine if n in ok], ok)
        longest = max(longest, max(d.values(), default=0) * C)
        hidden |= (ok & used) - set(d)
        total += len(ok & used)
    row("spawners per zone", not few and not dead, "%d spawners, at least %d in every zone%s" % (len(r["spawners"]), SPAWN_MIN, "; too few: " + ", ".join(few) if few else ""))
    beside = collections.defaultdict(list)                 # a zombie next to a crate hits who stands on it; high above him it does not
    for n in (legal & used) - hidden:
        beside[g.at[n][:2]].append(g.at[n][2])
    camp = {n for n in hidden for i, j, z in [g.at[n]] if not any(abs(z - v) <= MANTLE for x in range(-2, 3) for y in range(-2, 3) for v in beside.get((i + x, j + y), ()))}
    row("zombies reach the floor", longest <= SPAWN_WALK and len(camp) <= .05 * total, "longest walk from a spawner %d units (limit %d); %.1f%% of the floor is out of their reach (limit 5%%)" % (
        longest, SPAWN_WALK, 100 * len(camp) / max(1, total)))
    left, spots = set(camp), []
    while left:
        q = g.flood([min(left)], left)
        left -= q
        spots.append((len(q), g.xyz(min(q, key=lambda n: (-p.clear[n], n)))))
    spots = [q for q in sorted(spots, key=lambda q: (-q[0], q[1])) if q[0] >= 4][:8]
    row("ledges", None, "%.1f%% of the floor only by climbing%s" % (100 * len(hidden) / max(1, total),
        "; safe from zombies, close them or add a riser: " + ", ".join("%d %d %d" % tuple(q) for _c, q in spots) if spots else ""))
    ways = len(legal & on_foot) / max(1, len(legal))
    row("level ways", None, "%.0f%% of the floor is joined without climbing" % (100 * ways))
    lanes = p._runs({a for a in zone for b in g.climb[a] if b in zone and a not in shut and b not in shut})
    row("mantle lanes", None, "%d ledges to climb inside zones; zombies need a traversal there or walk around" % len(lanes))
    lines = sight(p)
    row("long views", None, "longest free line %d units, half of the floor sees over %d; %d places see further than %d" % (lines[0], lines[1], lines[2], SIGHT))
    return {"result": "PASS" if all(q["ok"] is not False for q in rows) else "FAIL", "scope": "offline walk grid; not tested in BO7", "rows": rows, "buy_order": order, "warnings": p.warn}


def sight(p, every=9):
    g, far = p.g, []
    nodes = [n for n in sorted(p.zone) if n not in p.block][::every]
    for n in nodes:
        i, j, z = g.at[n]
        best = 0
        for dx, dy in N4 + ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            k = 0
            while k < 200:
                q = (i + (k + 1) * dx, j + (k + 1) * dy)
                if any(z + 44 < v < z + 76 for v in g.occ.get(q, ())) or q not in g.occ:
                    break
                k += 1
            best = max(best, k * C * math.hypot(dx, dy))
        far.append(best)
    far.sort()
    return (far[-1], far[len(far) // 2], sum(v > SIGHT for v in far)) if far else (0, 0, 0)


# ============================================================================================== files
def boxes_of(p, nodes):
    """the blocked places as few boxes as possible: [(mins, maxs)]"""
    import map_import as MI
    by = collections.defaultdict(set)
    for n in nodes:
        i, j, z = p.g.at[n]
        by[round(z / 16) * 16, round(p.top[n] - z)].add((i, j))
    out = []
    for (z, h), cells in sorted(by.items()):
        for x0, y0, x1, y1 in MI.rects(cells):
            out.append(cell_box(x0, y0, x1, y1, z - 16.0, z + h))
    return out


def box_mesh(IS, name, boxes, kind="world"):
    v, f = [], []
    for lo, hi in boxes:
        o = len(v)
        v += [(x, y, z) for z in (lo[2], hi[2]) for x, y in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        for a, b, c, d in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            f += [(o + a, o + b, o + c), (o + a, o + c, o + d)]
    return IS.Mesh(name, v, f, kind)


def look_out(p, turns=16, far=48):
    """the way the players face at the start: where the floor of their own zone goes on longest, not a wall that was built later"""
    g, long = p.g, []
    for k in range(turns):
        x, y, z = g.xyz(p.start)
        n = 0
        for n in range(1, far):
            q = g.near((x + n * C * math.cos(2 * math.pi * k / turns), y + n * C * math.sin(2 * math.pi * k / turns), z), reach=0, up=40)
            if q is None or p.zone.get(q) != 0 or q in p.block:
                break
            z = g.at[q][2]
        long.append(n)
    best = max(range(turns), key=lambda k: (2 * long[k] + long[k - 1] + long[(k + 1) % turns], -k))
    return round(best * 360.0 / turns, 1)


def fence_mesh(IS, p, nodes, high=44.0):
    """a low picket fence along the closed borders. What stops people is the box round it, up to its full height, and nobody sees that one: a map
    full of brown slabs hides itself. The name says that one walks through it, so the fence is no shape of its own in the collision"""
    import numpy as np
    at = {n: p.g.at[n] for n in nodes}
    by = collections.defaultdict(list)
    for n, (i, j, _z) in at.items():
        by[i, j].append(n)

    def round_(n):
        i, j, z = at[n]
        return [m for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y for m in by.get((i + x, j + y), ()) if m in left and abs(at[m][2] - z) <= 40]
    left = set(at)
    for _k in range(12):                                         # a border two or three places wide becomes one line, a corner becomes a slant
        gone = 0
        for n in sorted(at, key=lambda n: (at[n][0] + at[n][1], n)):
            if n not in left:
                continue
            q = round_(n)
            if len(q) < 2 or len(q) > 6:
                continue
            seen, todo = {q[0]}, [q[0]]
            while todo:
                a = todo.pop()
                for b in q:
                    if b not in seen and max(abs(at[a][0] - at[b][0]), abs(at[a][1] - at[b][1])) == 1 and abs(at[a][2] - at[b][2]) <= 40:
                        seen.add(b)
                        todo.append(b)
            if len(seen) == len(q):
                left.discard(n)
                gone += 1
        if not gone:
            break
    pairs = {tuple(sorted((n, m))) for n in left for m in round_(n)}
    side = {(a, b) for a, b in pairs if at[a][0] == at[b][0] or at[a][1] == at[b][1]}
    joined = lambda a, b: (min(a, b), max(a, b)) in side
    lines = sorted(side | {(a, b) for a, b in pairs - side if not any(joined(a, m) and joined(b, m) for m in round_(a))})
    pos = lambda n: np.array(p.g.xyz(n))
    alone = left - {n for q in lines for n in q}
    runs = [(pos(a), pos(b)) for a, b in lines] + [(pos(n) - (14, 0, 0), pos(n) + (14, 0, 0)) for n in sorted(alone)]
    v, f = [], []

    def face(*q):
        o = len(v)
        v.extend(tuple(map(float, c)) for c in q)
        f.extend((o, o + k, o + k + 1) for k in range(1, len(q) - 1))
    up = np.array((0, 0, 1.0))
    for a, b in runs:
        flat = (b - a) * (1, 1, 0)
        long = np.linalg.norm(flat)
        d, n = flat / long, np.array((-flat[1], flat[0], 0)) / long
        most = max(1, round(long / 8))
        for k in range(most):                                    # the pickets, pointed
            c = a + (b - a) * (k + .5) / most
            for s in (1, -1):
                q = [c + d * x + n * s + up * z for x, z in ((-2.8, -10), (2.8, -10), (2.8, high - 5), (0, high), (-2.8, high - 5))]
                face(*(q if s < 0 else q[::-1]))
        for z in (12, 30):                                       # the rails behind them
            for s in (1.4, 2.6):
                q = [a + n * s + up * z, b + n * s + up * z, b + n * s + up * (z + 4), a + n * s + up * (z + 4)]
                face(*(q if s < 2 else q[::-1]))
            face(a + n * 1.4 + up * (z + 4), b + n * 1.4 + up * (z + 4), b + n * 2.6 + up * (z + 4), a + n * 2.6 + up * (z + 4))
    return IS.Mesh(FENCE, v, f, "world")


def planks(size=256, tone=(150, 104, 62)):
    """a picture of upright boards, made here: 4 boards on 128 units"""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(12)
    y, x = np.mgrid[0:size, 0:size] / size
    k = np.floor(x * 4).astype(int)
    u = x * 4 - k
    shade = rng.uniform(.84, 1.1, 4)[k]
    for n, w in ((9, .07), (23, .05), (47, .03)):                # the grain runs upwards and closes at the edge of the picture
        shade = shade + w * np.sin(2 * np.pi * (n * u + rng.uniform(0, 1, 4)[k] + .35 * np.sin(2 * np.pi * (y + rng.uniform(0, 1, 4)[k]))))
    shade = shade * np.clip(np.minimum(u, 1 - u) / .035, .35, 1)
    for at in (.2, .8):                                          # nails
        shade = np.where(np.hypot((u - .5) / 4, (y - at)) < .006, .3, shade)
    return Image.fromarray(np.clip(np.array(tone) * shade[..., None], 0, 255).astype(np.uint8), "RGB")


def door_brushes(p, first):
    """every door gets the next free *number. -> {number: boxes}"""
    out = {}
    for no, d in enumerate(p.doors, first):
        bx = out[no] = boxes_of(p, d["nodes"])
        d["brush"], d["center"] = no, [sum(b[0][i] + b[1][i] for b in bx) / 2 / len(bx) for i in range(3)]
    return out


def scaffold(p, r):
    """the Zombies entities, in the words of a BO3 map"""
    v = lambda q: " ".join("%g" % round(c, 2) for c in q)
    out = []
    for n in r["starts"]:
        q = p.g.xyz(n)
        out.append({"classname": "script_struct", "targetname": "initial_spawn_points", "script_noteworthy": "initial_spawn", "origin": v([q[0], q[1], q[2] + 2]),
                    "angles": "0 %g 0" % p.start_yaw})
    for z in range(p.nz):
        ns = [p.g.at[n] for n in p.zone if p.zone[n] == z]
        lo, hi = [min(q[i] for q in ns) for i in range(3)], [max(q[i] for q in ns) for i in range(3)]
        lo, hi = [lo[0] * C + OFF, lo[1] * C + OFF, lo[2] - 16], [(hi[0] + 1) * C + OFF, (hi[1] + 1) * C + OFF, hi[2] + 128]
        near = sorted(p.zname(q) for d in p.doors if z in d["zones"] for q in d["zones"] if q != z)
        out.append({"classname": "info_volume", "targetname": p.zname(z), "script_noteworthy": "player_volume", "origin": v([(a + b) / 2 for a, b in zip(lo, hi)]),
                    "mins": v(lo), "maxs": v(hi), "bw_adjacent": " ".join(sorted(set(near))), "bw_depth": str(p.depth.get(z, 0))})
    for d in p.doors:
        c, no = d["center"], d["brush"]
        out.append({"classname": "trigger_use_touch", "targetname": "zombie_" + d["kind"], "target": d["id"], "zombie_cost": str(d["cost"]), "script_flag": d["flag"],
                    "origin": v([c[0], c[1], d["pos"][2] + 48]), "angles": "0 %d 0" % (90 if d["along"] == "x" else 0), "bw_width": str(d["width"])})
        out.append({"classname": "script_brushmodel", "targetname": d["id"], "model": "*%d" % no, "origin": v([c[0], c[1], d["pos"][2] + 48]), "spawnflags": "1"})
    for w in r["windows"]:
        out.append({"classname": "zbarrier_zm_wallbarrier", "targetname": "bw_window", "origin": v(w["sill"][:2] + [w["pos"][2]]), "angles": "0 %g 0" % w["yaw"]})
        out.append({"classname": "script_struct", "targetname": "exterior_goal", "origin": v(p.g.xyz(w["outside"])), "angles": "0 %g 0" % w["yaw"]})
    for s in r["spawners"]:
        out.append({"classname": "script_struct", "targetname": p.zname(s["zone"]) + "_spawners", "script_noteworthy": "riser_location" if s["how"] == "riser" else "spawn_location",
                    "script_string": "find_flesh", "bw_spawner": s["how"], "origin": v(s["pos"]), "angles": "0 %g 0" % s["yaw"]})
    for k, i in enumerate(r["items"]):
        # 12-24: i["yaw"] looks to the room. BO3's machines have their front on their right (yaw 0 looks to -Y), its box on its left (measured on
        # The Giant and Kino); written as it was, every machine stood a quarter turn off. Our own models look along +X
        turn = {"pap": 90, "box": -90, "perk": 0 if str(i.get("model", "")).startswith("bw_") else 90}.get(i["kind"], 0)
        e = {"classname": "script_struct", "origin": v(i["pos"]), "angles": "0 %g 0" % round((i["yaw"] + turn) % 360, 2)}
        if i["kind"] == "perk" and i["what"] == "bw_tt_fizz":           # like BO3's place for a wandering Wunderfizz: the walk net goes round it, the map tool leaves it to its own script
            e.update(targetname="perk_random_machine_location", script_noteworthy=i["what"], model=i["model"])
        elif i["kind"] == "perk":
            e.update(targetname="zm_perk_machine", script_noteworthy=i["what"], model=i["model"])
        elif i["kind"] == "stop":
            e.update(targetname="perk_random_machine_location", script_noteworthy="bw_tt_stop", model=i["model"], bw_name=i["name"])
        elif i["kind"] == "wallbuy":
            e.update(targetname="weapon_upgrade", zombie_weapon_upgrade=i["what"], zombie_cost=str(i["cost"]), origin=v([*i["pos"][:2], i["pos"][2] + 48]))
        elif i["kind"] == "box":
            e.update(targetname="treasure_chest_use", script_noteworthy=i["what"])
        elif i["kind"] == "pap":
            e.update(targetname="zm_pack_a_punch", script_noteworthy="pack_a_punch")
        else:
            e.update(classname="trigger_use", targetname="use_elec_switch", origin=v([*i["pos"][:2], i["pos"][2] + 48]))
        out.append(e)
    return out


def doors_in_file_form(glb, ents, numbers):
    """the closed doors (brushmodel_<n>/bw_barricade) as GrayWolf leaves a moving part: the map tool adds the place of the entity itself
    (bo3_own_map_things.brush, since 12-22). Written at their place, every closed door was drawn at twice its place, far away. A second run changes nothing"""
    import numpy as np
    import bo3_map_room_to_ff as R
    from handoff_standard import euler_matrix
    by = {e["model"]: e for e in ents if e.get("model", "").startswith("*")}
    doc, buf = read_glb(glb)
    n = 0
    for nd in doc["nodes"]:
        m = re.match(r"brushmodel_(\d+)/bw_barricade$", nd.get("name") or "")
        if not m or "mesh" not in nd or int(m[1]) not in numbers or "*" + m[1] not in by or not np.allclose(R.matrix(nd), np.eye(4)):
            continue
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = euler_matrix(num3(by["*" + m[1]].get("angles")) or (0, 0, 0)), num3(by["*" + m[1]]["origin"])
        nd["matrix"] = [float(q) for q in np.linalg.inv(T).T.reshape(-1)]
        n += 1
    if n:
        save_glb(glb, doc, buf)
    return n


def write_json(path, data, indent=1):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent)


def write_ents(path, ents):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for e in ents:
            f.write("{\n" + "".join('"%s" "%s"\n' % (k, str(v).replace('"', "'")) for k, v in e.items() if not k.startswith("_")) + "}\n")


def nav(p, r, every=3):
    """a thin walk net for planning: points + links with their kind. BO7 makes its own navmesh, this does not replace it"""
    doors_ = p.door_nodes()
    g, ok = p.g, {n for n in p.zone if n in p.g.strict and (n not in p.block or n in doors_)}
    owner, todo, pts = {}, collections.deque(), []
    for n in sorted(ok):
        if g.at[n][0] % every == 0 and g.at[n][1] % every == 0:
            owner[n] = len(pts)
            pts.append(n)
            todo.append(n)
    left = sorted(ok - set(owner))
    while todo or left:
        if not todo:                                   # a small ledge without a grid point gets one
            n = left.pop()
            if n in owner:
                continue
            owner[n] = len(pts)
            pts.append(n)
            todo.append(n)
        a = todo.popleft()
        for b in g.walk[a]:
            if b in ok and b not in owner:
                owner[b] = owner[a]
                todo.append(b)
    links = {}
    for a in ok:
        for how, q in (("walk", g.walk[a]), ("mantle", g.climb[a]), ("drop", g.fall[a])):
            for b in q:
                if b in ok and owner[a] != owner[b]:
                    k = (owner[a], owner[b])
                    if links.get(k) != "walk":
                        links[k] = how
    doors = {n: d["id"] for d in p.doors for n in d["nodes"]}
    return {"units": "inches", "points": [[round(c, 1) for c in g.xyz(n)] for n in pts], "zone": [p.zname(p.zone[n]) for n in pts],
            "door": {str(i): doors[n] for i, n in enumerate(pts) if n in doors}, "links": [[a, b, h] for (a, b), h in sorted(links.items())],
            "note": "planning data from the walk grid; not a BO7 navmesh"}


def handoff(out, key, title, ents, brush, meshes, p, old=(), log=print):
    """the project's standard handoff bundle (handoff_standard.py): entities.json, models.json, geometry, manifest"""
    import handoff_standard as HS
    import numpy as np
    folder = os.path.join(out, "handoff", key)
    room = os.path.join(folder, "geometry", "rooms", "map")
    os.makedirs(room, exist_ok=True)
    rows, by = [], collections.defaultdict(list)
    for i, e in enumerate(ents):
        kv = {k: str(v) for k, v in e.items() if not k.startswith("_")}
        q = HS.base_entity({"kv": kv, "index": i}, "mp_to_zm" if e.get("_new") else "source_map")
        q["id"] = "e%05d" % i
        q["role"], q["subtype"], extra = HS.classify(kv)
        if extra:
            q["gameplay"] = extra
        if q["role"] == "wallbuy" and kv.get("zombie_cost"):
            q["gameplay"]["cost"] = int(kv["zombie_cost"])
        if e.get("_new") and q["role"] in HS.INTERACTABLE:
            lo, hi = HS.DEFAULT_FOOT.get(q["role"], ([-24, -24, 0], [24, 24, 96]))
            a, b = HS.world_aabb(lo, hi, q["origin"], q["angles"])
            q.update(interactable=True, visual_origin=q["origin"], interact_origin=q["origin"], interact_radius=HS.DEFAULT_RADIUS.get(q["role"], 64),
                     interact_source="mp_to_zm", footprint={"mins": HS.r3(a, 2), "maxs": HS.r3(b, 2), "source": "default"})
        m = re.match(r"\*(\d+)$", q["model"])
        if m and int(m[1]) in brush:
            bx = brush[int(m[1])]
            q["role"], q["subtype"] = "door", "blocker"
            q["clip_mins"], q["clip_maxs"] = [[f(b[s][k] for b in bx) for k in range(3)] for s, f in ((0, min), (1, max))]
            q["clip_angles"], q["clip_source"] = [0.0, 0.0, 0.0], "mp_to_zm boxes"
            by[q["targetname"]].append(q)
        if q["role"] == "window":
            q["clip_mins"], q["clip_maxs"] = HS.r3([q["origin"][0] - 32, q["origin"][1] - 32, q["origin"][2]], 2), HS.r3([q["origin"][0] + 32, q["origin"][1] + 32, q["origin"][2] + 128], 2)
        rows.append(q)
    for q in rows:
        if q["role"] == "door" and q["subtype"] != "blocker" and by.get(q["target"]):
            b = by[q["target"]][0]
            q.update(clip_mins=b["clip_mins"], clip_maxs=b["clip_maxs"], clip_angles=[0.0, 0.0, 0.0], clip_source="blocker", blockers=[x["id"] for x in by[q["target"]]])
    for i, e in enumerate(old):                             # inert: they are in no map_ents, so no script can start them
        kv = {k: str(v) for k, v in e.items() if not k.startswith("_")}
        q = HS.base_entity({"kv": kv, "index": e["_index"]}, "extinction")
        n = p.g.near(q["origin"], reach=4, up=160, ok=p.zone)
        q.update(id="x%05d" % i, role="other", subtype="extinction_" + e["_kind"], gameplay={"mode": "extinction", "kind": e["_kind"], "active": False,
                 "zone": p.zname(p.zone[n]) if n is not None else None})
        rows.append(q)
    roles = collections.Counter(q["role"] for q in rows)
    js = lambda n, d: write_json(os.path.join(folder, n), d)
    js("entities.json", {"schema": HS.SCHEMA, "version": HS.SCHEMA_VERSION, "map": key, "bo3_name": key, "units": "inches", "up": "z", "angles": "pitch yaw roll degrees",
                         "source": "mp_to_zm.py", "roles": dict(roles), "notes": ["scaffold rows have source mp_to_zm"] + (["Extinction-Preservation: rows with source extinction are the old mode's anchors, kept as data"] if old else []),
                         "extinction": dict(collections.Counter(e["_kind"] for e in old)), "role_list": list(HS.ROLES), "entities": rows})
    import import_sources as IS
    if sum(len(m.f) for m in meshes) > 400000:             # a full map: its props stay in the GLB, the bundle gets the building
        meshes = [m for m in meshes if m.kind != "prop"]
    flat = lambda q: [tuple(t) for t in q.tolist()] if hasattr(q, "tolist") else q
    look = lambda m: "bw_clip" if "bw_clip" in m.name else "bw_barricade" if m.name.startswith("bw_barricade") else "world"      # bw_clip: walls nobody sees (the edge of the map, the clips of the source); solid, never drawn
    IS.write_obj([IS.Mesh(m.name, flat(m.v), flat(m.f), m.kind) for m in meshes], os.path.join(room, "map.obj"), ["mp_to_zm.py: %s" % key, "z-up, units in (game units)"], "map.mtl", look)
    with open(os.path.join(room, "map.mtl"), "w", encoding="utf-8") as f:
        f.write("newmtl world\nKd 0.6 0.6 0.6\nnewmtl bw_barricade\nKd 0.35 0.25 0.15\nnewmtl bw_clip\nd 0.0\n")
    prims, groups = [], {"world": [], "bw_barricade": [], "bw_clip": []}
    for m in meshes:
        groups[look(m)].append(m)
    for name, group in groups.items():
        v, f, n = [], [], 0
        for m in group:
            if len(m.f):
                f.append(np.asarray(m.f, np.int64) + n)
                v.append(np.asarray(m.v, np.float64))
                n += len(m.v)
        if f:
            prims.append((name, np.concatenate(v), None, None, np.concatenate(f), {"hidden": name == "bw_clip"}))
    st = HS.write_gltf_arrays(prims, os.path.join(room, "map.gltf"), "map")
    js("geometry/manifest.json", {"format": "blackwing_visual_bundle", "version": 1, "rooms": [{"room": "map", "mesh": {k: "rooms/map/map" + e for k, e in (
        ("file", ".obj"), ("mtl", ".mtl"), ("gltf", ".gltf"), ("bin", ".bin"))}, "triangles": st["triangles"], "bounds": st["bounds"]}]})
    c = collections.Counter(q["model"] for q in rows if q["model"] and not q["model"].startswith(("*", "?")))
    js("models.json", {"schema": HS.SCHEMA, "version": HS.SCHEMA_VERSION, "map": key, "models": [{"name": n, "count": k} for n, k in sorted(c.items())], "textures": []})
    with open(os.path.join(folder, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# %s - Zombies scaffold\n\nMade by tools/mp_to_zm.py from a Multiplayer or Extinction map. Offline data: not loaded by BO7 today.\n"
                "1 unit = 1 inch, Z up. Rows with source `mp_to_zm` are new, `source_map` rows come from the old map.\n" % title)
    js("manifest.json", {"schema": HS.SCHEMA, "version": HS.SCHEMA_VERSION, "map": key, "title": title, "bo3_name": key, "units": "inches", "unit_scale_to_metres": 0.0254,
                         "axis": {"up": "z", "handedness": "right", "forward_at_yaw0": "+x"}, "counts": {"rooms": 1, "entities": len(rows), "entities_by_role": dict(roles)},
                         "runtime": "offline handoff data; not loaded by BO7 today", "entry_points": {"entities": "entities.json", "models": "models.json",
                         "geometry": "geometry/manifest.json", "readme": "README.md"}, "files": HS.file_rows(folder)})
    v = HS.validate(key, os.path.join(out, "handoff"))
    log("handoff: %s, %d entities, %d errors" % ("PASS" if v["ok"] else "FAIL", len(rows), len(v["errors"])))
    return folder, v


# ---- the GrayWolf-shaped folder of the real-rooms route
def read_glb(path):
    with open(path, "rb") as f:
        b = f.read()
    n = struct.unpack_from("<I", b, 12)[0]
    o = 20 + n
    return json.loads(b[20:o]), bytearray(b[o + 8:o + 8 + struct.unpack_from("<I", b, o)[0]] if len(b) > o else b"")


def save_glb(path, doc, buf):
    buf += b"\0" * (-len(buf) % 4)
    doc["buffers"] = [{"byteLength": len(buf)}]
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(buf)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(buf), b"BIN\0") + buf)


def add_mesh(doc, buf, name, v, f, mat, uv=None, nrm=None):
    """flat-shaded when no normals are given; texture 1 repeat per 128 units when no uv is given"""
    import numpy as np
    v, f = np.asarray(v, np.float32), np.asarray(f, np.int64)
    if nrm is None:
        t = v[f]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1)
        t, n = t[ln > 1e-6], n[ln > 1e-6] / ln[ln > 1e-6][:, None]
        if not len(t):
            return
        uv = None if uv is None else np.asarray(uv, np.float32)[f][ln > 1e-6].reshape(-1, 2)
        v, nrm, f = t.reshape(-1, 3), np.repeat(n, 3, 0).astype(np.float32), np.arange(len(t) * 3).reshape(-1, 3)
    if uv is None:
        ax = np.abs(nrm).argmax(1)
        uv = np.stack([np.where(ax == 0, v[:, 1], v[:, 0]), np.where(ax == 2, v[:, 1], v[:, 2])], 1) / 128
    at = {}
    for k, a, ct, ty in (("POSITION", v, 5126, "VEC3"), ("NORMAL", nrm, 5126, "VEC3"), ("TEXCOORD_0", uv, 5126, "VEC2"), ("i", f.reshape(-1).astype(np.uint32), 5125, "SCALAR")):
        buf += b"\0" * (-len(buf) % 4)
        raw = np.ascontiguousarray(a if k == "i" else np.asarray(a, np.float32)).tobytes()
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(raw)})
        buf += raw
        c = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": ct, "count": len(a), "type": ty}
        if k == "POSITION":
            c.update(min=[float(q) for q in v.min(0)], max=[float(q) for q in v.max(0)])
        doc["accessors"].append(c)
        at[k] = len(doc["accessors"]) - 1
    ids = {m["name"]: i for i, m in enumerate(doc["materials"])}
    if mat not in ids:
        doc["materials"].append({"name": mat, "doubleSided": True, "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0}})
        ids[mat] = len(doc["materials"]) - 1
    idx = at.pop("i")
    doc["meshes"].append({"name": name, "primitives": [{"attributes": at, "indices": idx, "material": ids[mat], "mode": 4}]})
    doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1, "matrix": [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]})
    return len(doc["nodes"]) - 1


def safe_names(doc, mats):
    """Ghosts names its layered materials '*19n_54'. The room maker names picture files after the material and Windows takes no * in a file name.
    '*...' -> 'mix_...', the other forbidden signs -> '_', the same in the .glb and the materials file; two names never become one"""
    rows = (doc.get("materials") or []) + mats["materials"]
    to, taken = {}, {str(m.get("name", "")).lower() for m in rows}
    for s in sorted({m["name"] for m in rows if m.get("name")}):
        n = re.sub(r'[<>:"/|?*\\\x00-\x1f]', "_", re.sub(r"^[*]", "mix_", s))
        if n != s:
            k, base = 2, n
            while n.lower() in taken:
                n, k = "%s_%d" % (base, k), k + 1
            taken.add(n.lower())
        to[s] = n
    for m in rows:
        if m.get("name"):
            m["name"] = to[m["name"]]
    return sum(a != b for a, b in to.items())


def in_scratch(p):
    """a temporary folder: Windows or a cleanup may empty it any day (12-23: three rooms of Exodus were built grey after one was cleared)"""
    import tempfile
    q = os.path.normcase(os.path.realpath(p))
    return q.startswith(os.path.normcase(os.path.realpath(tempfile.gettempdir())) + os.sep) or "scratchpad" in q.split(os.sep)


def lasting_pictures(doc, mats, folder, log=print):
    """Pictures in the export's own folder stay there. Those in a temporary folder are copied into `folder` (the map's own images), and the built-in
    $white / $black of Ghosts, which have no file, get a plain picture as colour (see-through for bloom cards). -> (copied, plain, colour pictures not found)"""
    import hashlib
    import shutil
    from PIL import Image
    done, plain, lost = {}, set(), set()

    def flat(name, rgba):
        if name not in plain:
            Image.new("RGBA", (64, 64), rgba).save(os.path.join(folder, name))
            plain.add(name)
        return os.path.join(folder, name)

    def home(p, colour, owner=""):
        p = os.path.normpath(p)
        if os.path.isfile(p):
            if not in_scratch(p) or os.path.normcase(os.path.dirname(os.path.realpath(p))) == os.path.normcase(os.path.realpath(folder)):
                return p
            if p not in done:
                a, e = os.path.splitext(os.path.basename(p))
                done[p] = os.path.join(folder, "%s_%s%s" % (a, hashlib.sha256(os.path.normcase(p).encode()).hexdigest()[:8], e))
                shutil.copyfile(p, done[p])
            return done[p]
        stem = os.path.splitext(os.path.basename(p))[0].lower()
        if colour and stem in ("$white", "$black"):
            if stem == "$white" and "bloom" in owner.lower():
                return flat("bw_unseen.png", (255, 255, 255, 0))
            return flat("bw_plain_white.png", (235, 235, 235, 255)) if stem == "$white" else flat("bw_plain_black.png", (10, 10, 10, 255))
        if colour:
            lost.add(p)
        return p
    for m in mats["materials"]:
        for k, a in m.items():
            if isinstance(a, dict) and isinstance(a.get("path"), str):
                a["path"] = home(a["path"], k == "albedo", m.get("name") or "")
    for im in doc.get("images", []):
        u = im.get("uri", "")
        if os.path.isabs(u):
            im["uri"] = home(u, False).replace(os.sep, "/")
    if done or plain:
        log("pictures: %d copied out of a temporary folder, %d plain ones for the built-in colours" % (len(done), len(plain)))
    if lost:
        log("WARNING: %d colour pictures are not there, these surfaces will be grey: %s" % (len(lost), ", ".join(sorted(lost)[:3])))
    return len(done), len(plain), len(lost)


def real_rooms(out, key, brush, meshes, wall, main, log=print, hidden=None, ents=(), gone=(), fence=None):
    """bo3_map_<key>\\bo3\\maps\\<key>.glb. A GrayWolf source keeps its own meshes and materials; anything else gets the plain meshes"""
    maps = os.path.join(out, "gw", "bo3_map_" + key, "bo3", "maps")
    os.makedirs(maps, exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(maps), "images"), exist_ok=True)
    side = os.path.splitext(main or "")[0] + ".materials.json"
    own = str(main or "").lower().endswith(".glb") and os.path.isfile(side)
    new = []
    if own:
        doc, buf = read_glb(main)
        with open(side, encoding="utf-8") as f:
            mats = json.load(f)
        src = os.path.dirname(os.path.abspath(main))
        for im in doc.get("images", []):                 # lasting_pictures() below decides which stay
            if im.get("uri", "").startswith(".."):
                im["uri"] = os.path.normpath(os.path.join(src, im["uri"])).replace(os.sep, "/")

        def fix(q):
            if isinstance(q, dict):
                return {k: os.path.normpath(os.path.join(src, v)) if k == "path" and isinstance(v, str) else fix(v) for k, v in q.items()}
            return [fix(v) for v in q] if isinstance(q, list) else q
        mats = fix(mats)
        lasting_pictures(doc, mats, os.path.join(os.path.dirname(maps), "images"), log)
        for k in ("materials", "meshes", "nodes", "accessors", "bufferViews"):
            doc.setdefault(k, [])
        import bo3_map_room_to_ff as R
        stand_brushes(doc, ents, gone, R.matrix, file_form=True)
    else:
        doc, buf = {"asset": {"version": "2.0", "generator": "mp_to_zm.py"}, "scene": 0, "scenes": [{"nodes": []}], **{k: [] for k in ("nodes", "meshes", "materials", "accessors", "bufferViews")}}, bytearray()
        mats = {"adapter": "mp_to_zm", "format": "materials", "game": "IW6", "version": 1, "materials": []}
        for i, m in enumerate(meshes):
            if len(m.f):
                new.append(add_mesh(doc, buf, ("smodel_%d" % i if m.kind == "prop" else "world/%s" % re.sub(r"[^A-Za-z0-9_]+", "_", m.name)), m.v, m.f, "bw_plain"))
    if wall and wall.f:
        new.append(add_mesh(doc, buf, "world/bw_barricade", wall.v, wall.f, "bw_barricade"))
    if hidden and hidden.f:                                  # solid, never drawn, like the clips of map_port/mp_source.py
        new.append(add_mesh(doc, buf, "world_clip/bw_clip_edge", hidden.v, hidden.f, "bw_clip_player"))
        if not any(m["name"] == "bw_clip_player" for m in mats["materials"]):
            mats["materials"].append({"name": "bw_clip_player", "alpha": "blend", "bw_collision": True})
    if fence and fence.f:
        new.append(add_mesh(doc, buf, "world/" + FENCE, fence.v, fence.f, FENCE))
    import import_sources as IS
    for no, bx in brush.items():
        m = box_mesh(IS, "door", bx)
        new.append(add_mesh(doc, buf, "brushmodel_%d/bw_barricade" % no, m.v, m.f, "bw_barricade"))
    root = doc["scenes"][doc.get("scene", 0)]["nodes"]
    keep = doc["nodes"][root[0]] if len(root) == 1 and "children" in doc["nodes"][root[0]] else None
    (keep["children"] if keep else root).extend(n for n in new if n is not None)
    from PIL import Image
    im = os.path.join(os.path.dirname(maps), "images")
    for n, rgb in (("bw_plain", (132, 130, 124)), ("bw_barricade", (86, 64, 42)), (FENCE, None)):
        if n == FENCE and fence is None:
            continue
        (planks() if fence is not None and n == "bw_barricade" else planks(tone=(214, 186, 142)) if n == FENCE else Image.new("RGB", (64, 64), rgb)).save(os.path.join(im, n + ".png"))
        if n not in {m["name"] for m in mats["materials"]} and any(m["name"] == n for m in doc["materials"]):
            mats["materials"].append({"name": n, "albedo": {"path": "../images/%s.png" % n}, "alpha": "opaque", "metalness_value": 0.0, "roughness_value": 0.8, "sources": [], "techset": ""})
    safe_names(doc, mats)
    glb = os.path.join(maps, key + ".glb")
    save_glb(glb, doc, buf)
    with open(os.path.join(maps, key + ".materials.json"), "w", encoding="utf-8") as f:
        json.dump(mats, f)
    log("real-rooms files: %s%s" % (glb, "" if own else " (plain grey surfaces: the source has no GrayWolf materials file)"))
    return glb


def report_md(key, rep, gone, profile, moved):
    s = ["# %s: MP to Zombies" % key, "", "**%s** on the offline walk grid. Not tested in BO7." % rep["result"], "", "| Check | Result | Found |", "|---|---|---|"]
    s += ["| %s | %s | %s |" % (q["check"], {True: "PASS", False: "FAIL", None: "note"}[q["ok"]], q["found"]) for q in rep["rows"]]
    s += ["", "Rules: %s. Map name changed in %d values. Taken out:" % (PROFILES[profile], moved), ""] + ["- %s: %d" % q for q in sorted(gone.items(), key=lambda q: -q[1])]
    if rep.get("extinction"):
        s += ["", "Extinction version: **%s**. %s" % (rep["extinction"], "Anchors kept as data in entities.json: " + (", ".join("%s %d" % q for q in rep["kept_anchors"].items()) or "none")
                                                     if rep["extinction"] == "preserve" else "The anchors of the old mode are left out."), "Cryptid, drill and hive models stay in both versions."]
    if rep["warnings"]:
        s += ["", "Notes:", ""] + ["- " + w for w in rep["warnings"]]
    return "\n".join(s) + "\n"


def glb_meshes(path, solid=(), ents=()):
    """the solid meshes of a GrayWolf-shaped GLB: inches, Z up, own node matrix only (as bo3_map_room_to_ff reads it).
    solid: materials that count although a word like light_ is in their name"""
    import numpy as np
    import bo3_map_room_to_ff as R
    import import_sources as IS
    import bo3_solid_map as S
    mp, out = R.Map(path), []
    stand_brushes(mp.j, ents, (), R.matrix)
    for nd in mp.j["nodes"]:
        name = nd.get("name") or ""
        if "mesh" not in nd or any(q in name.lower() for q in S.SKIP) and name.partition("/")[2] not in solid:
            continue
        M, v, f = R.matrix(nd), [], []
        for q in mp.j["meshes"][nd["mesh"]]["primitives"]:
            mat = mp.j["materials"][q["material"]].get("name", "") if "material" in q else ""
            if mat not in solid and any(k in mat.lower() for k in S.SKIP):
                continue
            a = mp.acc(q["attributes"]["POSITION"]).astype(float) @ M[:3, :3].T + M[:3, 3]
            i = mp.acc(q["indices"]).astype(np.int64) if "indices" in q else np.arange(len(a))
            f.append(i.reshape(-1, 3) + sum(map(len, v)))
            v.append(a)
        if f:
            v, f = np.concatenate(v), np.concatenate(f)
            if not name.startswith(("world", "terrain")) and np.ptp(v, axis=0).max() < 14:
                continue
            out.append(IS.Mesh(name, v, f, "prop" if name.startswith(("smodel_", "dynent_")) else "world"))
    return out


def scaffold_folder(maps, name, out, zones=0, mode="preserve", log=print):
    """hand-over from another reader: <maps>/<zm>.glb + .materials.json + .map_ents + .mp_source.json (schema blackwing_mp_source/1,
    MP entities already out). -> the same three things as convert()"""
    import import_sources as IS
    q = lambda e: os.path.join(maps, name + e)
    with open(q(".map_ents"), encoding="utf-8", errors="replace") as f:
        ents = IS.resolve_numbered_keys(IS.parse_entities(f.read()))
    hints = {}
    if os.path.isfile(q(".mp_source.json")):
        with open(q(".mp_source.json"), encoding="utf-8") as f:
            hints = json.load(f)
        if hints.get("schema") != "blackwing_mp_source/1":
            raise PlanError("%s: unknown schema %r" % (q(".mp_source.json"), hints.get("schema")))
        if hints.get("game") == "iw6":
            ents = [dict(e, _iw6=True) for e in ents]
    return convert(glb_meshes(q(".glb"), ents=ents), ents, hints.get("map_from") or name, out, q(".glb"), zones=zones, hints=hints, extinction=mode, log=log, to=name)


def preserved(ents):
    """Extinction-Preservation: the anchors of the old mode as plain data rows"""
    out = []
    for i, e in enumerate(ents):
        k = alien_kind(e)
        if k and num3(e.get("origin")) and not (e.get("classname") in MODEL_CLASS and e.get("targetname") == "delete_on_load"):
            out.append(dict({q: v for q, v in e.items() if not q.startswith("_")}, _kind=k, _index=i))
    return out


def convert(meshes, ents, name, out, main=None, profile="auto", zones=0, hints=None, extinction="preserve", log=print, to=None):
    """name = the map it was, to = the name it gets (zm_town_mp when zm_town is taken). extinction = "preserve" (default, owner 12-22) or "zombies"; only used for Extinction maps.
    -> (meshes with barricades, Zombies entities, result). Called by import_sources.convert(mode='zm')"""
    import import_sources as IS
    key = zm_name(to or name)
    hints = hints or {}
    if profile == "auto":
        profile = profile_of(name, ents)
    spots = spots_of(ents) + [(list(map(float, s["origin"])), float(s.get("yaw") or 0), "start" if s.get("start") else "spawn") for s in hints.get("spawns", ())]
    if extinction not in ("preserve", "zombies"):
        raise PlanError("extinction must be preserve or zombies, not %r" % extinction)
    ents0 = ents
    old = preserved(ents) if profile == "iw6_alien" and extinction == "preserve" else []
    keep, gone = strip(ents, profile, extinction)
    gone = dict(collections.Counter(gone) + collections.Counter(hints.get("stripped", {})))
    left = {shape_of(e) for e in ents0} - {shape_of(e) for e in keep} - {None}      # moving parts whose entity went: their shape goes too
    meshes = [m for m in meshes if (m.name or "").split("/")[0] not in left]
    ready = str(main or "").lower().endswith(".glb") and os.path.isfile(os.path.splitext(main)[0] + ".materials.json")

    def walker(g, base, ents, gone):
        """the converter's walker over the whole map"""
        pts = [s[0] for s in spots] if len(spots) >= 8 else [g.xyz(n) for n in range(len(g.at))]
        lo, hi, pad = [min(q[i] for q in pts) for i in range(3)], [max(q[i] for q in pts) for i in range(3)], 2048 if len(spots) >= 8 else 64
        return Second(base, [lo[0] - pad, lo[1] - pad, max(lo[2] - 512, min(q[2] for q in g.at) - 64)], [hi[0] + pad, hi[1] + pad, min(hi[2] + 1024, max(q[2] for q in g.at) + 256)], ents=ents, gone=gone)
    shut = set()
    if profile == "iw6_alien":
        shut = barriers(meshes, [e for e in ents0 if shape_of(e) not in left], spots, log, hints.get("gates"), (lambda g, out: walker(g, main, keep, left | out).common(g)) if ready else None)
    if shut:
        left |= shut
        keep = [e for e in keep if shape_of(e) not in shut]
        meshes = [m for m in meshes if (m.name or "").split("/")[0] not in shut]
        gone["doors and barriers that cut the map"] = len(shut)
    keep, moved = rename_refs(keep, name, key)
    log("MP to Zombies: %s -> %s, rules: %s; %d entities stay, %d go" % (name, key, PROFILES[profile], len(keep), sum(gone.values())))
    if not any(e.get("classname") == "worldspawn" for e in keep):
        keep.insert(0, {"classname": "worldspawn"})
    g = Grid(meshes, spots, log)
    if spots and g.hit * 2 < len(spots):
        raise PlanError("only %d of %d spawn spots stand on a floor of this mesh: the entity file and the mesh do not fit together (units, up axis or another map)" % (g.hit, len(spots)))
    os.makedirs(out, exist_ok=True)
    base = main if ready else real_rooms(out, key, {}, meshes, None, main, lambda *a: None)
    second = walker(g, base, keep, left)
    n = len(g.strict)
    g.strict = second.common(g)
    rough = Fine(meshes, log, spots)                                    # the map as it came; every new step is given to tie()
    rough.tie(g)
    log("both walkers accept %d of %d places" % (len(g.strict), n))
    thin, wood, low = ramps(g, spots, log, 1e9 if hints.get("stairs") else RAMP_THIN, hints.get("out_of_bounds", ())) if hints.get("stairs") or sum(s[2] == "ai" for s in spots) >= NET else ([], [], ())
    inner = fill_steps(g, thin + wood)
    if thin or wood or low:
        steps = [box_mesh(IS, "bw_ramp_clip", thin), box_mesh(IS, "bw_ramp", wood)]
        g2 = Grid(meshes + [m for m in steps if m.f], spots, log)
        s2 = walker(g2, real_rooms(os.path.join(out, "_ramps"), key, {}, meshes, steps[1], main if ready else None, lambda *a: None, box_mesh(IS, "bw_ramp_clip", thin + inner)), keep, left)
        g2.strict |= {g2.node[(i, j), z] for i, j, h in low for z in g2.levels.get((i, j), ()) if abs(z - h) <= 12}
        g2.strict = s2.common(g2)
        rough.tie(g2, thin + wood)

        def held(g):
            at = collections.Counter(n for n in (g.near(s[0], up=64, ok=g.strict) for s in spots) if n is not None)
            return max(sum(at[n] for n in q) for q in g.level_parts(g.strict))
        a, b = held(g), held(g2)                                  # measured, not believed
        log("old places in the best part zombies can walk: %d without the ramps, %d with them" % (a, b))
        if b > a:
            g, second = g2, s2
        else:
            thin, wood, low, inner = [], [], (), []
    players = mp_joins.player_spots(ents0, num3) if profile == "iw6_alien" else []
    if sum(s[2] == "ai" for s in spots) >= NET and len(players) >= 8:      # decks with no way between them: new stairs through free air
        def joined(g):
            at = collections.Counter(n for n in (g.near(q, reach=2, up=100, ok=g.strict) for q in players) if n is not None)
            old = collections.Counter(n for n in (g.near(s[0], up=64, ok=g.strict) for s in spots) if n is not None)
            best = max(g.level_parts(g.strict), key=lambda q: sum(old[n] for n in q))
            return sum(at[n] for n in best), sum(old[n] for n in best)
        best, idle = (g, second, wood, joined(g)), 0
        for _k in range(8):                                      # a rebuilt grid may show one more gap
            air, _rep = mp_joins.joins(g, spots, players, log, leads=lambda st, boxes: rough.leads(st, boxes + thin + wood))
            if not air:
                break
            steps = [box_mesh(IS, "bw_ramp_clip", thin), box_mesh(IS, "bw_ramp", wood + air)]
            g2 = Grid(meshes + [m for m in steps if m.f], spots, log)
            s2 = walker(g2, real_rooms(os.path.join(out, "_joins"), key, {}, meshes, steps[1], main if ready else None, lambda *a: None, box_mesh(IS, "bw_ramp_clip", thin + inner)), keep, left)
            g2.strict |= {g2.node[(i, j), z] for i, j, h in low for z in g2.levels.get((i, j), ()) if abs(z - h) <= 12}
            g2.strict = s2.common(g2)
            rough.tie(g2, thin + wood + air)
            a, b = best[3], joined(g2)
            log("places of players / old places in the best part: %d / %d without the new stairs, %d / %d with them" % (*a, *b))
            g, second, wood = g2, s2, wood + air
            idle = 0 if b > best[3] else idle + 1
            if not idle:
                best = g, second, wood, b
            elif idle > 1:                                       # one round without a gain is allowed: it may close the first half of a gap
                break
        g, second, wood, _b = best
    for a, b in hints.get("ways", ()):                           # seen on the real shapes: down a bank too steep to stand on, over a railing
        a, b = g.near(a, up=24), g.near(b, up=24)
        if a is not None and b is not None and a != b and b not in g.out(a):
            g.fall[a].append(b)
    p = Plan(g, spots, log, zones, hints.get("out_of_bounds", ()), bool(hints.get("zombies_walk")), hints.get("no_door", ()), hints.get("doorways", ()))
    p.machines = [tuple(q) for q in hints.get("machines", ())]
    p.stops, p.landmarks = hints.get("stops"), [tuple(q) for q in hints.get("landmarks", ())]
    second.p = p
    fine, best = Fine(meshes + [m for m in (box_mesh(IS, "bw_ramp_clip", thin), box_mesh(IS, "bw_ramp", wood)) if m.f], log), None
    for _k in range(16):
        choose_windows(p)
        bad = second.bad_doors()
        tight = [d for d in fine.narrow(p) if d not in bad]
        if not bad and (best is None or (len(tight), -p.nz) < best[0]):
            best = (len(tight), -p.nz), copy.deepcopy({k: v for k, v in vars(p).items() if k not in ("g", "log")})
        if not bad and not tight or best and _k >= 8:
            break
        if bad:
            log("%s: the converter's walker cannot use it, another place is taken" % ", ".join(d["id"] for d in bad))
        if tight:
            log("too narrow for a zombie, another place is looked for: %s" % ", ".join("%s at %d %d %d (%s)" % (d["id"], *d["pos"], "%g units" % fine.width(p, d) if fine.width(p, d) else "no way") for d in tight))
        p.ban |= {n for d in bad + tight for n in d["nodes"]}
        try:
            p.close_borders()
        except PlanError:
            if not best:
                raise
            break
    if best:                                                     # the plan with the fewest narrow doorways
        vars(p).update(best[1])
    stray = second.strays()
    if stray:
        log("%d places only the converter's walker knows lead past a closed door: boxes stand there" % len(stray))
    stray += [([x - r, y - r, z - 16.0], [x + r, y + r, z + WALL_H]) for x, y, z, r in hints.get("plugs", ())]      # gaps the real shapes have and the squares do not
    used = [int(m[1]) for e in keep for m in [re.match(r"\*(\d+)$", e.get("model", ""))] if m]
    if main and str(main).lower().endswith(".glb"):
        used += [int(m[1]) for m in (re.match(r"brushmodel_(\d+)", x.name or "") for x in meshes) if m]
    brush = door_brushes(p, max(used, default=0) + 1)
    shut = p.block - p.door_nodes()
    rim = {n for n in shut if n in p.edge and n not in p.zone}   # the edge of the map: invisible, no planks through a forest or up a cliff
    wall, hidden = box_mesh(IS, "bw_barricade", boxes_of(p, shut - rim) + wood + stray), box_mesh(IS, "bw_clip_edge", boxes_of(p, rim) + thin)
    fence = None
    if hints.get("fences"):
        p.start_yaw = look_out(p)
        # the walls between the areas: low fences to see, the full height to stop people
        fence = fence_mesh(IS, p, shut - rim)
        wall, hidden = box_mesh(IS, "bw_barricade", wood), box_mesh(IS, "bw_clip_edge", boxes_of(p, shut) + thin + stray)
        inner = inner + boxes_of(p, shut - rim) + stray
    glb = real_rooms(out, key, brush, meshes, wall, main, log, box_mesh(IS, "bw_clip_edge", boxes_of(p, rim) + thin + inner), keep, left, fence)
    write_ents(os.path.splitext(glb)[0] + ".map_ents", keep)      # the converter reads the places of the moving parts there; written again below with the new ones
    a = [g.xyz(n) for n in p.zone]
    second = Second(glb, [min(q[i] for q in a) - (64, 64, 160)[i] for i in range(3)], [max(q[i] for q in a) + (64, 64, 320)[i] for i in range(3)], list(brush))
    second.p, second.done = p, True
    p.agreed = second.reach([p.start], {d["id"] for d in p.doors}) & g.strict
    log("second walker agrees on %.0f%% of the level floor" % (100 * len(p.agreed & p.level) / len(p.level)))
    if len(p.agreed) < .5 * len(p.level):
        raise PlanError("the converter's own walker reaches only %d of %d floor places from the start" % (len(p.agreed), len(p.level)))
    if hints.get("keep_clear") is not None:                      # the reader knows doors, tunnels and stops: things stand flat at real walls, out of the way
        from bw_port import places
        walls = places.Walls(meshes)
        # the lane in front of our own doors stays free too
        clear = [list(q) for q in hints["keep_clear"]] + [[*d["pos"], d["width"] / 2 + 96.0] for d in p.doors]
        doors = p.door_nodes()
        foot = g.flood([p.start], {n for n in p.zone if n in g.strict and (n not in p.block or n in doors)}, walk=True)
        inside = [n for q in g.level_parts({n for n in p.agreed & foot if n not in p.block and n not in p.shut}) if len(q) >= 100 for n in q]       # a square up the stairs counts, a ledge does not
        both = lambda half, high: places.spots(g, inside, walls, clear, half, high) + places.rims(g, inside, walls, clear, half, high)
        p.flat = lambda half, high, hang=False: places.hang(both(half, high), walls) if hang else both(half, high)
    r = fill(p, spots, log)
    new = scaffold(p, r)
    for e in new:
        e["_new"] = True
    ents = keep + new
    far = max(math.dist(g.xyz(n)[:2], g.xyz(p.start)[:2]) for n in p.zone)
    if far > START_FAR:
        next(e for e in ents if e.get("classname") == "worldspawn")["bw_reach"] = "%d" % (math.ceil(far / 100) * 100 + 200)
    ents += grid_marks(key, ents)
    rep = tour(p, r)
    rep["rows"] += [used_row(p, spots)] + second.rows(r, rep["buy_order"])
    wide = {d["id"]: fine.width(p, d) for d in p.doors}
    tight = [k for k, w in wide.items() if (w or 0) < Fine.NEED]
    rep["rows"].append({"check": "a zombie fits through every door", "ok": not tight, "found": "narrowest way %g units on the fine grid (a zombie is 30 wide)%s" % (min((w or 0 for w in wide.values()), default=0), "; too narrow: " + ", ".join("%s %s" % (k, "no way" if not wide[k] else "%g" % wide[k]) for k in tight) if tight else "")})
    if players:
        on = [q for q in players if g.near(q, reach=2, up=100) is not None]
        n = sum(g.near(q, reach=2, up=100, ok=p.zone) is not None for q in on)
        rep["rows"].append({"check": "places players used", "ok": n >= PLAYED_MIN * len(on), "found": "%d of %d loot, locker, bomb, hive and trap places of the old mode are in the play area (%.0f%%, at least %.0f%%)" % (n, len(on), 100 * n / max(1, len(on)), 100 * PLAYED_MIN)})
    if any(q["ok"] is False for q in rep["rows"]):
        rep["result"] = "FAIL"
    folder, v = handoff(out, key, key, ents, brush, meshes + [w for w in (wall, hidden) if w.f], p, old, log)
    write_ents(os.path.splitext(glb)[0] + ".map_ents", ents)
    doors_in_file_form(glb, ents, set(brush))
    write_ents(os.path.join(out, key + ".map_ents"), ents)
    rep["rows"].append(converter_row(glb, key))
    if not rep["rows"][-1]["ok"]:
        rep["result"] = "FAIL"
    IS.write_obj([box_mesh(IS, d["id"], brush[d["brush"]]) for d in p.doors], os.path.join(out, key + "_doors.obj"), ["mp_to_zm.py doors of %s" % key, "z-up, units in (game units)"])
    write_json(os.path.join(out, "nav.json"), nav(p, r), None)
    if profile == "iw6_alien":
        spot = [(e["_kind"], g.near(num3(e["origin"]), reach=4, up=160, ok=p.zone) is not None) for e in preserved(ents0)]
        for k in ("hive", "cryptid_spawn", "ledge"):
            n = [ok for q, ok in spot if q == k]
            if n:
                rep["rows"].append({"check": "Extinction %s points" % k.replace("_", " "), "ok": None, "found": "%d of %d lie within 160 units of the playable floor" % (sum(n), len(n))})
    rep.update(extinction=extinction if profile == "iw6_alien" else None, kept_anchors=dict(collections.Counter(e["_kind"] for e in old)))
    rep.update(map=key, source=name, profile=profile, removed=gone, renamed_values=moved, handoff_ok=v["ok"], zones=[{"name": p.zname(z), "depth": p.depth.get(z), "cells": sum(q == z for q in p.zone.values()),
               "spawners": sum(s["zone"] == z for s in r["spawners"])} for z in range(p.nz)], doors=[{k: d[k] for k in ("id", "zones", "kind", "cost", "width", "pos")} for d in p.doors])
    if not v["ok"]:
        rep["result"] = "FAIL"
    write_json(os.path.join(out, "tour_report.json"), rep)
    with open(os.path.join(out, "tour_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(report_md(key, rep, gone, profile, moved))
    log("offline tour: %s (%s)" % (rep["result"], ", ".join(q["check"] for q in rep["rows"] if q["ok"] is False) or "all checks"))
    return meshes + [w for w in (wall, hidden) if w.f], ents, {"name": key, "report": rep, "handoff": folder, "glb": glb, "folder": out}
