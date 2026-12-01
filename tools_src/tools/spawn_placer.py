"""spawn_placer.py - automatic zombie spawn spots for imported Map Maker projects (data\\maps\\*.json), offline.

For every room with fewer than --per-room zombie spawns it picks spots that are
  1. on the HOST navmesh (tools\\nav_survey.py: data\\nav_survey\\<host>.json, else the geo probe grid it reads live),
  2. inside the room, >= --wall (64) from every wall box, >= --player (200) from every player spawn, >= --gap (160)
     from other zombie spawns, preferring spots near doors / openings (edges shared with a neighbour room that no wall
     closes) and room edges (zombies come IN, they do not appear in the middle),
  3. at the host ground height (the navmesh point's z, turned back into the project's BO3 frame).
Rooms without host navmesh get no spawn and are listed with the reason.

  py tools\\spawn_placer.py <project.json> [--per-room 2] [--dry-run] [--in-place] [--out p.json] [--json r.json]

Writes a COPY (<name>_spawns.json next to the project, map key <map>_sp so a Map Maker save cannot overwrite the
original) unless --in-place. --dry-run writes nothing. Importable: place(project, per_room=2, dry_run=True, out=None,
log=print, **opts) -> result dict.

RUNTIME NOTE (12-01): the BO7 import loader (tools\\map_import.py / bo3_room_to_bo7_geo.py GSC) does NOT read the
project's zombie_spawns: zombies come from the host map's own stock spawners, and gp_<key>_zs() only rescues stuck
zombies to a random navmesh point 250-900 from the nearest player. These spawns feed Map Maker, the plan, harvest /
tour checks - and a future loader spawn table (see the result's "runtime" text).
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import map_maker_core as M  # noqa: E402
import nav_survey as NS  # noqa: E402
import bo3_room_to_bo7_geo as geo  # noqa: E402

RUNTIME = ("BO7 runtime: imported zombie_spawns are NOT used. The pack GSC (map_import.py) has no spawn table; zombies "
           "spawn at the host's stock spawners and gp_<key>_zs() only teleports STUCK ones near the nearest player. "
           "To use them: map_import.py would write a @ZSROWS@ table (spawn offsets from the anchor + room index) and "
           "a thread that tags each new host zombie (getaiarray) once and forceteleport()s it to a spawn of a built / "
           "opened room 400-1500 from a player (navmesh-checked with getclosestpointonnavmesh).")


def _nearest_nav(nm, x, y, z, xy, tol):
    """closest host navmesh point within xy sideways and tol up / down of (x, y, z) -> (nx, ny, nz, d2d) or None"""
    kx, ky = nm.key(x, y)
    r = int(math.ceil(xy / NS.HASH))
    best = None
    for i in range(kx - r, kx + r + 1):
        for j in range(ky - r, ky + r + 1):
            for nx, ny, nz in nm.nav.get((i, j), ()):
                d = math.hypot(nx - x, ny - y)
                if d <= xy and abs(nz - z) < tol:
                    k = d + abs(nz - z) * 0.25
                    if best is None or k < best[0]:
                        best = (k, (nx, ny, nz, d))
    return best[1] if best else None


def _surveyed(nm, x, y, xy):
    kx, ky = nm.key(x, y)
    r = int(math.ceil(xy / NS.HASH))
    return any((i, j) in nm.seen for i in range(kx - r, kx + r + 1) for j in range(ky - r, ky + r + 1))


def _wall_dist(w, x, y):
    c, h = w["center"], w["half"]
    lx, ly, _ = geo.rot_z((x - c[0], y - c[1], 0.0), -float(w.get("yaw", 0) or 0))
    return math.hypot(max(abs(lx) - h[0], 0.0), max(abs(ly) - h[1], 0.0))


def _walls_near(walls, b, fz, pad):
    """walls whose box reaches the room (+pad) and the zombie's body height (floor + 8 .. floor + 72)"""
    out = []
    for w in walls:
        c, h = w["center"], w["half"]
        rr = math.hypot(h[0], h[1])
        if c[0] + rr < b["x0"] - pad or c[0] - rr > b["x1"] + pad or c[1] + rr < b["y0"] - pad or c[1] - rr > b["y1"] + pad:
            continue
        if len(c) > 2 and len(h) > 2 and (c[2] + h[2] < fz + 8 or c[2] - h[2] > fz + 72):
            continue
        out.append(w)
    return out


