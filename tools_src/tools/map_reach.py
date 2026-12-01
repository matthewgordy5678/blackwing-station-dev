r"""map_reach.py - Map Maker round 3 (12-01): reachability view, link fixes, over-budget room split, nav survey overlay
data and spawns on selected rooms. Headless; tools\map_maker.pyw draws / lists what these return.

Uses (imports, never copies) the import tools:
  * map_import._room_doors(proj)  -> which doors must be bought to reach each room (open edges, door pairs, pads)
  * map_import._touch / _box_gap / _free_spot, map_import.fit_rooms (the build's own room split)
  * spawn_placer._walls_near / _wall_dist / _nearest_nav / _surveyed / place, nav_survey.load_navmap

  py tools\map_reach.py <project.json> [--fix-copy out.json] [--split-copy out.json]
"""
import argparse
import copy
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import map_maker_core as M  # noqa: E402

HOW_COLORS = {"start": "#22c55e", "door": "#f59e0b", "pad": "#22d3ee", "unreachable": "#ef4444"}
HOW_LABELS = {"start": "start area (no door)", "door": "behind door(s)", "pad": "via teleport pad",
              "unreachable": "UNREACHABLE"}


def _mi():
    import map_import
    return map_import


def _sp():
    import spawn_placer
    return spawn_placer


# ===================================================================================================== reachability
def reach_map(proj):
    """-> {"need": {rid: [door ids]}, "how": {rid: (kind, [doors])}, "counts": {...}, "start": rid}
    kind: start | door | pad | unreachable. 'pad' = reached only when the teleport pads are used (a second
    map_import._room_doors run with no pads tells which rooms need one)."""
    MI = _mi()
    need = MI._room_doors(proj)
    if proj.get("pads"):
        nopad = MI._room_doors(dict(proj, pads=[]))
    else:
        nopad = need
    start = next((r for r, d in need.items() if not d and r in nopad), None)
    how = {}
    for r in proj.get("rooms", []):
        rid = r["id"]
        if rid not in need:
            how[rid] = ("unreachable", [])
        elif rid not in nopad:
            how[rid] = ("pad", need[rid])
        elif need[rid]:
            how[rid] = ("door", need[rid])
        else:
            how[rid] = ("start", [])
    counts = {k: 0 for k in HOW_COLORS}
    for k, _d in how.values():
        counts[k] += 1
    return {"need": need, "how": how, "counts": counts, "start": start}


def _overlap(a, b):
    """overlap depth of two room boxes on x and y (negative = gap)"""
    return min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]), min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])


def _near_box(b, c, h=(0.0, 0.0), pad=48.0):
    return (b["x0"] - pad - h[0] <= c[0] <= b["x1"] + pad + h[0]) and (b["y0"] - pad - h[1] <= c[1] <= b["y1"] + pad + h[1])


def _same_floor(r, z, tol=200.0):
    return abs(float(r["bounds"].get("floor_z", 0.0)) - float(z)) < tol


def _edge_open(proj, ra, rb, t):
    """the same test map_import._room_doors makes: a point of the shared edge more than 24 from every wall"""
    SP = _sp()
    ax, coord, lo, hi = t
    fz = float(ra["bounds"].get("floor_z", 0.0))
    bb = {"x0": min(ra["bounds"]["x0"], rb["bounds"]["x0"]), "x1": max(ra["bounds"]["x1"], rb["bounds"]["x1"]),
          "y0": min(ra["bounds"]["y0"], rb["bounds"]["y0"]), "y1": max(ra["bounds"]["y1"], rb["bounds"]["y1"])}
    near = SP._walls_near(proj.get("walls", []), bb, fz, 64.0)
    n = max(1, int((hi - lo) / 32.0))
    pts = [(coord, lo + (hi - lo) * k / n) if ax == 0 else (lo + (hi - lo) * k / n, coord) for k in range(n + 1)]
    return any(all(SP._wall_dist(w, x, y) > 24.0 for w in near) for x, y in pts)


