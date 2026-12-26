#!/usr/bin/env python3
"""bw_ownmap_host_check.py — is every Kino mod ready to host on the native map?

Blocker row 12 (BO7_NATIVE_BLOCKERS.md), MS3: Kino's 11 model zones already
load live on Ashes. For the NATIVE map (zm_blackwing_test) two things must
also be true for each mod:

  1. the mod's zone_maps must name zm_blackwing_test — otherwise SMZ only
     serves its zone into the zone lists of the maps it names (per_map), and
     the native map never sees it;
  2. the total of OUR zones enabled must stay inside the load ceiling —
     13 of our zones is the most that has loaded together, and the host's
     stock zones do NOT count toward it (2026-12-08: a Kino run with 13 of
     our zones on Ashes played 12 minutes clean; fixed after Claude 9's
     check). See bw_zone_step_planner for staging.

This checker audits a folder of mod packages (each a folder containing a
mod.json, or Kronos's mods folder) and reports, per mod:

  READY     zone_maps names the target map
  MISSING   zone_maps exists but does not name the target map (fix: add it)
  NO_MAPS   no zone_maps at all — where the zone goes is the loader default,
            not per-map; needs an owner decision, not a silent pass
  OWN_MAP   the mod is itself an own_map package (it IS the host)
  NO_JSON   no readable mod.json in the folder

...plus the totals: how many zones the READY mods would add, and the
running total against the caps (default: 13 zones together, from the
blocker board; host zones default 6).

Read-only: it only reads mod.json files.

Usage
-----
  py -3.12 bw_ownmap_host_check.py <mods folder>
             [--map zm_blackwing_test] [--host-zones 6] [--max-zones 13]
             [--json out.json]

Exit code: 0 = audit produced, 2 = folder not found / no mod folders in it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def read_mod(folder: Path) -> dict | None:
    for candidate in (folder / "mod.json",):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8",
                                                      errors="replace"))
            except (OSError, json.JSONDecodeError):
                return None
    return None


def zone_maps_of(mod: dict) -> list[str] | None:
    """zone_maps may live at top level or inside a zones/zone_load block."""
    if isinstance(mod.get("zone_maps"), list):
        return [str(x) for x in mod["zone_maps"]]
    for key in ("zones", "zone_load", "smz"):
        block = mod.get(key)
        if isinstance(block, dict) and isinstance(block.get("zone_maps"), list):
            return [str(x) for x in block["zone_maps"]]
    return None


def zone_count_of(mod: dict) -> int:
    """How many zones this mod adds when served (best evidence in mod.json)."""
    own = mod.get("own_map")
    if isinstance(own, dict) and isinstance(own.get("zones"), list):
        return len(own["zones"])
    for key in ("zones", "zone_names"):
        value = mod.get(key)
        if isinstance(value, list):
            return len(value)
    return 1  # a served mod contributes at least its own zone


def audit(mods_dir: Path, target_map: str) -> dict:
    rows = []
    for folder in sorted(p for p in mods_dir.iterdir() if p.is_dir()):
        mod = read_mod(folder)
        if mod is None:
            if (folder / "mod.json").exists() or any(folder.iterdir()):
                rows.append({"mod": folder.name, "status": "NO_JSON",
                             "zones": 0, "zone_maps": None})
            continue
        if isinstance(mod.get("own_map"), dict):
            status = "OWN_MAP"
        else:
            zm = zone_maps_of(mod)
            if zm is None:
                status = "NO_MAPS"
            elif target_map in zm:
                status = "READY"
            else:
                status = "MISSING"
        rows.append({"mod": folder.name, "status": status,
                     "zones": zone_count_of(mod),
                     "zone_maps": zone_maps_of(mod)})
    return {"target_map": target_map, "mods": rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Own-map host readiness audit (read-only).")
    ap.add_argument("mods", help="folder whose subfolders are mod packages with mod.json")
    ap.add_argument("--map", default="zm_sat_firefly",
                    help="map the mods' zone_maps must name (default: the "
                         "current host map zm_sat_firefly; use "
                         "zm_blackwing_test for the native-map audit)")
    ap.add_argument("--host-zones", type=int, default=6,
                    help="context only: the host's stock zones — not counted "
                         "toward the cap (our zones only count)")
    ap.add_argument("--max-zones", type=int, default=13,
                    help="cap on OUR zones loaded together (default 13)")
    ap.add_argument("--json", help="also write the audit as JSON to this path")
    args = ap.parse_args(argv)

    mods_dir = Path(args.mods)
    if not mods_dir.is_dir():
        print(f"Not a folder: {mods_dir}")
        return 2
    result = audit(mods_dir, args.map)
    if not result["mods"]:
        print("No mod folders found there.")
        return 2

    ready_zones = 0
    counts: dict[str, int] = {}
    for row in result["mods"]:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        if row["status"] == "READY":
            ready_zones += row["zones"]
        print(f"{row['status']:<8} {row['mod']}  (zones: {row['zones']})")
    # The cap applies to OUR zones only; the host's stock zones (including
    # the own_map package's own zones, which ARE the host side) don't count.
    total = ready_zones
    print(f"\nTarget map: {args.map}")
    print("Counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"If every READY mod is enabled: {ready_zones} of our zones "
          f"(cap {args.max_zones} of our zones; host stock zones don't count)"
          + (" — OVER the zone cap: stage the load with bw_zone_step_planner."
             if total > args.max_zones else " — inside the zone cap."))
    missing = [r["mod"] for r in result["mods"] if r["status"] == "MISSING"]
    if missing:
        print("Fix for MISSING mods: add "
              f"\"{args.map}\" to their zone_maps, then re-run this check.")
    result["totals"] = {"host_zones": args.host_zones,
                        "ready_mod_zones": ready_zones,
                        "total_if_all_ready_enabled": total,
                        "max_zones": args.max_zones,
                        "over_cap": total > args.max_zones}
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
