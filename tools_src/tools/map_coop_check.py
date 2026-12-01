r"""map_coop_check.py - Map Maker (12-01): is this map ready for co-op (default 4 players)? Headless, offline.

check(project, players=4, log=print) -> {"ok", "summary", "issues": [{level, code, text, ...}], "spawns", "start",
                                          "items", "doors", "arena"}
  spawns   at least `players` player spawns; the start group spread (>= SPREAD apart), clear of walls, on the host
           navmesh (tools\nav_survey.load_navmap; only when survey data exists, else 'unknown')
  start    the start area (rooms reached with no door and no pad) big enough for the group (free floor >= START_MIN)
  items    every buyable / perk / Pack-a-Punch reachable from the start (map_buyables.room_doors = map_import._room_doors)
           and what the doors on the way cost
  doors    door prices sane for co-op (first doors cheap, 0 / odd / huge prices, doors opening one room)
  arena    Survival (project import.arena): start group, spawns and buyables inside the arena radius
fix_spawns(project, out=None, dry_run=True, players=4, log=print) -> proposes `players` spread spawns in the start
area (existing good ones kept). Writes a COPY (default data\maps\<key>_coop.json, never the source) when dry_run=False.

  py -3.12 tools\map_coop_check.py data\maps\imp_kino_lf_v2.json [--players 4] [--fix] [--write] [--out x.json]
"""
import argparse
import copy
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import map_maker_core as M  # noqa: E402

SPREAD = 128.0          # player spawns at least this far apart
SPREAD_PICK = 160.0     # fix_spawns keeps this much (margin over SPREAD)
GROUP_MAX = 768.0       # the start group stays within this of the first spawn (players start together)
WALL_MIN = 16.0         # body (capsule ~15) clear of every wall
WALL_PICK = 32.0        # fix_spawns: clearance for a new spawn
NAV_XY, NAV_TOL = 96.0, 300.0     # map_import.zspawn_rows' navmesh test
CELL = 64.0             # free-floor sample cell
START_MIN_PER = 64.0 * 64.0 * 16  # free floor per player in the start area (warn below; error below a quarter)
DOOR_MIN, DOOR_MAX = 250, 5000
FIRST_DOOR_MAX = 1500   # a door you need to leave the start area should be cheap


def _load(project):
    if isinstance(project, str):
        return os.path.abspath(project), M.load_project(project)
    return None, copy.deepcopy(project)


def _mi():
    import map_import
    return map_import


def _mb():
    import map_buyables
    return map_buyables


def _issue(out, level, code, text, **kw):
    d = {"level": level, "code": code, "text": text}
    d.update(kw)
    out.append(d)


def start_point(proj):
    a3 = proj["anchor_bo3"]
    so = proj.get("import", {}).get("start_offset") or [0.0, 0.0]
    return [a3[0] + so[0], a3[1] + so[1], a3[2]]


def navmap(proj, log=None):
    """host navmesh map when survey data exists (data\\nav_survey\\<host>.json, raw surveys or the geo probe) else None"""
    try:
        import nav_survey as NS
        nm = NS.load_navmap(proj.get("bo7map", ""), log or (lambda *a, **k: None))
    except Exception:  # noqa: BLE001
        return None
    return nm if nm and nm.nav else None


def nav_state(proj, nm, p):
    if nm is None:
        return "unknown"
    p7 = M.to_bo7(proj, p[0], p[1], p[2] if len(p) > 2 else proj["anchor_bo3"][2])
    return nm.state(p7[0], p7[1], p7[2], NAV_XY, NAV_TOL)


def wall_clear(proj, p):
    d, _w = _mb().nearest_wall(proj, p[0], p[1], p[2] if len(p) > 2 else 0.0, reach=128.0)
    return 999.0 if d is None else d


def start_rooms(proj, need=None):
    """rooms reached with no door and no pad (map_reach.reach_map 'start'); falls back to the room holding the start"""
    import map_reach as R
    rm = R.reach_map(proj)
    ids = [rid for rid, (k, _d) in rm["how"].items() if k == "start"]
    if not ids:
        sp = start_point(proj)
        r = M.room_at(proj["rooms"], sp[0], sp[1]) or M.nearest_room(proj["rooms"], sp[0], sp[1])
        ids = [r] if r else []
    return ids, rm