def door_rooms(proj, d):
    """rooms of one floor that the door's trigger touches (trigger box + 48), most overlap first"""
    c, h = d["trigger"]["center"], d["trigger"].get("half", [64, 64, 48])
    z = c[2] - 48 if len(c) > 2 else 0.0
    out = []
    for r in proj["rooms"]:
        b = r["bounds"]
        if not _same_floor(r, z) or not _near_box(b, c, h, 48.0):
            continue
        ox = min(b["x1"], c[0] + h[0] + 48) - max(b["x0"], c[0] - h[0] - 48)
        oy = min(b["y1"], c[1] + h[1] + 48) - max(b["y0"], c[1] - h[1] - 48)
        out.append((-(max(ox, 0) * max(oy, 0)), r["id"]))
    return [rid for _a, rid in sorted(out)]


def unreachable_reasons(proj, rm=None):
    """-> {rid: [reason, ...]} for every unreachable room, the likeliest reason first"""
    MI = _mi()
    rm = rm or reach_map(proj)
    how = rm["how"]
    rooms = proj["rooms"]
    by_id = {r["id"]: r for r in rooms}
    reach = lambda rid: how.get(rid, ("unreachable",))[0] != "unreachable"  # noqa: E731
    lv_reach = {}
    for r in rooms:
        if reach(r["id"]):
            lv_reach[r.get("level", 0)] = True
    pad_levels = set()
    pad_ends = {}
    for pd in proj.get("pads", []):
        for end, lk in (("a", "level_a"), ("b", "level_b")):
            rid = M.room_at(rooms, pd[end][0], pd[end][1])
            pad_ends.setdefault(rid, []).append((pd, end))
            if pd.get(lk) is not None:
                pad_levels.add(pd.get(lk))
    out = {}
    for u in [r for r in rooms if not reach(r["id"])]:
        rid, b, lv = u["id"], u["bounds"], u.get("level", 0)
        why = []
        # doors on the room
        for d in proj.get("doors", []):
            c, h = d["trigger"]["center"], d["trigger"].get("half", [64, 64, 48])
            if not _near_box(b, c, h, 64.0) or not _same_floor(u, (c[2] - 48) if len(c) > 2 else 0.0):
                continue
            op = [x for x in dict.fromkeys(d.get("opens") or []) if x in by_id]
            if rid in op and len(op) < 2:
                why.append((0, "door %s only touches one room (%s): it links nothing" % (d["id"], rid)))
            elif rid not in op:
                why.append((1, "door %s sits on it but opens %s, not %s" % (d["id"], ", ".join(op) or "nothing", rid)))
        # pads
        for pd, end in pad_ends.get(rid, []):
            other = "b" if end == "a" else "a"
            orid = M.room_at(rooms, pd[other][0], pd[other][1])
            if not orid:
                why.append((0, "pad %s: its other end is outside every room (pad end missing)" % pd["id"]))
            elif not reach(orid):
                why.append((3, "pad %s comes from %s, which is unreachable too" % (pd["id"], orid)))
        for pd in proj.get("pads", []):
            for end in ("a", "b"):
                p = pd[end]
                if not M.room_at(rooms, p[0], p[1]) and _near_box(b, p, (0, 0), 512.0):
                    why.append((0, "pad %s end %s lands outside every room, %d from it (pad end missing)" % (
                        pd["id"], end, math.hypot(p[0] - (b["x0"] + b["x1"]) / 2, p[1] - (b["y0"] + b["y1"]) / 2))))
        # neighbours on the same level
        for o in rooms:
            if o is u or o.get("level", 0) != lv:
                continue
            ob = o["bounds"]
            ox, oy = _overlap(b, ob)
            tag = "reachable " if reach(o["id"]) else ""
            if ox > 1 and oy > 1:
                why.append((0 if reach(o["id"]) else 2, "overlaps %sroom %s by %d x %d: overlapping boxes never link "
                            "(their edges must meet)" % (tag, o["id"], ox, oy)))
                continue
            t = MI._touch(b, ob, gap=8.0)
            if t:
                if not _edge_open(proj, u, o, t):
                    why.append((1 if reach(o["id"]) else 4, "shared edge with %sroom %s (%d long) is closed by walls" % (
                        tag, o["id"], t[3] - t[2])))
                continue
            g = MI._box_gap(b, ob)
            if 0 < g <= 96 and MI._touch(b, ob, gap=96.0):
                why.append((2 if reach(o["id"]) else 5, "%sroom %s is %d away (a wall gap?): boxes must meet edge to edge"
                            % (tag, o["id"], g)))
        if not lv_reach.get(lv) and lv not in pad_levels and lv != 0:
            why.append((1, "no teleport pad reaches level %s" % lv))
        if not why:
            why.append((6, "no room, door or pad touches it (an island)"))
        why.sort(key=lambda w: w[0])
        out[rid] = [w[1] for w in why]
    return out


