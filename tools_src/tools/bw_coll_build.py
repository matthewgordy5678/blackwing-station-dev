#!/usr/bin/env python3
"""bw_coll_build - config-driven collision build planner/verifier for Blackwing own maps.

Generalises Claude 2's bw_kino_coll3_build (which is hard-coded to Kino on
Ashes: one placement offset, cells 501/533, slots 11/20, one door). This tool
takes any map's collision boxes plus a JSON config and produces:

  * the per-cell box plan (door-gap walls dropped, stairs generated, apron
    and ground patches added) in the team's box format
    {middle, size, turn, part} in world coordinates;
  * the full offline verification coll3 runs: walk points standing on the
    planned boxes, ground height under a named exit point, door-gap rays
    and the stair profile (max rise between samples);
  * a build plan JSON the PC-side pack driver (bw_coll_pack.py) feeds to
    the team's codec (bo7_collision_boxes / bo7_native_map.pack_tiles).

The geometry core (ray vs oriented box) is pure Python and reimplements the
semantics coll3 gets from bo7_collision_boxes.hit: a hit is the fraction of
the segment a->b at which the ray enters the box. Axis-aligned boxes (the
overwhelming case in our maps) are exact; turned boxes are handled in
box-local space with turn read as (yaw, pitch, roll) degrees, the codec's own
convention (confirmed against bo7_collision_boxes.matrix(spin()) in rev2).

Config (JSON):
{
  "map": "zm_theater",
  "placement": [46412.0, -758.0, 60.0],          // world offset of map origin
  "boxes": "solid_boxes.json",                   // [{middle,size,turn,part}] map-local
  "walk_points": [[x, y, z], ...],               // map-local; or "points" in boxes file
  "cells": [                                     // host cells this build replaces
    {"cell": 501, "slot": 11, "x": [40960, 49152], "y": [-8192, 0]},
    {"cell": 533, "slot": 20, "x": [40960, 49152], "y": [0, 8192]}
  ],
  "door": {                                      // optional
    "gap_local": [-150.0, -1535.0, 150.0, -1425.0],   // x0 y0 x1 y1, map-local
    "stair_x_local": [-90.0, 90.0], "stair_y0_local": -1420.0,
    "landing": 80.0, "rise": 16.0, "tread": 28.0,
    "floor_top_world": 148.0, "ground_world": -126.0, "bottom_world": -170.0,
    "profile_from_y_local": -1380.0, "profile_to_offset": 120.0
  },
  "exit_out_local": [0.0, -1900.0, -170.0],      // optional ground check point
  "apron": {"nav_survey": "nav.json", "skip_within": 128.0},   // optional
  "ground_patches": "patches.json"               // optional [{middle,size,turn}] world
}

Usage:
    python bw_coll_build.py plan config.json [--out plan.json] [--report report.json]
"""
import argparse
import json
import math
import sys


# ---------------------------------------------------------------- geometry

def _rot_matrix(turn):
    """turn = (yaw, pitch, roll) DEGREES, exactly as bo7_collision_boxes.spin()/matrix() (checked numerically, rev2): the same
    quaternion formula, 'turned about z, then the new y, then the new x'. (rev1 read the tuple as (pitch, yaw, roll): wrong.)"""
    yaw, pitch, roll = turn
    a, b, c = (math.radians(v) / 2 for v in (yaw, pitch, roll))
    (sa, ca), (sb, cb), (sc, cc) = ((math.sin(v), math.cos(v)) for v in (a, b, c))
    x, y, z, w = (sc * cb * ca - cc * sb * sa, cc * sb * ca + sc * cb * sa, cc * cb * sa - sc * sb * ca, cc * cb * ca + sc * sb * sa)
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def ray_box_fraction(box, a, b):
    """Fraction s in [0,1] where segment a->b first enters the box, or None.

    Matches the semantics coll3 uses from bo7_collision_boxes.hit: callers
    recover the hit point as a + s * (b - a).
    """
    m = box["middle"]
    half = [s / 2.0 for s in box["size"]]
    turn = box.get("turn", (0.0, 0.0, 0.0))
    if any(abs(t) > 1e-9 for t in turn):
        R = _rot_matrix(turn)
        # world -> local: v' = R^T (v - middle)
        def to_local(v):
            d = [v[i] - m[i] for i in range(3)]
            return [R[0][i] * d[0] + R[1][i] * d[1] + R[2][i] * d[2] for i in range(3)]
        la, lb = to_local(a), to_local(b)
    else:
        la = [a[i] - m[i] for i in range(3)]
        lb = [b[i] - m[i] for i in range(3)]
    s_min, s_max = 0.0, 1.0
    for i in range(3):
        d = lb[i] - la[i]
        if abs(d) < 1e-12:
            if la[i] < -half[i] or la[i] > half[i]:
                return None
            continue
        t1 = (-half[i] - la[i]) / d
        t2 = (half[i] - la[i]) / d
        lo, hi = min(t1, t2), max(t1, t2)
        s_min, s_max = max(s_min, lo), min(s_max, hi)
        if s_min > s_max:
            return None
    return s_min


