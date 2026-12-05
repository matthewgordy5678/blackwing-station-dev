"""Fail-closed status/preflight for the experimental BO7 own_map route.

This module intentionally does not emit or install a map package. The old
scaffold claimed to create valid assets while emitting a hash-renamed opaque
collision blob, BO3-style entity text, and zone references to absent world
files. The installed Stock Mod Zones v4.10 configuration also exempts
publisher zone-signature verification, which conflicts with Blackwing's
security rules. Keep this route blocked until both issues are resolved through
an authorized, signature-preserving interface.
"""

from __future__ import annotations

import argparse
import sys


STATUS = "blocked_unverified_native_world_package"
BLOCKERS = (
    "The installed Stock Mod Zones v4.10 mod.json says publisher-signature validation is exempted; using this route would violate the project's no-bypass rule.",
    "No verified BO7 gfx_map/gfx_map_trzone writer is available; the former BSP builder returned None.",
    "A box-only Havok compound writer exists in tools/bo7_collision_boxes.py and has offline round-trip/ray checks for floors, walls, stairs, ramps and catwalks. It is not integrated here or live-tested; compressed-mesh roots (0x207), other shapes and some wrapper layouts remain unsupported. The former 264-byte blob remains invalid.",
    "The former map_ents input was BO3 text, not a verified BO7 compiled asset.",
    "The former navmesh, AI path, tactical graph and FX outputs did not pass the strict 14-type gate.",
    "The own_map selector route has not been live-tested with a Blackwing map; installed loader notes/contract identify Kronos v1.41, not v1.42.",
)


def package_preflight(map_name: str | None = None) -> dict:
    """Return current blockers; no filesystem or game paths are touched."""
    return {
        "map_name": map_name,
        "status": STATUS,
        "ready": False,
        "native_bo7_verified": False,
        "output_created": False,
        "blockers": list(BLOCKERS),
    }


def main(map_name: str, out_root: str, display_name: str | None = None) -> dict:
    """Preserve the old CLI signature but refuse to create a fake package."""
    report = package_preflight(map_name)
    print(f"BLOCKED: no BO7 own_map package was created for {map_name}.", flush=True)
    for blocker in report["blockers"]:
        print(f" - {blocker}", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map_name", help="proposed map ID, e.g. zm_bw_native_test_01")
    parser.add_argument("out_root", help="legacy argument; no output is written")
    parser.add_argument("--display", help="legacy argument; no output is written")
    args = parser.parse_args()
    sys.exit(0 if main(args.map_name, args.out_root, args.display).get("ready") else 2)
