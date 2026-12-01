"""host_wizard.py - which BO7 host map suits an imported map, and where does each of its levels go?

OFFLINE only (reads probe / survey / project files, never launches BO7). Two jobs for the Map Maker GUI:

  recommend(project_path, modes=("solo", "survival")) -> ranked list of host picks
        For every candidate host (Kowakujo zm_sat_hornet, Ashes zm_sat_firefly, Paradox zm_sat_mantis, Astra Malorum
        zm_sat_ruby, Totenreich zm_sat_locust) that has probe data: the best yaw-0 anchor (map_maker_core.auto_anchor,
        dead zones avoided; Survival: the start inside the arena radius), then a score breakdown:
          nav     rooms on host navmesh (nav_survey's self-test rule: 5 floor points, 96 sideways / 300 up-down)
          floor   share of room floor on navmesh (auto_anchor's 64-unit samples), start room share
          dead    room floor inside host dead zones (data\\maps\\host_deadzones.json)
          budget  host base entities (probe, or data\\maps\\host_measured.json when higher: Ashes 515, Kowakujo 455),
                  entities free per streamed room (map_import.unit_cap rule) and plan rooms whose tiles fit that
          arena   (survival) rooms within the arena radius (2500) of its centre: players outside end the match ~20 s
          walls   map_import.host_rank penalty for hosts whose thinnest wall class is too thick (Totenreich)
        Hosts without probe data, Survival arenas without a centre and hosts without an in-game nav survey
        (data\\nav_survey\\<host>.json; the probe grid is used instead) are listed in each pick's "notes".

  place_levels(project_path, host=None, out=None, dry_run=True, keep_links=True, mode="solo", max_shift=None)
        Multi-level maps (rooms carry "level"): every level (or every group of levels joined by a door / short stair
        pad that lines up now, when keep_links) gets its OWN offset on the host, start group first, then the largest:
        the spot (navmesh point under one of the group's biggest rooms) with the most rooms on navmesh, clear of the
        groups already placed and of the host dead zones (Survival: every room centre inside the arena).
        Teleport pads keep working (both ends move with their level); doors / short pads whose two levels get
        different offsets are reported as broken. Writes a COPY <map>_levels.json (map key <map>_lv) unless dry_run.

CLI:  py -3.12 tools\\host_wizard.py recommend <project.json> [--modes solo survival]
      py -3.12 tools\\host_wizard.py levels <project.json> [--host H] [--write] [--out p] [--free-links]
                                                           [--mode survival] [--max-shift N]
Reuses map_maker_core, map_import and nav_survey (imported, never edited).
"""
import argparse
import copy
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import map_maker_core as M  # noqa: E402
import map_import as MI  # noqa: E402
import nav_survey as NS  # noqa: E402

HOSTS = [("zm_sat_hornet", "Kowakujo"), ("zm_sat_firefly", "Ashes of the Damned"), ("zm_sat_mantis", "Paradox Junction"),
         ("zm_sat_ruby", "Astra Malorum"), ("zm_sat_locust", "Totenreich")]
ARENA_RADIUS = 2500.0       # Survival: players far outside the arena end the match in ~20 s
ARENA_MARGIN = 150.0        # map_import arena builds keep pads / rooms inside radius - 150
NAV_XY, NAV_TOL = 96.0, 300.0   # nav_survey / self-test rule
LINK_PAD_MAX = 384.0        # a pad shorter than this (XY) is a stair / door link, not a teleport
LINK_DOOR_NEAR = 256.0      # a door lines up when its trigger is within this of both rooms (XY)
LINK_SLACK = 32.0           # relative shift a physical link tolerates
GAP = 128.0                 # clear gap between placed groups
WEIGHTS = {"nav": 0.55, "start": 0.10, "budget": 0.15, "dead": 0.10, "arena": 0.10}


def _q(log):
    return log if log else (lambda *a: None)


# ===================================================================================================== navmesh data
_NM = {}


