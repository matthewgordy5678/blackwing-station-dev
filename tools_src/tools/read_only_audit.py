#!/usr/bin/env python3
"""
read_only_audit.py

Read-only audit of BO3 Blackwing source map:
- Brush counts and materials per room (from sheets/map_rooms.json + .map)
- Door list per room (from sheets/map_doors.json)
- Status/features/theme from sheets/architecture.json
- Entity classname scan from .map

Nothing is edited. Output is printed to stdout only.
"""

import json
import os
import re
import sys


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
MAP_PATH = os.path.join(bw_paths.bo3_project(), "map_source", "zm", "zm_battlefront_outbreak.map")
SHEETS_DIR = os.path.join(bw_paths.bo3_project(), "sheets")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_map_brushes(map_path):
    """Parse .map into list of brush dicts with sides and materials."""
    brushes = []
    with open(map_path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    brush_pattern = re.compile(
        r"//\s*brush\s+(\d+)\s*\{(.*?)\n\}",
        re.DOTALL
    )
    side_pattern = re.compile(
        r"^\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
        r"\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
        r"\(\s*[0-9.\-]+\s+[0-9.\-]+\s+[0-9.\-]+\s*\)\s+"
    )

    for m in brush_pattern.finditer(text):
        brush_id = int(m.group(1))
        block = m.group(2)
        lines = [ln for ln in block.splitlines() if ln.strip()]

        sides = []
        materials = set()
        for ln in lines:
            stripped = ln.strip()
            if side_pattern.match(stripped):
                sides.append(stripped)
                mat_match = re.match(
                    r"\([^)]*\)\s*\([^)]*\)\s*\([^)]*\)\s+([^\s]+)",
                    stripped
                )
                if mat_match:
                    materials.add(mat_match.group(1))

        if not sides:
            continue

        all_nums = []
        for side in sides:
            coords = re.findall(
                r"\(\s*([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s*\)",
                side
            )
            for c in coords:
                all_nums.extend([float(c[0]), float(c[1]), float(c[2])])

        cx = sum(all_nums[0::3]) / len(all_nums[0::3]) if all_nums else 0
        cy = sum(all_nums[1::3]) / len(all_nums[1::3]) if all_nums else 0
        cz = sum(all_nums[2::3]) / len(all_nums[2::3]) if all_nums else 0

        brushes.append({
            "brush_id": brush_id,
            "sides": sides,
            "materials": materials,
            "cx": cx,
            "cy": cy,
            "cz": cz,
        })

    return brushes


def brush_in_room(brush, room):
    x0, y0, x1, y1 = room["x0"], room["y0"], room["x1"], room["y1"]
    return x0 <= brush["cx"] <= x1 and y0 <= brush["cy"] <= y1


def main():
    map_rooms = load_json(os.path.join(SHEETS_DIR, "map_rooms.json"))
    doors = load_json(os.path.join(SHEETS_DIR, "map_doors.json"))
    architecture = load_json(os.path.join(SHEETS_DIR, "architecture.json"))

    # Index architecture by room id
    arch_by_id = {}
    for a in architecture:
        if a.get("id"):
            arch_by_id[a["id"]] = a

    # Index doors by zone_a and zone_b
    doors_by_zone = {}
    for d in doors:
        for zone in (d.get("zone_a"), d.get("zone_b")):
            if zone:
                doors_by_zone.setdefault(zone, []).append(d)

    brushes = parse_map_brushes(MAP_PATH)
    print(f"Total brushes in .map: {len(brushes)}")
    print(f"Total rooms in map_rooms.json: {len(map_rooms)}")
    print(f"Total rooms in architecture.json: {len(architecture)}")
    print()

    # Build audit rows
    rows = []
    for room in map_rooms:
        rid = room["id"]
        rzone = room.get("zone", "")
        rname = room.get("display_name", rid)

        room_brushes = [b for b in brushes if brush_in_room(b, room)]
        all_mats = set()
        for b in room_brushes:
            all_mats |= b["materials"]

        arch = arch_by_id.get(rid, {})
        status = arch.get("status", "not in architecture sheet")
        features = arch.get("features", "")
        theme = arch.get("theme", "")
        ee_role = arch.get("ee_role", "")
        film_note = arch.get("film_room_note", "")
        open_sky = arch.get("open_sky", False)
        film_wing = arch.get("film_wing", False)

        zone_doors = doors_by_zone.get(rzone, [])
        door_list = []
        for d in zone_doors:
            other = d["zone_b"] if d["zone_a"] == rzone else d["zone_a"]
            door_list.append(f"{d['id']}->{other} ({d.get('open_flag','?')}, {d.get('cost','?')}pts)")

        rows.append({
            "id": rid,
            "name": rname,
            "zone": rzone,
            "status": status,
            "door_cost": room.get("door_cost", "?"),
            "box": (room["x0"], room["y0"], room["x1"], room["y1"]),
            "ceiling": room.get("ceiling", "?"),
            "brush_count": len(room_brushes),
            "materials": sorted(all_mats),
            "doors": door_list,
            "features": features,
            "theme": theme,
            "ee_role": ee_role,
            "film_note": film_note,
            "open_sky": open_sky,
            "film_wing": film_wing,
        })

    # Sort: spawn_bay first, then by id order as they appear
    def sort_key(r):
        if r["id"] == "spawn_bay":
            return (0, "")
        return (1, r["id"])

    rows.sort(key=sort_key)

    print("=" * 120)
    print("ROOM AUDIT — BO3 Blackwing Source (read-only, no edits)")
    print("=" * 120)
    print()

    for r in rows:
        print(f"## {r['id']}")
        print(f"  Name:        {r['name']}")
        print(f"  Zone:        {r['zone']}")
        print(f"  Status:      {r['status'][:100]}")
        print(f"  Door cost:   {r['door_cost']}")
        print(f"  Box:         ({r['box'][0]}, {r['box'][1]}) to ({r['box'][2]}, {r['box'][3]}), ceiling Z={r['ceiling']}")
        print(f"  Brushes:     {r['brush_count']}")
        print(f"  Materials:   {', '.join(r['materials']) if r['materials'] else 'NONE FOUND'}")
        if r['doors']:
            print(f"  Doors:       {'; '.join(r['doors'])}")
        else:
            print(f"  Doors:       none")
        if r['features']:
            print(f"  Features:    {r['features'][:120]}")
        if r['theme']:
            print(f"  Theme:       {r['theme']}")
        if r['ee_role']:
            print(f"  EE role:     {r['ee_role'][:100]}")
        if r['film_note']:
            print(f"  Film note:   {r['film_note'][:120]}")
        if r['open_sky']:
            print(f"  *** OPEN SKY (no ceiling) ***")
        if r['film_wing']:
            print(f"  *** FILM WING room ***")
        print()

    # Summary
    total_brushes = sum(r["brush_count"] for r in rows)
    print("=" * 120)
    print("SUMMARY")
    print("=" * 120)
    print(f"Total rooms audited: {len(rows)}")
    print(f"Total brushes in rooms: {total_brushes}")
    print(f"Rooms with 0 brushes found: {sum(1 for r in rows if r['brush_count'] == 0)}")
    print(f"Open sky rooms: {sum(1 for r in rows if r['open_sky'])}")
    print(f"Film wing rooms: {sum(1 for r in rows if r['film_wing'])}")
    print()

    # Entity scan
    print("=" * 120)
    print("ENTITY SCAN (from .map)")
    print("=" * 120)
    print()
    with open(MAP_PATH, encoding="utf-8", errors="replace") as f:
        text = f.read()

    entity_pattern = re.compile(r"//\s*entity\s+\d+\s*\{", re.DOTALL)
    entities = list(entity_pattern.finditer(text))
    print(f"Total entity blocks: {len(entities)}")

    classnames = {}
    for m in entities:
        block = m.group(0)
        cm_match = re.search(r'"classname"\s+"([^"]+)"', block)
        if cm_match:
            cm = cm_match.group(1)
            classnames[cm] = classnames.get(cm, 0) + 1

    if classnames:
        print("Entity classnames:")
        for cm, count in sorted(classnames.items(), key=lambda x: -x[1]):
            print(f"  {cm}: {count}")
    else:
        print("No classname matches found — checking entity block format...")
        if entities:
            print("First entity block sample:")
            print(entities[0].group(0)[:500])


if __name__ == "__main__":
    main()
