"""Component 4: Blackwing Gameplay Compiler.

This compiler turns the World Compiler's source records into reusable, explicit
gameplay inputs: collision candidates, navigation source records, spawn and
interaction candidates, lighting references, and translated GSC drafts. It
does not emit BO7 ClipMaps/navmeshes or register gameplay with the game.

Every report separates source-preserved/offline data from target-native output.
GSC translation uses the existing translator and leaves unknown calls as stubs;
such drafts are not executable gameplay implementations.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Iterable


TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


NATIVE_BLOCKERS = [
    "REQ-03: a supported BO7 World BSP / ClipMap writer and runtime registration API",
    "REQ-04: a supported BO7 navigation mesh format, compiler, and registration API",
    "REQ-05: a standalone custom map entry and launch contract",
    "Gameplay entity hooks for custom spawn, door, perk, wall-buy, and trigger behavior",
]
NAV_SUFFIXES = {".nav", ".navmesh", ".aabb", ".colmap"}
SCRIPT_SUFFIXES = {".gsc", ".csc"}


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dependency_records(world: dict) -> list[dict]:
    dependencies = world.get("dependencies") or {}
    if isinstance(dependencies, dict):
        rows = dependencies.get("dependencies") or []
        if rows:
            return [dict(row) for row in rows if isinstance(row, dict)]
        # Also accept the flat resolved-reference form used by some package versions.
        rows = dependencies.get("resolved_references") or []
        return [dict(row) for row in rows if isinstance(row, dict)]
    return []


def _entity_records(world: dict) -> list[dict]:
    entities = [dict(row) for row in (world.get("entities") or []) if isinstance(row, dict)]
    if entities:
        return entities
    # Compatible with compact map-intermediate documents that retain origins separately.
    return [dict(row) for row in (world.get("entity_origins") or []) if isinstance(row, dict)]


def _classify_entity(row: dict) -> dict:
    keys = dict(row.get("keys") or {})
    classname = str(row.get("classname") or keys.get("classname") or "")
    tokens = " ".join(str(value) for value in (classname, keys.get("targetname"),
                    keys.get("script_noteworthy"), keys.get("target"), keys.get("script_flag")) if value).casefold()
    if any(word in tokens for word in ("player_spawn", "info_player_start", "initial_spawn", "respawn")):
        category = "player_spawn_candidate"
    elif any(word in tokens for word in ("zombie_spawn", "zombie_spawner", "riser", "zombie_rise")):
        category = "zombie_spawn_candidate"
    elif any(word in tokens for word in ("door", "debris_door")):
        category = "door_interaction_candidate"
    elif any(word in tokens for word in ("perk", "vending", "wunderfizz")):
        category = "perk_interaction_candidate"
    elif any(word in tokens for word in ("wallbuy", "wall_buy", "weapon_buy", "mystery_box", "pack_a_punch", "pap")):
        category = "weapon_or_machine_interaction_candidate"
    elif str(classname).casefold().startswith("trigger_"):
        category = "trigger_candidate"
    else:
        category = "unclassified_source_entity"
    return {
        "entity_id": row.get("id") or row.get("entity_id"),
        "category": category,
        "classification_basis": "source classname/target/script keys; candidate only",
        "classname": classname,
        "targetname": keys.get("targetname") or row.get("targetname"),
        "origin": row.get("origin") or keys.get("origin"),
        "angles": row.get("angles") or keys.get("angles"),
        "scale": keys.get("modelscale_vec") or keys.get("modelscale") or keys.get("scale"),
        "keys": keys,
        "source_entity_preserved": True,
        "gameplay_compiled": False,
    }


def _safe_output_name(path: Path) -> str:
    readable = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem).strip("._-") or "asset"
    return f"{_sha256(path)[:10]}_{readable}{path.suffix.lower()}"


def _explicit_paths(paths: Iterable[str | Path] | str | Path | None) -> list[Path]:
    if paths is None:
        return []
    if isinstance(paths, (str, Path)):
        paths = [paths]
    result: list[Path] = []
    for item in paths:
        path = Path(item).expanduser()
        if path.is_dir():
            result.extend(p for p in path.rglob("*") if p.is_file() and p.suffix.casefold() in SCRIPT_SUFFIXES | NAV_SUFFIXES)
        elif path.is_file():
            result.append(path)
    return sorted({p.resolve() for p in result}, key=lambda p: str(p).casefold())


def _world_source_paths(world: dict, suffixes: set[str]) -> list[Path]:
    found: set[Path] = set()
    for row in _dependency_records(world):
        source = row.get("source_path")
        if source:
            path = Path(str(source)).expanduser()
            if path.suffix.casefold() in suffixes and path.is_file():
                found.add(path.resolve())
        # Dependency summaries may instead carry a files list.
        for source in row.get("files", []) or []:
            path = Path(str(source)).expanduser()
            if path.suffix.casefold() in suffixes and path.is_file():
                found.add(path.resolve())
    return sorted(found, key=lambda p: str(p).casefold())


def _collect_scripts(world: dict, script_paths=None) -> list[Path]:
    scripts = {p for p in _explicit_paths(script_paths) if p.suffix.casefold() in SCRIPT_SUFFIXES}
    scripts.update(_world_source_paths(world, SCRIPT_SUFFIXES))
    return sorted(scripts, key=lambda p: str(p).casefold())


def _collect_navigation(world: dict, navigation_files=None) -> list[Path]:
    nav = {p for p in _explicit_paths(navigation_files) if p.suffix.casefold() in NAV_SUFFIXES}
    nav.update(_world_source_paths(world, NAV_SUFFIXES))
    return sorted(nav, key=lambda p: str(p).casefold())


def _translate_scripts(world: dict, output_dir: Path, scripts: list[Path], target: str) -> dict:
    source_dir = output_dir / "gameplay" / "scripts" / "source"
    draft_dir = output_dir / "gameplay" / "scripts" / "bo7_drafts"
    rows: list[dict] = []
    if not scripts:
        return {"schema": "blackwing.gameplay_script_report/1", "status": "no_related_scripts_found",
                "files": [], "drafts_are_executable": False, "note": "No related GSC/CSC dependencies were found or supplied."}
    source_dir.mkdir(parents=True, exist_ok=True)
    for source in scripts:
        digest = _sha256(source)
        copied = source_dir / _safe_output_name(source)
        if not copied.exists() or _sha256(copied) != digest:
            shutil.copy2(source, copied)
        row = {"source": str(source), "source_sha256": digest,
               "preserved_source_copy": str(copied), "suffix": source.suffix.casefold(),
               "translation_status": "not_attempted", "draft": None, "unsupported_calls": [], "notes": []}
        if source.suffix.casefold() == ".csc":
            row["translation_status"] = "unsupported_client_script"
            row["notes"].append("Existing BO7/Kronos path has no verified CSC import contract; source was preserved only.")
        elif target != "bo7":
            row["translation_status"] = "unsupported_target_translator"
            row["notes"].append("The existing GSC translator only produces BO7 drafts; no translation was guessed for this target.")
        else:
            try:
                tools_dir = str(Path(__file__).resolve().parent.parent)
                if tools_dir not in sys.path:
                    sys.path.insert(0, tools_dir)
                import gsc_translate
                translated = gsc_translate.translate_file(str(source), str(draft_dir))
                stubs = translated.get("stubs") or {}
                link = translated.get("link") or {}
                row.update({
                    "translation_status": "draft_with_unsupported_calls" if stubs else "draft_requires_semantic_review",
                    "draft": translated.get("out"),
                    "unsupported_calls": sorted({str(value.get("bo3") or name) for name, value in stubs.items()}),
                    "stub_count": len(stubs),
                    "link_check": link.get("verdict") if isinstance(link, dict) else None,
                    "notes": list(translated.get("notes") or []),
                    "semantic_equivalence_verified": False,
                })
            except Exception as exc:  # preserve input and report translator/environment failure
                row["translation_status"] = "translation_failed"
                row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    unsupported = sum(len(row.get("unsupported_calls", [])) for row in rows)
    failures = sum(row.get("translation_status") in {"translation_failed", "unsupported_client_script", "unsupported_target_translator"} for row in rows)
    return {
        "schema": "blackwing.gameplay_script_report/1",
        "status": "drafts_with_gaps" if unsupported or failures else "drafts_require_review",
        "files": rows,
        "unsupported_call_count": unsupported,
        "unsupported_file_count": failures,
        "drafts_are_executable": False,
        "semantic_equivalence_verified": False,
        "note": "GSC drafts are not executable map gameplay until stubs and semantic differences are resolved and a supported runtime validates them.",
    }


def compile_gameplay_world(world: dict, output_dir: str | Path, target: str = "bo7",
                           script_paths=None, navigation_files=None) -> dict:
    """Compile source world records into reusable offline gameplay artifacts.

    This stable API lets a batch orchestrator feed the World Compiler's parsed
    document directly, avoiding another map conversion or source parse.
    """
    import cod_targets as CT
    tid = CT.normalize_cod(target)
    if not isinstance(world, dict):
        raise TypeError("world must be a parsed World Compiler document")
    out = Path(output_dir).expanduser().resolve()
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "gameplay compilation")
    except ImportError:
        pass
    source_map = world.get("source_map") or (world.get("map") or {}).get("source_path")
    if source_map:
        source = Path(str(source_map)).expanduser()
        if source.exists() and source.resolve().parent in out.parents:
            raise ValueError("Gameplay output must be outside the original BO3 source project")
    out.mkdir(parents=True, exist_ok=True)

    brushes = list(world.get("brushes") or world.get("geometry_brushes") or [])
    collision_candidates = list(world.get("collision_candidates") or world.get("collision_brushes") or [])
    materials = set()
    for brush in brushes:
        materials.update(str(x) for x in (brush.get("materials") or []) if x)
    explicit_clip = [row for row in brushes if any(str(m).casefold() in {"clip", "clip_player", "clip_monster", "collision"}
                    or "collision" in str(m).casefold() for m in (row.get("materials") or []))]
    bounds = world.get("bounds")
    entities = _entity_records(world)
    classified = [_classify_entity(row) for row in entities]
    p_spawns = list(world.get("player_spawns") or [row for row in classified if row["category"] == "player_spawn_candidate"])
    z_spawns = list(world.get("zombie_spawns") or [row for row in classified if row["category"] == "zombie_spawn_candidate"])
    triggers = list(world.get("triggers") or [row for row in classified if row["category"] == "trigger_candidate"])
    lights = list(world.get("lights") or [])

    nav_paths = _collect_navigation(world, navigation_files)
    nav_copies = []
    nav_dir = out / "navigation" / "source"
    for source in nav_paths:
        nav_dir.mkdir(parents=True, exist_ok=True)
        target_path = nav_dir / _safe_output_name(source)
        if not target_path.exists() or _sha256(target_path) != _sha256(source):
            shutil.copy2(source, target_path)
        nav_copies.append({"source_path": str(source), "package_path": str(target_path),
                           "sha256": _sha256(source), "format": source.suffix.casefold(),
                           "target_conversion_status": "preserved_unconverted"})

    # Keep all brush planes and mesh records available to a future native collision adapter.
    collision_doc = {
        "schema": "blackwing.collision_intermediate/1",
        "source_map": str(source_map) if source_map else None,
        "source_brush_count": len(brushes),
        "explicit_clip_or_collision_material_brush_count": len(explicit_clip),
        "world_compiler_collision_candidates": collision_candidates,
        "source_brushes": brushes,
        "source_materials": sorted(materials),
        "preserves_original_face_planes": True,
        "preserves_reconstructed_polyhedra": any(bool(row.get("polyhedron")) for row in brushes),
        "target_collision_compiled": False,
        "target_format": None,
        "status": "source_geometry_preserved_no_supported_bo7_clipmap_writer",
    }
    _atomic_json(out / "collision_intermediate.json", collision_doc)

    nav_area = 0.0
    if isinstance(bounds, dict) and bounds.get("min") and bounds.get("max"):
        nav_area = max(0.0, float(bounds["max"][0]) - float(bounds["min"][0])) * max(
            0.0, float(bounds["max"][1]) - float(bounds["min"][1]))
    nav_doc = {
        "schema": "blackwing.navigation_intermediate/1",
        "source_map": str(source_map) if source_map else None,
        "source_navigation_files": nav_copies,
        "source_navigation_present": bool(nav_paths),
        "source_footprint_xy_sq_units": round(nav_area, 1),
        "generated_target_navmesh": False,
        "target_format": None,
        "registration_status": "blocked_no_verified_bo7_navmesh_contract",
        "status": "source_preserved_unconverted" if nav_paths else "source_navmesh_missing",
        "note": "A footprint estimate is not navigation. No polygon mesh, links, or zombie pathfinding data were fabricated.",
    }
    _atomic_json(out / "navigation_intermediate.json", nav_doc)

    interaction_rows = [row for row in classified if row["category"] not in {"unclassified_source_entity"}]
    gameplay_doc = {
        "schema": "blackwing.gameplay_entities/1",
        "source_map": str(source_map) if source_map else None,
        "player_spawn_candidates": p_spawns,
        "zombie_spawn_candidates": z_spawns,
        "trigger_candidates": triggers,
        "door_perk_wallbuy_candidates": [row for row in interaction_rows if row["category"] in {
            "door_interaction_candidate", "perk_interaction_candidate", "weapon_or_machine_interaction_candidate"}],
        "all_classified_entities": classified,
        "source_positions_and_keys_preserved": True,
        "gameplay_compiled_for_target": False,
        "status": "source_entities_preserved_gameplay_hooks_unavailable",
    }
    _atomic_json(out / "gameplay_entities.json", gameplay_doc)

    scripts = _collect_scripts(world, script_paths)
    script_doc = _translate_scripts(world, out, scripts, tid)
    _atomic_json(out / "script_translation_report.json", script_doc)

    errors: list[str] = []
    warnings: list[str] = []
    has_geometry = bool(brushes and bounds)
    if not has_geometry:
        errors.append("No source brush mesh and bounds data were available for collision preparation.")
    if not nav_paths:
        warnings.append("No related BO3 navigation source file was found; a target navmesh was not generated.")
    if not p_spawns:
        warnings.append("No player spawn candidate was found in this source slice.")
    if not z_spawns:
        warnings.append("No zombie spawn candidate was found in this source slice.")
    if script_doc.get("unsupported_call_count") or script_doc.get("unsupported_file_count"):
        warnings.append("Gameplay scripts contain unsupported calls/files or failed translation; review script_translation_report.json.")

    checks = [
        {"check": "source_brush_geometry", "ok": has_geometry, "count": len(brushes),
         "native_collision_compiled": False},
        {"check": "explicit_clip_candidates", "ok": bool(explicit_clip or collision_candidates),
         "count": max(len(explicit_clip), len(collision_candidates)), "native_collision_compiled": False},
        {"check": "navigation_source", "ok": bool(nav_paths), "count": len(nav_paths),
         "target_navmesh_generated": False},
        {"check": "navigation_footprint_estimate", "ok": nav_area >= 16384.0,
         "sq_units": round(nav_area, 1), "is_pathfinding_data": False},
        {"check": "player_spawns", "ok": bool(p_spawns), "count": len(p_spawns), "gameplay_compiled": False},
        {"check": "zombie_spawn_candidates", "ok": bool(z_spawns), "count": len(z_spawns), "gameplay_compiled": False},
        {"check": "door_perk_wallbuy_trigger_candidates", "ok": True, "count": len(interaction_rows),
         "runtime_hooks_compiled": False},
        {"check": "lighting_source_records", "ok": bool(lights or world.get("lighting_environment")),
         "count": len(lights), "target_lighting_baked": False},
    ]
    contract = {
        "schema": "bo7_gameplay_contract/2",
        "compiled_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "target": tid,
        "world_package": str(out),
        "world_json": world.get("world_document"),
        "source_map": str(source_map) if source_map else None,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "artifacts": {
            "collision": str(out / "collision_intermediate.json"),
            "navigation": str(out / "navigation_intermediate.json"),
            "gameplay_entities": str(out / "gameplay_entities.json"),
            "script_translation": str(out / "script_translation_report.json"),
        },
        "offline_gameplay_contract_valid": not errors,
        "native_collision_compiled": False,
        "native_navmesh_compiled": False,
        "gameplay_hooks_compiled": False,
        "bo7_runtime_launchable": False,
        "host_map_routing_used": False,
        "verified_in_game": False,
        "missing_runtime_hooks": list(NATIVE_BLOCKERS),
        "limitations": [
            "Collision artifacts preserve source brushes and clip candidates; they are not BO7 ClipMaps.",
            "Navigation source files are copied with hashes when found; footprint estimates are not navmeshes.",
            "Spawns, doors, perks, wall buys, and triggers are source candidates only; no BO7 gameplay hooks were emitted.",
            "GSC output is a translation draft; unresolved stubs and semantic differences must be handled before any runtime use.",
            "A successful offline contract is not proof of BO7 loading or playable gameplay.",
        ],
    }
    _atomic_json(out / "gameplay_contract.json", contract)
    return contract


def compile_gameplay_contract(world_package_dir: str | Path, target: str = "bo7",
                              script_paths=None, navigation_files=None) -> dict:
    """Compile a gameplay contract from an existing World Compiler directory."""
    pkg = Path(world_package_dir).resolve()
    world_files = sorted((pkg / "world").glob("*.world.json"))
    if not world_files:
        raise FileNotFoundError(f"No compiled *.world.json found under {pkg / 'world'}")
    world = json.loads(world_files[0].read_text(encoding="utf-8-sig"))
    world["world_document"] = str(world_files[0])
    return compile_gameplay_world(world, pkg, target=target, script_paths=script_paths,
                                  navigation_files=navigation_files)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Gameplay Compiler: preserve offline collision/nav/spawn/script contracts")
    ap.add_argument("--world-package", required=True, help="Output folder from the World Compiler")
    ap.add_argument("--target", default="bo7", help="Target game supported by the Universal SDK")
    ap.add_argument("--script", action="append", default=[], help="Related source GSC/CSC file or folder (repeatable)")
    ap.add_argument("--navigation", action="append", default=[], help="Related source nav file (repeatable)")
    args = ap.parse_args(argv)
    result = compile_gameplay_contract(args.world_package, target=args.target,
                                       script_paths=args.script or None,
                                       navigation_files=args.navigation or None)
    print(json.dumps(result, indent=2))
    return 0 if result["offline_gameplay_contract_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