def first_hit_fraction(boxes, a, b):
    hits = [s for s in (ray_box_fraction(v, a, b) for v in boxes) if s is not None]
    return min(hits) if hits else None


# ---------------------------------------------------------------- checks

def stands_on(boxes, x, y, z, tol=18.0):
    """coll3 semantics: a ray from 64 above to 96 below the point must meet a
    box top within tol of the point's height."""
    s = first_hit_fraction(boxes, (x, y, z + 64), (x, y, z - 96))
    return s is not None and abs(64 - s * 160) <= tol


def ground_under(boxes, x, y, z, drop=256.0):
    """Height of the first box top below (x, y, z + 64), or None."""
    s = first_hit_fraction(boxes, (x, y, z + 64), (x, y, z - drop))
    return round(z + 64 - s * (64 + drop), 1) if s is not None else None


def door_checks(boxes, cfg, at):
    """Rays through the door gap plus the stair profile, as in coll3."""
    door = cfg["door"]
    door_z = door["floor_top_world"]
    rays = {}
    cx = at[0] + (door["gap_local"][0] + door["gap_local"][2]) / 2.0
    for dz in (20, 60, 100):
        a = (cx, door["profile_from_y_local"] + at[1], door_z + dz)
        b = (cx, door["gap_local"][1] - 175.0 + at[1], door_z + dz)
        rays[str(dz)] = "blocked" if first_hit_fraction(boxes, a, b) is not None else "open"
    prof = []
    y = door["profile_from_y_local"] + at[1]
    end_y = cfg["exit_out_world"][1] - door.get("profile_to_offset", 120.0)
    while y > end_y:
        prof.append((round(y), ground_under(boxes, cx, y, 200.0, drop=400.0)))
        y -= 8.0
    zs = [z for _y, z in prof if z is not None]
    rises = [abs(p - q) for p, q in zip(zs, zs[1:])]
    return {"gap_rays": rays, "stair_profile_samples": len(prof),
            "stair_profile_missing": sum(z is None for _y, z in prof),
            "stair_top": zs[0] if zs else None, "stair_bottom": zs[-1] if zs else None,
            "max_rise_between_8u_samples": max(rises) if rises else None}


# ---------------------------------------------------------------- planning

def drop_door_gap_walls(boxes, gap):
    gx0, gy0, gx1, gy1 = gap
    keep = [b for b in boxes if not (b.get("part") == "walls"
            and gx0 <= b["middle"][0] <= gx1 and gy0 <= b["middle"][1] <= gy1)]
    return keep, len(boxes) - len(keep)


def make_stairs(cfg, at):
    """Landing at the door floor, then steps down to the host ground height.
    Same algorithm as coll3's stairs(), parameterised."""
    door = cfg["door"]
    bottom = door["bottom_world"]
    top_z, end_z = door["floor_top_world"], door["ground_world"]
    x0, x1 = door["stair_x_local"][0] + at[0], door["stair_x_local"][1] + at[0]
    out = []

    def box(ya, yb, top):
        out.append({"middle": [(x0 + x1) / 2, (ya + yb) / 2, (top + bottom) / 2],
                    "size": [x1 - x0, abs(ya - yb), top - bottom],
                    "turn": [0.0, 0.0, 0.0], "part": "stairs"})

    y = door["stair_y0_local"] + at[1]
    box(y, y - door["landing"], top_z)
    y -= door["landing"]
    z = top_z
    while z - door["rise"] > end_z:
        z -= door["rise"]
        box(y, y - door["tread"], z)
        y -= door["tread"]
    box(y, y - 320.0, end_z)
    return out


