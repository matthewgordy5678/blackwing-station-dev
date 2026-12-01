#!/usr/bin/env python3
"""tour_report.py - turn the BO7 import self-test + room tour results into a pass/fail report.

Reads   C:\\BO7 Kronos\\cod25\\kronos\\geo_port_dbg\\<pack>.json   (written by the map_import.py GSC: gp_<key>_log)
Writes  a console table per pack + G:\\My Drive\\Blackwing\\outbreak_code_share\\tour_results\\<pack>_<date>.md

Keys it reads (all "<pack>.<name>" inside "values"):
  init            "1828 tile rows in 41 rooms, 12 doors"
  switch          "... -> on 1, selftest 1"           (was the self-test asked for?)
  switch_on / start_move / wait / evict / st   (shown as context)
  selftest        "walls 1/2 blocked, door OK, pad OK, nav rooms 24/24"
  selftest_walls / selftest_door / selftest_pad / selftest_badspots
  tour_<room>     "loaded after 3 s, 34 tiles, map entities 602, live tiles 84, navmesh yes"
                  "NOT loaded in 20 s (needs 34, map entities 602, live tiles 84), navmesh no"
  tour            "12 of 41 rooms loaded when the host stood in them, navmesh at 30, 245 s (8-minute cap)"
                  or "FAIL: no live host"

Default verdict: PASS when >= 90% of toured rooms load, the run did not stop early (no crash / cut-off),
the door test is OK (or the pack has no doors) and every judged wall tile blocks. All thresholds are options.
Navmesh (from data\\maps\\<pack>.json zombie_spawns / doors / room bounds): a toured spawn room with nav=no FAILs
("zombies will idle", --allow-dead-spawns). Doorways: BUYABLE DOORS (door id + price) vs OPEN connections (touching
rooms); only an open connection without navmesh is a "nav gap" warning (--strict-doorways makes it fail), a door
without navmesh is INFO. Needs tour_door_<id> / tour_gap_<n> lines ("<a>-<b> nav yes|no ..."), which the map_import
tour logs (connection_rows -> @CONNROWS@, tour loop after the room loop) plus a tour_connections summary. When a log
has none of those lines, the report names that as GAP doorway-nav (see analyse_nav) instead of silently omitting it.

Read-only on the game files; never launches BO7.  Run:  py -3.12 tools\\tour_report.py <pack> [<pack> ...] | --all
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

DBG_DIR = r"C:\BO7 Kronos\cod25\kronos\geo_port_dbg"
OUT_DIR = r"G:\My Drive\Blackwing\outbreak_code_share\tour_results"
MAPS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "maps")

RE_INIT = re.compile(r"(\d+) tile rows in (\d+) rooms, (\d+) doors")
RE_SELFTEST = re.compile(r"walls (\d+)/(\d+) blocked(.*?), door (.+?), pad (.+?), nav rooms (\d+)/(\d+)")
RE_TOUR_OK = re.compile(r"loaded after (\d+) s, (\d+) tiles, map entities (\d+), live tiles (\d+), navmesh (\w+)")
RE_TOUR_NO = re.compile(r"NOT loaded in (\d+) s \(needs (\d+), map entities (\d+), live tiles (\d+)\), navmesh (\w+)")
RE_TOUR_SUM = re.compile(r"(\d+) of (\d+) rooms loaded when the host stood in them, navmesh at (\d+), (\d+) s(.*)")
RE_SWITCH = re.compile(r"on (\d+), selftest (\d+)")
# doorway lines the GSC logs (map_import.py tour loop, map_import.connection_rows -> @CONNROWS@):
# "<pack>.tour_door_<door id>" / "<pack>.tour_gap_<n>" =
#   "<room a>-<room b> nav yes|no (navmesh <d> from the doorway point <x> <y> <z>)"
# plus "<pack>.tour_connections" = "<n> of <m> doorways / open connections on host navmesh".
RE_DOORWAY = re.compile(r"(\S+)-(\S+) nav (yes|no)")
RE_CONN_SUM = re.compile(r"(\d+) of (\d+) doorways / open connections on host navmesh")
DOORWAY_PREFIXES = ("tour_door_", "tour_gap_")
DOORWAY_SPEC = ("for every buyable door and every open connection (touching rooms) the tour logs one line: "
                "`<pack>.tour_door_<door id>` for a door, `<pack>.tour_gap_<n>` for an open connection, value "
                "`<room a>-<room b> nav yes|no (navmesh <d> from the doorway point <x> <y> <z>)`, from "
                "getclosestpointonnavmesh(<doorway point>) with the same < 256 rule as the room middle. "
                "Doorway point = the door trigger centre (project json doors[].trigger.center) or the middle of the "
                "shared room edge. (Open connections are guessed from touching room bounds, so some may be walls.)")
CONTEXT_KEYS = ("switch", "switch_on", "start_move", "start", "wait", "evict", "st", "last")


def load_values(path):
    """the 'values' dict; falls back to line-by-line "key": "value" parsing for a half-written file"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        return None, "cannot read: %s" % e
    try:
        data = json.loads(text)
        vals = data.get("values", data) if isinstance(data, dict) else {}
        return {str(k): str(v) for k, v in vals.items()}, ""
    except ValueError:
        vals = {}
        for m in re.finditer(r'^\s*"([^"]+)"\s*:\s*"((?:[^"\\]|\\.)*)"', text, re.M):
            try:
                vals[m.group(1)] = json.loads('"' + m.group(2) + '"')
            except ValueError:
                vals[m.group(1)] = m.group(2)
        return vals, "file is not valid JSON (partial write?): read %d lines line-by-line" % len(vals)