def navmap(host, log=None):
    """nav_survey NavMap of host: the in-game survey (data\\nav_survey\\<host>.json) MERGED with the geo probe grid so
    spots outside the survey area are known too; probe grid only when there is no survey. -> (NavMap, has_survey)"""
    if host in _NM:
        return _NM[host]
    p = os.path.join(NS.DATA_DIR, host + ".json")
    has = os.path.isfile(p)
    if not has:
        nm = NS.load_navmap(host, _q(log))
    else:
        d = M.load_json(p)
        pts = {(round(x), round(y)): lst for x, y, lst in d["points"]}
        _meta, pp = NS.probe_points(host)
        seen = {NS.NavMap.key(x, y) for x, y in pts}
        for (x, y), lst in pp.items():
            if NS.NavMap.key(x, y) not in seen:
                pts[(x, y)] = [list(n) for n in lst] or None
        nm = NS.NavMap(host, {"step": d.get("step", 128.0), "sources": d.get("sources", []),
                              "points": [[k[0], k[1], v] for k, v in pts.items()]})
    _NM[host] = (nm, has)
    return _NM[host]


def has_probe(host):
    return os.path.isfile(M.probe_path(host)) and M.probe_valid(host)[0]


# ===================================================================================================== rooms + links
def _rooms(proj):
    """plan rooms (what the self-test counts) with level (None -> 0), 5 floor points from the BO3 anchor, centre"""
    rooms, src = NS.plan_rooms(proj)
    pts = NS.room_points(proj, rooms)
    out = []
    for r, rp in zip(rooms, pts):
        b = r["bounds"]
        out.append({"id": r["id"], "level": r.get("level") or 0, "bounds": b, "pts": rp, "c": rp[0],
                    "area": (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])})
    return out, src


def _plan_tiles(proj):
    p = os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
    try:
        return {r["room"]: int(r.get("tiles", 0) if not isinstance(r.get("tiles"), list) else len(r["tiles"]))
                for r in M.load_json(p)["rooms"]}
    except Exception:  # noqa: BLE001
        return {}


def _near_rect(p, b, d):
    return b["x0"] - d <= p[0] <= b["x1"] + d and b["y0"] - d <= p[1] <= b["y1"] + d


def links(proj):
    """every link between two levels: pads (teleport, or a short 'stair' pad) and doors whose rooms are on two levels.
    -> [{id, kind, la, lb, physical, aligned (lines up now)}]"""
    lv = {r["id"]: r.get("level", 0) for r in proj["rooms"]}
    rb = {r["id"]: r["bounds"] for r in proj["rooms"]}
    out = []
    for pd in proj.get("pads", []) or []:
        la, lb = pd.get("level_a", 0), pd.get("level_b", 0)
        if la == lb:
            continue
        d = math.hypot(pd["a"][0] - pd["b"][0], pd["a"][1] - pd["b"][1])
        out.append({"id": pd["id"], "kind": "pad", "la": la, "lb": lb, "physical": d <= LINK_PAD_MAX,
                    "aligned": d <= LINK_PAD_MAX, "why": pd.get("why", ""), "len": round(d)})
    for dr in proj.get("doors", []) or []:
        ops = [o for o in dr.get("opens", []) or [] if o in lv]
        lvs = sorted({lv[o] for o in ops})
        if len(lvs) < 2:
            continue
        c = dr["trigger"]["center"]
        al = all(_near_rect(c, rb[o], LINK_DOOR_NEAR) for o in ops)
        out.append({"id": dr["id"], "kind": "door", "la": lv[ops[0]], "lb": next(lv[o] for o in ops if lv[o] != lv[ops[0]]),
                    "physical": True, "aligned": al, "why": dr.get("why", "")})
    return out


