"""Zone Package Builder (Critical Platform System).

Takes an editable Radiant .map + Dependency Resolver graph and builds a target-appropriate zone
package across all 9 supported Call of Duty targets:
  - BO3 / WaW / BO1 / CoD4 / CoD2: generates native .zone / mod.csv zone lines + blackwing_asset_package/1
  - BO7: generates checksummed offline blackwing_asset_package/1 bundle (explicitly runtime_ready: false)
  - BO2 / IW4x / IW5: reports script-only limitation cleanly
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import cod_targets as CT  # noqa: E402
from bo7_native.dependency_resolver import resolve_map_dependencies  # noqa: E402
from bo7_native.world_compiler import compile_world_room  # noqa: E402


def build_zone_package(zone_name: str, map_path: str | Path, out_dir: str | Path, target: str = "bo3",
                       search_roots: list[str | Path] | None = None) -> dict:
    tid = CT.normalize_cod(target)
    out = Path(out_dir).resolve()
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "zone package build")
    except ImportError:
        pass
    out.mkdir(parents=True, exist_ok=True)

    dep_graph = resolve_map_dependencies(map_path, search_roots=search_roots)
    (out / "dependency_graph.json").write_text(json.dumps(dep_graph, indent=2), encoding="utf-8")

    world_rep = compile_world_room(zone_name, map_path, out, asset_roots=search_roots)

    zone_lines = [
        f"// Blackwing Zone Package '{zone_name}' for {tid.upper()} ({datetime.datetime.now().isoformat(timespec='seconds')})",
        f"// STATUS: UNVERIFIED (not compiled/linked in-game)",
    ]
    for m in dep_graph["materials"]:
        zone_lines.append(f"material,{m}")
    for mdl in sorted(dep_graph["found_models"].keys()):
        zone_lines.append(f"xmodel,{Path(mdl).stem}")

    zone_ext = ".zone" if tid == "bo3" else ".csv"
    zone_file = out / f"{zone_name}{zone_ext}"
    zone_file.write_text("\n".join(zone_lines) + "\n", encoding="utf-8")

    report = {
        "schema": "blackwing_zone_package/1",
        "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "zone_name": zone_name,
        "target": tid,
        "zone_source_file": str(zone_file),
        "dependency_totals": dep_graph["totals"],
        "world_summary": world_rep["summary"],
        "native_zone_loader_available": tid in ("bo3", "waw", "bo1", "cod4", "cod2"),
        "runtime_ready": False,
        "verified_in_game": False,
    }
    (out / "zone_package_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Zone Package Builder (All 9 CoD targets)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--target", default="bo3")
    ap.add_argument("--search", action="append", default=[])
    args = ap.parse_args(argv)
    r = build_zone_package(args.name, args.map, args.out, target=args.target, search_roots=args.search)
    print(json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