def free_cells(proj, room_ids, clear=WALL_MIN, cell=CELL):
    """free floor sample points (cell grid) of the given rooms: inside a room, clear of walls -> [(x, y, z, room)]"""
    MB = _mb()
    by = {r["id"]: r for r in proj["rooms"]}
    out, seen = [], set()
    for rid in room_ids:
        b = by[rid]["bounds"]
        fz = float(b.get("floor_z", 0.0))
        walls = MB._walls_band(proj.get("walls", []), (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, fz + 8, fz + 72,
                               math.hypot(b["x1"] - b["x0"], b["y1"] - b["y0"]) / 2 + clear)
        x = b["x0"] + cell / 2
        while x < b["x1"]:
            y = b["y0"] + cell / 2
            while y < b["y1"]:
                k = (int(x // cell), int(y // cell), int(fz // 64))
                if k not in seen and all(MB._wall_dist(w, x, y) > clear for w in walls):
                    seen.add(k)
                    out.append((x, y, fz, rid))
                y += cell
            x += cell
    return out


def _group(spawns, players):
    """the start group: the first `players` spawns (the game fills spawns in list order)"""
    return list(spawns[:players])


def _arena(proj):
    a = proj.get("import", {}).get("arena") or {}
    if not a:
        return None
    return {"name": a.get("name", ""), "center": a.get("center"), "radius": float(a.get("radius", 0) or 0)}


def _arena_dist(proj, arena, p):
    p7 = M.to_bo7(proj, p[0], p[1], p[2] if len(p) > 2 else 0.0)
    return math.hypot(p7[0] - arena["center"][0], p7[1] - arena["center"][1])


def check(project, players=4, log=print):
    _src, proj = _load(project)
    MB = _mb()
    issues = []
    nm = navmap(proj)
    rooms = proj.get("rooms", [])
    # ------------------------------------------------------------------------------------------------ spawns
    sps = proj.get("player_spawns", [])
    if len(sps) < players:
        _issue(issues, "error", "few_spawns", "%d player spawn(s) for %d players (fix_spawns proposes %d)" % (
            len(sps), players, players))
    grp = _group(sps, players)
    srep = []
    for s in grp:
        p = s["pos"]
        rid = M.room_at(rooms, p[0], p[1])
        wc = wall_clear(proj, p)
        ns = nav_state(proj, nm, p)
        srep.append({"id": s["id"], "pos": p, "room": rid, "wall": round(wc, 1), "nav": ns})
        if not rid:
            _issue(issues, "error", "spawn_outside", "spawn %s at %d %d is outside every room" % (s["id"], p[0], p[1]))
        if wc <= 0.5:
            _issue(issues, "error", "spawn_in_wall", "spawn %s is inside a wall" % s["id"])
        elif wc < WALL_MIN:
            _issue(issues, "warn", "spawn_near_wall", "spawn %s only %d from a wall" % (s["id"], wc))
        if ns == "none":
            _issue(issues, "error", "spawn_off_nav", "spawn %s is off the host navmesh (surveyed)" % s["id"])
    close = []
    for i, a in enumerate(grp):
        for b in grp[i + 1:]:
            d = math.hypot(a["pos"][0] - b["pos"][0], a["pos"][1] - b["pos"][1])
            if d < SPREAD and abs(a["pos"][2] - b["pos"][2]) < 72:
                close.append((a["id"], b["id"], round(d)))
    for a, b, d in close:
        _issue(issues, "error", "spawns_close", "spawns %s and %s only %d apart (need %d)" % (a, b, d, SPREAD))
    far = [s["id"] for s in grp[1:] if math.hypot(s["pos"][0] - grp[0]["pos"][0], s["pos"][1] - grp[0]["pos"][1]) > GROUP_MAX]
    if far:
        _issue(issues, "warn", "spawns_apart", "spawn(s) %s more than %d from %s: the group starts split" % (
            ", ".join(far), GROUP_MAX, grp[0]["id"]))
    # ------------------------------------------------------------------------------------------------ start area
    sids, rm = start_rooms(proj)
    need = MB.room_doors(proj)
    cells = free_cells(proj, sids)
    free = len(cells) * CELL * CELL
    want = START_MIN_PER * players
    start = {"rooms": sids, "free_floor": int(free), "want": int(want), "cells": len(cells)}
    if free < want / 4:
        _issue(issues, "error", "start_small", "start area %d sq units free floor, %d players need ~%d" % (free, players, want))
    elif free < want:
        _issue(issues, "warn", "start_small", "start area %d sq units free floor (want ~%d for %d players)" % (
            free, want, players))
    # ------------------------------------------------------------------------------------------------ buyables
    price = {d["id"]: int(d.get("price", 0) or 0) for d in proj.get("doors", [])}
    irep = {"total": 0, "reachable": 0, "unreachable": [], "in_start": 0, "pap_cost": None, "max_cost": 0}
    for it in MB.items(proj):
        irep["total"] += 1
        p = it["pos"]
        rid = M.room_at(rooms, p[0], p[1]) or it.get("room")
        label = "%s %s" % (it["key"] or "?", it["perk"] or it["what"] or it["id"])
        if rid not in need:
            irep["unreachable"].append(it["id"])
            _issue(issues, "error", "item_unreachable", "%s (%s) in %s is not reachable from the start" % (
                it["id"], label, rid), id=it["id"])
            continue
        irep["reachable"] += 1
        cost = sum(price.get(d, 0) for d in need[rid])
        irep["max_cost"] = max(irep["max_cost"], cost)
        if not need[rid]:
            irep["in_start"] += 1
        if it["key"] == "pap":
            irep["pap_cost"] = cost if irep["pap_cost"] is None else min(irep["pap_cost"], cost)
    if irep["total"] and irep["in_start"] == 0:
        _issue(issues, "warn", "start_no_buy", "nothing to buy in the start area (BO3 starts have wall-buys)")
    if not any(it["key"] == "pap" for it in MB.items(proj)):
        _issue(issues, "warn", "no_pap", "no Pack-a-Punch on the map")
    # ------------------------------------------------------------------------------------------------ doors
    first = set()
    for rid, dl in need.items():
        if len(dl) == 1:
            first.add(dl[0])
    drep = {"count": len(proj.get("doors", [])), "first": sorted(first), "free": [], "odd": [], "dead": []}
    by = {r["id"] for r in rooms}
    for d in proj.get("doors", []):
        pr = int(d.get("price", 0) or 0)
        if pr == 0:
            drep["free"].append(d["id"])
            if not d.get("survival_free"):
                _issue(issues, "info", "door_free", "door %s is free" % d["id"])
        elif pr < DOOR_MIN or pr > DOOR_MAX:
            drep["odd"].append(d["id"])
            _issue(issues, "warn", "door_price", "door %s costs %d (co-op doors %d..%d)" % (d["id"], pr, DOOR_MIN, DOOR_MAX))
        elif pr % 50:
            drep["odd"].append(d["id"])
            _issue(issues, "warn", "door_price", "door %s costs %d (not a multiple of 50)" % (d["id"], pr))
        if d["id"] in first and pr > FIRST_DOOR_MAX:
            _issue(issues, "warn", "first_door_dear", "door %s leads out of the start area but costs %d (BO3: 750-1000)"
                   % (d["id"], pr))
        o = [x for x in dict.fromkeys(d.get("opens", [])) if x in by]
        if len(o) < 2:
            drep["dead"].append(d["id"])
            _issue(issues, "warn", "door_one_room", "door %s opens %d room(s) (map_doors_auto fixes that)" % (
                d["id"], len(o)))
    unreach_rooms = [rid for rid, (k, _d) in rm["how"].items() if k == "unreachable"]
    if unreach_rooms:
        _issue(issues, "warn", "rooms_unreachable", "%d room(s) unreachable from the start" % len(unreach_rooms))
    # ------------------------------------------------------------------------------------------------ arena
    arena = _arena(proj)
    arep = None
    if arena:
        arep = dict(arena, fits=None, outside=[])
        if not arena["center"] or arena["radius"] <= 0:
            _issue(issues, "warn", "arena_unknown", "Survival arena %s has no centre / radius: cannot check" % arena["name"])
        else:
            rr = arena["radius"] - 150.0     # map_import's arena builds use radius - 150
            for s in grp:
                if _arena_dist(proj, arena, s["pos"]) > rr:
                    arep["outside"].append(s["id"])
            for it in MB.items(proj):
                if _arena_dist(proj, arena, it["pos"]) > rr:
                    arep["outside"].append(it["id"])
            ins = [c for c in free_cells(proj, list(need)) if _arena_dist(proj, arena, c) <= rr]
            arep["free_floor"] = int(len(ins) * CELL * CELL)
            arep["fits"] = not [x for x in arep["outside"] if x in {s["id"] for s in grp}] and arep["free_floor"] >= want
            for x in arep["outside"]:
                _issue(issues, "error" if x in {s["id"] for s in grp} else "warn", "arena_outside",
                       "%s is outside the Survival arena (radius %d - 150)" % (x, arena["radius"]))
            if arep["free_floor"] < want:
                _issue(issues, "error", "arena_small", "only %d sq units of reachable floor inside the arena" % arep["free_floor"])
    lv = {"error": 0, "warn": 0, "info": 0}
    for i in issues:
        lv[i["level"]] += 1
    res = {"ok": lv["error"] == 0, "summary": lv, "issues": issues, "players": players,
           "spawns": {"count": len(sps), "group": srep, "close": close, "nav_data": nm is not None},
           "start": start, "items": irep, "doors": drep, "arena": arep, "unreachable_rooms": len(unreach_rooms)}
    log("%s co-op x%d: %s - spawns %d (group %d, %d too close), start %d sq (%d rooms), items %d/%d reachable, "
        "PaP cost %s, doors %d (%d warn), nav %s" % (proj.get("map"), players, "OK" if res["ok"] else "NOT READY",
                                                     len(sps), len(grp), len(close), free, len(sids), irep["reachable"],
                                                     irep["total"], irep["pap_cost"], drep["count"],
                                                     len(drep["odd"]) + len(drep["dead"]), "yes" if nm else "no"))
    return res


# ===================================================================================================== fix spawns
def fix_spawns(project, out=None, dry_run=True, players=4, log=print):
    """-> {"kept": [ids], "added": [spawn], "moved_first": bool, "project": copy, "written"}. Good existing spawns of the
    start group are kept; the rest are filled from free start-area floor nearest the start, SPREAD_PICK apart, clear of
    walls, on the navmesh when survey data says so, inside the Survival arena when there is one. New spawns go FIRST in
    the list (the game fills spawns in order); the old ones stay after them."""
    src, proj = _load(project)
    nm = navmap(proj)
    sids, _rm = start_rooms(proj)
    sp = start_point(proj)
    arena = _arena(proj)
    rr = (arena["radius"] - 150.0) if arena and arena.get("center") and arena["radius"] > 0 else None

    def good(p):
        if wall_clear(proj, p) < WALL_PICK - 8:
            return False
        if nav_state(proj, nm, p) == "none":
            return False
        if rr is not None and _arena_dist(proj, arena, p) > rr:
            return False
        return bool(M.room_at(proj["rooms"], p[0], p[1]))

    chosen = []
    for s in _group(proj.get("player_spawns", []), players):
        if s["pos"] and good(s["pos"]) and all(math.hypot(s["pos"][0] - c["pos"][0], s["pos"][1] - c["pos"][1]) >= SPREAD
                                              for c in chosen):
            chosen.append(s)
    kept = [s["id"] for s in chosen]
    cands = free_cells(proj, sids, clear=WALL_PICK, cell=32.0)
    ref = chosen[0]["pos"] if chosen else sp
    cands.sort(key=lambda c: math.hypot(c[0] - ref[0], c[1] - ref[1]))
    added = []
    for x, y, z, rid in cands:
        if len(chosen) >= players:
            break
        p = [round(x, 1), round(y, 1), round(z + 8.0, 1)]
        if any(math.hypot(p[0] - c["pos"][0], p[1] - c["pos"][1]) < SPREAD_PICK for c in chosen):
            continue
        if not good(p):
            continue
        yaw = round(math.degrees(math.atan2(ref[1] - p[1], ref[0] - p[0])) % 360.0, 1) if (p[0], p[1]) != tuple(ref[:2]) else 0.0
        s = {"id": M.new_id(proj, "ps"), "pos": p, "yaw": yaw, "room": rid, "why": "map_coop_check.fix_spawns"}
        proj["player_spawns"].append(s)
        chosen.append(s)
        added.append(s)
    # the group first, in order, then every other spawn
    ids = [c["id"] for c in chosen]
    proj["player_spawns"] = chosen + [s for s in proj["player_spawns"] if s["id"] not in ids]
    res = {"kept": kept, "added": added, "short": max(0, players - len(chosen)), "project": proj, "written": None}
    log("%s fix_spawns x%d: kept %d, added %d%s" % (proj.get("map"), players, len(kept), len(added),
                                                    (", %d short (start area too small)" % res["short"]) if res["short"] else ""))
    if not dry_run:
        if out is None:
            if not src:
                raise ValueError("out= is needed when the project was given as a dict")
            out = os.path.join(os.path.dirname(src), "%s_coop.json" % os.path.splitext(os.path.basename(src))[0])
        proj.setdefault("log", []).append("%s map_coop_check.fix_spawns: kept %d, added %d" % (
            time.strftime("%Y-%m-%d %H:%M"), len(kept), len(added)))
        res["written"] = _mb().save_copy(proj, out, src=src)
        log("written: %s" % res["written"])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--fix", action="store_true", help="propose spread spawns (fix_spawns)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--all", action="store_true", help="show info lines too")
    a = ap.parse_args(argv)
    r = check(a.project, a.players)
    for i in r["issues"]:
        if i["level"] != "info" or a.all:
            print("%-5s %-17s %s" % (i["level"].upper(), i["code"], i["text"]))
    if a.fix:
        f = fix_spawns(a.project, out=a.out, dry_run=not a.write, players=a.players)
        for s in f["added"]:
            print("spawn %s at %s yaw %s (%s)" % (s["id"], s["pos"], s["yaw"], s["room"]))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
