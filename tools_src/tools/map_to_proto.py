#!/usr/bin/env python3
"""
map_to_proto.py

Parses a BO3 T7 Radiant .map source file and extracts a compact room's brushes,
emitting a BO7 Kronos prop-placement JSON manifest.

Usage:
    python tools/map_to_proto.py \
        --map <path to .map> \
        --room <room id from sheets/map_rooms.json> \
        --sheets <path to sheets folder> \
        --out <output json path>

If --sheets is omitted, looks for sheets/ next to the .map file's project root.
If --room is omitted, defaults to "spawn_bay".

The .map file is read-only. Nothing in BO3 or BO7 is modified.
"""

import argparse
import json
import math
import os
import re
import sys

CELL = 64
WALL = 16

# Default room: spawn_bay (start zone, 1024x1024, flat ceiling, compact)
DEFAULT_ROOM = "spawn_bay"

# BO7 prop model name templates for each surface type.
# These must match models available in BO7 Kronos' forge_tool model pool
# (see mods/forge_tool/lua/zm_builder_models_post.lua for the full list).
PROP_MODELS = {
    "floor":  "bo7_prop_floor_tile_01",
    "ceiling": "bo7_prop_ceiling_tile_01",
    "wall":   "bo7_prop_wall_panel_01",
}


def parse_args():
    ap = argparse.ArgumentParser(description="Convert BO3 .map room to BO7 prop manifest")
    ap.add_argument("--map", required=True, help="Path to BO3 .map source file")
    ap.add_argument("--room", default=DEFAULT_ROOM, help="Room id from sheets/map_rooms.json")
    ap.add_argument("--sheets", default=None, help="Path to sheets folder (default: sheets/ next to project root)")
    ap.add_argument("--out", required=True, help="Output JSON path")
    return ap.parse_args()


def load_room(room_id, sheets_dir):
    """Load room definition from sheets/map_rooms.json."""
    rooms_path = os.path.join(sheets_dir, "map_rooms.json")
    with open(rooms_path, encoding="utf-8") as f:
        rooms = json.load(f)
    for r in rooms:
        if r.get("id") == room_id:
            return r
    raise SystemExit(f"Room '{room_id}' not found in {rooms_path}")


def parse_map_brushes(map_path):
    """Parse a T7 .map file into a list of brush dicts.

    Each brush: { "planes": [ [ (x,y,z), (x,y,z), (x,y,z) ], ... ], "material": str, "u_shift": float, ... }
    Only the first 3 points of each plane are captured (enough for orientation classification).
    """
    brushes = []
    with open(map_path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    # Split on brush blocks: "// brush N\n{ ... \n}"
    # The closing "}" is on its own line; match to "\n}" to avoid stopping
    # at a "}" inside a GUID string.
    brush_pattern = re.compile(
        r"//\s*brush\s+\d+\s*\{(.*?)\n\}",
        re.DOTALL
    )

    for m in brush_pattern.finditer(text):
        block = m.group(1)
        # Extract material: first quoted string after the planes
        mat_match = re.search(r'"([^"]+)"\s+\d+\s+\d+', block)
        material = mat_match.group(1) if mat_match else "unknown"

        # Extract planes: each line in the block that starts with "( x y z ) ( x y z ) ( x y z )"
        planes = []
        single_plane = re.compile(
            r"\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)\s*"
            r"\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)\s*"
            r"\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)"
        )
        for line in block.splitlines():
            m = single_plane.search(line)
            if m:
                p1 = (float(m.group(1)), float(m.group(2)), float(m.group(3)))
                p2 = (float(m.group(4)), float(m.group(5)), float(m.group(6)))
                p3 = (float(m.group(7)), float(m.group(8)), float(m.group(9)))
                planes.append((p1, p2, p3))

        brushes.append({
            "planes": planes,
            "material": material,
        })

    # Drop brushes with no planes (invalid / empty brush blocks)
    brushes = [b for b in brushes if b["planes"]]

    return brushes


def plane_normal(p1, p2, p3):
    """Return the normal vector of a plane defined by 3 points."""
    u = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    v = (p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2])
    nx = u[1] * v[2] - u[2] * v[1]
    ny = u[2] * v[0] - u[0] * v[2]
    nz = u[0] * v[1] - u[1] * v[0]
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length == 0:
        return (0, 0, 0)
    return (nx / length, ny / length, nz / length)


def plane_center(planes):
    """Average of all plane points = approximate brush center."""
    xs, ys, zs = [], [], []
    for p1, p2, p3 in planes:
        for p in (p1, p2, p3):
            xs.append(p[0]); ys.append(p[1]); zs.append(p[2])
    return (sum(xs) / len(xs), sum(ys) / len(ys), sum(zs) / len(zs))


def plane_extents(planes):
    """Return (min, max) for each axis across all plane points."""
    xs, ys, zs = [], [], []
    for p1, p2, p3 in planes:
        for p in (p1, p2, p3):
            xs.append(p[0]); ys.append(p[1]); zs.append(p[2])
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def classify_surface(center_z, room_z_min, room_z_max):
    """Classify a brush as floor, ceiling, or wall based on Z position.

    Floor: brush center at or near room Z minimum.
    Ceiling: brush center at or near room Z maximum.
    Wall: everything in between.
    """
    z_mid = (room_z_min + room_z_max) / 2.0
    if center_z <= z_mid - 8:
        return "floor"
    elif center_z >= z_mid + 8:
        return "ceiling"
    return "wall"