def make_apron(cfg, at, map_boxes_world, cell_ids):
    """Flat ground boxes at navmesh heights on the host cells, skipped near
    the map's own floors (coll3 apron()). Nav survey: {points: [[x,y,hits]]},
    hits[0][2] = ground height; points are world coordinates."""
    nav = cfg["_nav"]
    floors = [b["middle"] for b in map_boxes_world if b.get("part") == "floors"]
    skip = cfg["apron"].get("skip_within", 128.0)
    cell_rects = [(c["x"], c["y"]) for c in cfg["cells"] if c["cell"] in cell_ids]
    out = []
    for x, y, hits in nav["points"]:
        if not hits:
            continue
        if not any(xr[0] <= x <= xr[1] and yr[0] <= y <= yr[1] for xr, yr in cell_rects):
            continue
        z = hits[0][2]
        if any(abs(fx - x) < skip and abs(fy - y) < skip for fx, fy, _fz in floors):
            continue
        out.append({"middle": [x, y, z - 8.0], "size": [136.0, 136.0, 16.0],
                    "turn": [0.0, 0.0, 0.0], "part": "apron"})
    return out


def cell_of(cfg, x, y):
    for c in cfg["cells"]:
        if c["x"][0] <= x <= c["x"][1] and c["y"][0] <= y <= c["y"][1]:
            return c["cell"]
    return None


def _mat_vec(M, v): return [sum(M[i][j] * v[j] for j in range(3)) for i in range(3)]


def _clip(b, g, step_up):
    """pieces of wall box b outside gap g (coll3_new12s.clip): cut along the box's own longest level axis."""
    M, s, m = _rot_matrix(b["turn"]), list(b["size"]), list(b["middle"])
    ax = [i for i in range(3) if math.hypot(M[0][i], M[1][i]) > .7]
    if not ax:
        return []
    i = max(ax, key=lambda k: s[k])
    d = [M[0][i], M[1][i], M[2][i]]
    t = [sum(d[k] * (c[k] - m[k]) for k in range(3)) for c in ((x, y, z) for x in (g[1], g[3]) for y in (g[2], g[4]) for z in (g[5] + step_up, g[6]))]
    out = []
    for lo, hi in ((-s[i] / 2, min(t)), (max(t), s[i] / 2)):
        if hi - lo >= 2.0:
            q = dict(b)
            sz = list(s); sz[i] = hi - lo
            q["middle"] = [m[k] + d[k] * (lo + hi) / 2 for k in range(3)]
            q["size"] = sz
            out.append(q)
    return out


def cut_door_gaps(boxes, gaps, walkers, step_up=18.0):
    """rev2 (from coll3_new12s.gaps_out): wall boxes reaching into a zombie-door gap (world coords: id, x0, y0, x1, y1, z0, z1, ...)
    above the door floor are cut to the part outside the gap; floors only when they start over the step; a box a walk point stands
    on stays whole. -> (kept, {gap id: boxes cut})"""
    keep, cut = [], {}
    for b in boxes:
        M = _rot_matrix(b["turn"])
        ext = [sum(abs(M[i][j]) * b["size"][j] / 2 for j in range(3)) for i in range(3)]
        bl = [b["middle"][i] - ext[i] for i in range(3)]
        bh = [b["middle"][i] + ext[i] for i in range(3)]
        hit = next((g for g in gaps if bl[0] < g[3] and bh[0] > g[1] and bl[1] < g[4] and bh[1] > g[2]
                    and bh[2] > g[5] + step_up and bl[2] < g[6]
                    and (b.get("part") == "walls" or bl[2] > g[5] + step_up)), None)
        if hit and any(bl[0] - 8 <= w[0] <= bh[0] + 8 and bl[1] - 8 <= w[1] <= bh[1] + 8 and abs(w[2] - bh[2]) <= step_up for w in walkers):
            hit = None
        if hit:
            cut[hit[0]] = cut.get(hit[0], 0) + 1
            keep += _clip(b, hit, step_up)
        else:
            keep.append(b)
    return keep, cut


def _norm(b, part=None):
    return {"middle": [float(v) for v in b["middle"]], "size": [float(v) for v in b["size"]],
            "turn": [float(v) for v in b.get("turn", (0, 0, 0))], "part": part if part is not None else b.get("part", "")}