# ===================================================================================================== link fixes
def propose_link_fixes(proj, rm=None):
    """the obvious cases only -> [{"kind", "text", ...data}]. Nothing is changed (apply_fixes does that).
      door_opens: a door whose trigger touches exactly the rooms it should open, but lists fewer than two
      snap_edge:  two overlapping rooms of one level, one unreachable: trim one box so the edges meet
      pad_end:    a pad end outside every room: move it onto the nearest free floor of the nearest room of its level"""
    MI = _mi()
    rm = rm or reach_map(proj)
    how = rm["how"]
    rooms = proj["rooms"]
    by_id = {r["id"]: r for r in rooms}
    reach = lambda rid: how.get(rid, ("unreachable",))[0] != "unreachable"  # noqa: E731
    out = []
    for d in proj.get("doors", []):
        op = [x for x in dict.fromkeys(d.get("opens") or []) if x in by_id]
        if len(op) >= 2:
            continue
        near = door_rooms(proj, d)
        lv = {by_id[x].get("level", 0) for x in op} or {by_id[x].get("level", 0) for x in near[:1]}
        cand = [x for x in near if x not in op and by_id[x].get("level", 0) in lv]
        if not cand:
            continue
        new = (op + cand)[:2]
        if len(new) < 2:
            continue
        links = [x for x in new if not reach(x)]
        out.append({"kind": "door_opens", "door": d["id"], "opens": new,
                    "text": "door %s: opens %s -> %s%s" % (d["id"], op or "nothing", " + ".join(new),
                                                          (" (reaches unreachable %s)" % ", ".join(links)) if links else "")})
    seen = set()
    for u in rooms:
        if reach(u["id"]):
            continue
        for o in rooms:
            if o is u or o.get("level", 0) != u.get("level", 0):
                continue
            key = frozenset((u["id"], o["id"]))
            if key in seen:
                continue
            ox, oy = _overlap(u["bounds"], o["bounds"])
            if ox <= 1 or oy <= 1:
                continue
            seen.add(key)
            best = None
            for ax, depth in ((0, ox), (1, oy)):
                lo, hi = ("x0", "x1") if ax == 0 else ("y0", "y1")
                for trim, keep in ((u, o), (o, u)):
                    tb, kb = trim["bounds"], keep["bounds"]
                    size = tb[hi] - tb[lo]
                    # trim the side of `trim` that lies inside `keep`
                    if tb[hi] <= kb[hi] and tb[hi] > kb[lo]:
                        edge, val = hi, kb[lo]
                    elif tb[lo] >= kb[lo] and tb[lo] < kb[hi]:
                        edge, val = lo, kb[hi]
                    else:
                        continue
                    left = (val - tb[lo]) if edge == hi else (tb[hi] - val)
                    if left < 64 or depth > 0.6 * size:
                        continue
                    share = depth / max(size, 1.0)
                    if best is None or share < best[0]:
                        best = (share, trim["id"], edge, val, keep["id"], depth)
            if best:
                _s, tid, edge, val, kid, depth = best
                out.append({"kind": "snap_edge", "room": tid, "edge": edge, "value": val, "other": kid,
                            "text": "rooms %s / %s overlap: trim %s.%s %g -> %g (%d units) so the edges meet" % (
                                u["id"], o["id"], tid, edge, by_id[tid]["bounds"][edge], val, depth)})
    for pd in proj.get("pads", []):
        for end, lk in (("a", "level_a"), ("b", "level_b")):
            p = pd[end]
            if M.room_at(rooms, p[0], p[1]):
                continue
            lv = pd.get(lk)
            cands = [r for r in rooms if lv is None or r.get("level", 0) == lv]
            if not cands:
                continue
            r = min(cands, key=lambda r: MI._box_gap(r["bounds"], {"x0": p[0], "x1": p[0], "y0": p[1], "y1": p[1]}))
            spot = MI._free_spot(r["bounds"], [w for w in proj.get("walls", []) if w.get("room") == r["id"]], list(p))
            out.append({"kind": "pad_end", "pad": pd["id"], "end": end, "pos": [round(spot[0], 1), round(spot[1], 1),
                                                                               float(r["bounds"].get("floor_z", p[2]))],
                        "text": "pad %s end %s is outside every room: move it into %s (%d, %d)" % (
                            pd["id"], end, r["id"], spot[0], spot[1])})
    return out


