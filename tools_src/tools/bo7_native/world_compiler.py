"""Source-preserving BO3 Radiant world compiler for Blackwing.

The compiler consumes the existing Blackwing map intermediate/package builder. It
retains Radiant brushes, reconstructed convex faces, raw UV parameters, entities,
lighting records, model/prefab placements, collision candidates, and dependency
reports. Outputs are offline preparation packages only; this module does not emit
BO7 zone files or register assets in the game.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Callable, Iterable
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bo3_map_intermediate as intermediate  # noqa: E402
import loader_contract as LC  # noqa: E402
from bo7_native.geometry_reconciliation import reconcile_world_brushes  # noqa: E402


def _safe_id(value: str) -> str:
    """Return a stable path-safe map id without silently accepting an empty name."""
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value).strip()).strip("._-")
    if not name:
        raise ValueError("World name must contain at least one letter or number")
    return name


def _vec3(value: object) -> list[float] | None:
    if not isinstance(value, str):
        return None
    try:
        parts = [float(x) for x in value.replace(",", " ").split()]
    except ValueError:
        return None
    return parts[:3] if len(parts) >= 3 else None


def _bounds(brushes: list[dict]) -> dict | None:
    points = [b.get("bounds") for b in brushes if b.get("bounds")]
    if not points:
        return None
    return {
        "min": [min(row[i] for row in points) for i in range(3)],
        "max": [max(row[i + 3] for row in points) for i in range(3)],
    }


def _classify_entities(entities: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Classify common spawn/trigger entities while retaining their full source keys."""
    players, zombies, triggers = [], [], []
    for row in entities:
        keys = dict(row.get("keys") or {})
        classname = str(keys.get("classname", "")).casefold()
        targetname = str(keys.get("targetname", "")).casefold()
        origin = _vec3(keys.get("origin"))
        record = {
            "entity_id": row.get("id"),
            "classname": keys.get("classname", ""),
            "targetname": keys.get("targetname", ""),
            "origin": origin,
            "angles": keys.get("angles"),
            "keys": keys,
            "brush_count": row.get("brush_count", 0),
        }
        if any(token in classname for token in ("info_player_start", "player_spawn", "initial_spawn")) \
                or any(token in targetname for token in ("initial_spawn", "player_respawn")):
            players.append(record)
        if any(token in classname for token in ("spawner", "zombie_spawn", "riser")) \
                or any(token in targetname for token in ("zombie", "spawner", "riser")):
            zombies.append(record)
        if classname.startswith("trigger_") or classname in {"script_brushmodel", "script_model"} \
                and any(k in keys for k in ("target", "script_flag", "script_noteworthy")):
            triggers.append(record)
    return players, zombies, triggers