def build_plan(cfg):
    """Order (same as coll3_new12s, so a pack of the plan is byte-comparable): map boxes (drops, door-gap cuts / door wall drop)
    + [stairs, apron] + wall patches + ground patches. Patch middles get cfg['patch_dz'] added to z (the builders store them pre-raise)."""
    at = cfg["placement"]
    local = [_norm(b) for b in cfg["_boxes"]]
    world = [{**b, "middle": [b["middle"][i] + at[i] for i in range(3)]} for b in local]
    dropped = []
    for d in cfg.get("drops", []):                      # rev2: BO3 (map-local) middles of plan boxes; each must match exactly one (+-1)
        hit = [b for b in world if all(abs(b["middle"][i] - at[i] - d["bo3"][i]) <= 1.0 for i in range(3))]
        if len(hit) != 1:
            raise SystemExit("drop %s matches %d boxes" % (d["bo3"], len(hit)))
        world.remove(hit[0]); dropped.append(d["bo3"])
    gap_dropped, cut = 0, {}
    if cfg.get("door_gaps"):                            # rev2: precomputed zombie-door gaps, world coords
        walkers = [(x + at[0], y + at[1], z + at[2]) for x, y, z in cfg.get("_points", [])]
        world, cut = cut_door_gaps(world, cfg["door_gaps"], walkers, cfg.get("step_up", 18.0))
    if "door" in cfg:
        gx0, gy0, gx1, gy1 = cfg["door"]["gap_local"]
        keep = [b for b in world if not (b.get("part") == "walls" and gx0 <= b["middle"][0] - at[0] <= gx1 and gy0 <= b["middle"][1] - at[1] <= gy1)]
        gap_dropped, world = len(world) - len(keep), keep
    steps = make_stairs(cfg, at) if "door" in cfg else []
    extra = []
    apron_boxes = make_apron(cfg, at, world, {c["cell"] for c in cfg["cells"]}) if "apron" in cfg else []
    if steps:  # no apron box inside the stair footprint (coll3)
        door = cfg["door"]
        sx0 = door["stair_x_local"][0] + at[0] - 68
        sx1 = door["stair_x_local"][1] + at[0] + 68
        sy1 = door["stair_y0_local"] + at[1] + 68
        sy0 = steps[-1]["middle"][1] + steps[-1]["size"][1] / 2
        apron_boxes = [b for b in apron_boxes if not (sx0 <= b["middle"][0] <= sx1 and sy0 <= b["middle"][1] <= sy1)]
    extra = steps + apron_boxes
    dz = cfg.get("patch_dz", 0.0)
    for key, part in (("_wall_patches", "wallpatch"), ("_patches", "groundpatch")):
        extra += [{"middle": [p["middle"][0], p["middle"][1], p["middle"][2] + dz], "size": list(p["size"]),
                   "turn": list(p.get("turn", (0, 0, 0))), "part": part} for p in cfg.get(key, [])]
    all_boxes = world + extra
    by_cell = {}
    stray = []
    for b in all_boxes:
        c = cell_of(cfg, b["middle"][0], b["middle"][1])
        (by_cell.setdefault(c, []).append(b) if c is not None else stray.append(b))
    expected = {c["cell"] for c in cfg["cells"]}
    if set(by_cell) != expected or stray:
        raise SystemExit("boxes fall in cells %s (stray %d), expected %s"
                         % (sorted(k for k in by_cell if k is not None), len(stray), sorted(expected)))
    return {"map": cfg.get("map", ""), "placement": at, "door_gap_walls_dropped": gap_dropped, "dropped_cells": dropped, "zombie_door_boxes_cut": cut,
            "cells": {str(c): {"slot": next(cc["slot"] for cc in cfg["cells"] if cc["cell"] == c),
                               "boxes": by_cell[c]} for c in sorted(by_cell)},
            "counts": {"map_boxes": len(world), "stair_boxes": len(steps),
                       "apron_boxes": sum(b["part"] == "apron" for b in extra),
                       "wall_patch_boxes": sum(b["part"] == "wallpatch" for b in extra),
                       "ground_patch_boxes": sum(b["part"] == "groundpatch" for b in extra)}}


