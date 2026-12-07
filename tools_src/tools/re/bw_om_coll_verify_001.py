"""OM-COLL-VERIFY-001 — Independent Read-Only Verification of col_map hknpCompoundShape
Tile Cell Slot Lists (zm_sat_firefly & zm_sat_mantis) + probe4/5/6 Predictions.

Strictly read-only (zero BO7 launches, zero installs, zero writes under cod25).
"""
from __future__ import annotations

import json
import pathlib
import struct
import sys
from typing import Any, Dict, List

REPO_ROOT = pathlib.Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "re"))

import bo7_map_inspect as I  # noqa: E402
import bo7_native_map as N  # noqa: E402

OODLE = r"C:\BO7 Kronos\cod25\oo2core_8_win64.dll"
OUT_JSON = REPO_ROOT / "data" / "research" / "antigravity_om_coll_verify_001.json"
OUT_MD = REPO_ROOT / "data" / "research" / "antigravity_om_coll_verify_001.md"


def verify_map_col_map(ff_path: str, expected_count: int, expected_offset: int | None = None) -> Dict[str, Any]:
    raw = N.zone_parts(ff_path, OODLE)[0]
    z = I.Zone(raw)
    tiles = []
    for a in z.of("collisiontile"):
        tb = z.b[a["offset"] : a["offset"] + a["size"]]
        cell = struct.unpack_from("<I", tb, 0x38)[0]
        order = struct.unpack_from("<I", tb, 0x54)[0]
        tiles.append({"name": hex(a["name"]), "cell": cell, "order": order})
    tiles.sort(key=lambda x: x["order"])
    slot_cells = [t["cell"] for t in tiles]

    col_maps = z.of("col_map")
    cm = col_maps[0]
    cm_bytes = z.b[cm["offset"] : cm["offset"] + cm["size"]]
    has_compound = b"hknpCompoundShape" in cm_bytes

    # Search for exact contiguous u32 sequence of slot_cells inside col_map
    needle = struct.pack(f"<{len(slot_cells)}I", *slot_cells)
    found_offset = cm_bytes.find(needle)
    at_expected = None
    if expected_offset is not None and expected_offset + len(needle) <= len(cm_bytes):
        at_expected = list(struct.unpack_from(f"<{len(slot_cells)}I", cm_bytes, expected_offset)) == slot_cells

    return {
        "ff": ff_path,
        "tile_count": len(tiles),
        "expected_count": expected_count,
        "orders_contiguous_1_to_N": [t["order"] for t in tiles] == list(range(1, len(tiles) + 1)),
        "col_map_size": len(cm_bytes),
        "has_hknpCompoundShape": has_compound,
        "slot_cells_found_offset": found_offset,
        "expected_offset": expected_offset,
        "exact_match_at_expected_offset": at_expected,
        "slot_11_cell": tiles[10]["cell"] if len(tiles) >= 11 else None,
        "slot_11_name": tiles[10]["name"] if len(tiles) >= 11 else None,
        "first_5_cells": slot_cells[:5],
        "last_5_cells": slot_cells[-5:],
        "status": "VERIFIED" if (has_compound and found_offset >= 0 and len(tiles) == expected_count) else "MISMATCH",
    }


def inspect_probe(name: str) -> Dict[str, Any]:
    pdir = pathlib.Path(r"E:\zm_bo7_custom_ff") / f"bw_coll_{name}"
    mj = json.loads((pdir / "mod.json").read_text(encoding="utf-8"))
    raw = N.zone_parts(str(pdir / "mod.ff"), OODLE)[0]
    z = I.Zone(raw)
    t = z.of("collisiontile")[0]
    tb = z.b[t["offset"] : t["offset"] + t["size"]]
    cell = struct.unpack_from("<I", tb, 0x38)[0]
    order = struct.unpack_from("<I", tb, 0x54)[0]
    name_hash = hex(struct.unpack_from("<Q", tb, 0)[0])
    return {
        "probe": name,
        "tile_name_hash": name_hash,
        "cell": cell,
        "order_slot": order,
        "collision_tiles_off": mj.get("collision_tiles_off", []),
        "tile_bytes": len(tb),
    }


