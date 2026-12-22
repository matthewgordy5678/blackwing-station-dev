"""bw_coll_standings -- WHICH waypoints have no floor, measured on the shipped bytes, and what is in the way.

WHY THIS EXISTS
Every collision build report so far says "597 of 601" and stops there. That number is enough to fail a
map and useless for repairing one: nobody can patch a count. The four missing points on the Giant and the
one on Nacht have been carried as "a collision patch under a handful of coordinates" for a day without
anyone knowing which coordinates, so the repair could not even be scoped.

This answers the question the reports leave open. It decodes the collision tiles out of the built
`mod.ff` -- not out of the plan that was meant to produce it -- and runs the same 160-unit downward ray
the builders use (`bw_coll_build.stands_on`, `coll3`) at every waypoint, then names each one that does not
stand: its index, its map-local and world coordinates, and what is there instead.

Reading the shipped package matters. A plan can be right and the pack wrong; the game only ever sees the
pack. `giant_walk_verify` already reads a package this way for the Giant's walk helper; this generalises
it to any map, any points file, and reports failures instead of only counting them.

WHY "OFFSET BY 64" IS NOT A ROUNDING ERROR
A point whose nearest hit is exactly RAY_UP above it is a point the ray STARTS inside. coll3 and
bw_coll_build both report that as a miss, which is correct -- the player would be standing inside a wall,
not on a floor -- but the honest name for it is `inside_geometry`, and the repair is to move the waypoint
or remove the box that encloses it, never to lay a floor under it. Laying a floor there would turn a
visible defect into an invisible one. So each failure is diagnosed:

  * `inside_geometry` -- a box encloses the waypoint itself (usually a wall).
  * `no_hit`          -- nothing at all under the point within 96 units.
  * `offset`          -- a surface is under the point but outside `--tol`: a step or a lip.
  * `far_below`       -- the nearest surface is more than 96 units down: a missing intermediate floor.

CLASSIFICATION IS REPORTING, NOT GATING
This tool never decides a map is ready. It produces the repair list; `bw_playtest_ready` still owns the
verdict, and a point named here must still stand after a rebuild before that verdict changes.

USAGE
    py -3.12 tools\\bw_coll_standings.py --ff <mod.ff> --points <solid.json> --at X Y Z
    py -3.12 tools\\bw_coll_standings.py --ff ... --points ... --at ... --json
    py -3.12 tools\\bw_coll_standings.py --ff ... --points ... --at ... --only-failing

Exit: 0 every point stands, 1 some do not, 2 cannot assess (missing package, points or codec).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
_RE = os.path.join(HERE, "re")
if _RE not in sys.path:
    sys.path.insert(0, _RE)

#: The builders' ray: from 64 above the point to 96 below, and a hit counts as standing when its height is
#: within `tol` of the point. Same numbers as bw_coll_build.stands_on, deliberately -- two different
#: tolerances would let a package pass one check and fail the other.
RAY_UP = 64.0
RAY_DOWN = 96.0
DEFAULT_TOL = 18.0

#: Anything taller than this is treated as a wall for reporting. It is not a rule about the map, only a way
#: to say "this obstruction is a wall-shaped box" without pretending to know what it was authored as.
TALL = 32.0

#: How deep inside a box a point must be before calling it enclosed. A waypoint that lands 0.3 units under a
#: rotated slab it is standing on is not trapped in a wall, and reporting it as one would be the same
#: mistake in the other direction. 8 units is smaller than any authored wall thickness in these maps.
MARGIN = 8.0


def _import_codec():
    """The .ff reader and box decoder, or (None, reason). Import failure is 'cannot assess', never empty."""
    try:
        import bo7_collision_boxes as B
        import giant_walk_verify as GV
        return (B, GV), None
    except Exception as exc:                      # noqa: BLE001 - report it, do not crash
        return (None, None), "%s: %s" % (type(exc).__name__, exc)


def points_from(path):
    """Waypoints from a solid.json ({points:[[x,y,z]...]}) or a bare list, plus the file's own provenance."""
    with open(path, encoding="utf-8-sig") as f:
        doc = json.load(f)
    if isinstance(doc, dict):
        pts = doc.get("points") or []
        meta = {k: doc.get(k) for k in ("format", "schema", "provenance") if doc.get(k) is not None}
    else:
        pts, meta = doc, {}
    out = []
    for i, p in enumerate(pts):
        if not (isinstance(p, (list, tuple)) and len(p) >= 3):
            raise ValueError("point %d is not [x,y,z]: %r" % (i, p))
        out.append((float(p[0]), float(p[1]), float(p[2])))
    return out, meta


# ---------------------------------------------------------------- single-body geometry
# Same conventions as bo7_collision_boxes.hit: place and half_size are in half-units (1/32 world unit),
# rotation is a quaternion [x, y, z, w], and local = M^T (world - place) with M = matrix(rotation).