def load_project(pack, maps_dir):
    """the map project json (rooms with bounds, doors, zombie_spawns) - data\\maps\\<pack>.json; plan json fallback"""
    proj, plan = None, None
    for name in (pack + ".json", pack + "_plan.json"):
        fp = os.path.join(maps_dir, name)
        if not os.path.isfile(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        if name.endswith("_plan.json"):
            plan = d
        else:
            proj = d
    return proj, plan


def adjacent_pairs(rooms, tol=8.0, min_overlap=32.0):
    """touching room pairs from shared bounds (same level): {(a, b): doorway point (x, y, z)}"""
    out = {}
    bb = []
    for r in rooms:
        b = r.get("bounds") or {}
        try:
            bb.append((r["id"], r.get("level", 0), float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"]),
                       float(b.get("floor_z", 0))))
        except (KeyError, TypeError, ValueError):
            pass
    for i in range(len(bb)):
        ia, la, ax0, ay0, ax1, ay1, az = bb[i]
        for j in range(i + 1, len(bb)):
            ib, lb, bx0, by0, bx1, by1, bz = bb[j]
            if la != lb or ia == ib:
                continue
            oy = min(ay1, by1) - max(ay0, by0)
            ox = min(ax1, bx1) - max(ax0, bx0)
            pt = None
            if oy >= min_overlap and (abs(ax1 - bx0) <= tol or abs(bx1 - ax0) <= tol):
                x = ax1 if abs(ax1 - bx0) <= tol else ax0
                pt = (x, (max(ay0, by0) + min(ay1, by1)) / 2)
            elif ox >= min_overlap and (abs(ay1 - by0) <= tol or abs(by1 - ay0) <= tol):
                y = ay1 if abs(ay1 - by0) <= tol else ay0
                pt = ((max(ax0, bx0) + min(ax1, bx1)) / 2, y)
            if pt:
                out[tuple(sorted((ia, ib)))] = (round(pt[0]), round(pt[1]), round((az + bz) / 2))
    return out


def analyse_nav(r, proj, plan, args):
    """navmesh checks: spawn rooms without navmesh; doorways split into BUYABLE DOORS (closed at start by design,
    info only) and OPEN connections (a gap there is a real warning). Doorway nav needs tour_door_/tour_gap_ lines."""
    nav = {x["room"]: x["nav"] for x in r["rooms"]}
    n = {"source": "", "toured": len(nav), "with_nav": sum(1 for v in nav.values() if v == "yes"),
         "dead": [], "unknown_spawn_rooms": [], "spawn_rooms": 0, "spawns": 0,
         "conns": [], "gaps": [], "door_info": [], "door_logs": False, "door_note": ""}
    r["nav"] = n
    spawns = {}
    if proj:
        n["source"] = "data\\maps\\%s.json" % r["pack"]
        for z in proj.get("zombie_spawns", []) or []:
            if isinstance(z, dict) and z.get("room"):
                k = spawns.setdefault(z["room"], {"n": 0, "kinds": set()})
                k["n"] += 1
                k["kinds"].add(str(z.get("kind", "?")))
    elif plan:
        n["source"] = "data\\maps\\%s_plan.json" % r["pack"]
        for pr in plan.get("rooms", []) or []:
            c = pr.get("zombie_spawns") if isinstance(pr, dict) else 0
            if isinstance(c, int) and c > 0:
                spawns[pr.get("room")] = {"n": c, "kinds": {"plan"}}
    else:
        r["notes"].append("no project / plan json in %s: spawn rooms and doorways not checked" % args.maps_dir)
    n["spawn_rooms"] = len(spawns)
    n["spawns"] = sum(v["n"] for v in spawns.values())
    for rid in sorted(spawns):
        if rid not in nav:
            n["unknown_spawn_rooms"].append(rid)
        elif nav[rid] == "no":
            n["dead"].append((rid, spawns[rid]["n"], "/".join(sorted(spawns[rid]["kinds"]))))

    # connections: {pair: {"kind": "door"|"open", "label", "pt"}}; a door wins over touching bounds
    conns = {}
    if proj:
        for pair, pt in adjacent_pairs(proj.get("rooms", []) or []).items():
            conns[pair] = {"kind": "open", "label": "open connection", "pt": pt}
        for d in proj.get("doors", []) or []:
            op = d.get("opens") or []
            if len(op) == 2 and op[0] != op[1]:
                c = (d.get("trigger") or {}).get("center") or [0, 0, 0]
                conns[tuple(sorted(op))] = {"kind": "door", "label": "door %s, price %s" % (
                    d.get("id", "?"), d.get("price", "?")), "pt": tuple(round(float(v)) for v in c[:3])}
    logged = {}
    for k, v in r["own"].items():
        if k.startswith(DOORWAY_PREFIXES):
            m = RE_DOORWAY.search(v)
            if m:
                logged[tuple(sorted((m.group(1), m.group(2))))] = (k, m.group(3), v)
    n["door_logs"] = bool(logged)
    summ = r.get("doorway_summary")
    if summ:
        on_nav, total = summ
        if total != len(logged):
            r["notes"].append("tour_connections says %d doorways but %d tour_door_/tour_gap_ lines are in the file "
                              "(older lines from an earlier run, or lines lost)" % (total, len(logged)))
        yes = sum(1 for _k, res, _v in logged.values() if res == "yes")
        if on_nav != yes:
            r["notes"].append("tour_connections says %d doorways on navmesh but %d logged lines say nav yes"
                              % (on_nav, yes))
    for pair in sorted(set(conns) | set(logged)):
        a, b = pair
        both = nav.get(a) == "yes" and nav.get(b) == "yes"
        c = conns.get(pair) or {"kind": "door" if logged[pair][0].startswith("tour_door_") else "open",
                                "label": logged[pair][0], "pt": None}
        res = logged[pair][1] if pair in logged else "not logged"
        if not both and pair not in logged:
            continue
        n["conns"].append((a, b, c["kind"], c["label"], c["pt"], res))
        if res == "no" and both:
            if c["kind"] == "open":
                n["gaps"].append((a, b, c["label"], c["pt"], logged[pair][2]))
            else:
                n["door_info"].append((a, b, c["label"], c["pt"], logged[pair][2]))
    if not logged:
        # Named gap, never a silent omission: the GSC logs these lines now
        # (map_import tour connections pass, after the room loop - it runs even
        # when the tour stops early, so a log without them predates the logging
        # or the game closed before the connections pass). Missing doorway
        # lines do NOT fail the pack: packs built before the logging exist.
        nd = sum(1 for x in n["conns"] if x[2] == "door")
        n_open = len(n["conns"]) - nd
        if n["conns"]:
            n["door_note"] = ("doorway navmesh is NOT in the logs (GAP doorway-nav), so doorway gaps cannot be "
                              "judged yet: %d open connection(s) and %d buyable door(s) join two rooms that both "
                              "have navmesh. To judge them, %s" % (n_open, nd, DOORWAY_SPEC))
        elif n["source"]:
            n["door_note"] = ("doorway navmesh is NOT in the logs (GAP doorway-nav) and no two navmesh rooms are "
                              "joined by a door or an open connection in %s, so there is nothing to judge. To judge "
                              "them when they exist, %s" % (n["source"], DOORWAY_SPEC))
        else:
            n["door_note"] = ("doorway navmesh is NOT in the logs (GAP doorway-nav) and there is no project json "
                              "in %s, so the expected connections are unknown and doorway gaps cannot be judged at "
                              "all. To judge them, %s" % (args.maps_dir, DOORWAY_SPEC))
        r["notes"].append("GAP doorway-nav: no tour_door_/tour_gap_ lines in this log "
                          "(see Doorway gaps in the markdown report)")

    if r["rooms"] and n["source"]:
        names = ", ".join("%s (%d %s)" % d for d in n["dead"])
        r["checks"].append(("spawn nav", (not n["dead"]) or args.allow_dead_spawns,
                            ("%d spawn room(s) without navmesh: zombies will idle (rounds stall): %s%s" % (
                                len(n["dead"]), names, " (allowed: --allow-dead-spawns)" if args.allow_dead_spawns
                                else "")) if n["dead"] else
                            "every toured spawn room has navmesh (%d spawn rooms, %d not toured)" % (
                                n["spawn_rooms"], len(n["unknown_spawn_rooms"]))))
    for a, b, label, pt, line in n["gaps"]:
        r["notes"].append("doorway %s-%s: nav gap (AI may detour) [%s]" % (a, b, label))
        if args.strict_doorways:
            r["checks"].append(("doorway nav", False, "doorway %s-%s: nav gap (AI may detour)" % (a, b)))
    for a, b, label, pt, line in n["door_info"]:
        r["notes"].append("INFO %s (%s-%s): no navmesh at the door; after buying, zombies may detour here" % (label, a, b))


def analyse(pack, values, args):
    p = pack + "."
    own = {k[len(p):]: v for k, v in values.items() if k.startswith(p)}
    r = {"pack": pack, "own": own, "rooms": [], "checks": [], "notes": [], "status": ""}

    m = RE_INIT.search(own.get("init", ""))
    r["pack_rooms"] = int(m.group(2)) if m else None
    r["pack_doors"] = int(m.group(3)) if m else None
    m = RE_SWITCH.search(own.get("switch", ""))
    r["asked_on"] = m and m.group(1) == "1"
    r["asked_selftest"] = m and m.group(2) == "1"

    # tour rooms - but NOT the connections summary or the landing records:
    # "tour_connections" is the GSC's doorway summary (parsed below) and
    # "tour_land_<room>" is a per-room landing record; both used to be counted
    # as rooms (a "connections" / "land_<room>" row with an unrecognised line),
    # inflating the toured count and dragging the load %.
    r["land_lines"] = sum(1 for k in own if k.startswith("tour_land_"))
    for k in sorted(own):
        if not k.startswith("tour_") or k.startswith(DOORWAY_PREFIXES):
            continue
        if k == "tour_connections" or k.startswith("tour_land_"):
            continue
        v = own[k]
        row = {"room": k[5:], "raw": v}
        mo, mn = RE_TOUR_OK.search(v), RE_TOUR_NO.search(v)
        if mo:
            row.update(loaded=True, secs=int(mo.group(1)), tiles=int(mo.group(2)), ents=int(mo.group(3)),
                       live=int(mo.group(4)), nav=mo.group(5))
        elif mn:
            row.update(loaded=False, secs=int(mn.group(1)), tiles=int(mn.group(2)), ents=int(mn.group(3)),
                       live=int(mn.group(4)), nav=mn.group(5))
        else:
            row.update(loaded=None, secs=None, tiles=None, ents=None, live=None, nav="?")
            r["notes"].append("tour_%s: unrecognised line: %s" % (row["room"], v[:120]))
        r["rooms"].append(row)

    # summaries
    m = RE_CONN_SUM.search(own.get("tour_connections", ""))
    r["doorway_summary"] = (int(m.group(1)), int(m.group(2))) if m else None
    if "tour_connections" in own and not m:
        r["notes"].append("tour_connections: unrecognised line: %s" % own["tour_connections"][:120])
    st = own.get("selftest", "")
    ms = RE_SELFTEST.search(st)
    tour = own.get("tour", "")
    mt = RE_TOUR_SUM.search(tour)
    toured = len(r["rooms"])
    loaded = sum(1 for x in r["rooms"] if x["loaded"])
    r["toured"], r["loaded"] = toured, loaded

    if not st and not tour and not toured:
        r["status"] = "NOT RUN"
        if r["pack_rooms"] == 0:
            r["status"] = "NOT RUN (pack has 0 rooms)"
        elif r["asked_selftest"]:
            r["notes"].append("the switch asked for a self-test but no result was logged: the match ended or crashed "
                              "before the self-test finished")
            r["status"] = "STOPPED (self-test never finished)"
        return r

    # 1. rooms load
    pct = (100.0 * loaded / toured) if toured else 0.0
    r["pct"] = pct
    if toured:
        ok = pct >= args.min_load_pct
        r["checks"].append(("rooms load", ok, "%d/%d = %.0f%% (need %.0f%%)" % (loaded, toured, pct, args.min_load_pct)))
    else:
        r["checks"].append(("rooms load", False, "no tour lines (tour not run or stopped before room 1)"))

    # 2. no crash / run complete
    if tour.startswith("FAIL"):
        r["checks"].append(("run complete", False, "tour: " + tour))
    elif mt:
        stop = mt.group(5).strip()
        if int(mt.group(2)) != toured:
            r["notes"].append("tour summary says %s rooms but %d tour_ lines are in the file (older lines from an "
                              "earlier run, or lines lost)" % (mt.group(2), toured))
        if stop:
            partial_ok = args.allow_partial
            r["checks"].append(("run complete", partial_ok, "tour stopped at room %d of %s %s%s" % (
                toured, r["pack_rooms"] if r["pack_rooms"] is not None else "?", stop,
                " (allowed: --allow-partial)" if partial_ok else "")))
        else:
            r["checks"].append(("run complete", True, "tour finished: %s" % tour))
        r["tour_secs"] = int(mt.group(4))
        r["tour_nav"] = int(mt.group(3))
    elif toured:
        r["checks"].append(("run complete", False, "stopped at room %d: no tour summary (game closed or crashed "
                                                   "mid-tour)" % toured))
    elif st and not ms:
        r["checks"].append(("run complete", False, "stopped during the self-test (still running, or the game closed "
                                                   "/ crashed); last state: " + st[:120]))
    elif st:
        r["checks"].append(("run complete", True, "self-test finished; the tour was not run (bundle-switch "
                                                  "selftest without --no-tour runs it)"))

    # 3. door + 4. walls (from the self-test line)
    if ms:
        wb, wn, door = int(ms.group(1)), int(ms.group(2)), ms.group(4).strip()
        r["walls"] = (wb, wn)
        r["door"] = door
        r["pad"] = ms.group(5).strip()
        r["nav_rooms"] = (int(ms.group(6)), int(ms.group(7)))
        if ms.group(3).strip():
            r["notes"].append("self-test: " + ms.group(3).strip(" ,()"))
        door_ok = door == "OK" or (door == "none" and not r["pack_doors"]) or (door.startswith("skipped") and args.allow_door_skip)
        why = door
        if door == "none" and r["pack_doors"]:
            why = "none (pack has %d doors but none was tested)" % r["pack_doors"]
        r["checks"].append(("door OK", door_ok, why))
        if wn == 0:
            r["checks"].append(("walls block", args.allow_no_walls, "no wall tile could be judged"))
        else:
            ratio = 100.0 * wb / wn
            r["checks"].append(("walls block", ratio >= args.min_wall_pct,
                                "%d/%d blocked = %.0f%% (need %.0f%%)" % (wb, wn, ratio, args.min_wall_pct)))
        if args.require_pad:
            r["checks"].append(("pad OK", r["pad"] in ("OK", "none"), r["pad"]))
    elif st:
        r["checks"].append(("door OK", False, "no self-test result yet"))
        r["checks"].append(("walls block", False, "no self-test result yet"))
    else:
        why = "no self-test line (stopped before it finished)"
        r["checks"].append(("door OK", False, why))
        r["checks"].append(("walls block", False, why))

    proj, plan = load_project(pack, args.maps_dir)
    analyse_nav(r, proj, plan, args)
    r["status"] = "PASS" if all(c[1] for c in r["checks"]) else "FAIL"
    return r


def fmt(v):
    return "-" if v is None else str(v)


def table_rows(r):
    out = []
    for x in r["rooms"]:
        out.append([x["room"], {True: "yes", False: "NO", None: "?"}[x["loaded"]], fmt(x["secs"]), fmt(x["tiles"]),
                    fmt(x["ents"]), x["nav"]])
    return out


HEAD = ["room", "loaded", "secs", "tiles", "entities", "nav"]


def totals(r):
    rows = [x for x in r["rooms"] if x["loaded"] is not None]
    secs = [x["secs"] for x in rows if x["loaded"]]
    tiles = sum(x["tiles"] for x in rows if x["tiles"] is not None)
    ents = [x["ents"] for x in rows if x["ents"] is not None]
    nav = sum(1 for x in rows if x["nav"] == "yes")
    return {
        "toured": r["toured"], "loaded": r["loaded"], "not_loaded": sum(1 for x in rows if not x["loaded"]),
        "tiles": tiles, "max_ents": max(ents) if ents else None, "nav": nav,
        "avg_secs": (sum(secs) / len(secs)) if secs else None, "max_secs": max(secs) if secs else None,
    }


def print_report(r, path, stamp):
    print("=" * 78)
    print("PACK %s   [%s]   file %s (%s)" % (r["pack"], r["status"], os.path.basename(path), stamp))
    if r["pack_rooms"] is not None:
        print("  pack: %d rooms, %d doors" % (r["pack_rooms"], r["pack_doors"]))
    if r["rooms"]:
        rows = table_rows(r)
        w = [max(len(HEAD[i]), *(len(row[i]) for row in rows)) for i in range(len(HEAD))]
        line = "  " + "  ".join(h.ljust(w[i]) for i, h in enumerate(HEAD))
        print(line)
        print("  " + "  ".join("-" * w[i] for i in range(len(HEAD))))
        for row in rows:
            print("  " + "  ".join(c.ljust(w[i]) for i, c in enumerate(row)))
        t = totals(r)
        print("  TOTAL: %d toured, %d loaded, %d not loaded, %d tiles, navmesh at %d, avg %s s / max %s s, "
              "peak map entities %s" % (t["toured"], t["loaded"], t["not_loaded"], t["tiles"], t["nav"],
                                        "-" if t["avg_secs"] is None else "%.1f" % t["avg_secs"],
                                        fmt(t["max_secs"]), fmt(t["max_ents"])))
        if r.get("land_lines"):
            print("  (plus %d tour_land_ landing lines, not counted as rooms)" % r["land_lines"])
    else:
        print("  (no tour_ lines)")
    for name in ("selftest", "tour"):
        if name in r["own"]:
            print("  %s: %s" % (name, r["own"][name]))
    n = r.get("nav")
    if n:
        print("  navmesh: %s" % nav_line(r))
        for rid, cnt, kinds in n["dead"]:
            print("    spawn room without navmesh: %s (%d spawns, %s): zombies will idle (rounds stall)" % (rid, cnt, kinds))
        if n["door_logs"]:
            print("    connections: %d; open-connection nav gaps: %d; buyable doors without nav (info): %d" % (
                len(n["conns"]), len(n["gaps"]), len(n["door_info"])))
            if r.get("doorway_summary"):
                print("    tour_connections (GSC summary): %d of %d doorways / open connections on host navmesh"
                      % r["doorway_summary"])
        elif n.get("door_note"):
            print("    doorways: GAP doorway-nav - no tour_door_/tour_gap_ lines in this log "
                  "(%d connection(s) to judge once the tour runs the connections pass)" % len(n["conns"]))
    for name, ok, why in r["checks"]:
        print("  [%s] %-12s %s" % ("ok" if ok else "XX", name, why))
    for n in r["notes"]:
        print("  note: " + n)
    print("  VERDICT: %s" % r["status"])


def nav_line(r):
    n = r["nav"]
    pct = (100.0 * n["with_nav"] / n["toured"]) if n["toured"] else 0.0
    s = ("%d/%d toured rooms have navmesh (%.0f%%)" % (n["with_nav"], n["toured"], pct)) if n["toured"] else \
        "no tour, so per-room navmesh not known"
    if r.get("nav_rooms"):
        s += "; self-test nav rooms %d/%d" % r["nav_rooms"]
    if n["source"]:
        s += "; %d zombie spawns in %d rooms (%s), %d dead, %d spawn rooms not toured" % (
            n["spawns"], n["spawn_rooms"], n["source"], len(n["dead"]), len(n["unknown_spawn_rooms"]))
    return s


def md_escape(s):
    return str(s).replace("|", "\\|")


RAW_CUT = 600        # the main report shows this many characters of a raw log line
CONN_ROWS = 200      # and this many unlogged connections; the companion file has everything


def write_connections_md(r, out_dir, stem):
    """Full unlogged-connections table + the raw lines in full, as a companion file next to the main report
    (12-01, Muse's tour_report_full idea; written only when the main report had to cut something).

    The main report keeps its 200-row summary; this file is the whole table, so
    on big maps (Mustafar 140 rooms, Origins) the truncated tail - exactly the
    connections nobody has logged yet - is not lost. Returns the path, or ""
    when there is nothing unlogged. The path is also stored on r["connections_file"].
    """
    todo = [x for x in (r.get("nav") or {}).get("conns", []) if x[5] == "not logged"]
    long_raw = [(k, v) for k, v in sorted((r.get("own") or {}).items()) if isinstance(v, str) and len(v) >= RAW_CUT]
    if len(todo) <= CONN_ROWS and not long_raw:
        return ""
    out = os.path.join(out_dir, "%s_connections.md" % stem)
    L = ["# Unlogged connections: %s - %s" % (r["pack"], r["status"]), "",
         "- companion to the main report `%s.md` (same tour log, same day)" % stem,
         "- %d connection(s) join two rooms that both have navmesh but were never logged as "
         "tour_door_/tour_gap_ lines." % len(todo),
         "- The main report keeps the first 200 rows as its summary; this file is the full table.",
         "", "| room a | room b | type | door id / price | point |", "|---|---|---|---|---|"]
    for a, b, kind, label, pt, _ in todo:
        L.append("| %s | %s | %s | %s | %s |" % (
            a, b, "BUYABLE DOOR" if kind == "door" else "open", label if kind == "door" else "-",
            " ".join(str(v) for v in pt) if pt else "-"))
    if long_raw:
        L += ["", "## Raw lines in full (cut at %d characters in the main report)" % RAW_CUT, ""]
        L += ["- `%s`: %s" % (k, md_escape(v)) for k, v in long_raw]
    L.append("")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    return out


def write_md(r, path, stamp, args):
    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, "%s_%s.md" % (r["pack"], dt.date.today().isoformat()))
    L = ["# Tour report: %s - %s" % (r["pack"], r["status"]), "",
         "- source: `%s` (last written %s)" % (path, stamp),
         "- made by `tools\\tour_report.py` on %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
         "- rules: rooms load >= %.0f%%, walls block >= %.0f%%, run complete%s, door OK%s" % (
             args.min_load_pct, args.min_wall_pct, " (partial allowed)" if args.allow_partial else "",
             " (skip allowed)" if args.allow_door_skip else "")]
    if r["pack_rooms"] is not None:
        L.append("- pack: %d rooms, %d doors" % (r["pack_rooms"], r["pack_doors"]))
    L.append("")
    L += ["## Verdict: **%s**" % r["status"], ""]
    if r["checks"]:
        L += ["| check | result | detail |", "|---|---|---|"]
        for name, ok, why in r["checks"]:
            L.append("| %s | %s | %s |" % (name, "ok" if ok else "**FAIL**", md_escape(why)))
        L.append("")
    if r["rooms"]:
        t = totals(r)
        L += ["## Totals", "",
              "- toured %d, loaded %d, not loaded %d" % (t["toured"], t["loaded"], t["not_loaded"]),
              "- tiles %d, navmesh at %d rooms" % (t["tiles"], t["nav"]),
              "- load time avg %s s, max %s s; peak map entities %s" % (
                  "-" if t["avg_secs"] is None else "%.1f" % t["avg_secs"], fmt(t["max_secs"]), fmt(t["max_ents"])),
              "", "## Rooms", "", "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
        for row in table_rows(r):
            L.append("| " + " | ".join(md_escape(c) for c in row) + " |")
        L.append("")
    n = r.get("nav")
    if n:
        L += ["## Navmesh", "", "- " + md_escape(nav_line(r)), "", "### Spawn rooms without navmesh", ""]
        if n["dead"]:
            L += ["| room | spawns | kind | problem |", "|---|---|---|---|"]
            for rid, cnt, kinds in n["dead"]:
                L.append("| %s | %d | %s | spawn room without navmesh: zombies will idle (rounds stall) |" % (rid, cnt, kinds))
        elif not n["source"]:
            L.append("- not checked: no project / plan json")
        elif not r["rooms"]:
            L.append("- not judged: no tour")
        else:
            L.append("- none among the toured rooms")
        if n["unknown_spawn_rooms"] and r["rooms"]:
            L.append("- spawn rooms not toured, so not judged: " + ", ".join(n["unknown_spawn_rooms"]))
        L += ["", "### Doorway gaps (open connections)", ""]
        if n["door_logs"]:
            if r.get("doorway_summary"):
                L.append("- tour_connections (GSC summary): %d of %d doorways / open connections on host navmesh"
                         % r["doorway_summary"])
            if n["gaps"]:
                for a, b, label, pt, line in n["gaps"]:
                    L.append("- doorway %s-%s: nav gap (AI may detour) - `%s`" % (a, b, md_escape(line)))
            else:
                L.append("- none (%d connections logged)" % len(n["conns"]))
            L += ["", "### INFO: buyable doors without navmesh (closed at start by design, not a fail)", ""]
            if n["door_info"]:
                for a, b, label, pt, line in n["door_info"]:
                    L.append("- %s (%s-%s): after buying, zombies may detour here" % (label, a, b))
            else:
                L.append("- none")
        else:
            L.append("- " + md_escape(n["door_note"]) if n["door_note"] else "- not checked")
            todo = [x for x in n["conns"] if x[5] == "not logged"]
            if todo:
                L += ["", "Connections to log (both rooms have navmesh):", "",
                      "| room a | room b | type | door id / price | point |", "|---|---|---|---|---|"]
                for a, b, kind, label, pt, _ in todo[:CONN_ROWS]:
                    L.append("| %s | %s | %s | %s | %s |" % (
                        a, b, "BUYABLE DOOR" if kind == "door" else "open", label if kind == "door" else "-",
                        " ".join(str(v) for v in pt) if pt else "-"))
                if len(todo) > CONN_ROWS:
                    L.append("| ... | %d more (full table: `%s_%s_connections.md`) | | | |" % (
                        len(todo) - CONN_ROWS, r["pack"], dt.date.today().isoformat()))
        L.append("")
    comp = write_connections_md(r, args.out_dir, "%s_%s" % (r["pack"], dt.date.today().isoformat()))
    if comp:
        r["connections_file"] = comp
    L += ["## Raw lines", ""]
    for k in ("init", "selftest", "selftest_walls", "selftest_door", "selftest_pad", "selftest_badspots", "tour") + CONTEXT_KEYS:
        if k in r["own"]:
            v = r["own"][k]
            L.append("- `%s`: %s" % (k, md_escape(v if len(v) < RAW_CUT else v[:RAW_CUT] + " ... (full line in the "
                                                                                      "_connections.md companion)")))
    if r["notes"]:
        L += ["", "## Notes", ""] + ["- " + md_escape(n) for n in r["notes"]]
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pass/fail report from the import self-test + room tour logs.")
    ap.add_argument("packs", nargs="*", help="pack keys, e.g. imp_giant_farm (reads <dbg-dir>\\<pack>.json)")
    ap.add_argument("--all", action="store_true", help="every <pack>.json in the dbg dir changed today")
    ap.add_argument("--dbg-dir", default=DBG_DIR)
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--no-md", action="store_true", help="console only, no markdown file")
    ap.add_argument("--md-not-run", action="store_true", help="also write a markdown file for packs that were not run")
    ap.add_argument("--maps-dir", default=MAPS_DIR, help="project / plan jsons (data\\maps)")
    ap.add_argument("--allow-dead-spawns", action="store_true", help="spawn rooms without navmesh may pass")
    ap.add_argument("--strict-doorways", action="store_true", help="an open-connection nav gap fails the pack")
    ap.add_argument("--min-load-pct", type=float, default=90.0, help="rooms that must load, %% of toured (90)")
    ap.add_argument("--min-wall-pct", type=float, default=100.0, help="judged wall tiles that must block, %% (100)")
    ap.add_argument("--allow-partial", action="store_true", help="a tour cut off by the 8-minute / entity cap may pass")
    ap.add_argument("--allow-door-skip", action="store_true", help="door 'skipped (rooms busy)' may pass")
    ap.add_argument("--allow-no-walls", action="store_true", help="0 judged wall tiles may pass")
    ap.add_argument("--require-pad", action="store_true", help="also check the pad (OK or none)")
    args = ap.parse_args(argv)

    jobs = []
    if args.all:
        today = dt.date.today()
        try:
            names = sorted(os.listdir(args.dbg_dir))
        except OSError as e:
            print("cannot list %s: %s" % (args.dbg_dir, e))
            return 2
        for n in names:
            fp = os.path.join(args.dbg_dir, n)
            if n.lower().endswith(".json") and dt.date.fromtimestamp(os.path.getmtime(fp)) == today:
                jobs.append(n[:-5])
        if not jobs:
            print("no pack json changed today in %s" % args.dbg_dir)
    jobs += [p for p in args.packs if p not in jobs]
    if not jobs:
        ap.print_help()
        return 2

    summary = []
    for pack in jobs:
        path = os.path.join(args.dbg_dir, pack + ".json")
        if not os.path.isfile(path):
            print("=" * 78)
            print("PACK %s   [NOT RUN]   no file %s" % (pack, path))
            summary.append((pack, "NOT RUN", "no json"))
            continue
        stamp = dt.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        values, warn = load_values(path)
        if values is None:
            print("PACK %s   [NOT RUN]   %s" % (pack, warn))
            summary.append((pack, "NOT RUN", warn))
            continue
        r = analyse(pack, values, args)
        if warn:
            r["notes"].insert(0, warn)
        print_report(r, path, stamp)
        skip_md = args.no_md or (r["status"].startswith("NOT RUN") and not args.md_not_run)
        md = "" if skip_md else write_md(r, path, stamp, args)
        if md:
            print("  markdown: " + md)
        if md and r.get("connections_file"):
            print("  connections: " + r["connections_file"])
        summary.append((pack, r["status"], "%d/%d rooms loaded" % (r["loaded"], r["toured"]) if r["rooms"] else ""))

    print("=" * 78)
    print("SUMMARY")
    for pack, st, extra in summary:
        print("  %-24s %-36s %s" % (pack, st, extra))
    return 1 if any(s[1] == "FAIL" for s in summary) else 0


if __name__ == "__main__":
    sys.exit(main())