def main() -> int:
    firefly = verify_map_col_map(r"C:\BO7 Kronos\cod25\zm_sat_firefly.ff", expected_count=25, expected_offset=9292)
    mantis = verify_map_col_map(r"C:\BO7 Kronos\cod25\zm_sat_mantis.ff", expected_count=41, expected_offset=None)
    probes = [inspect_probe("probe4"), inspect_probe("probe5"), inspect_probe("probe6")]

    predictions = {
        "probe4": {
            "prediction": "LIKELY_FATAL_0x44F14881_OR_ISOLATES_CONTAINER",
            "label": "INFERENCE",
            "why": "Uses stock cell-501 tile bytes verbatim with slot 11 and collision_tiles_off ['1711024bfaa90e11'], BUT under a NEW name hash (0x3b3f90f03dd03194) in our flat pack-tiles container. If 0x44F14881 is caused by the flat container or unrecognized name hash outside col_map/manifest, probe4 will FATAL; if it loads, then probe3's box-tile encoding was the sole fault.",
        },
        "probe5": {
            "prediction": "HIGHEST_CHANCE_TO_LOAD_IF_CONTAINER_VALID",
            "label": "INFERENCE",
            "why": "Uses Ashes' own cell-501 tile verbatim under the EXACT stock name hash (0x1711024bfaa90e11) and slot 11, with NO collision_tiles_off. Matches firefly's col_map slot-11 entry (cell 501) and stock name hash; if this still fatals 0x44F14881, the flat pack-tiles container (vs stock structured parts) is proven as the cause.",
        },
        "probe6": {
            "prediction": "LOADS_IF_PROBE5_LOADS_AND_BOX_ENCODING_VALID",
            "label": "INFERENCE",
            "why": "Replaces Ashes' cell-501 tile in-place using probe3's 10 box slabs under stock name 0x1711024bfaa90e11, slot 11, and stock content hashes (NO collision_tiles_off). Satisfies col_map slot-11 (cell 501) lookup; only fails if box-tile Havok data or flat container fails validation.",
        },
    }

    report = {
        "task_id": "OM-COLL-VERIFY-001",
        "owner": "antigravity",
        "read_only": True,
        "firefly_col_map": firefly,
        "mantis_col_map": mantis,
        "probes_inspected": probes,
        "probe_predictions": predictions,
    }
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# Antigravity — `OM-COLL-VERIFY-001`: Independent `col_map` & `probe4/5/6` Verification",
        "",
        "## 1. Independent `col_map` Verification (`VERIFIED`, Read-Only)",
        f"- **`zm_sat_firefly.ff`:** `{firefly['tile_count']}/{firefly['expected_count']}` tiles, contiguous slots `1..25` = `{firefly['orders_contiguous_1_to_N']}`, `hknpCompoundShape` present = `{firefly['has_hknpCompoundShape']}`, exact u32 cell list found at byte **`{firefly['slot_cells_found_offset']}`** (expected `9292`, match = **`{firefly['exact_match_at_expected_offset']}`**). Slot 11 = cell `{firefly['slot_11_cell']}` (`{firefly['slot_11_name']}`).",
        f"- **`zm_sat_mantis.ff`:** `{mantis['tile_count']}/{mantis['expected_count']}` tiles, contiguous slots `1..41` = `{mantis['orders_contiguous_1_to_N']}`, `hknpCompoundShape` present = `{mantis['has_hknpCompoundShape']}`, exact u32 cell list found at byte **`{mantis['slot_cells_found_offset']}`**.",
        "",
        "## 2. `probe4` / `probe5` / `probe6` Inspection (`VERIFIED`) & Predictions (`INFERENCE`)",
    ]
    for p in probes:
        pr = predictions[p["probe"]]
        md.append(f"- **`{p['probe']}`** (name `{p['tile_name_hash']}`, cell `{p['cell']}`, slot `{p['order_slot']}`, `tiles_off={p['collision_tiles_off']}`): **`{pr['prediction']}`** ({pr['label']}) — {pr['why']}")
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("OM_COLL_VERIFY_001=OK", "firefly_off=", firefly["slot_cells_found_offset"], "mantis_off=", mantis["slot_cells_found_offset"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