def _half_world(body, codec):
    hs = [h * s for h, s in zip(body["half_size"], body["scale"])]
    return [h * codec.UNIT for h in hs]


def enclosed(body, p, codec, margin=MARGIN):
    """Is `p` inside this box *by more than* `margin` world units on every axis?

    Plain containment is not enough: a waypoint standing on a rotated slab is inside it by a fraction of a
    unit, and so is every point coll3 and bw_coll_build count as standing. Only real depth inside a box
    means the player is trapped, so the margin is what separates the two.
    """
    m = codec.matrix(body["rotation"])
    d = [(p[k] / codec.UNIT) - body["place"][k] for k in range(3)]
    loc = [sum(m[k][j] * d[k] for k in range(3)) for j in range(3)]
    hs = [h * s for h, s in zip(body["half_size"], body["scale"])]
    mh = margin / codec.UNIT
    return all(abs(loc[j]) <= hs[j] - mh for j in range(3))


def entry(body, a, b, codec):
    """Fraction along a->b at which this one body is first met, or None. 0.0 means a is already inside."""
    m = codec.matrix(body["rotation"])
    A = [x / codec.UNIT for x in a]
    D = [(y - x) / codec.UNIT for x, y in zip(a, b)]
    r = [x - y for x, y in zip(A, body["place"])]
    lp = [sum(m[j][i] * r[j] for j in range(3)) for i in range(3)]
    ld = [sum(m[j][i] * D[j] for j in range(3)) for i in range(3)]
    hs = [h * s for h, s in zip(body["half_size"], body["scale"])]
    t0, t1 = 0.0, 1.0
    for i in range(3):
        if abs(ld[i]) < 1e-12:
            if not (-hs[i] <= lp[i] <= hs[i]):
                return None
            continue
        lo, hi = sorted(((-hs[i] - lp[i]) / ld[i], (hs[i] - lp[i]) / ld[i]))
        t0, t1 = max(t0, lo), min(t1, hi)
        if t0 > t1:
            return None
    return t0


def _blocks(tiles):
    """every body in every decoded tile, as (tile id, body index, body)"""
    for t in tiles:
        for i, body in enumerate(t.get("bodies") or []):
            yield t.get("tile"), i, body


def diagnose(tiles, p, codec, tol=DEFAULT_TOL):
    """What is around one waypoint: boxes that enclose it, what blocks the ray itself, and the surface under it.

    Two different enclosures matter and they are not interchangeable:

      * `encloses_point` -- the waypoint is inside a box. The player spawns or walks into solid geometry.
      * `blocks_ray`     -- the RAY START (64 above the waypoint) is inside a box. This is what makes a
                            builder report a miss of exactly 64: the ray never travelled, so there is no
                            surface to compare against, and the true fault (a wall through the waypoint)
                            hides behind a number that looks like a tolerance problem.

    `floor_below` ignores anything the ray starts inside, which is the whole point: otherwise a wall the
    waypoint sits in masks a perfectly good floor 19 units down and the report says "64 away".
    """
    x, y, z = p
    a, b = (x, y, z + RAY_UP), (x, y, z - RAY_DOWN)
    encloses_point, blocks_ray, below = [], [], None

    def _note(tile, idx, body):
        ext = _half_world(body, codec)
        return {"tile": tile, "body": idx, "centre": [round(v, 1) for v in body["place"]],
                "top": round(body["place"][2] * codec.UNIT + ext[2], 1),
                "bottom": round(body["place"][2] * codec.UNIT - ext[2], 1),
                "height": round(2 * ext[2], 1),
                "kind": "flat" if 2 * ext[2] <= TALL else "tall"}

    for tile, idx, body in _blocks(tiles):
        if enclosed(body, p, codec):
            encloses_point.append(_note(tile, idx, body))
        if enclosed(body, a, codec):
            blocks_ray.append(_note(tile, idx, body))
        f = entry(body, a, b, codec)
        if f is None or f <= 0.0:
            continue
        hz = z + RAY_UP - f * (RAY_UP + RAY_DOWN)
        if hz <= z + tol and (below is None or hz > below["z"]):
            ext = _half_world(body, codec)
            below = {"z": round(hz, 1), "tile": tile, "body": idx, "height": round(2 * ext[2], 1)}
    return {"encloses_point": encloses_point, "blocks_ray": blocks_ray, "floor_below": below}