def apply_fixes(proj, fixes):
    """apply proposals (from propose_link_fixes) to proj in place -> list of notes"""
    notes = []
    for f in fixes:
        if f["kind"] == "door_opens":
            d = next((x for x in proj["doors"] if x["id"] == f["door"]), None)
            if d is not None:
                M.set_door_opens(proj, d, f["opens"])
                notes.append(f["text"])
        elif f["kind"] == "snap_edge":
            r = M.room_by_id(proj, f["room"])
            if r is not None:
                r["bounds"][f["edge"]] = f["value"]
                notes.append(f["text"])
        elif f["kind"] == "pad_end":
            pd = next((x for x in proj.get("pads", []) if x["id"] == f["pad"]), None)
            if pd is not None:
                pd[f["end"]] = list(f["pos"])
                notes.append(f["text"])
    if notes:
        proj.setdefault("log", []).append("%s map_reach: %d link fix(es) applied" % (M.now(), len(notes)))
    return notes


def fix_links_all(proj, rounds=4, log=print):
    """apply every proposal, again until nothing new (on a COPY - the caller's dict is not touched) ->
    (copy, before counts, after counts, applied notes)"""
    P = copy.deepcopy(proj)
    before = reach_map(P)["counts"]
    applied = []
    for _r in range(rounds):
        fx = propose_link_fixes(P)
        fx = [f for f in fx if f["text"] not in applied]
        if not fx:
            break
        applied += apply_fixes(P, fx)
    after = reach_map(P)["counts"]
    log("link fixes: %d applied; unreachable %d -> %d" % (len(applied), before["unreachable"], after["unreachable"]))
    return P, before, after, applied


# ===================================================================================================== room split
def budget_stats(proj):
    """-> {"cap", "rooms", "over": [(rid, tiles)], "biggest"} with the checks' own per-room cap"""
    plan, cf = M.derive_plan(proj)
    res = M.run_checks(proj, plan, cf)
    cap = res.get("room_cap", res.get("free"))
    rt = res["room_tiles"]
    over = sorted(((r, n) for r, n in rt.items() if n > cap), key=lambda kv: -kv[1])
    return {"cap": cap, "rooms": len(rt), "over": over, "biggest": max(rt.values() or [0]),
            "tiles": res.get("total_tiles", 0)}


def split_over_budget(proj, log=print):
    """map_import.fit_rooms (the build's own split: halve the room box on its long side, halve long wall boxes first,
    walls / spawns / props go to the nearer half; rounds until every room fits) on a COPY ->
    (copy, before stats, after stats)"""
    if proj.get("builder") == "harvest_pack":
        raise SystemExit("Harvest pack projects keep the harvest_pack rooms; split works on imported projects")
    P = copy.deepcopy(proj)
    before = budget_stats(P)
    _mi().fit_rooms(P, log=log)
    after = budget_stats(P)
    new = len(P["rooms"]) - len(proj["rooms"])
    P.setdefault("log", []).append("%s map_reach: split over-budget rooms: %d over -> %d, %d new rooms" % (
        M.now(), len(before["over"]), len(after["over"]), new))
    log("split: rooms %d -> %d, over the %s-tile budget %d -> %d, biggest %d -> %d" % (
        before["rooms"], after["rooms"], before["cap"], len(before["over"]), len(after["over"]), before["biggest"],
        after["biggest"]))
    return P, before, after


