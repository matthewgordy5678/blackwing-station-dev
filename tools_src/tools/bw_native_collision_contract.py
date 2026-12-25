"""Blackwing Universal Native Collision & Zone-Loading Contract Validator (Isolated Staging).

Map-independent preflight validator for all supported maps (Giant, Kino, Nacht, Origins, future maps).
Encodes verified BO7 engine constraints from offline/live research without inventing undocumented fields:
- Collision tile slot contract (+0x54 order_in_map): refuses slot 0 on 1-based host maps, duplicate slots,
  or cells without a host slot; requires matching collision_tiles_off entries when replacing host cells.
- Zone-loading capacity contract: enforces verified SMZ zone-count ceiling (14) and vertex/point budget
  (8,110,794) so multi-map installs never exceed runtime zone/point limits.
- Explicitly separates documented_format / offline_validated / live_runtime_proven.
"""
from __future__ import annotations

from typing import Any, Dict, List, Set

VERIFIED_SMZ_ZONE_CEILING = 14
VERIFIED_SMZ_POINTS_CAP = 8_110_794

#: Pass this as `host_map` for a map that is its own host -- the native route (our own map loaded by
#: its own name), which is the direction that does not rely on a stock host workaround. There is no
#: host tile to replace and no host slot table to borrow, so the host rules below do not apply and
#: nothing here may pretend they do: only the checks that stand on their own are enforced, and the
#: slot-range rule is reported as unproven rather than guessed.
SELF_HOSTED = "native"

HOST_MAP_SLOT_RANGES: Dict[str, Dict[str, Any]] = {
    "zm_sat_firefly": {"min_slot": 1, "max_slot": 25, "allows_zero": False},
    "zm_sat_ruby": {"min_slot": 0, "max_slot": 12, "allows_zero": True},
    "zm_sat_mantis": {"min_slot": 1, "max_slot": 41, "allows_zero": False},
}


def validate_collision_tiles_contract(
    host_map: str,
    tiles: List[Dict[str, Any]],
    collision_tiles_off: List[str],
) -> Dict[str, Any]:
    """Validate map-independent collision tile slot assignments before packaging.

    host_map may name a stock host (the slot table above is used) or be SELF_HOSTED, for a native
    own map. In self-hosted mode the host-derived rules cannot be applied and are not applied; the
    result says so instead of inventing a range.
    """
    if host_map == SELF_HOSTED:
        return _validate_self_hosted(tiles, collision_tiles_off)

    host_spec = HOST_MAP_SLOT_RANGES.get(host_map)
    if not host_spec:
        return {"ok": False, "errors": [f"Unknown host_map slot table: {host_map!r}"], "live_runtime_proven": False}

    errors: List[str] = []
    seen_slots: Set[int] = set()
    off_set = {str(x).lower() for x in (collision_tiles_off or [])}

    for idx, t in enumerate(tiles or []):
        slot = t.get("order_in_map")
        cell = t.get("cell_id")
        host_hash = str(t.get("replaces_host_tile_hash") or "").lower()
        if not isinstance(slot, int):
            errors.append(f"tile[{idx}] missing integer order_in_map (+0x54).")
            continue
        if slot == 0 and not host_spec["allows_zero"]:
            errors.append(f"tile[{idx}] cell={cell} uses slot 0 on {host_map} (causes DEV ERROR 0x44F14881).")
        if not (host_spec["min_slot"] <= slot <= host_spec["max_slot"]):
            errors.append(f"tile[{idx}] slot {slot} outside {host_map} range [{host_spec['min_slot']}..{host_spec['max_slot']}].")
        if slot in seen_slots:
            errors.append(f"Duplicate collision tile slot {slot}.")
        seen_slots.add(slot)
        if host_hash and host_hash not in off_set:
            errors.append(f"tile[{idx}] replaces host tile {host_hash} without listing it in collision_tiles_off.")

    return {
        "ok": len(errors) == 0,
        "host_map": host_map,
        "tile_count": len(tiles or []),
        "errors": errors,
        "documented_format": True,
        "offline_validated": len(errors) == 0,
        "live_runtime_proven": False,
    }


def _validate_self_hosted(
    tiles: List[Dict[str, Any]],
    collision_tiles_off: List[str],
) -> Dict[str, Any]:
    """Checks that hold for a map with no host: they stand on their own, or they are not made.

    Enforced: every tile has an integer order_in_map; no two tiles share a slot; no host tile is
    claimed to be switched off, because a self-hosted map has no host tiles to switch off.
    NOT enforced, and said so: the legal slot range. On a stock host the range comes from that host's
    table; a self-hosted map has no such table on this machine, and guessing one would turn an
    unproven number into a passing check -- exactly the failure mode this module exists to prevent.
    """
    errors: List[str] = []
    seen_slots: Set[int] = set()

    for idx, t in enumerate(tiles or []):
        slot = t.get("order_in_map")
        cell = t.get("cell_id")
        if not isinstance(slot, int):
            errors.append(f"tile[{idx}] missing integer order_in_map (+0x54).")
            continue
        if slot in seen_slots:
            errors.append(f"Duplicate collision tile slot {slot}.")
        seen_slots.add(slot)
        if t.get("replaces_host_tile_hash"):
            errors.append(
                f"tile[{idx}] cell={cell} claims to replace a host tile, but a self-hosted map has "
                f"no host tiles to replace."
            )

    if collision_tiles_off:
        errors.append(
            "collision_tiles_off is non-empty on a self-hosted map; there is no host tile to switch "
            "off. Either the map is still hosted, or this list is stale from the hosted build."
        )

    return {
        "ok": len(errors) == 0,
        "host_map": SELF_HOSTED,
        "self_hosted": True,
        "tile_count": len(tiles or []),
        "errors": errors,
        "slot_range_proven": False,
        "documented_format": True,
        "offline_validated": len(errors) == 0,
        "live_runtime_proven": False,
        "note": "slot range is not enforced: no verified slot table exists for a self-hosted map.",
    }


def validate_zone_loading_budget(active_zones: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Validate active zone count and total point count against verified SMZ runtime ceilings."""
    z_count = len(active_zones or [])
    total_pts = sum(int(z.get("points", 0)) for z in (active_zones or []))
    errors: List[str] = []
    if z_count > VERIFIED_SMZ_ZONE_CEILING:
        errors.append(f"Active zone count {z_count} exceeds verified SMZ ceiling ({VERIFIED_SMZ_ZONE_CEILING}).")
    if total_pts > VERIFIED_SMZ_POINTS_CAP:
        errors.append(f"Total points {total_pts:,} exceeds verified SMZ cap ({VERIFIED_SMZ_POINTS_CAP:,}).")
    return {
        "ok": len(errors) == 0,
        "active_zone_count": z_count,
        "total_points": total_pts,
        "zone_ceiling": VERIFIED_SMZ_ZONE_CEILING,
        "points_cap": VERIFIED_SMZ_POINTS_CAP,
        "errors": errors,
        "offline_validated": len(errors) == 0,
        "live_runtime_proven": False,
    }