def classify(point_z, hit_z, tol, diag=None):
    """(verdict, detail) for one point.

    The ray rule comes FIRST and unchanged: standing is standing. A point that the builder counts as
    standing is not re-labelled by this file, because two definitions of "stands" is how a package passes
    one check and fails another. Enclosure is only used to explain a point that already failed.
    """
    if hit_z is not None and abs(hit_z - point_z) <= tol:
        return "stands", "floor %.1f below/above (within %.0f)" % (point_z - hit_z, tol)
    diag = diag or {}
    if diag.get("blocks_ray"):
        worst = max(diag["blocks_ray"], key=lambda b: b["height"])
        return "inside_geometry", (
            "the ray starts inside %d box(es) -- the tallest is %s, z %.0f..%.0f (tile %s body %d) -- so the "
            "waypoint is inside solid geometry, not missing a floor"
            % (len(diag["blocks_ray"]), worst["kind"], worst["bottom"], worst["top"], worst["tile"], worst["body"]))
    if diag.get("encloses_point"):
        worst = max(diag["encloses_point"], key=lambda b: b["height"])
        return "inside_geometry", (
            "the waypoint is inside %d box(es); the tallest is %s z %.0f..%.0f (tile %s body %d)"
            % (len(diag["encloses_point"]), worst["kind"], worst["bottom"], worst["top"], worst["tile"], worst["body"]))
    if hit_z is None:
        return "no_hit", "nothing under the point within %.0f units" % RAY_DOWN
    dz = hit_z - point_z
    if hit_z < point_z - RAY_DOWN:
        return "far_below", "nearest floor %.1f below the point, past the %.0f ray" % (point_z - hit_z, RAY_DOWN)
    return "offset", "floor %.1f away, outside the %.0f tolerance" % (dz, tol)


def measure(ff, points, at=(0.0, 0.0, 0.0), tol=DEFAULT_TOL, diagnose_failures=True):
    """Per-point verdicts against the tiles actually inside `ff`."""
    (codec, GV), why = _import_codec()
    if codec is None:
        return {"ok": False, "cannot_assess": True, "why": why}
    if not os.path.isfile(ff):
        return {"ok": False, "cannot_assess": True, "why": "no package at %s" % ff}
    tiles = GV.tiles_of(ff)
    ax, ay, az = at
    rows, counts = [], {}
    for i, (lx, ly, lz) in enumerate(points):
        x, y, z = lx + ax, ly + ay, lz + az
        hit = GV.top(tiles, x, y, z)
        diag = diagnose(tiles, (x, y, z), codec, tol) if diagnose_failures else None
        verdict, detail = classify(z, hit, tol, diag)
        counts[verdict] = counts.get(verdict, 0) + 1
        row = {"index": i, "local": [lx, ly, lz], "world": [x, y, z], "floor": hit,
               "verdict": verdict, "detail": detail}
        if diag and verdict != "stands":
            row["encloses_point"] = diag["encloses_point"]
            row["blocks_ray"] = diag["blocks_ray"]
            row["floor_below"] = diag["floor_below"]
        rows.append(row)
    failing = [r for r in rows if r["verdict"] != "stands"]
    return {"ok": not failing, "cannot_assess": False, "ff": ff, "at": list(at), "tol": tol,
            "tiles": len(tiles),
            "points": len(points), "standing": len(points) - len(failing),
            "counts": counts, "failing": failing, "rows": rows}


def render(res):
    if res.get("cannot_assess"):
        return "CANNOT ASSESS: %s" % res.get("why")
    out = ["%s  (%d tiles)" % (res["ff"], res["tiles"]),
           "at %s, tol %.0f" % (res["at"], res["tol"]),
           "%d of %d stand" % (res["standing"], res["points"])]
    for kind, n in sorted(res["counts"].items()):
        out.append("   %-16s %d" % (kind, n))
    if res["failing"]:
        out.append("")
        out.append("  NOT STANDING (repair list):")
        for r in res["failing"]:
            out.append("   [%3d] local %-22s world %-24s %s"
                       % (r["index"], r["local"], [round(v, 1) for v in r["world"]], r["verdict"]))
            out.append("         %s" % r["detail"])
            fb = r.get("floor_below")
            out.append("         best surface beneath: %s"
                       % ("none" if not fb else "z %.1f (tile %s body %d, %.0f tall) -- %.1f below the waypoint"
                          % (fb["z"], fb["tile"], fb["body"], fb["height"], r["world"][2] - fb["z"])))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ff", required=True, help="the built collision mod.ff to measure")
    ap.add_argument("--points", required=True, help="solid.json (or a bare [[x,y,z],...] list)")
    ap.add_argument("--at", nargs=3, type=float, default=[0.0, 0.0, 0.0], metavar=("X", "Y", "Z"),
                    help="map-local -> world placement offset the builder used")
    ap.add_argument("--tol", type=float, default=DEFAULT_TOL)
    ap.add_argument("--only-failing", action="store_true", help="print just the repair list")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    try:
        pts, meta = points_from(a.points)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "cannot_assess": True, "why": "%s: %s" % (type(exc).__name__, exc)}, indent=1))
        return 2
    res = measure(a.ff, pts, a.at, a.tol)
    res["points_file"] = a.points
    res["points_meta"] = meta
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        print(render(res))
    if res.get("cannot_assess"):
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