def parse_radiant_map(map_path: str | Path, *, source_roots: Iterable[str | Path] | None = None,
                      asset_index: dict | None = None) -> dict:
    """Parse through the canonical IWMap parser and expose complete source geometry.

    Brush `polyhedron` meshes are derived from Radiant face planes by the existing
    intermediate package builder. The original face text and Radiant UV parameters
    remain attached verbatim. UV parameters are not falsely labeled as pixel UVs.
    """
    mp = Path(map_path).resolve(strict=True)
    parsed = intermediate.parse_map(mp)
    lights = []
    for row in parsed.get("lights", []):
        keys = dict(row.get("keys") or {})
        lights.append({
            "entity_id": row.get("entity"),
            "origin": row.get("origin"),
            "color": keys.get("_color"),
            "intensity": keys.get("intensity"),
            "radius": keys.get("radius"),
            "source_keys": keys,
        })
    player_spawns, zombie_spawns, triggers = _classify_entities(parsed.get("entities", []))

    brushes = parsed.get("brushes", [])
    closed = sum(bool(row.get("polyhedron", {}).get("closed")) for row in brushes)
    open_count = len(brushes) - closed
    reconciliation = reconcile_world_brushes({
        "source_map": str(mp), "source_sha256": parsed.get("source_sha256"),
        "brush_count": len(brushes), "brushes": brushes,
    })
    planes = sum(len(row.get("faces_iwmap", [])) for row in brushes)
    worldspawn = [
        row for row in parsed.get("entities", [])
        if str((row.get("keys") or {}).get("classname", "")).casefold() == "worldspawn"
    ]
    lighting = intermediate.lighting_environment(parsed)
    deps = intermediate.dependency_scan(mp, source_roots, asset_index=asset_index)

    return {
        "schema": "blackwing.world_source/1",
        "source_map": str(mp),
        "source_sha256": parsed.get("source_sha256"),
        "source_format": parsed.get("format"),
        "coordinate_system": "BO3 Radiant source units; unchanged",
        "brush_count": len(brushes),
        "plane_count": planes,
        "entity_count": len(parsed.get("entities", [])),
        "bounds": _bounds(brushes),
        "brushes": brushes,
        "geometry_reconciliation": reconciliation,
        "geometry_validation": {
            "closed_convex_brushes": closed,
            "open_or_invalid_brushes": open_count,
            "closure_test": "existing source-plane reconstruction test; not BO7 collision validation",
        },
        "entities": parsed.get("entities", []),
        "entity_origins": parsed.get("entity_origins", []),
        "worldspawn": worldspawn,
        "lighting_environment": lighting,
        "lights": lights,
        "player_spawns": player_spawns,
        "zombie_spawns": zombie_spawns,
        "triggers": triggers,
        "model_references": parsed.get("model_refs", []),
        "referenced_materials": parsed.get("materials", []),
        "referenced_models": sorted({str(r.get("model")) for r in parsed.get("model_refs", [])
                                      if r.get("model") and not str(r.get("model")).casefold().endswith(".map")}),
        "referenced_prefabs": sorted({str(r.get("model")) for r in parsed.get("model_refs", [])
                                       if str(r.get("model", "")).casefold().endswith(".map")
                                       or "_prefabs/" in str(r.get("model", "")).casefold()}),
        "patches_unconverted": parsed.get("patches_unconverted", 0),
        "collision_candidates": parsed.get("collision_brushes", []),
        "collision_status": "source collision candidates only; no target-engine collision compiled",
        "dependencies": deps,
        "preservation": {
            "original_face_plane_strings": True,
            "radiant_uv_parameter_records": True,
            "material_assignments": True,
            "entity_positions_rotations_scales": True,
            "lighting_entity_key_values": True,
            "prefab_placement_records": True,
            "source_project_modified": False,
            "stock_substitution": False,
        },
        "limitations": [
            "Radiant face parameters are preserved verbatim; the compiler does not claim validated BO3 pixel-UV reconstruction.",
            "Curved patches are inventoried but not converted into meshes by this world compiler.",
            "Prefab map references and placements are retained; prefabs are not flattened into transformed world meshes.",
            "Collision is represented by original brush candidates and bounds; no BO7 clipmap was compiled.",
            "Source lighting records are retained; target lighting bake, probe capture, and BO7 binding are not compiled.",
            "This offline world package is not a BO7-loadable zone and has not been tested in-game.",
        ],
        "native_bo7_loading_verified": False,
        "runtime_ready": False,
    }


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def compile_world_room(room_name: str, map_path: str | Path, out_dir: str | Path,
                       asset_roots: Iterable[str | Path] | None = None,
                       asset_index: dict | None = None) -> dict:
    """Compile one editable Radiant room into an offline, dependency-complete package.

    The `.bwmap.zip` is generated by the shared `bo3_map_intermediate.build_package`
    API. The asset-package manifest points at that archive and structured world
    metadata for Client Builder / Map Maker / Native Asset Bridge consumption.
    """
    mp = Path(map_path).resolve(strict=True)
    if not mp.is_file() or mp.suffix.casefold() != ".map":
        raise ValueError(f"Editable Radiant .map not found: {mp}")
    out = Path(out_dir).resolve()
    if out == mp.parent or mp.parent in out.parents:
        raise ValueError("Output folder must be outside the original BO3 source tree")
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "world compilation")
    except ImportError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    world_dir = out / "world"
    world_dir.mkdir(parents=True, exist_ok=True)

    sid = _safe_id(room_name)
    roots = [Path(r).resolve(strict=True) for r in (asset_roots or [])]
    roots = list(dict.fromkeys([mp.parent, *roots]))
    if asset_index is None:
        asset_index = intermediate.build_dependency_index([mp], roots)
    parsed = parse_radiant_map(mp, source_roots=roots, asset_index=asset_index)
    dependencies = parsed["dependencies"]

    rel_map = f"world/{mp.name}"
    source_copy = out / rel_map
    source_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(mp, source_copy)
    rel_world = f"world/{sid}.world.json"
    world_doc = dict(parsed)
    world_doc["room_name"] = sid
    _atomic_json(out / rel_world, world_doc)
    _atomic_json(out / "world" / f"{sid}.geometry_reconciliation.json", parsed["geometry_reconciliation"])
    _atomic_json(out / "world" / f"{sid}.lighting.json", parsed["lighting_environment"])
    _atomic_json(out / "world" / f"{sid}.dependencies.json", dependencies)

    # The shared package builder has a no-overwrite contract. Build beside the
    # destination and atomically replace only after its CRC/source-hash checks pass.
    package_path = out / f"{sid}.bwmap.zip"
    staged = out / f".{sid}.building.bwmap.zip"
    staged.unlink(missing_ok=True)
    source_root = mp.parent
    extra_roots = [r for r in roots if r != source_root]
    try:
        intermediate.build_package(
            mp, staged, source_root=source_root, asset_roots=extra_roots,
            asset_index=asset_index,
        )
        os.replace(staged, package_path)
    finally:
        staged.unlink(missing_ok=True)

    summary = {
        "brushes": parsed["brush_count"],
        "planes": parsed["plane_count"],
        "closed_brushes": parsed["geometry_validation"]["closed_convex_brushes"],
        "open_or_invalid_brushes": parsed["geometry_validation"]["open_or_invalid_brushes"],
        "geometry_reconciliation": {
            "source_brushes": parsed["geometry_reconciliation"]["source_brush_count"],
            "accounted": parsed["geometry_reconciliation"]["all_source_brushes_accounted"],
            "category_counts": parsed["geometry_reconciliation"]["category_counts"],
            "unsupported_geometry": parsed["geometry_reconciliation"]["role_counts"]["unsupported_geometry"],
        },
        "entities": parsed["entity_count"],
        "lights": len(parsed["lights"]),
        "player_spawns": len(parsed["player_spawns"]),
        "zombie_spawns": len(parsed["zombie_spawns"]),
        "triggers": len(parsed["triggers"]),
        "materials": len(parsed["referenced_materials"]),
        "models": len(parsed["referenced_models"]),
        "prefabs": len(parsed["referenced_prefabs"]),
        "resolved_dependencies": len(dependencies.get("dependencies", [])),
        "unresolved_references": len(dependencies.get("unresolved_references", [])),
        "patches_unconverted": parsed["patches_unconverted"],
    }
    report = {
        "schema": "bo7_world_compiler_report/2",
        "compiled_at": dt.datetime.now().isoformat(timespec="seconds"),
        "room_name": sid,
        "source_map": str(mp),
        "source_sha256": parsed["source_sha256"],
        "out_dir": str(out),
        "package": str(package_path),
        "world_document": str(out / rel_world),
        "summary": summary,
        "geometry_reconciliation_file": str(out / "world" / f"{sid}.geometry_reconciliation.json"),
        "bounds": parsed["bounds"],
        "preservation": parsed["preservation"],
        "limitations": parsed["limitations"],
        "dependency_summary": {
            "resolved_references": len(dependencies.get("resolved_references", [])),
            "unresolved_references": len(dependencies.get("unresolved_references", [])),
            "material_texture_slots": len(dependencies.get("material_textures", {})),
        },
        "stock_substitution": False,
        "host_map_routing_used": False,
        "runtime_ready": False,
        "verified_in_game": False,
        "native_export_status": "blocked_unverified_bo7_world_backend",
        "note": "The source-preserving map archive and world metadata are offline preparation outputs; no BO7 zone or runtime registration is produced.",
    }
    _atomic_json(out / "world_compiler_report.json", report)
    LC.build_asset_package(out, {
        "assets": [{
            "id": f"map:{sid}", "kind": "map",
            "files": [rel_map, rel_world, f"world/{sid}.lighting.json",
                      f"world/{sid}.dependencies.json", package_path.name,
                      "world_compiler_report.json"],
            "dependencies": [],
            "source_format": "iwmap 4",
            "fidelity": "source_preserved_offline",
            "native_bo7_loading_verified": False,
            "runtime_ready": False,
        }]
    })
    return report


