r"""map_doors_auto.py - Map Maker (12-01): find doorways and set BO3-style door prices. Headless, offline.

propose(project, dry_run=True, out=None, log=print, reprice=False, survival=None) -> dict
  1. existing doors: 'opens' with fewer than two rooms get the rooms their trigger touches (map_reach.propose_link_fixes
     'door_opens'); a door with no slab gets one; a slab far from its trigger is moved onto the trigger
  2. BO3 export doors: the plan JSON (data\maps\<key>_plan.json) rooms[].doors (trigger_use zombie_door / zombie_debris)
     and rooms[].door_brushes (script_brushmodel) with no project door near them become doors (BO3 zombie_cost kept)
  3. wall gaps: a doorway-wide opening (<= GAP_MAX) between two rooms of one level whose zones are ALREADY split by a
     door elsewhere (the opening lets players walk round that door) gets a door; wider leaks are reported only
  4. prices by door depth from the start (map_import._room_doors, fewest doors): 750 / 1000 / 1250 / 1500, debris
     1000 / 1250. Owner / BO3 prices (price_from, price_owner, hand-made doors with no 'why') are kept unless
     reprice=True. Survival (project import.arena, or survival=True): doors inside the arena are free (price 0) unless
     the project says so (import.arena.paid_doors or survival_paid_doors).
Writes a COPY (default data\maps\<key>_doors.json, never the source) when dry_run=False.

Imports, never copies: map_import._room_doors / _touch / PRICES, map_reach (door_rooms, propose_link_fixes,
reach_map), spawn_placer (_walls_near, _wall_dist), map_maker_core (ids, add_wall, to_bo7), map_buyables.save_copy.

  py -3.12 tools\map_doors_auto.py data\maps\imp_kino_lf_v2.json [--write] [--out x.json] [--reprice]
"""
import argparse
import copy
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import map_maker_core as M  # noqa: E402

DEPTH_PRICES = [750, 1000, 1250, 1500]     # BO3 doors by depth from the start (1st, 2nd, 3rd, 4th+)
DEBRIS_PRICES = [1000, 1250]                # BO3 debris piles
GAP_MIN = 48.0          # an opening narrower than this is no passage (player capsule ~30)
GAP_MAX = 320.0         # an opening up to this wide is a doorway a door can close
SLAB_FAR = 192.0        # a door slab further than this from its trigger is misplaced
PLAN_NEAR = 160.0       # a BO3 plan door this close to a project door is the same door
WALL_CLEAR = 24.0       # map_import._room_doors: an edge point more than 24 from every wall is open


def _mi():
    import map_import
    return map_import


def _reach():
    import map_reach
    return map_reach


def _sp():
    import spawn_placer
    return spawn_placer


def _load(project):
    if isinstance(project, str):
        return os.path.abspath(project), M.load_project(project)
    return None, copy.deepcopy(project)


def is_debris(d):
    t = " ".join(str(d.get(k, "")) for k in ("marker_kind", "kind", "id", "why", "marker_name")).lower()
    return "debris" in t or "junk" in t


def price_locked(d):
    """True = the owner / BO3 set this price: kept unless reprice=True"""
    if d.get("price_owner") or d.get("price_from"):
        return True
    why = str(d.get("why", ""))
    return not why      # hand-made / BO3 sheet doors carry no 'why'; importer doors say 'auto:' / 'named ...'


def depth_price(depth, debris=False):
    tiers = DEBRIS_PRICES if debris else DEPTH_PRICES
    return tiers[max(0, min(depth - 1, len(tiers) - 1))]


def door_depths(proj, need=None):
    """{door id: depth} - 1 + the fewest doors to reach the nearer of its rooms without this door; None = neither room
    reachable"""
    need = need if need is not None else _mi()._room_doors(proj)
    out = {}
    for d in proj.get("doors", []):
        best = None
        for r in d.get("opens", []):
            if r in need and d["id"] not in need[r]:
                n = len(need[r]) + 1
                best = n if best is None else min(best, n)
        if best is None:        # both rooms only behind this door itself: count the other doors on the way
            alt = [len([x for x in need[r] if x != d["id"]]) + 1 for r in d.get("opens", []) if r in need]
            best = min(alt) if alt else None
        out[d["id"]] = best
    return out