def _openings(room, rooms, walls, step=32.0, clear=40.0):
    """points on the room's edges shared with a neighbour room of the same level that no wall closes"""
    b, lv = room["bounds"], room.get("level", 0)
    pts = []
    for o in rooms:
        if o is room or o.get("level", 0) != lv:
            continue
        ob = o["bounds"]
        segs = []
        for xa, xb in ((b["x0"], ob["x1"]), (b["x1"], ob["x0"])):       # vertical shared edges
            if abs(xa - xb) <= 8:
                lo, hi = max(b["y0"], ob["y0"]), min(b["y1"], ob["y1"])
                if hi - lo >= 48:
                    segs.append(((xa, lo), (xa, hi)))
        for ya, yb in ((b["y0"], ob["y1"]), (b["y1"], ob["y0"])):       # horizontal shared edges
            if abs(ya - yb) <= 8:
                lo, hi = max(b["x0"], ob["x0"]), min(b["x1"], ob["x1"])
                if hi - lo >= 48:
                    segs.append(((lo, ya), (hi, ya)))
        for (x0, y0), (x1, y1) in segs:
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
            for k in range(n + 1):
                x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
                if all(_wall_dist(w, x, y) > clear for w in walls):
                    pts.append((x, y))
    # gaps in a walled outer edge (a barn door): edge points with no wall while the same edge has walls elsewhere
    for (x0, y0), (x1, y1) in (((b["x0"], b["y0"]), (b["x0"], b["y1"])), ((b["x1"], b["y0"]), (b["x1"], b["y1"])),
                               ((b["x0"], b["y0"]), (b["x1"], b["y0"])), ((b["x0"], b["y1"]), (b["x1"], b["y1"]))):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        edge = [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n)]
        free = [p for p in edge if all(_wall_dist(w, p[0], p[1]) > clear for w in walls)]
        if free and len(free) <= 0.6 * len(edge):
            pts.extend(p for p in free if p not in pts)
    return pts