def compile_world_project(source_root: str | Path, out_dir: str | Path,
                          asset_roots: Iterable[str | Path] | None = None,
                          cancel: Callable[[], bool] | None = None,
                          progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Batch-compile the editable maps in a project using the existing SDK workflow.

    Delegates discovery, incremental checks, cancellation, and `.bwmap.zip` creation
    to `bw_batch_convert.convert_project`; this keeps a single canonical batch path.
    """
    src = Path(source_root).resolve(strict=True)
    out = Path(out_dir).resolve()
    if out == src or src in out.parents:
        raise ValueError("Output folder must be outside the original BO3 project")
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "world project compilation")
    except ImportError:
        pass
    import bw_batch_convert  # imported lazily to avoid adding a UI dependency
    report = bw_batch_convert.convert_project(
        src, out, cancel=cancel, progress=progress, dependency_roots=list(asset_roots or [])
    )
    statuses = [row.get("status") for row in report.get("maps", [])]
    report["world_compiler"] = {
        "status": "complete" if statuses and all(x in {"converted", "unchanged"} for x in statuses) else "partial",
        "map_package_count": sum(x in {"converted", "unchanged"} for x in statuses),
        "failed_count": sum(x == "failed" for x in statuses),
        "cancelled_count": sum(x == "cancelled" for x in statuses),
        "source_project_modified": False,
        "native_bo7_loading_verified": False,
        "runtime_ready": False,
        "native_export_status": "blocked_unverified_bo7_world_backend",
    }
    # `bw_batch_convert` persists before this wrapper adds its component summary.
    _atomic_json(out / "batch_manifest.json", report)
    return report


def read_world_package(package_path: str | Path) -> dict:
    """Read structured world data from one existing `.bwmap.zip` without rebuilding it.

    This is the documented handoff to the Gameplay Compiler. Zip reads validate the
    CRCs of the consumed entries; original map/entity/brush text remains in the same
    package for exact source inspection.
    """
    package = Path(package_path).resolve(strict=True)
    with ZipFile(package) as archive:
        required = {
            "map": "map_intermediate.json",
            "geometry": "geometry/brush_geometry.json",
            "entities_lighting_collision": "entities_lighting_collision.json",
            "dependencies": "dependencies.json",
        }
        contents = {}
        names = set(archive.namelist())
        for key, member in required.items():
            if member not in names:
                raise ValueError(f"World package is missing {member}: {package}")
            contents[key] = json.loads(archive.read(member))
        if "lighting_environment.json" in names:
            contents["lighting"] = json.loads(archive.read("lighting_environment.json"))

    manifest = contents["map"]
    entity_lighting = contents["entities_lighting_collision"]
    lights = entity_lighting.get("lights", manifest.get("lights", []))
    lighting = contents.get("lighting")
    if lighting is None:
        # Backward compatibility for packages created before the lighting sidecar
        # was introduced. Rebuild only the summary from the preserved key/value
        # records already inside the archive; never infer missing target settings.
        lighting = intermediate.lighting_environment({
            "entities": entity_lighting.get("entities", manifest.get("entities", [])),
            "lights": lights,
            "brushes": contents["geometry"].get("brushes", []),
        })
        lighting["compatibility_source"] = "legacy_package_entity_sidecar"
    return {
        "schema": "blackwing.project_world_document/1",
        "package": str(package),
        "map": manifest.get("map", {}),
        "source_sha256": manifest.get("map", {}).get("source_sha256"),
        "entities": entity_lighting.get("entities", manifest.get("entities", [])),
        "entity_origins": manifest.get("entity_origins", []),
        "geometry": contents["geometry"],
        "lights": lights,
        "lighting_environment": lighting,
        "collision": manifest.get("collision", {}),
        "collision_brushes": entity_lighting.get("collision", []),
        "model_references": manifest.get("model_references", []),
        "material_references": manifest.get("material_references", []),
        "material_textures": manifest.get("material_textures", {}),
        "dependencies": contents["dependencies"],
        "resolved_references": manifest.get("resolved_references", []),
        "unresolved_references": manifest.get("unresolved_references", []),
        "patches_unconverted": contents["geometry"].get("patches_unconverted", 0),
        "source_project_modified": False,
        "stock_substitution": bool(manifest.get("original_assets_substituted")),
        "package_declared_native_status": bool(manifest.get("native_bo7_loading_verified", False)),
        "native_bo7_loading_verified": False,
        "runtime_ready": False,
    }


def iter_project_world_documents(report_or_output: dict | str | Path):
    """Yield per-map world documents from a batch report/output folder.

    Gameplay and registration steps can consume these records after one batch build;
    the iterator opens existing packages and never reparses or rebuilds source maps.
    Failed/cancelled map rows are skipped, while a missing package for a successful
    row raises a clear error instead of silently losing that map.
    """
    if isinstance(report_or_output, dict):
        report = report_or_output
        output_root = Path(str(report.get("output_root", "."))).resolve()
    else:
        path = Path(report_or_output).resolve()
        if path.is_dir():
            output_root = path
            manifest_path = path / "batch_manifest.json"
        else:
            manifest_path = path
            output_root = path.parent
        report = json.loads(manifest_path.read_text(encoding="utf-8"))

    for row in report.get("maps", []):
        if row.get("status") not in {"converted", "unchanged"}:
            continue
        raw = row.get("package")
        if not raw:
            raise ValueError(f"Successful map row has no package path: {row.get('map')}")
        package = Path(raw)
        if not package.is_absolute():
            package = output_root / package
        document = read_world_package(package)
        document["project_map"] = row.get("map")
        yield document


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing offline World Compiler: preserve Radiant geometry and dependencies")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--map", help="One editable Radiant .map file")
    source.add_argument("--project", help="BO3 project folder; uses Universal SDK batch conversion")
    ap.add_argument("--name", help="Room name when compiling one map")
    ap.add_argument("--asset-root", action="append", default=[], help="Additional shared source asset root (repeatable)")
    ap.add_argument("--out", required=True, help="Output folder outside the original source project")
    args = ap.parse_args(argv)
    if args.project:
        result = compile_world_project(args.project, args.out, asset_roots=args.asset_root)
    else:
        result = compile_world_room(args.name or Path(args.map).stem, args.map, args.out, asset_roots=args.asset_root)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