# ===================================================================================================== nav survey overlay
_NM = {}


def navmap(host):
    """nav_survey.load_navmap, cached per host (survey file mtime)"""
    import nav_survey as NS
    p = os.path.join(NS.DATA_DIR, host + ".json")
    st = os.path.getmtime(p) if os.path.isfile(p) else 0
    c = _NM.get(host)
    if c and c[0] == st:
        return c[1]
    nm = NS.load_navmap(host, lambda *a, **k: None)
    _NM[host] = (st, nm)
    return nm


def nav_runs(proj, nm):
    """navmesh coverage as BO3-space polygons: navmesh points snapped to the survey grid, merged into runs along x
    (one polygon per run) -> [(x0, y0, x1, y1, [(x, y) x4])]"""
    step = nm.step or 128.0
    cells = {}
    for x, y, _z in nm.points:
        cells[(int(math.floor(x / step)), int(math.floor(y / step)))] = True
    rows = {}
    for i, j in cells:
        rows.setdefault(j, []).append(i)
    out = []
    for j, xs in rows.items():
        xs.sort()
        s = p = xs[0]
        for i in xs[1:] + [None]:
            if i is not None and i == p + 1:
                p = i
                continue
            pts = []
            for cx, cy in ((s * step, j * step), ((p + 1) * step, j * step), ((p + 1) * step, (j + 1) * step),
                           (s * step, (j + 1) * step)):
                b3 = M.from_bo7(proj, cx, cy)
                pts.append((b3[0], b3[1]))
            xx, yy = [q[0] for q in pts], [q[1] for q in pts]
            out.append((min(xx), min(yy), max(xx), max(yy), pts))
            if i is not None:
                s = p = i
    return out


def spawn_nav_states(proj, nm):
    """{spawn id: 'on' | 'off' | 'unknown'} - the same test map_import.zspawn_rows makes (96 sideways, 300 up/down)"""
    SP = _sp()
    a3 = proj["anchor_bo3"]
    out = {}
    for z in proj.get("zombie_spawns", []):
        p = z["pos"]
        p7 = M.to_bo7(proj, p[0], p[1], p[2] if len(p) > 2 else a3[2])
        if SP._nearest_nav(nm, p7[0], p7[1], p7[2], 96.0, 300.0):
            out[z["id"]] = "on"
        elif SP._surveyed(nm, p7[0], p7[1], 96.0):
            out[z["id"]] = "off"
        else:
            out[z["id"]] = "unknown"
    return out


def spawns_for_rooms(proj, room_ids, per_room=2, log=print):
    """spawn_placer.place (dry run, on a copy) for the given rooms only -> list of new spawn objects (ids unique in
    proj). The caller adds them (an undo step in the Map Maker)."""
    SP = _sp()
    want = set(room_ids)
    res = SP.place(copy.deepcopy(proj), per_room=per_room, dry_run=True, log=log)
    added = [o for o in res.get("added", []) if o["room"] in want]
    used = {o["id"] for o in proj.get("zombie_spawns", [])}
    for o in added:
        if o["id"] in used:
            o["id"] = M.new_id(proj, "zsp")
        used.add(o["id"])
    skipped = [s for s in res.get("skipped", []) if s["room"] in want]
    return added, skipped


# ===================================================================================================== cli
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--fix-copy", help="apply every link fix and write this copy")
    ap.add_argument("--split-copy", help="split over-budget rooms and write this copy")
    a = ap.parse_args(argv)
    P = M.load_project(a.project)
    rm = reach_map(P)
    print("reach %s: %s" % (P["map"], ", ".join("%s %d" % kv for kv in rm["counts"].items())))
    for rid, why in unreachable_reasons(P, rm).items():
        print("  %-8s %s" % (rid, why[0]))
    for f in propose_link_fixes(P, rm):
        print("  FIX " + f["text"])
    if a.fix_copy:
        Q, _b, _a, _n = fix_links_all(P)
        print("wrote", M.save_project(Q, a.fix_copy))
    if a.split_copy:
        Q, _b, _a = split_over_budget(P)
        print("wrote", M.save_project(Q, a.split_copy))


if __name__ == "__main__":
    main()