# ===================================================================================================== open edges
def _edge_runs(proj, ra, rb, step=16.0):
    """open stretches of the border two same-level rooms share -> (touch, [(lo, hi)], [door ids of slabs on it]).
    Same wall test as map_import._room_doors (24 from every solid wall); door slabs listed separately"""
    MI, SP = _mi(), _sp()
    t = MI._touch(ra["bounds"], rb["bounds"], gap=8.0)
    if not t:
        return None, [], []
    ax, coord, lo, hi = t
    fz = float(ra["bounds"].get("floor_z", 0.0))
    bb = {"x0": min(ra["bounds"]["x0"], rb["bounds"]["x0"]), "x1": max(ra["bounds"]["x1"], rb["bounds"]["x1"]),
          "y0": min(ra["bounds"]["y0"], rb["bounds"]["y0"]), "y1": max(ra["bounds"]["y1"], rb["bounds"]["y1"])}
    near = SP._walls_near(proj.get("walls", []), bb, fz, 64.0)
    solid = [w for w in near if w.get("purpose") != "door"]
    slabs = [w for w in near if w.get("purpose") == "door"]
    n = max(1, int((hi - lo) / step))
    runs, cur, slab_ids = [], None, set()
    for k in range(n + 1):
        s = lo + (hi - lo) * k / n
        x, y = (coord, s) if ax == 0 else (s, coord)
        free = all(SP._wall_dist(w, x, y) > WALL_CLEAR for w in solid)
        hit = [w.get("targetname") for w in slabs if SP._wall_dist(w, x, y) <= WALL_CLEAR]
        if hit:
            slab_ids.update(h for h in hit if h)
            free = False
        if free:
            cur = [s, s] if cur is None else [cur[0], s]
        elif cur is not None:
            runs.append(tuple(cur))
            cur = None
    if cur is not None:
        runs.append(tuple(cur))
    return t, runs, sorted(slab_ids)


def open_links(proj):
    """every same-level room pair with an open border -> [{"a", "b", "axis", "coord", "runs", "slabs"}]"""
    rooms = proj["rooms"]
    out = []
    for i, ra in enumerate(rooms):
        for rb in rooms[i + 1:]:
            if ra.get("level", 0) != rb.get("level", 0):
                continue
            t, runs, slabs = _edge_runs(proj, ra, rb)
            if t and (runs or slabs):
                out.append({"a": ra["id"], "b": rb["id"], "axis": t[0], "coord": t[1], "runs": runs, "slabs": slabs})
    return out


# ===================================================================================================== proposals
def _slab_for(proj, d):
    """add a slab wall (purpose door) across the door trigger"""
    c, h = d["trigger"]["center"], d["trigger"].get("half", [64.0, 64.0, 48.0])
    hx, hy = (8.0, h[1]) if h[0] <= h[1] else (h[0], 8.0)
    return M.add_wall(proj, c[0], c[1], hx, hy, 192.0, "door", d["id"])


def _fix_existing(proj, log):
    R = _reach()
    fixed = []
    for f in R.propose_link_fixes(proj):
        if f["kind"] != "door_opens":
            continue
        d = next((x for x in proj["doors"] if x["id"] == f["door"]), None)
        if d is None:
            continue
        M.set_door_opens(proj, d, f["opens"])
        fixed.append({"door": d["id"], "fix": "opens", "text": f["text"]})
    walls_by = {}
    for w in proj.get("walls", []):
        if w.get("purpose") == "door":
            walls_by.setdefault(w.get("targetname"), []).append(w)
    for d in proj.get("doors", []):
        c = d["trigger"]["center"]
        sl = walls_by.get(d["id"], [])
        if not sl:
            w = _slab_for(proj, d)
            fixed.append({"door": d["id"], "fix": "slab_added", "text": "door %s had no slab: %s added" % (d["id"], w["id"])})
            continue
        for w in sl:
            dist = math.hypot(w["center"][0] - c[0], w["center"][1] - c[1])
            if dist <= SLAB_FAR:
                continue
            if not R.door_rooms(proj, d):        # the trigger itself sits outside the rooms: leave both, report
                fixed.append({"door": d["id"], "fix": "report", "text": "door %s: trigger outside every room and slab "
                              "%s %d away - check by hand" % (d["id"], w["id"], dist)})
                continue
            fz = c[2] - 48.0        # trigger centre = floor + 48 (map_maker_core.add_door)
            w["center"] = [round(c[0], 2), round(c[1], 2), round(fz + w["half"][2], 2)]
            if w.get("band"):
                w["band"] = [round(fz - 8.0, 2), round(fz + 2 * w["half"][2], 2)]
            w["room"] = M.nearest_room(proj["rooms"], c[0], c[1])
            fixed.append({"door": d["id"], "fix": "slab_moved",
                          "text": "door %s: slab %s was %d from its trigger - moved onto it" % (d["id"], w["id"], dist)})
    return fixed