def _groups(levels, lks, keep_links):
    """union levels joined by a physical link that lines up now (keep_links) -> {level: group id (its min level)}"""
    par = {l: l for l in levels}

    def f(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    if keep_links:
        for k in lks:
            if k["physical"] and k["aligned"] and k["la"] in par and k["lb"] in par:
                a, b = f(k["la"]), f(k["lb"])
                if a != b:
                    par[max(a, b)] = min(a, b)
    return {l: f(l) for l in levels}


# ===================================================================================================== scoring helpers
def _count(nm, rooms, off):
    """rooms on navmesh / unknown with the BO3 anchor at off (yaw 0) -> (on, unknown, per-room states)"""
    on, unk, st = NS.score(nm, [r["pts"] for r in rooms], off, NAV_XY, NAV_TOL, True)
    return on, unk, st


def _bucket_hit(nm, x, y, z):
    for n in nm.nav.get(NS.NavMap.key(x, y), ()):
        if abs(n[2] - z) < NAV_TOL:
            return True
    return False


def _cells(rooms, off, gap=GAP):
    """128-unit cells covered by the rooms (padded by gap) at offset off"""
    out = set()
    for r in rooms:
        b = r["bounds"]
        x0, y0 = b["x0"] - r["_a3"][0] + off[0] - gap, b["y0"] - r["_a3"][1] + off[1] - gap
        x1, y1 = b["x1"] - r["_a3"][0] + off[0] + gap, b["y1"] - r["_a3"][1] + off[1] + gap
        for i in range(int(math.floor(x0 / 128.0)), int(math.floor(x1 / 128.0)) + 1):
            for j in range(int(math.floor(y0 / 128.0)), int(math.floor(y1 / 128.0)) + 1):
                out.add((i, j))
    return out


def _dead_cells(host):
    out = set()
    for x0, y0, x1, y1 in M.host_deadzones(host):
        for i in range(int(math.floor(x0 / 128.0)), int(math.floor(x1 / 128.0)) + 1):
            for j in range(int(math.floor(y0 / 128.0)), int(math.floor(y1 / 128.0)) + 1):
                out.add((i, j))
    return out


def _arena(host, name=None):
    """the host's Survival arena with a centre -> (name, (x, y, radius)) or (None, None) + why"""
    arenas = M.load_arenas().get("hosts", {}).get(host, {})
    for an in ([name] if name else list(arenas)):
        if an not in arenas:
            continue
        _h, a = M.arena_info(an, host)
        if a and a.get("center"):
            return an, (float(a["center"][0]), float(a["center"][1]), float(a.get("radius", ARENA_RADIUS) or ARENA_RADIUS))
    return None, ("no arena listed" if not arenas else "arena(s) %s have no centre yet (v1.1 probe in Survival)"
                  % ", ".join(arenas))


def _in_arena(rooms, off, reg, margin=ARENA_MARGIN):
    return sum(1 for r in rooms if math.hypot(off[0] + r["c"][0] - reg[0], off[1] + r["c"][1] - reg[1]) <= reg[2] - margin)


def _budget(proj, host, tiles):
    """host base entities + free per streamed room (map_import rules) + plan rooms whose tiles fit it"""
    q = copy.deepcopy(proj)
    q["bo7map"] = host
    try:
        ents = int(M.probe_values(host).get("entities"))
        q["budget"]["base"] = 520 if ents > 650 else ents
    except (TypeError, ValueError):
        pass
    base = MI.host_base(q)
    try:
        free = MI.room_free(q)
    except Exception:  # noqa: BLE001
        free = q["budget"]["cap"] - MI.WORK_MARGIN - base - int(q["budget"].get("visible", 0) or 0)
    unit = max(0, free // MI.ROOM_SHARE)
    fit = sum(1 for t in tiles.values() if t <= unit) if tiles else None
    return {"base": base, "cap": q["budget"]["cap"], "free_per_room": free, "unit_cap": unit,
            "plan_rooms_fit_budget": fit, "plan_rooms": len(tiles) or None,
            "score": max(0.0, min(1.0, free / 300.0))}


# ===================================================================================================== recommend
def recommend(project_path, modes=("solo", "survival"), hosts=None, log=print):
    """-> ranked list of dicts {host, title, mode, arena, anchor_bo7, yaw, score, breakdown{...}, notes[...]}"""
    log = _q(log)
    proj = M.load_project(project_path) if isinstance(project_path, str) else copy.deepcopy(project_path)
    rooms, rsrc = _rooms(proj)
    tiles = _plan_tiles(proj)
    nlev = len({r["level"] for r in rooms})
    out, skipped = [], []
    for h, title in (hosts or HOSTS):
        if not has_probe(h):
            skipped.append({"host": h, "title": title, "why": "no valid geo probe (kronos\\geo_port_probe\\%s.json)" % h})
            log("host %s (%s): NO probe data - skipped" % (h, title))
            continue
        nm, has_survey = navmap(h)
        bud = _budget(proj, h, tiles)
        try:
            thick_rank, thick = MI.host_rank(h, 1.0)
        except Exception:  # noqa: BLE001
            thick_rank, thick = 1.0, None
        for mode in modes:
            notes = []
            if not has_survey:
                notes.append("no in-game nav survey for %s: probe grid only (coarser, 'unknown' outside its spots)" % h)
            region, an = None, None
            if mode == "survival":
                an, reg = _arena(h)
                if an is None:
                    notes.append("Survival: %s" % reg)
                    out.append({"host": h, "title": title, "mode": mode, "arena": None, "anchor_bo7": None, "yaw": 0,
                                "score": 0.0, "breakdown": {"budget": bud}, "notes": notes, "usable": False})
                    continue
                region = reg
            q = copy.deepcopy(proj)
            q["bo7map"] = h
            t0 = time.time()
            res = M.auto_anchor(q, flat_tol=MI.IMPORT_FLAT_TOL, region=region)
            if res is None:
                notes.append("no navmesh spot%s" % (" in the arena" if region else ""))
                out.append({"host": h, "title": title, "mode": mode, "arena": an, "anchor_bo7": None, "yaw": 0,
                            "score": 0.0, "breakdown": {"budget": bud}, "notes": notes, "usable": False})
                continue
            pick = res["best_yaw0"]
            # candidates: auto_anchor's (floor + start room), nav_survey fit's best (rooms on navmesh, self-test rule)
            # and the project's own anchor on its own host; the most rooms on navmesh wins (start room on first)
            cands = [("auto_anchor", pick["anchor_bo7"])]
            try:
                wf = NS.fit(dict(q, anchor_bo7=pick["anchor_bo7"], yaw=0), log=lambda *a: None, top=3,
                            arena=an if region else None, use_arena=False,
                            cand_stride=max(1, len(nm.points) // 2500))
                cands += [("nav_fit", b["anchor_bo7"]) for b in wf["best"]]
            except Exception as e:  # noqa: BLE001
                notes.append("nav fit failed: %s" % e)
            if h == proj["bo7map"]:
                cands.append(("current", proj["anchor_bo7"]))
            pts_si = M._room_samples(q)
            best_c = None
            for src, c in cands:
                c = [float(v) for v in c]
                if region and math.hypot(c[0] - region[0], c[1] - region[1]) > region[2]:
                    continue
                on_c, unk_c, _ = _count(nm, rooms, c)
                fs_c = M.fit_score(q, c, 0, MI.IMPORT_FLAT_TOL, pts_si)
                k = (fs_c["start"] >= 0.5, on_c, fs_c["total"])
                if best_c is None or k > best_c[0]:
                    best_c = (k, src, c, on_c, unk_c, fs_c)
            _k, asrc, a7, on, unk, fs = best_c
            a7 = [round(v, 1) for v in a7]
            bd = {"rooms": len(rooms), "room_source": rsrc, "levels": nlev,
                  "rooms_on_nav": on, "rooms_unknown": unk, "nav": round(on / float(max(1, len(rooms))), 3),
                  "floor_on_nav": fs["total"], "start_room": fs["start"], "dead": fs.get("dead") or 0.0,
                  "dead_zone": pick.get("dead_zone"), "anchor_from": asrc, "budget": bud,
                  "thinnest_wall": round(thick) if thick else None, "wall_factor": thick_rank}
            if pick.get("dead_zone") == "unavoidable":
                notes.append("every spot touches a host dead zone")
            if region:
                ina = _in_arena(rooms, a7, region)
                bd.update({"arena_centre": [round(v) for v in region[:2]], "arena_radius": region[2],
                           "rooms_in_arena": ina, "arena": round(ina / float(max(1, len(rooms))), 3)})
                if ina < len(rooms):
                    notes.append("%d of %d rooms lie outside the Survival arena (players there end the match in ~20 s)"
                                 % (len(rooms) - ina, len(rooms)))
            arena_part = bd.get("arena", 1.0)
            s = (WEIGHTS["nav"] * bd["nav"] + WEIGHTS["start"] * bd["start_room"] + WEIGHTS["budget"] * bud["score"]
                 + WEIGHTS["dead"] * (1.0 - bd["dead"]) + WEIGHTS["arena"] * arena_part) * thick_rank
            bd["weights"] = WEIGHTS
            out.append({"host": h, "title": title, "mode": mode, "arena": an, "anchor_bo7": a7, "yaw": 0,
                        "score": round(s, 4), "breakdown": bd, "notes": notes, "usable": True})
            log("%-15s %-8s %s rooms on nav %3d/%d (unknown %d)  floor %4.1f%%  start %3.0f%%  dead %.1f%%  base %d "
                "free/room %d%s  score %.3f  (%.1f s)" % (
                    h, mode, ("arena %-6s" % an) if an else "", on, len(rooms), unk, 100 * fs["total"],
                    100 * fs["start"], 100 * bd["dead"], bud["base"], bud["unit_cap"],
                    "  in arena %d" % bd["rooms_in_arena"] if region else "", s, time.time() - t0))
    out.sort(key=lambda r: (-r["usable"], -r["score"]))
    for i, r in enumerate(out):
        r["rank"] = i + 1
    if skipped:
        out.append({"host": None, "skipped": skipped})
    return out


# ===================================================================================================== level placement
MAX_CANDS = 6000    # navmesh points tried per group (every k-th on big probe grids: Ashes has 7407)


def _place_group(nm, grp, a7, occupied, reg, max_shift, start_id, cur_off, refs=4, top=80, extra=()):
    """best offset (BO3 anchor landing, yaw 0) for one group of rooms -> (key, off) or None.
    extra: more offsets to try (the whole-map fit's best anchors)"""
    big = sorted(grp, key=lambda r: -r["area"])[:refs]
    cands = [tuple(e) for e in extra]
    pts = nm.points
    if len(pts) * len(big) > MAX_CANDS:
        pts = pts[::int(math.ceil(len(pts) * len(big) / float(MAX_CANDS)))]
    for nx, ny, nz in pts:
        for r in big:
            c = r["c"]
            off = (nx - c[0], ny - c[1], nz - c[2])
            if max_shift is not None and math.hypot(off[0] - cur_off[0], off[1] - cur_off[1]) > max_shift:
                continue
            cands.append(off)
    cands.append(tuple(cur_off))
    # coarse: room centres whose 128 bucket has navmesh at that height
    scored = []
    for off in cands:
        hit = sum(1 for r in grp if _bucket_hit(nm, off[0] + r["c"][0], off[1] + r["c"][1], off[2] + r["c"][2]))
        scored.append((hit, -math.hypot(off[0] - cur_off[0], off[1] - cur_off[1]), off))
    scored.sort(key=lambda s: (-s[0], -s[1]))
    scored = [(0, 0, tuple(e)) for e in extra] + scored      # the whole-map fit's anchors always get the exact test
    best, tried, seen = None, 0, set()
    for _h, _d, off in scored:
        k = (round(off[0] / 64.0), round(off[1] / 64.0))
        if k in seen:
            continue
        seen.add(k)
        if occupied and _cells(grp, off) & occupied:
            continue
        if reg and _in_arena(grp, off, reg) < len(grp):
            continue
        on, unk, st = _count(nm, grp, off)
        s_on = 1 if (start_id and any((r["id"] == start_id or r["id"].startswith(start_id + "_")) and s == "nav" for r, s in zip(grp, st))) else 0
        key = (s_on, on, -unk, -math.hypot(off[0] - cur_off[0], off[1] - cur_off[1]))
        if best is None or key > best[0]:
            best = (key, off)
        tried += 1
        if tried >= top:
            break
    return best


def _nearest_clear(grp, cur, occupied, step=256.0):
    """nearest offset (rings of step) where the group overlaps nothing placed (reached by its pads anyway)"""
    for rad in range(1, 200):
        for di in range(-rad, rad + 1):
            for dj in ((-rad, rad) if abs(di) != rad else range(-rad, rad + 1)):
                off = (cur[0] + di * step, cur[1] + dj * step, cur[2])
                if not (_cells(grp, off) & occupied):
                    return off
    return cur


def place_levels(project_path, host=None, out=None, dry_run=True, keep_links=True, mode="solo", arena=None,
                 max_shift=None, log=print):
    """per-level (per link group) placement on host (default: the project's). -> report dict; writes a COPY
    <map>_levels.json unless dry_run. keep_links: levels joined by a door / short pad that lines up now move together."""
    log = _q(log)
    path = project_path if isinstance(project_path, str) else None
    proj = M.load_project(project_path) if path else copy.deepcopy(project_path)
    host = host or proj["bo7map"]
    if not has_probe(host):
        raise SystemExit("no probe data for %s" % host)
    nm, has_survey = navmap(host)
    rooms, rsrc = _rooms(proj)
    a3 = proj["anchor_bo3"]
    for r in rooms:
        r["_a3"] = a3
    if host != proj["bo7map"]:          # another host: start from its auto anchor
        q = copy.deepcopy(proj)
        q["bo7map"] = host
        reg0 = _arena(host, arena)[1] if mode == "survival" else None
        res = M.auto_anchor(q, flat_tol=MI.IMPORT_FLAT_TOL, region=reg0 if isinstance(reg0, tuple) else None)
        a7 = list(res["best_yaw0"]["anchor_bo7"]) if res else [float(v) for v in proj["anchor_bo7"]]
    else:
        a7 = [float(v) for v in proj["anchor_bo7"]]
    if float(proj.get("yaw", 0) or 0) % 360:
        log("note: project yaw %s ignored (the loader only uses yaw 0)" % proj.get("yaw"))
    reg, an = None, None
    if mode == "survival":
        an, reg = _arena(host, arena)
        if an is None:
            log("Survival: %s -> placed as solo" % reg)
            reg = None
    lks = links(proj)
    levels = sorted({r["level"] for r in rooms} | {r.get("level", 0) for r in proj["rooms"]})
    gid = _groups(levels, lks, keep_links)
    groups = {}
    for r in rooms:
        groups.setdefault(gid[r["level"]], []).append(r)
    start_id = M.room_at(proj["rooms"], a3[0], a3[1])
    g0 = gid.get(0, min(groups))
    on0, unk0, st0 = _count(nm, rooms, a7)
    log("%s on %s: %d rooms (%s), %d levels in %d groups (%s), %d links; whole-map now %d/%d on navmesh (%d unknown)%s" % (
        proj["map"], host, len(rooms), rsrc, len(levels), len(groups), "links kept" if keep_links else "levels free",
        len(lks), on0, len(rooms), unk0, "" if has_survey else "  [no nav survey: probe grid]"))
    # whole-map best (nav_survey fit) for comparison
    wf = NS.fit(proj if host == proj["bo7map"] else dict(proj, bo7map=host, anchor_bo7=a7), log=lambda *a: None,
                top=5, use_arena=False, cand_stride=max(1, len(nm.points) // 3000))
    extra = [tuple(float(v) for v in b["anchor_bo7"]) for b in wf["best"]]
    whole_best = max([_count(nm, rooms, e)[0] for e in extra] + [on0])
    dead = _dead_cells(host)
    t0 = time.time()
    cur = tuple(a7)                         # where every group is now (all levels share the project anchor)
    before = {g: _count(nm, groups[g], cur) for g in groups}

    def one(g, occupied):
        grp = groups[g]
        bon = before[g][0]
        best = _place_group(nm, grp, a7, occupied, reg if (reg and (g == g0 or mode == "survival")) else None,
                            max_shift, start_id if g == g0 else None, cur, extra=extra)
        why = "moved"
        if best is None and reg:
            best = _place_group(nm, grp, a7, occupied, None, max_shift, start_id if g == g0 else None, cur, extra=extra)
            why = "moved (OUTSIDE the arena: no clear spot inside)"
        if best is None:
            off, why = cur, "kept (no clear navmesh spot)"
            if _cells(grp, cur) & occupied:      # its spot now overlaps a placed level / dead zone: nearest clear spot
                off, why = _nearest_clear(grp, cur, occupied), "moved off navmesh (no clear navmesh spot left)"
        else:
            off = best[1]
            if best[0][1] <= bon and not (_cells(grp, cur) & occupied):
                off, why = cur, "kept"
        return off, why

    def run(order):
        offs, whys, occupied = {}, {}, set(dead)
        for g in order:
            offs[g], whys[g] = one(g, occupied)
            occupied |= _cells(groups[g], offs[g])
        # refinement: every group again, with all the others placed (keeps a change only when it gains rooms)
        for g in order[1:]:
            occ = set(dead)
            for h, o in offs.items():
                if h != g:
                    occ |= _cells(groups[h], o)
            o2, w2 = one(g, occ)
            if _count(nm, groups[g], o2)[0] > _count(nm, groups[g], offs[g])[0]:
                offs[g], whys[g] = o2, w2 + " (2nd pass)"
        tot = sum(_count(nm, groups[g], o)[0] for g, o in offs.items())
        return tot, offs, whys
    rest = [g for g in groups if g != g0]
    orders = {"largest first": sorted(rest, key=lambda g: -len(groups[g])),
              "best covered now first": sorted(rest, key=lambda g: (-before[g][0], -len(groups[g]))),
              "best share now first": sorted(rest, key=lambda g: (-before[g][0] / float(len(groups[g])), -len(groups[g])))}
    tries = {name: run([g0] + o) for name, o in orders.items()}
    oname = max(tries, key=lambda k: tries[k][0])
    _tot, offs, whys = tries[oname]
    log("group orders tried: %s -> using '%s'" % (", ".join("%s %d" % (k, v[0]) for k, v in tries.items()), oname))
    rep = []
    for g in [g0] + orders[oname]:
        grp, off = groups[g], offs[g]
        on, unk, _ = _count(nm, grp, off)
        d = (off[0] - a7[0], off[1] - a7[1], off[2] - a7[2])
        rep.append({"group": g, "levels": sorted({r["level"] for r in grp}), "rooms": len(grp), "before": before[g][0],
                    "after": on, "unknown": unk, "shift": [round(v) for v in d], "what": whys[g],
                    "in_arena": _in_arena(grp, off, reg) if reg else None})
    # result
    lvl_off = {l: offs[gid[l]] for l in levels if gid[l] in offs}
    on1 = sum(x["after"] for x in rep)
    unk1 = sum(x["unknown"] for x in rep)
    d0 = offs[g0]

    def rel(l):          # BO3-frame shift of a level relative to the start group (yaw 0)
        o = lvl_off.get(l, d0)
        return (o[0] - d0[0], o[1] - d0[1], o[2] - d0[2])
    broken, kept, tele = [], [], []
    for k in lks:
        ra, rb = rel(k["la"]), rel(k["lb"])
        same = math.hypot(ra[0] - rb[0], ra[1] - rb[1]) <= LINK_SLACK and abs(ra[2] - rb[2]) <= LINK_SLACK
        if not k["physical"]:
            tele.append(k["id"])
        elif not k["aligned"]:
            kept.append(k["id"] + " (already apart before)")
        elif same:
            kept.append(k["id"])
        else:
            broken.append({"id": k["id"], "kind": k["kind"], "levels": [k["la"], k["lb"]], "why": k["why"]})
    result = {"project": path or proj["map"], "host": host, "mode": mode, "arena": an, "has_survey": has_survey,
              "rooms": len(rooms), "room_source": rsrc, "levels": len(levels), "groups": len(groups),
              "keep_links": keep_links, "before": on0, "whole_map_best": whole_best, "after": on1,
              "unknown_after": unk1, "anchor_bo7": [round(v, 1) for v in d0],
              "level_shifts": {str(l): [round(v) for v in rel(l)] for l in levels},
              "placement": rep, "links": {"total": len(lks), "teleport_pads_ok": len(tele), "kept": kept,
                                         "broken": broken},
              "seconds": round(time.time() - t0, 1), "written": None}
    log("per-level placement: %d/%d rooms on navmesh (whole map now %d, whole-map best %d), %d unknown; links: %d "
        "teleport pads ok, %d physical kept, %d BROKEN (%.1f s)" % (
            on1, len(rooms), on0, whole_best, unk1, len(tele), len(kept), len(broken), result["seconds"]))
    for x in rep:
        if x["after"] != x["before"] or x["what"] != "kept":
            log("  levels %-14s %3d rooms: %3d -> %3d on nav  shift %s  %s" % (
                ",".join(map(str, x["levels"]))[:14], x["rooms"], x["before"], x["after"], x["shift"], x["what"]))
    for b in broken:
        log("  BROKEN %s %s between levels %d and %d (%s)" % (b["kind"], b["id"], b["levels"][0], b["levels"][1], b["why"]))
    if not dry_run:
        cp = _apply(proj, host, d0, {l: rel(l) for l in levels})
        cp["map"] = (proj["map"] + "_lv")[:40]
        cp["title"] = proj.get("title", proj["map"]) + " (per-level placement)"
        cp["anchor_note"] = "host_wizard place_levels %s: %d/%d rooms on host navmesh (was %d)" % (
            M.now(), on1, len(rooms), on0)
        cp.setdefault("log", []).append(cp["anchor_note"])
        cp.setdefault("import", {})["host_wizard_levels"] = {k: result[k] for k in (
            "before", "after", "whole_map_best", "level_shifts", "links", "keep_links", "mode", "arena")}
        dst = out or os.path.join(M.MAPS_DIR, proj["map"] + "_levels.json")
        if path and os.path.abspath(dst) == os.path.abspath(path):
            raise ValueError("out must not be the original project")
        M.save_project(cp, dst)
        result["written"] = dst
        log("wrote the copy %s (map key %s); the original is unchanged" % (dst, cp["map"]))
    return result


def _apply(proj, host, a7, shifts):
    """copy of proj on host with anchor a7 and each level shifted (BO3 frame) - same objects as map_import.level_fit"""
    cp = copy.deepcopy(proj)
    cp["bo7map"] = host
    cp["bo7_title"] = MI.HOST_TITLES.get(host, host)
    cp["anchor_bo7"] = [round(v, 1) for v in a7]
    cp["yaw"] = 0
    lv = {r["id"]: r.get("level", 0) for r in cp["rooms"]}

    def mv(p, li):
        m = shifts.get(li, (0.0, 0.0, 0.0))
        p[0] += m[0]
        p[1] += m[1]
        if len(p) > 2:
            p[2] += m[2]
    for r in cp["rooms"]:
        m = shifts.get(r.get("level", 0), (0.0, 0.0, 0.0))
        b = r["bounds"]
        b["x0"] += m[0]
        b["x1"] += m[0]
        b["y0"] += m[1]
        b["y1"] += m[1]
        b["floor_z"] += m[2]
        b["ceiling_z"] += m[2]
    for w in cp.get("walls", []):
        li = lv.get(w.get("room"), 0)
        mv(w["center"], li)
        if "band" in w:
            m = shifts.get(li, (0.0, 0.0, 0.0))
            w["band"] = [w["band"][0] + m[2], w["band"][1] + m[2]]
    for d in cp.get("doors", []):
        mv(d["trigger"]["center"], lv.get((d.get("opens") or [None])[0], 0))
    for pd in cp.get("pads", []):
        mv(pd["a"], pd.get("level_a", 0))
        mv(pd["b"], pd.get("level_b", 0))
    for lay in ("zombie_spawns", "player_spawns", "props", "buys", "perks"):
        for o in cp.get(lay, []):
            if "pos" in o:
                mv(o["pos"], lv.get(o.get("room"), 0))
    return cp


# ===================================================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("recommend")
    r.add_argument("project")
    r.add_argument("--modes", nargs="+", default=["solo", "survival"])
    r.add_argument("--json", help="also write the result here")
    lv = sub.add_parser("levels")
    lv.add_argument("project")
    lv.add_argument("--host")
    lv.add_argument("--write", action="store_true", help="write the copy <map>_levels.json")
    lv.add_argument("--out")
    lv.add_argument("--free-links", action="store_true", help="every level on its own (doors / stairs may break)")
    lv.add_argument("--mode", default="solo", choices=["solo", "survival"])
    lv.add_argument("--arena")
    lv.add_argument("--max-shift", type=float)
    lv.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "recommend":
        res = recommend(a.project, tuple(a.modes))
        print("\nranked:")
        for x in res:
            if x.get("host") is None:
                for s in x["skipped"]:
                    print("  skipped %s: %s" % (s["host"], s["why"]))
                continue
            print("  %d. %-15s %-8s %-7s score %.3f  anchor %s  %s" % (
                x["rank"], x["host"], x["mode"], x["arena"] or "", x["score"], x["anchor_bo7"], "; ".join(x["notes"])))
    else:
        res = place_levels(a.project, a.host, a.out, not a.write, not a.free_links, a.mode, a.arena, a.max_shift)
    if getattr(a, "json", None):
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