def brush_in_room(brush, room):
    """Check if a brush's center falls within the room's XY bounding box."""
    cx, cy, cz = plane_center(brush["planes"])
    x0, y0, x1, y1 = room["x0"], room["y0"], room["x1"], room["y1"]
    return x0 <= cx <= x1 and y0 <= cy <= y1


def compute_angles(surface_type):
    """Compute BO7 prop rotation angles (pitch, yaw, roll) from surface type."""
    if surface_type == "floor":
        return [0, 0, 0]
    elif surface_type == "ceiling":
        return [0, 0, 0]
    elif surface_type == "wall":
        return [0, 0, 0]  # walls placed by the Lua script face outward
    return [0, 0, 0]


def compute_scale(brush, surface_type):
    """Estimate prop scale from brush extents."""
    xmin, xmax, ymin, ymax, zmin, zmax = plane_extents(brush["planes"])
    sx = (xmax - xmin) / 128.0  # assume 128-unit prop base
    sy = (ymax - ymin) / 128.0
    sz = (zmax - zmin) / 128.0
    # Clamp to sensible range
    sx = max(0.5, min(4.0, sx))
    sy = max(0.5, min(4.0, sy))
    sz = max(0.5, min(4.0, sz))
    return [round(sx, 2), round(sy, 2), round(sz, 2)]


def main():
    args = parse_args()

    # Determine sheets directory
    if args.sheets:
        sheets_dir = args.sheets
    else:
        # Look for sheets/ next to the project root (parent of map_source/)
        map_dir = os.path.dirname(os.path.abspath(args.map))
        project_root = os.path.dirname(map_dir)  # parent of map_source/
        sheets_dir = os.path.join(project_root, "sheets")

    if not os.path.isdir(sheets_dir):
        raise SystemExit(f"Sheets directory not found: {sheets_dir}")

    # Load room definition
    room = load_room(args.room, sheets_dir)
    print(f"[map_to_proto] Room: {room['id']} — {room.get('display_name', room['id'])}")
    print(f"[map_to_proto] Box: ({room['x0']}, {room['y0']}) to ({room['x1']}, {room['y1']}), ceiling: {room['ceiling']}")

    # Parse map brushes
    brushes = parse_map_brushes(args.map)
    print(f"[map_to_proto] Parsed {len(brushes)} brushes from {args.map}")

    # Filter brushes within the room
    room_brushes = [b for b in brushes if brush_in_room(b, room)]
    print(f"[map_to_proto] {len(room_brushes)} brushes inside room '{args.room}'")

    if not room_brushes:
        print("[map_to_proto] WARNING: No brushes found inside room. Check room coordinates vs map content.")

    # Build prop placements
    props = []

    # Compute room Z bounds from all brushes in the room
    all_zs = []
    for b in room_brushes:
        _, _, cz = plane_center(b["planes"])
        all_zs.append(cz)
    room_z_min = min(all_zs) if all_zs else 0
    room_z_max = max(all_zs) if all_zs else 0

    # Material: token after the 3rd ")" on a plane line, e.g.
    #   ( 512 512 -16 ) ( -512 512 -16 ) ( -512 -512 -16 ) zm_outbreak_floor_01 512 512 ...
    material_pattern = re.compile(
        r"\([^)]*\)\s*\([^)]*\)\s*\([^)]*\)\s+([^\s]+)"
    )

    for b in room_brushes:
        cx, cy, cz = plane_center(b["planes"])
        surface = classify_surface(cz, room_z_min, room_z_max)
        angles = compute_angles(surface)
        scale = compute_scale(b, surface)
        model = PROP_MODELS.get(surface, "bo7_prop_generic_01")

        # Try to extract material from any plane line in the original block
        mat = "unknown"
        for p1, p2, p3 in b["planes"]:
            line = f"({p1[0]} {p1[1]} {p1[2]}) ({p2[0]} {p2[1]} {p2[2]}) ({p3[0]} {p3[1]} {p3[2]})"
            mat_match = material_pattern.search(line)
            if mat_match:
                mat = mat_match.group(1)
                break

        props.append({
            "model": model,
            "origin": [round(cx, 1), round(cy, 1), round(cz, 1)],
            "angles": angles,
            "scale": scale,
            "surface": surface,
            "material": mat,
        })

    # Sort: floor first, then walls, then ceiling (for stable spawning order)
    order = {"floor": 0, "wall": 1, "ceiling": 2}
    props.sort(key=lambda p: order.get(p["surface"], 9))

    manifest = {
        "room_id": args.room,
        "room_name": room.get("display_name", args.room),
        "zone": room.get("zone", ""),
        "box": [room["x0"], room["y0"], room["x1"], room["y1"]],
        "ceiling": room.get("ceiling", 0),
        "floor_material": room.get("floor_material", ""),
        "wall_material": room.get("wall_material", ""),
        "source_map": os.path.abspath(args.map),
        "prop_count": len(props),
        "props": props,
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"[map_to_proto] Wrote {len(props)} props to {args.out}")


if __name__ == "__main__":
    main()