def place(project, per_room=2, dry_run=True, out=None, log=print, in_place=False, step=32.0, wall=64.0,
          player=200.0, gap=160.0, xy=64.0, tol=200.0, count_off_nav=True):
    """add zombie spawns to rooms with fewer than per_room. project = path or dict. dry_run -> nothing written;
    else a COPY (<name>_spawns.json / out) unless in_place. -> {"added": [...], "rooms": [...], "skipped": [...], ...}"""
    path = project if isinstance(project, str) else None
    proj = M.load_project(path) if path else json.loads(json.dumps(project))
    host = proj["bo7map"]
    nm = NS.load_navmap(host, log)
    dead = M.host_deadzones(host)
    rooms = proj["rooms"]
    walls = proj.get("walls", [])
    pspawns = [p["pos"] for p in proj.get("player_spawns", [])]
    zs = proj.setdefault("zombie_spawns", [])
    have = {}
    # existing spawns off the host navmesh (info only, never moved; count_off_nav=False -> they do not fill a room)
    off_existing = []
    for z in zs:
        p7 = M.to_bo7(proj, *z["pos"][:3])
        off = not _nearest_nav(nm, p7[0], p7[1], p7[2], 96.0, 300.0)
        if off:
            off_existing.append(z["id"])
        if count_off_nav or not off:
            have[z.get("room")] = have.get(z.get("room"), 0) + 1
    doors = [d["trigger"]["center"] for d in proj.get("doors", []) if d.get("trigger", {}).get("center")]
    added, per, skipped = [], [], []
    log("%s on %s: %d rooms, %d zombie spawns already (%d of them off host navmesh), want %d per room" % (
        proj.get("map"), host, len(rooms), len(zs), len(off_existing), per_room))
    for r in rooms:
        rid, b = r["id"], r["bounds"]
        need = per_room - have.get(rid, 0)
        if need <= 0:
            continue
        fz = float(b.get("floor_z", proj["anchor_bo3"][2]))
        w_room = _walls_near(walls, b, fz, wall + 64)
        opens = _openings(r, rooms, w_room)
        dpts = [(c[0], c[1]) for c in doors if b["x0"] - 256 <= c[0] <= b["x1"] + 256 and b["y0"] - 256 <= c[1] <= b["y1"] + 256
                and abs(c[2] - fz) < 200]
        targets = opens + dpts
        inset = min(wall, (b["x1"] - b["x0"]) / 2 - 1, (b["y1"] - b["y0"]) / 2 - 1)
        why = {"grid": 0, "wall": 0, "player": 0, "dead": 0, "no_nav": 0, "unknown": 0}
        cands = []
        nx_ = max(1, int((b["x1"] - b["x0"] - 2 * inset) / step))
        ny_ = max(1, int((b["y1"] - b["y0"] - 2 * inset) / step))
        for i in range(nx_ + 1):
            for j in range(ny_ + 1):
                x = b["x0"] + inset + (b["x1"] - b["x0"] - 2 * inset) * i / nx_
                y = b["y0"] + inset + (b["y1"] - b["y0"] - 2 * inset) * j / ny_
                why["grid"] += 1
                p7 = M.to_bo7(proj, x, y, fz)
                n = _nearest_nav(nm, p7[0], p7[1], p7[2], xy, tol)
                if not n:
                    why["no_nav" if _surveyed(nm, p7[0], p7[1], xy) else "unknown"] += 1
                    continue
                if any(_wall_dist(w, x, y) < wall for w in w_room):
                    why["wall"] += 1
                    continue
                if any(math.hypot(x - p[0], y - p[1]) < player and abs(p[2] - fz) < 200 for p in pspawns):
                    why["player"] += 1
                    continue
                if dead and NS._in_boxes(p7[0], p7[1], dead):
                    why["dead"] += 1
                    continue
                gz = M.from_bo7(proj, n[0], n[1], n[2])[2]
                d_edge = min(x - b["x0"], b["x1"] - x, y - b["y0"], b["y1"] - y)
                d_door = min((math.hypot(x - t[0], y - t[1]) for t in targets), default=None)
                cost = (min(d_door, 2000.0) if d_door is not None else 1000.0) + 0.75 * d_edge + 0.5 * n[3]
                cands.append((cost, x, y, gz, n, d_door, d_edge))
        if not cands:
            onnav = why["grid"] - why["no_nav"] - why["unknown"]
            reason = ("no host navmesh in the room" if not onnav and why["no_nav"] else
                      "outside every navmesh survey (run nav_survey.py build / collect)" if not onnav else
                      "%d navmesh spots, all ruled out: %d within %d of a wall, %d within %d of a player spawn, %d in a "
                      "host dead zone" % (onnav, why["wall"], wall, why["player"], player, why["dead"]))
            skipped.append({"room": rid, "name": r.get("name", rid), "level": r.get("level", 0), "reason": reason,
                            "counts": why})
            log("  SKIP %-10s %-24s %s" % (rid, (r.get("name") or "")[:24], reason))
            continue
        cands.sort(key=lambda c: c[0])
        taken = [z["pos"] for z in zs if z.get("room") == rid]
        mine = []
        for c in cands:
            if len(mine) >= need:
                break
            if any(math.hypot(c[1] - t[0], c[2] - t[1]) < gap for t in taken):
                continue
            zid = M.new_id(proj, "zsp")
            o = {"id": zid, "pos": [round(c[1], 1), round(c[2], 1), round(c[3], 1)], "room": rid, "kind": "spawn_placer",
                 "nav_bo7": [round(v, 1) for v in c[4][:3]],
                 "near": "door/opening %d" % c[5] if c[5] is not None and c[5] < 400 else "room edge %d" % c[6]}
            zs.append(o)
            taken.append(o["pos"])
            mine.append(o)
            added.append(o)
        per.append({"room": rid, "name": r.get("name", rid), "had": have.get(rid, 0), "added": len(mine),
                    "candidates": len(cands), "openings": len(targets)})
        log("  %-10s %-24s had %d, added %d (%d navmesh spots, %d door/opening points)%s" % (
            rid, (r.get("name") or "")[:24], have.get(rid, 0), len(mine), len(cands), len(targets),
            "" if len(mine) >= need else "  (short: spots closer than %d to each other)" % gap))
    res = {"project": path or proj.get("map"), "host": host, "added": added, "rooms": per, "skipped": skipped,
           "existing_off_navmesh": off_existing, "written": None, "runtime": RUNTIME,
           "nav_sources": [{k: s.get(k) for k in ("kind", "file", "valid")} for s in nm.sources]}
    log("%d spawns added in %d rooms, %d rooms skipped%s" % (
        len(added), sum(1 for p in per if p["added"]), len(skipped), " (dry run: nothing written)" if dry_run else ""))
    if not dry_run and added:
        if in_place:
            if not path:
                raise ValueError("in_place needs a project path")
            dst = path
        else:
            base = path or os.path.join(M.MAPS_DIR, proj["map"] + ".json")
            dst = out or os.path.splitext(base)[0] + "_spawns.json"
            if path and os.path.abspath(dst) == os.path.abspath(path):
                raise ValueError("out must not be the original project (use in_place)")
            proj["map"] = (proj["map"] + "_sp")[:40]
            proj["title"] = proj.get("title", proj["map"]) + " (auto spawns)"
        proj.setdefault("log", []).append("%s spawn_placer: %d zombie spawns added (%d per room), %d rooms skipped" % (
            M.now(), len(added), per_room, len(skipped)))
        res["written"] = M.save_project(proj, dst)
        log("wrote %s%s" % (dst, "" if in_place else " (copy, map key %s; the original is unchanged)" % proj["map"]))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("project")
    ap.add_argument("--per-room", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--in-place", action="store_true", help="edit the project itself (default: a _spawns copy)")
    ap.add_argument("--out", help="copy path (default <name>_spawns.json)")
    ap.add_argument("--wall", type=float, default=64.0)
    ap.add_argument("--player", type=float, default=200.0)
    ap.add_argument("--gap", type=float, default=160.0)
    ap.add_argument("--xy", type=float, default=64.0, help="navmesh point within this sideways")
    ap.add_argument("--tol", type=float, default=200.0, help="navmesh point within this up / down of the floor")
    ap.add_argument("--top-up-off-nav", action="store_true",
                    help="existing spawns off the host navmesh do not count: their rooms get new spawns too")
    ap.add_argument("--json", help="also write the result dict here")
    a = ap.parse_args(argv)
    r = place(a.project, a.per_room, a.dry_run, a.out, in_place=a.in_place, wall=a.wall, player=a.player, gap=a.gap,
              xy=a.xy, tol=a.tol, count_off_nav=not a.top_up_off_nav)
    print(RUNTIME)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
