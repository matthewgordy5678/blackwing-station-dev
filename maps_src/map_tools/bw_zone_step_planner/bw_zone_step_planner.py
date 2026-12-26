#!/usr/bin/env python3
"""bw_zone_step_planner.py — staged zone-load planner for Blackwing own maps.

Blocker row 12 (BO7_NATIVE_BLOCKERS.md): Kino's geometry on the native map.
The limit that matters is on OUR zones: 13 of our own zones is the most that
has loaded together (loading two own maps at once crashed, 2026-12-06; a
13-own-zone Kino run on Ashes played 12 minutes clean, 2026-12-08 — the
host's stock zones do not count toward it). Points stack the same way: the
default points cap is 8,200,000 — proven bounds: works at 8,110,794 (W327,
13 zones, 700 s, no ejection), ejected at 8.58M (per Claude 9, 2026-12-08).
(The 8.1M figure is the zone-MERGE cap, not the live-load ceiling.)

So Kino-on-native must be loaded IN STEPS. This tool plans those steps:

  * Input A: an SMZ log file — it extracts every "zone <name> served
    (mod.ff <size> MB" line, in order, as the zone list.
  * Input B: a zones CSV/JSON manifest — name, points (optional), size_mb
    (optional), in the order the zones should be added.
  * Optional points CSV (name,points) overrides / fills in real per-zone
    points (from the zone-merge data on the PC).

  * It packs zones, in order, into stages so that at every stage:
      our zones added in the stage <= --max-zones (default 13)
      our zones' points in the stage <= --points-cap (default 8,100,000)
    Both caps apply to OUR (mod) zones only — the host's stock zones do not
    count. Evidence (2026-12-08): a Kino run with 13 of our own zones on
    Ashes played 12 minutes with no crash. (Fixed after Claude 9's check:
    the first version wrongly charged the host's zones against the cap.)
    A stage is a set of zones to enable together for one live session; the
    next stage is tested in a later session (or after a restart), never by
    piling more zones onto a live session past the caps.

  * When per-zone points are unknown it plans by zone count and MB;
    --points <points.csv> makes the plan points-true.

Read-only: it only reads the files you point it at and prints/writes a plan.

Usage
-----
  py -3.12 bw_zone_step_planner.py <smz log | zones.csv | zones.json>
             [--points points.csv] [--host-zones 6] [--host-points 0]
             [--max-zones 13] [--points-cap 8100000] [--out plan.md]

Exit code: 0 = plan produced, 2 = bad input.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

SERVED_RX = re.compile(
    r"zone\s+(kmod_\w+)\s+served\s+\(mod\.ff\s+([\d.]+)\s*MB", re.IGNORECASE)


def zones_from_log(path: Path) -> list[dict]:
    zones, seen = [], set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = SERVED_RX.search(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            zones.append({"name": m.group(1), "size_mb": float(m.group(2)),
                          "points": None})
    return zones


def zones_from_manifest(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data["zones"] if isinstance(data, dict) else data
        return [{"name": r["name"],
                 "size_mb": float(r["size_mb"]) if r.get("size_mb") else None,
                 "points": int(r["points"]) if r.get("points") else None}
                for r in rows]
    zones = []
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            zones.append({
                "name": row["name"],
                "size_mb": float(row["size_mb"]) if row.get("size_mb") else None,
                "points": int(row["points"]) if row.get("points") else None,
            })
    return zones


def apply_points(zones: list[dict], points_path: Path | None) -> None:
    if not points_path:
        return
    points = {}
    with points_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            points[row["name"]] = int(row["points"])
    for z in zones:
        if z["name"] in points:
            z["points"] = points[z["name"]]


def plan_stages(zones: list[dict], host_zones: int, host_points: int,
                max_zones: int, points_cap: int) -> list[dict]:
    """First-fit, in the given order. Each stage is one live session's set.

    The caps apply to OUR zones only: host_zones / host_points are accepted
    for context and are NOT charged against either cap (2026-12-08 fix).
    Stage totals therefore count the stage's own zones and points.
    """
    stages = []
    cur, cur_zones, cur_points = [], 0, 0
    for z in zones:
        zp = z["points"] or 0
        over_zones = cur_zones + 1 > max_zones
        over_points = (z["points"] is not None
                       and cur_points + zp > points_cap)
        if cur and (over_zones or over_points):
            stages.append({"zones": cur, "total_zones": cur_zones,
                           "total_points": cur_points})
            cur, cur_zones, cur_points = [], 0, 0
        cur.append(z)
        cur_zones += 1
        cur_points += zp
    if cur:
        stages.append({"zones": cur, "total_zones": cur_zones,
                       "total_points": cur_points})
    return stages


def render(zones: list[dict], stages: list[dict], args) -> str:
    have_points = all(z["points"] is not None for z in zones)
    lines = []
    lines.append("ZONE STEP PLAN")
    lines.append(f"caps apply to OUR zones only (host stock zones don't "
                 f"count): max {args.max_zones} of our zones per stage, "
                 f"points cap {args.points_cap:,} per stage")
    if not have_points and not getattr(args, "points", None):
        lines.append("points: not provided for every zone — packing by zone "
                     "count; points totals show known points only.")
    lines.append("Rule: never co-load two own maps in one session; one stage "
                 "per session, in order.")
    for i, st in enumerate(stages, 1):
        names = ", ".join(z["name"] for z in st["zones"])
        mb = sum(z["size_mb"] or 0 for z in st["zones"])
        lines.append(f"\nStage {i}: enable {len(st['zones'])} of our zone(s) "
                     f"-> {st['total_points']:,} points, {mb:.1f} MB")
        lines.append(f"  {names}")
    if len(stages) > 1:
        lines.append(f"\n{len(zones)} zones need {len(stages)} stages at these "
                     "caps. If a stage crashes, split that stage in half and "
                     "note the new real ceiling — do not just retry it whole.")
    else:
        lines.append(f"\nAll {len(zones)} zones fit in one stage at these caps.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Staged zone-load planner (read-only).")
    ap.add_argument("source", help="SMZ log file, or zones CSV/JSON manifest")
    ap.add_argument("--points", help="CSV with name,points to fill in real per-zone points")
    ap.add_argument("--host-zones", type=int, default=6,
                    help="context only: zones the host loads — NOT charged "
                         "against the caps (our zones only count)")
    ap.add_argument("--host-points", type=int, default=0,
                    help="context only: host points — NOT charged against the cap")
    ap.add_argument("--max-zones", type=int, default=13,
                    help="max of OUR zones loaded together (default 13, the most seen live)")
    ap.add_argument("--points-cap", type=int, default=8_200_000,
                    help="points ceiling for OUR zones per stage (default "
                         "8,200,000 — proven bounds: works at 8,110,794 "
                         "(W327, 13 zones, 700 s, no ejection), ejected at "
                         "8.58M. Set per Claude 9, 2026-12-08.)")
    ap.add_argument("--out", help="also write the plan to this file")
    args = ap.parse_args(argv)

    src = Path(args.source)
    if not src.is_file():
        print(f"Not a file: {src}")
        return 2
    zones = (zones_from_log(src) if src.suffix.lower() in (".log", ".txt")
             else zones_from_manifest(src))
    if not zones:
        print("No zones found in that source.")
        return 2
    apply_points(zones, Path(args.points) if args.points else None)

    stages = plan_stages(zones, args.host_zones, args.host_points,
                         args.max_zones, args.points_cap)
    text = render(zones, stages, args)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