def plan_doors(proj, plan_path=None):
    """BO3 export doors of the plan JSON -> [{"id", "pos", "half", "price", "debris", "src"}] (project space)"""
    p = plan_path or os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
    try:
        with open(p, encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for r in plan.get("rooms", []) if isinstance(plan, dict) else []:
        for d in r.get("doors", []) or []:
            bb = d.get("bbox")
            if not bb:
                continue
            c = [(bb[0][i] + bb[1][i]) / 2.0 for i in range(3)]
            h = [max(8.0, (bb[1][i] - bb[0][i]) / 2.0) for i in range(3)]
            cost = d.get("zombie_cost")
            out.append({"id": d.get("sheet_door_id") or d.get("target") or "", "pos": c, "half": h,
                        "price": int(float(cost)) if cost not in (None, "") else None,
                        "debris": "debris" in str(d.get("targetname", "")).lower(), "src": "plan trigger",
                        "zones": [z for z in (d.get("zone_a"), d.get("zone_b")) if z]})
        for b in r.get("door_brushes", []) or []:
            bb = b.get("bbox")
            if not bb:
                continue
            c = [(bb[0][i] + bb[1][i]) / 2.0 for i in range(3)]
            h = [max(8.0, (bb[1][i] - bb[0][i]) / 2.0) for i in range(3)]
            tx, ty = (64.0, h[1]) if h[0] <= h[1] else (h[0], 64.0)
            out.append({"id": b.get("targetname") or "", "pos": [c[0], c[1], bb[0][2] + 48.0], "half": [tx, ty, 48.0],
                        "price": None, "debris": "debris" in str(b.get("script_string", "")).lower()
                        or "debris" in str(b.get("targetname", "")).lower(), "src": "plan door brush"})
    return out


def _new_door(proj, x, y, z, half, price, why, opens, debris=False, did=None):
    did = did if did and not any(o.get("id") == did for o in proj.get("doors", [])) else M.new_id(proj, "door_new")
    d = {"id": did, "price": int(price), "zone_a": "", "zone_b": "", "opens": [], "flag": "enter_" + did,
         "trigger": {"center": M.rd([x, y, z]), "half": M.rd(list(half[:2]) + [48.0])}, "why": why, "auto_doors": 1}
    if debris:
        d["marker_kind"] = "zombie_debris"
    M.set_door_opens(proj, d, opens)
    proj["doors"].append(d)
    _slab_for(proj, d)
    return d


def _zone_room(proj, z, pos, reach=256.0):
    """the room of zone z on the trigger's floor nearest the trigger (within reach) or None"""
    MI = _mi()
    pt = {"x0": pos[0], "x1": pos[0], "y0": pos[1], "y1": pos[1]}
    best = None
    for r in proj["rooms"]:
        if r.get("zone") != z or abs(float(r["bounds"].get("floor_z", 0.0)) - (pos[2] - 48.0)) > 200.0:
            continue
        g = MI._box_gap(r["bounds"], pt)
        if g <= reach and (best is None or g < best[0]):
            best = (g, r["id"])
    return best[1] if best else None


def _add_plan_doors(proj, plan_path, log):
    R = _reach()
    added = []
    have = [(d["id"], d["trigger"]["center"]) for d in proj.get("doors", [])]
    zone = {r["id"]: r.get("zone") for r in proj["rooms"]}
    for pd in plan_doors(proj, plan_path):
        if pd["id"] and any(pd["id"] == i for i, _c in have):
            continue
        if any(math.hypot(pd["pos"][0] - c[0], pd["pos"][1] - c[1]) < PLAN_NEAR for _i, c in have):
            continue
        tmp = {"trigger": {"center": pd["pos"], "half": pd["half"]}}
        near = R.door_rooms(proj, tmp)
        rooms = near[:2]
        zr = [next((r for r in near if zone.get(r) == z), None) or _zone_room(proj, z, pd["pos"])
              for z in pd.get("zones", [])]
        if len(zr) == 2 and all(zr) and zr[0] != zr[1]:
            rooms = zr                          # the BO3 zones of the two sides

        if len(rooms) < 2:
            log("plan door %s at %d %d: fewer than two rooms near it - skipped" % (pd["id"] or "?", pd["pos"][0], pd["pos"][1]))
            continue
        d = _new_door(proj, pd["pos"][0], pd["pos"][1], pd["pos"][2], pd["half"], pd["price"] or 1000,
                      "bo3 %s %s" % (pd["src"], pd["id"]), rooms, pd["debris"], did=pd["id"] or None)
        if pd["price"] is not None:
            d["price_from"] = "bo3 zombie_cost"
        have.append((d["id"], d["trigger"]["center"]))
        added.append({"door": d["id"], "why": d["why"], "opens": d["opens"], "price": d["price"]})
    return added


def _gated_zone_pairs(proj):
    by = {r["id"]: r for r in proj["rooms"]}
    out = {}
    for d in proj.get("doors", []):
        o = [x for x in d.get("opens", []) if x in by]
        if len(o) >= 2 and by[o[0]].get("zone") != by[o[1]].get("zone"):
            out.setdefault(frozenset((by[o[0]]["zone"], by[o[1]]["zone"])), d)
    return out


def _add_gap_doors(proj, links, log):
    """openings that let players walk round an existing door: doorway-wide ones get a door, wide ones are reported"""
    by = {r["id"]: r for r in proj["rooms"]}
    gated = _gated_zone_pairs(proj)
    added, wide = [], []
    door_pairs = {frozenset(d.get("opens", [])[:2]) for d in proj.get("doors", []) if len(d.get("opens", [])) >= 2}
    for lk in links:
        ra, rb = by[lk["a"]], by[lk["b"]]
        if ra.get("zone") == rb.get("zone") or frozenset((lk["a"], lk["b"])) in door_pairs:
            continue
        g = gated.get(frozenset((ra.get("zone"), rb.get("zone"))))
        if g is None or lk["slabs"]:
            continue
        for lo, hi in lk["runs"]:
            width = hi - lo + 2 * WALL_CLEAR
            if width < GAP_MIN:
                continue
            mid = (lo + hi) / 2.0
            x, y = (lk["coord"], mid) if lk["axis"] == 0 else (mid, lk["coord"])
            if width > GAP_MAX:
                wide.append({"rooms": [lk["a"], lk["b"]], "pos": [round(x), round(y)], "width": round(width),
                             "bypasses": g["id"], "text": "%s|%s opening %d wide at %d %d walks round door %s "
                             "(too wide for a door: needs a wall)" % (lk["a"], lk["b"], width, x, y, g["id"])})
                continue
            fz = max(float(ra["bounds"].get("floor_z", 0.0)), float(rb["bounds"].get("floor_z", 0.0)))
            half = (64.0, width / 2.0) if lk["axis"] == 0 else (width / 2.0, 64.0)
            d = _new_door(proj, x, y, fz + 48.0, half, g.get("price", 1000),
                          "gap: %d-wide opening round %s" % (width, g["id"]), [lk["a"], lk["b"]], is_debris(g))
            d["companion_of"] = g["id"]         # priced like the door it closes the way round
            added.append({"door": d["id"], "why": d["why"], "opens": d["opens"], "price": d["price"]})
    return added, wide


def _arena(proj, survival):
    a = proj.get("import", {}).get("arena") or {}
    if survival is False or (not a and not survival):
        return None
    if not a.get("center") or not a.get("radius"):
        return {"center": None, "radius": 0, "paid": bool(proj.get("survival_paid_doors"))}
    return {"center": a["center"], "radius": float(a["radius"]),
            "paid": bool(a.get("paid_doors") or proj.get("survival_paid_doors"))}


def in_arena(proj, arena, pos):
    if not arena:
        return False
    if not arena.get("center"):
        return True         # survival with no known centre: the whole pack is the arena
    p7 = M.to_bo7(proj, pos[0], pos[1], pos[2] if len(pos) > 2 else 0.0)
    return math.hypot(p7[0] - arena["center"][0], p7[1] - arena["center"][1]) <= arena["radius"]


def _price_all(proj, reprice, survival, new_ids, log):
    MI = _mi()
    need = MI._room_doors(proj)
    depth = door_depths(proj, need)
    arena = _arena(proj, survival)
    out = []
    doors = sorted(proj.get("doors", []), key=lambda d: 1 if d.get("companion_of") else 0)
    final = {}
    for d in doors:
        old = int(d.get("price", 0) or 0)
        final[d["id"]] = old
        if d.get("companion_of") in final:
            new, why = final[d["companion_of"]], "same as %s (its way round)" % d["companion_of"]
        elif arena and not arena["paid"] and in_arena(proj, arena, d["trigger"]["center"]):
            new, why = 0, "free inside the Survival arena"
            d["survival_free"] = 1
        else:
            dep = depth.get(d["id"])
            if dep is None:
                continue
            if price_locked(d) and not reprice and d["id"] not in new_ids:
                continue
            if d["id"] in new_ids and d.get("price_from") and not reprice:
                continue
            new, why = depth_price(dep, is_debris(d)), "depth %d%s" % (dep, " debris" if is_debris(d) else "")
        final[d["id"]] = new
        if new != old:
            d["price"] = new
            d["price_auto"] = why
            out.append({"door": d["id"], "old": old, "new": new, "why": why})
    return out


def bypassed_doors(proj, links=None):
    """doors whose two rooms are joined anyway without buying anything (open borders only, no pads)"""
    links = links if links is not None else open_links(proj)
    adj = {}
    for lk in links:
        if lk["runs"] and not lk["slabs"]:
            adj.setdefault(lk["a"], set()).add(lk["b"])
            adj.setdefault(lk["b"], set()).add(lk["a"])
    out = []
    for d in proj.get("doors", []):
        o = d.get("opens", [])
        if len(o) < 2:
            continue
        seen, st = {o[0]}, [o[0]]
        while st:
            u = st.pop()
            for v in adj.get(u, ()):
                if v not in seen:
                    seen.add(v)
                    st.append(v)
        if o[1] in seen:
            out.append(d["id"])
    return out


def propose(project, dry_run=True, out=None, log=print, reprice=False, survival=None, plan_path=None, gaps=True):
    """-> {"added", "fixed", "repriced", "wide_gaps", "bypassed_before", "bypassed_after", "reach_before",
    "reach_after", "doors_before", "doors_after", "project" (the copy), "written"}"""
    R = _reach()
    src, proj = _load(project)
    before = R.reach_map(proj)["counts"]
    n0 = len(proj.get("doors", []))
    links0 = open_links(proj) if gaps else []
    byp0 = bypassed_doors(proj, links0) if gaps else []
    fixed = _fix_existing(proj, log)
    added = _add_plan_doors(proj, plan_path, log)
    wide = []
    if gaps:
        g_added, wide = _add_gap_doors(proj, open_links(proj), log)
        added += g_added
    new_ids = {a["door"] for a in added}
    repriced = _price_all(proj, reprice, survival, new_ids, log)
    after = R.reach_map(proj)["counts"]
    byp1 = bypassed_doors(proj) if gaps else []
    res = {"added": added, "fixed": fixed, "repriced": repriced, "wide_gaps": wide, "bypassed_before": byp0,
           "bypassed_after": byp1, "reach_before": before, "reach_after": after, "doors_before": n0,
           "doors_after": len(proj.get("doors", [])), "project": proj, "written": None}
    log("%s: doors %d -> %d (added %d, fixed %d, repriced %d); wide gaps %d; bypassed doors %d -> %d; unreachable "
        "rooms %d -> %d" % (proj.get("map"), n0, res["doors_after"], len(added), len(fixed), len(repriced), len(wide),
                            len(byp0), len(byp1), before["unreachable"], after["unreachable"]))
    if not dry_run:
        import map_buyables as MB
        if out is None:
            if not src:
                raise ValueError("out= is needed when the project was given as a dict")
            out = os.path.join(os.path.dirname(src), "%s_doors.json" % os.path.splitext(os.path.basename(src))[0])
        proj.setdefault("log", []).append("%s map_doors_auto: %d added, %d fixed, %d repriced" % (
            time.strftime("%Y-%m-%d %H:%M"), len(added), len(fixed), len(repriced)))
        res["written"] = MB.save_copy(proj, out, src=src)
        log("written: %s" % res["written"])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--write", action="store_true", help="write the copy (default: dry run)")
    ap.add_argument("--out")
    ap.add_argument("--reprice", action="store_true")
    ap.add_argument("--survival", action="store_true")
    ap.add_argument("--no-gaps", action="store_true")
    a = ap.parse_args(argv)
    r = propose(a.project, dry_run=not a.write, out=a.out, reprice=a.reprice, survival=True if a.survival else None,
                gaps=not a.no_gaps)
    for k in ("added", "fixed", "repriced", "wide_gaps"):
        for x in r[k]:
            print("%-9s %s" % (k, x.get("text") or json.dumps(x)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