def verify(cfg, plan):
    at = cfg["placement"]
    all_boxes = [b for cell in plan["cells"].values() for b in cell["boxes"]]
    report = {"counts": plan["counts"], "door_gap_walls_dropped": plan["door_gap_walls_dropped"]}
    pts = cfg.get("_points", [])
    if pts:
        good = sum(stands_on(all_boxes, x + at[0], y + at[1], z + at[2]) for x, y, z in pts)
        report["walk_points_standing"] = "%d of %d" % (good, len(pts))
    if "exit_out_local" in cfg:
        ex = [cfg["exit_out_local"][i] + at[i] for i in range(3)]
        cfg["exit_out_world"] = ex
        report["exit_out_ground_below"] = ground_under(all_boxes, *ex)
    if "door" in cfg:
        if "exit_out_world" not in cfg:
            raise SystemExit("door checks need exit_out_local in the config")
        report["door"] = door_checks(all_boxes, cfg, at)
    return report


def load_config(path):
    with open(path, encoding="utf-8-sig") as fh:
        cfg = json.load(fh)
    base = path.rsplit("/", 1)[0] if "/" in path else "."

    def load(rel):
        with open(rel if rel.startswith("/") or ":" in rel else base + "/" + rel, encoding="utf-8-sig") as fh:
            return json.load(fh)

    boxes_doc = load(cfg["boxes"])
    if isinstance(boxes_doc, dict):
        cfg["_boxes"] = boxes_doc["boxes"]
        cfg.setdefault("_points", boxes_doc.get("points", []))
    else:
        cfg["_boxes"] = boxes_doc
    if "walk_points" in cfg:
        cfg["_points"] = cfg["walk_points"]
    if "apron" in cfg and "nav_survey" in cfg["apron"]:
        cfg["_nav"] = load(cfg["apron"]["nav_survey"])
    if "wall_patches" in cfg:
        doc = load(cfg["wall_patches"])
        cfg["_wall_patches"] = doc["patches"] if isinstance(doc, dict) else doc
        if isinstance(doc, dict) and doc.get("drop") and "drops" not in cfg:
            cfg["drops"] = doc["drop"]
    if "ground_patches" in cfg:
        doc = load(cfg["ground_patches"])
        cfg["_patches"] = doc["patches"] if isinstance(doc, dict) else doc
    return cfg


def archive_build(cfg_path, cfg, report, base):
    """2026-12-19 subq_savant: archive the collision build configuration next to its report.

    The 12-07 Nacht build lost its cfg, so the one unsupported walk point cannot be reproduced.
    Every future build writes this archive automatically: the original config, the referenced
    input files with SHA-256, and the resolved counts.
    """
    import hashlib
    import os
    base_dir = os.path.dirname(os.path.abspath(cfg_path))
    try:
        with open(cfg_path, encoding="utf-8-sig") as fh:
            original = json.load(fh)
    except (OSError, ValueError) as e:
        original = {"unreadable": str(e)}

    def sha(p):
        try:
            with open(p if os.path.isabs(p) or ":" in p else os.path.join(base_dir, p), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            return None

    refs = {}
    for key in ("boxes", "ground_patches", "wall_patches"):
        if isinstance(original.get(key), str):
            refs[key] = {"path": original[key], "sha256": sha(original[key])}
    if isinstance(original.get("apron"), dict) and isinstance(original["apron"].get("nav_survey"), str):
        refs["apron.nav_survey"] = {"path": original["apron"]["nav_survey"],
                                    "sha256": sha(original["apron"]["nav_survey"])}
    doc = {"schema": "blackwing.collision_build_archive/1",
           "config_path": os.path.abspath(cfg_path),
           "config_sha256": sha(cfg_path),
           "config": original,
           "input_files": refs,
           "resolved": {"boxes": len(cfg.get("_boxes") or []), "points": len(cfg.get("_points") or [])},
           "report_summary": {k: report.get(k) for k in
                              ("walk_points_standing", "tiles", "cells", "boxes", "lost")}}
    out = base + ".cfg_archive.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Config-driven collision build planner/verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("config")
    p.add_argument("--out")
    p.add_argument("--report")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    plan = build_plan(cfg)
    report = verify(cfg, plan)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=1)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)
    base = args.report or args.out
    if base:
        print("cfg archive: %s" % archive_build(args.config, cfg, report, base))
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
