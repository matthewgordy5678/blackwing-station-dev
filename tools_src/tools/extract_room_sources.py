import importlib.util, json, os, sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("map_to_radiant", TOOL_DIR / "map_to_radiant.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

sys.path.insert(0, str(TOOL_DIR))
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30
BO3 = Path(bw_paths.bo3_project())
JOBS = [
    ("blackwing_station", BO3 / "map_source" / "zm" / "zm_battlefront_outbreak.map", BO3 / "sheets"),
    ("mustafar", BO3 / "map_source" / "zm" / "zm_battlefront_mustafar.map", BO3 / "map2" / "sheets"),
    ("harvest_feast", BO3 / "map_source" / "zm" / "zm_harvest_feast.map", BO3 / "map3" / "sheets"),
]
OUT = Path(bw_paths.workbench()) / "data" / "room_sources"


def main():
    """Slice every room's brushes out of its BO3 .map into per-room source files.

    Runs ONLY when this file is executed as a script. Importing it (e.g. to
    reuse JOBS / OUT, or from a test) must do no work and raise nothing: the
    old module-level loop ran the whole extraction - and raise SystemExit on
    a missing input - at import time.
    """
    summary = []
    for name, map_path, sheets in JOBS:
        if not map_path.is_file() or not sheets.is_dir():
            raise SystemExit(f"Missing source input for {name}: {map_path} / {sheets}")
        rooms = json.loads((sheets / "map_rooms.json").read_text(encoding="utf-8"))
        source_text = map_path.read_text(encoding="utf-8", errors="replace")
        preamble, worldspawn_header = mod.split_worldspawn(source_text)
        brushes = mod.parse_map_brushes(map_path)
        dest_dir = OUT / name
        dest_dir.mkdir(parents=True, exist_ok=True)
        missing = []
        for room in rooms:
            selected = [b for b in brushes if mod.brush_in_room(b, room)]
            selected.sort(key=lambda b: b["brush_id"])
            if not selected:
                missing.append(room["id"])
                continue
            output = dest_dir / f"{room['id']}_room_source.map"
            with output.open("w", encoding="utf-8", newline="\n") as f:
                f.write(preamble)
                f.write(worldspawn_header)
                for brush in selected:
                    f.write(brush["raw"] + "\n")
                f.write("}\n\n// Room slice: " + room["id"] + " - " + room.get("display_name", room["id"]) + "\n")
                f.write("// Source geometry only; gameplay entities, assets, navmesh, lighting and BO7 compilation are not included.\n")
            summary.append({"map": name, "room": room["id"], "display_name": room.get("display_name", room["id"]), "brushes": len(selected), "file": str(output)})
        if missing:
            print(f"WARNING {name}: no brushes in {len(missing)}/{len(rooms)} room boxes: {', '.join(missing[:20])}")
        print(f"{name}: {len(rooms)} room boxes; {len(rooms)-len(missing)} exported; source brushes={len(brushes)}")
    manifest = OUT / "room_source_manifest.json"
    manifest.write_text(json.dumps({"purpose":"Radiant room source slices, not compiled/playable BO7 maps", "rooms":summary}, indent=2), encoding="utf-8")
    print(f"Wrote {len(summary)} room source files and manifest: {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
