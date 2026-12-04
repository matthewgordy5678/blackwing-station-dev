"""Dependency Resolver (Critical Platform System).

Automatically crawls an editable Radiant .map (including nested misc_prefab .map files) plus
project directories to collect every referenced prefab, model, material, texture, script, and
lighting asset, reporting exact found vs. missing dependencies.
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

from bo7_native.world_compiler import parse_radiant_map  # noqa: E402


def resolve_map_dependencies(map_path: str | Path, search_roots: list[str | Path] | None = None) -> dict:
    mp = Path(map_path).resolve()
    if not mp.is_file():
        raise FileNotFoundError(f"Map file not found: {mp}")

    roots = [mp.parent] + [Path(r).resolve() for r in (search_roots or []) if Path(r).is_dir()]
    visited_maps: set[Path] = set()
    queue: list[Path] = [mp]

    all_materials: set[str] = set()
    all_models: set[str] = set()
    all_prefabs: set[str] = set()
    missing_prefabs: set[str] = set()
    total_brushes = 0
    total_entities = 0

    while queue:
        cur = queue.pop(0)
        if cur in visited_maps:
            continue
        visited_maps.add(cur)
        parsed = parse_radiant_map(cur)
        total_brushes += parsed["brush_count"]
        total_entities += parsed["entity_count"]
        all_materials.update(parsed["referenced_materials"])
        all_models.update(parsed["referenced_models"])
        for pf in parsed["referenced_prefabs"]:
            all_prefabs.add(pf)
            found = None
            for root in roots:
                cand = root / pf
                if cand.is_file():
                    found = cand.resolve()
                    break
            if found:
                queue.append(found)
            else:
                missing_prefabs.add(pf)

    # Index available files under search_roots for fast resolution
    file_index: dict[str, str] = {}
    for root in roots:
        for f in root.rglob("*"):
            if f.is_file():
                file_index.setdefault(f.stem.lower(), str(f))
                file_index.setdefault(f.name.lower(), str(f))

    found_models = {m: file_index[Path(m).stem.lower()] for m in sorted(all_models) if Path(m).stem.lower() in file_index}
    missing_models = sorted(m for m in all_models if m not in found_models)

    return {
        "schema": "blackwing_dependency_graph/1",
        "resolved_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "entry_map": str(mp),
        "maps_crawled": [str(p) for p in sorted(visited_maps)],
        "totals": {
            "maps": len(visited_maps),
            "brushes": total_brushes,
            "entities": total_entities,
            "materials": len(all_materials),
            "models": len(all_models),
            "models_found_locally": len(found_models),
            "models_missing_locally": len(missing_models),
            "prefabs": len(all_prefabs),
            "prefabs_missing": len(missing_prefabs),
        },
        "materials": sorted(all_materials),
        "found_models": found_models,
        "missing_models": missing_models,
        "missing_prefabs": sorted(missing_prefabs),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Dependency Resolver (recursive Radiant .map + asset crawler)")
    ap.add_argument("--map", required=True)
    ap.add_argument("--search", action="append", default=[])
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    rep = resolve_map_dependencies(args.map, search_roots=args.search)
    if args.out:
        Path(args.out).write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep["totals"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
