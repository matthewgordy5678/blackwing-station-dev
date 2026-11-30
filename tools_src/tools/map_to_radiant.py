#!/usr/bin/env python3
"""
map_to_radiant.py

Extracts actual brushes for a given room from a BO3 T7 Radiant .map source file
and writes them to a Radiant-ready .map file.

Usage:
    python tools/map_to_radiant.py \
        --map <path to .map> \
        --room <room id> \
        --sheets <path to sheets folder> \
        --out <output .map path>

The .map output contains only worldspawn + the room's brushes, preserving
original materials, texture shifts, and plane coordinates. Ready to open in
T7 Radiant or BO7's equivalent.

Nothing in BO3 or BO7 is modified. No .ff/.xpak files are touched.
"""

import argparse
import json
import os
import re
import sys


def parse_args():
    ap = argparse.ArgumentParser(description="Extract BO3 .map room brushes to Radiant .map")
    ap.add_argument("--map", required=True, help="Path to BO3 .map source file")
    ap.add_argument("--room", default="spawn_bay", help="Room id from sheets/map_rooms.json")
    ap.add_argument("--sheets", default=None, help="Path to sheets folder")
    ap.add_argument("--out", required=True, help="Output .map path")
    return ap.parse_args()


def load_room(room_id, sheets_dir):
    rooms_path = os.path.join(sheets_dir, "map_rooms.json")
    with open(rooms_path, encoding="utf-8") as f:
        rooms = json.load(f)
    for r in rooms:
        if r.get("id") == room_id:
            return r
    raise SystemExit(f"Room '{room_id}' not found in {rooms_path}")


def parse_map_brushes(map_path):
    """Parse worldspawn brushes while retaining their original Radiant blocks."""
    brushes = []
    with open(map_path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    # Match brush blocks: "// brush N\n{ ... \n}". Keep the raw block so
    # real brush GUIDs and the source side formatting survive extraction.
    brush_pattern = re.compile(
        r"//\s*brush\s+(\d+)\s*\{(.*?)\n\}",
        re.DOTALL
    )

    for m in brush_pattern.finditer(text):
        brush_id = int(m.group(1))
        block = m.group(2)
        lines = [ln for ln in block.splitlines() if ln.strip()]

        # Extract side lines: lines starting with "( x y z )"
        # Note: inside [...] use [0-9.\-] not [-\d.] because \d is not a digit class in [...]
        side_pattern = re.compile(
            r"^\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
            r"\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
            r"\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
        )
        sides = []
        for ln in lines:
            if side_pattern.match(ln.strip()):
                sides.append(ln.strip())

        if not sides:
            continue

        # Compute center from side lines
        all_nums = []
        for side in sides:
            # Extract all numbers from the first 3 coordinate groups
            coords = re.findall(r"\(\s*([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s*\)", side)
            for c in coords:
                all_nums.extend([float(c[0]), float(c[1]), float(c[2])])

        cx = sum(all_nums[0::3]) / len(all_nums[0::3]) if all_nums else 0
        cy = sum(all_nums[1::3]) / len(all_nums[1::3]) if all_nums else 0
        cz = sum(all_nums[2::3]) / len(all_nums[2::3]) if all_nums else 0

        brushes.append({
            "brush_id": brush_id,
            "sides": sides,
            "raw": m.group(0).strip(),
            "cx": cx,
            "cy": cy,
            "cz": cz,
        })

    return brushes


def split_worldspawn(text):
    """Return map preamble, worldspawn header, and first brush position."""
    entity_match = re.search(r"(?m)^//\s*entity\s+0\s*$", text)
    if not entity_match:
        raise SystemExit("Could not find the source worldspawn entity marker")

    brush_match = re.search(r"(?m)^\s*//\s*brush\s+\d+\s*$", text[entity_match.end():])
    if not brush_match:
        raise SystemExit("Could not find any brushes inside the source worldspawn")

    brush_start = entity_match.end() + brush_match.start()
    preamble = text[:entity_match.start()]
    worldspawn_header = text[entity_match.start():brush_start]
    return preamble, worldspawn_header


def brush_in_room(brush, room):
    x0, y0, x1, y1 = room["x0"], room["y0"], room["x1"], room["y1"]
    return x0 <= brush["cx"] <= x1 and y0 <= brush["cy"] <= y1


def main():
    args = parse_args()

    if args.sheets:
        sheets_dir = args.sheets
    else:
        map_dir = os.path.dirname(os.path.abspath(args.map))
        project_root = os.path.dirname(map_dir)
        sheets_dir = os.path.join(project_root, "sheets")

    if not os.path.isdir(sheets_dir):
        raise SystemExit(f"Sheets directory not found: {sheets_dir}")

    room = load_room(args.room, sheets_dir)
    print(f"[map_to_radiant] Room: {room['id']} — {room.get('display_name', room['id'])}")
    print(f"[map_to_radiant] Box: ({room['x0']}, {room['y0']}) to ({room['x1']}, {room['y1']}), ceiling: {room['ceiling']}")

    brushes = parse_map_brushes(args.map)
    print(f"[map_to_radiant] Parsed {len(brushes)} brushes from {args.map}")

    room_brushes = [b for b in brushes if brush_in_room(b, room)]
    print(f"[map_to_radiant] {len(room_brushes)} brushes inside room '{args.room}'")

    if not room_brushes:
        print("[map_to_radiant] WARNING: No brushes found inside room.")

    # Sort by original brush id for stable output
    room_brushes.sort(key=lambda b: b["brush_id"])

    # Keep the BO3/T7 map header and the complete worldspawn key/value block.
    # Radiant brushes belong inside the worldspawn entity; placing them after a
    # closed stub entity produces a file that looks balanced but is not a map.
    with open(args.map, encoding="utf-8", errors="replace") as f:
        source_text = f.read()
    preamble, worldspawn_header = split_worldspawn(source_text)

    # Write Radiant .map file
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(preamble)
        f.write(worldspawn_header)
        for b in room_brushes:
            f.write(b["raw"] + "\n")
        f.write("}\n")
        f.write("\n// Extracted room: " + room["id"] + " — " + room.get("display_name", room["id"]) + "\n")
        f.write("// Source brushes and materials preserved; gameplay entities are not included.\n")

    print(f"[map_to_radiant] Wrote {len(room_brushes)} brushes to {out_path}")


if __name__ == "__main__":
    main()
