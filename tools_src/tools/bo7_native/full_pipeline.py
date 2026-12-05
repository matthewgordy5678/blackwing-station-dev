"""Unified 6-Stage Pipeline: Copy -> Paste -> Dependency Resolve -> Asset Compile -> World Compile -> Zone Package -> Gameplay Compile -> Runtime Loader.

Connects all existing Blackwing native components into one automated workflow for real projects
(Mustafar, Blackwing Station, or any editable Radiant .map across all 9 supported CoD targets).

Never substitutes stock BO7 models, never treats host-map routing as custom map importing, and
only enables `build_and_play_ready` when verified runtime capabilities exist for the target.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import cod_clipboard as CC  # noqa: E402
import cod_targets as CT  # noqa: E402
from bo7_native.asset_compiler import compile_map_assets, compile_model_package  # noqa: E402
from bo7_native.dependency_resolver import resolve_map_dependencies  # noqa: E402
from bo7_native.gameplay_integration import compile_gameplay_contract  # noqa: E402
from bo7_native.runtime_backend import validate_and_probe_runtime  # noqa: E402
from bo7_native.world_compiler import compile_world_room  # noqa: E402
from bo7_native.zone_package_builder import build_zone_package  # noqa: E402
from bo7_native import modular_room_adapter as MRA  # noqa: E402
from bo7_native.modular_room_adapter import build_modular_room_plan  # noqa: E402
from bo7_native.runtime_sdk import read_bwzone, report_bo7_capability, write_bwzone  # noqa: E402
from bo7_native.multi_backend_sdk import (  # noqa: E402
    BackendSelectionError,
    recommend_route_profile,
    select_backend_for_capabilities,
)
import bw_map_copy_paste  # noqa: E402
import bw_material_converter as BMC  # noqa: E402
import bw_lighting_converter as BLC  # noqa: E402


DEFAULT_REPORTED_ZONE_POINT_REFERENCE = 8_100_000
ZONE_POINT_REFERENCE_EVIDENCE = (
    "The 2026-12-04 Kino handoff reports 8.0M points loaded and 8.58M returned to lobby; "
    "bo3_zone_merge.py uses 8.1M as a stop value. This is a reported planning reference, "
    "not a verified BO7 engine ceiling."
)


def _is_cancelled(cancel) -> bool:
    if cancel is None:
        return False
    if callable(cancel):
        return bool(cancel())
    if hasattr(cancel, "is_set"):
        return bool(cancel.is_set())
    return bool(cancel)


def _emit_progress(callback, current: int, total: int, label: str) -> None:
    if not callback:
        return
    try:
        callback(current, total, label)
    except TypeError:
        callback(label)


def _merge_dependency_roots(source_root: Path, explicit_roots, manifest_roots) -> list[Path]:
    """Keep roots found during Copy/Batch available to later compilers, validating the manifest boundary."""
    if manifest_roots is None:
        manifest_roots = []
    if not isinstance(manifest_roots, list):
        raise ValueError("The batch manifest dependency_roots field must be a list.")
    merged, seen = [], {os.path.normcase(str(source_root.resolve()))}
    for origin, values in (("caller", explicit_roots or []), ("batch manifest", manifest_roots)):
        if not isinstance(values, (list, tuple)):
            raise ValueError("The %s dependency roots must be a list." % origin)
        for value in values:
            if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
                raise ValueError("The %s contains an invalid dependency root." % origin)
            try:
                path = Path(value).expanduser().resolve(strict=True)
            except (OSError, RuntimeError):
                raise ValueError("A %s dependency root is missing or cannot be resolved: %s" % (origin, value)) from None
            if not path.is_dir():
                raise ValueError("A %s dependency root is not a folder: %s" % (origin, path))
            key = os.path.normcase(str(path))
            if key in seen:
                continue
            seen.add(key)
            merged.append(path)
    return merged


def _coordinate_transform_for_map(map_path: Path, world: dict, explicit=None,
                                  project_root: Path | None = None) -> tuple[dict | None, str]:
    """Resolve an explicit shared coordinate contract without guessing a host anchor.

    Accepted sources are an explicit caller object, a transform embedded in the
    world document, or a project/map sidecar named
    ``blackwing_coordinate_transform.json`` / ``*.bwtransform.json``.
    """
    if isinstance(explicit, dict) and isinstance(explicit.get("maps"), dict):
        keyed = explicit["maps"]
        rel = None
        if project_root is not None:
            try:
                rel = map_path.resolve().relative_to(project_root.resolve()).as_posix()
            except ValueError:
                pass
        explicit = next((keyed[k] for k in (rel, map_path.stem, map_path.name)
                         if k is not None and k in keyed), None)
    candidates = []
    if explicit is not None:
        candidates.append((explicit, "caller_argument"))
    embedded = world.get("coordinate_transform") if isinstance(world, dict) else None
    if isinstance(embedded, dict):
        candidates.append((embedded, "world_document"))
    search_dirs = [map_path.parent]
    if project_root is not None:
        search_dirs.append(project_root)
    sidecars = [map_path.with_suffix(".bwtransform.json")]
    sidecars.extend(directory / "blackwing_coordinate_transform.json" for directory in search_dirs)
    seen = set()
    for sidecar in sidecars:
        if sidecar in seen:
            continue
        seen.add(sidecar)
        if not sidecar.is_file():
            continue
        try:
            value = json.loads(sidecar.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Coordinate sidecar could not be read: {sidecar}: {exc}") from exc
        if isinstance(value, dict) and isinstance(value.get("maps"), dict):
            rel = None
            if project_root is not None:
                try:
                    rel = map_path.resolve().relative_to(project_root.resolve()).as_posix()
                except ValueError:
                    pass
            keyed = value["maps"]
            value = next((keyed[k] for k in (rel, map_path.stem, map_path.name)
                          if k is not None and k in keyed), None)
            if value is None:
                continue
        candidates.append((value, str(sidecar)))

    for value, source in candidates:
        if not isinstance(value, dict) or value.get("schema") != MRA.COORDINATE_TRANSFORM_SCHEMA:
            raise ValueError(f"Coordinate configuration from {source} must use {MRA.COORDINATE_TRANSFORM_SCHEMA}")
        MRA.MapCoordinateTransform.from_dict(value)  # validate finite values and units before staging
        return value, source
    return None, "missing_explicit_host_anchor"


def _prepare_bwr_room_artifacts(world_dir: Path, map_path: Path, project_name: str,
                                coordinate_transform: dict | None = None,
                                project_root: Path | None = None) -> dict:
    """Create a validated Blackwing room archive and compatibility plan.

    The archive is a portable Blackwing package, not a BO7 zone. The host adapter
    is only probed; this function never attempts registration or launches a game.
    """
    report_path = world_dir / "world_compiler_report.json"
    compiler_report = json.loads(report_path.read_text(encoding="utf-8-sig"))
    world_path = Path(compiler_report["world_document"]).resolve(strict=True)
    world = json.loads(world_path.read_text(encoding="utf-8-sig"))
    coordinate_transform, transform_source = _coordinate_transform_for_map(
        map_path, world, coordinate_transform, project_root=project_root)
    identity = str(project_name or map_path.stem).casefold()
    if "mustafar" in identity or "mustafar" in str(map_path).casefold():
        map_id = "mustafar"
    elif "station" in identity or "station" in str(map_path).casefold():
        map_id = "blackwing_station"
    else:
        map_id = map_path.stem
    plan = build_modular_room_plan(world, map_id, coordinate_transform=coordinate_transform)
    plan["coordinate_frame_configuration"]["configuration_source"] = transform_source
    plan_path = world_dir / "modular_room_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    archive_path = world_dir / f"{map_path.stem}.bwzone"
    receipt = write_bwzone(world_dir, archive_path)
    with read_bwzone(archive_path) as package:
        validation = package.validation
    return {
        "status": "portable_blackwing_room_package_validated_offline",
        "package": str(archive_path), "package_sha256": receipt["sha256"],
        "package_validation": validation, "plan_path": str(plan_path),
        "host_candidate": plan.get("host"),
        "room_compatibility": plan.get("compatibility"),
        "collision_plan": plan.get("collision_plan"),
        "navigation_plan": plan.get("navigation_plan"),
        "coordinate_frame_configuration": plan.get("coordinate_frame_configuration"),
        "alignment_audit": plan.get("alignment_audit"),
        "bo7_native_capability": report_bo7_capability(),
        "runtime_verified": False, "playable": False,
        "stock_substitution": False,
        "note": "A validated .bwzone is a Blackwing archive, not a BO7 zone; host, collision and navigation results remain unverified in-game.",
    }


def _backend_route_plan(target: str) -> dict:
    """Report capability-selected preparation and runtime routes without executing loaders.

    A preparation/package route is not a runtime registration route. For BO7 the
    limited script/UI package remains separately reportable while native map
    registration fails closed until a verified adapter exists.
    """
    raw_target = str(target).strip().casefold()
    target = "standalone" if raw_target in {"standalone", "blackwing_standalone"} else CT.normalize_cod(raw_target)
    plan = {"target": target, "selection_performed": False, "runtime_launch_enabled": False}
    if target == "bo7":
        package_backend, package_boundary = recommend_route_profile("bo7_scripts_ui_package")
        plan["limited_package_route"] = {
            "status": package_backend.status,
            "backend_id": package_backend.id,
            "boundary": package_boundary,
        }
        try:
            native_backend, native_boundary = recommend_route_profile("bo7_native_custom_map")
        except (BackendSelectionError, ValueError) as exc:
            plan["native_map_route"] = {
                "status": "blocked",
                "backend_id": None,
                "reason": str(exc),
                "boundary": "Preparation output cannot be treated as registered or playable in BO7.",
            }
        else:  # pragma: no cover - requires independently reviewed native capability data
            plan["native_map_route"] = {
                "status": native_backend.status,
                "backend_id": native_backend.id,
                "boundary": native_boundary,
            }
            plan["runtime_launch_enabled"] = native_backend.status == "available_native_verified"
        return plan

    if target == "standalone":
        backend, boundary = recommend_route_profile("standalone_world_preview")
        plan["preparation_route"] = {"status": backend.status, "backend_id": backend.id, "boundary": boundary}
        plan["runtime_launch_enabled"] = False
        return plan

    if target == "bo3":
        backend, boundary = recommend_route_profile("bo3_offline_map_preparation")
        plan["preparation_route"] = {"status": backend.status, "backend_id": backend.id, "boundary": boundary}
        plan["runtime_launch_enabled"] = False
        return plan

    try:
        backend = select_backend_for_capabilities(target, ["custom_models", "world_geometry"], "offline_build")
    except (BackendSelectionError, ValueError) as exc:
        plan["preparation_route"] = {"status": "blocked", "backend_id": None, "reason": str(exc)}
    else:
        plan["preparation_route"] = {
            "status": backend.status,
            "backend_id": backend.id,
            "boundary": "Offline asset/world preparation only; runtime registration and launching are not implied.",
        }
    return plan


def _resolve_zone_point_reference(value: int | None = None) -> int:
    """Resolve a configurable planning threshold; never present it as engine-certified."""
    raw = value if value is not None else os.environ.get(
        "BW_BO7_ZONE_POINT_REFERENCE", str(DEFAULT_REPORTED_ZONE_POINT_REFERENCE))
    if isinstance(raw, bool):
        raise ValueError("zone_point_reference must be a positive integer.")
    try:
        result = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("zone_point_reference must be a positive integer.") from exc
    if result <= 0:
        raise ValueError("zone_point_reference must be a positive integer.")
    return result


def _model_zone_point_files(search_roots) -> tuple[list[Path], list[str]]:
    """Find generated ``bw_models.json`` count manifests only under explicit output roots."""
    found: dict[str, Path] = {}
    errors: list[str] = []
    for root_value in search_roots or []:
        root = Path(root_value).expanduser()
        if not root.is_dir():
            continue
        try:
            for candidate in root.rglob("bw_models.json"):
                try:
                    if candidate.is_symlink() or not candidate.is_file():
                        continue
                    resolved = candidate.resolve(strict=True)
                except OSError as exc:
                    errors.append(f"{candidate}: {type(exc).__name__}: {exc}")
                    continue
                found.setdefault(os.path.normcase(str(resolved)), resolved)
        except OSError as exc:
            errors.append(f"{root}: {type(exc).__name__}: {exc}")
    return sorted(found.values(), key=lambda path: str(path).casefold()), errors


def _read_model_zone_points(path: Path) -> tuple[int | None, str | None]:
    """Read only the existing named ``models[].verts`` field used by the zone merger."""
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, f"{path}: {type(exc).__name__}: {exc}"
    models = value.get("models") if isinstance(value, dict) else None
    if not isinstance(models, list):
        return None, f"{path}: missing named models array"
    total = 0
    for index, model in enumerate(models):
        verts = model.get("verts") if isinstance(model, dict) else None
        if isinstance(verts, bool) or not isinstance(verts, int) or verts < 0:
            return None, f"{path}: models[{index}].verts is missing or invalid"
        total += verts
    return total, None


def _geometry_zone_budget_report(world_summary: dict | None, search_roots, *, target: str,
                                 zone_point_reference: int | None = None) -> dict:
    """Report source geometry and exact generated model-zone points separately.

    Source brush/plane counts are never compared to model vertex counts. The
    8.1M default is a reported BO7 planning threshold only, and no result here
    certifies runtime capacity or successful loading.
    """
    reference = _resolve_zone_point_reference(zone_point_reference)
    canonical_target = str(target).casefold()
    is_bo7_target = canonical_target == "bo7"
    summary = world_summary if isinstance(world_summary, dict) else {}
    source_keys = ("brushes", "planes", "entities", "lights", "models", "prefabs",
                   "player_spawns", "zombie_spawns", "triggers", "open_or_invalid_brushes")
    source_geometry = {
        key: (summary.get(key) if isinstance(summary.get(key), int) and not isinstance(summary.get(key), bool)
              and summary.get(key) >= 0 else None)
        for key in source_keys
    }
    files, discovery_errors = _model_zone_point_files(search_roots)
    file_results = []
    parse_errors = []
    for path in files:
        points, error = _read_model_zone_points(path)
        file_results.append({"path": str(path), "zone_points": points, "valid": error is None})
        if error:
            parse_errors.append(error)
    known = [row["zone_points"] for row in file_results if row["valid"]]
    complete = bool(files) and not discovery_errors and not parse_errors and len(known) == len(files)
    total = sum(known) if complete else None
    warnings = []
    if not files:
        warnings.append(
            "No generated bw_models.json point manifests were found; source brush/plane counts are not model-zone point counts, so point headroom is unavailable."
        )
    if discovery_errors or parse_errors:
        warnings.extend(discovery_errors + parse_errors)
    headroom = None
    over_reference_by = None
    if not is_bo7_target:
        status = "reference_not_applicable_to_target"
    elif total is None:
        status = "point_count_unavailable"
    else:
        headroom = reference - total
        over_reference_by = max(0, -headroom)
        if total >= reference:
            status = "at_or_above_reported_reference"
            warnings.append(
                "Count meets/exceeds the reported planning reference; this is not a verified engine limit and requires controlled runtime evidence."
            )
        elif total >= int(reference * 0.8):
            status = "near_reported_reference"
            warnings.append(
                "Less than 20% headroom remains against the reported planning reference; this is a caution, not a verified engine limit."
            )
        else:
            status = "below_reported_reference"
    return {
        "schema": "blackwing.geometry_zone_point_budget/1",
        "target": canonical_target,
        "source_geometry_counts": source_geometry,
        "model_zone_points": total,
        "known_partial_model_zone_points": sum(known) if known else None,
        "point_metadata_complete": complete,
        "point_metadata_files": file_results,
        "point_metadata_errors": discovery_errors + parse_errors,
        "reference_points": reference,
        "reference_kind": "configurable_reported_safety_reference_unverified_not_engine_ceiling",
        "reference_evidence": ZONE_POINT_REFERENCE_EVIDENCE,
        "reference_applicable": is_bo7_target,
        "status": status,
        "headroom_points": max(0, headroom) if headroom is not None else None,
        "over_reference_by_points": over_reference_by,
        "runtime_verified": False,
        "warnings": warnings,
        "note": "Offline source geometry counts and generated model-zone vertex counts are reported separately; no runtime capacity or playability is inferred.",
    }


def _aggregate_geometry_zone_budgets(reports: list[dict], *, target: str,
                                     zone_point_reference: int) -> dict:
    """Combine per-map point counts without treating missing metadata as zero."""
    source_rows = list(reports or [])
    rows = [row for row in source_rows if isinstance(row, dict)]
    known = [row.get("model_zone_points") for row in rows
             if isinstance(row.get("model_zone_points"), int) and not isinstance(row.get("model_zone_points"), bool)]
    unknown_count = len(source_rows) - len(known)
    total = sum(known) if source_rows and unknown_count == 0 else None
    source_totals: dict[str, int] = {}
    for row in rows:
        for key, value in (row.get("source_geometry_counts") or {}).items():
            if isinstance(value, int) and not isinstance(value, bool):
                source_totals[key] = source_totals.get(key, 0) + value
    if str(target).casefold() != "bo7":
        status = "reference_not_applicable_to_target"
        headroom = None
    elif total is None:
        status = "incomplete_point_metadata"
        headroom = None
    else:
        headroom = zone_point_reference - total
        status = ("at_or_above_reported_reference" if total >= zone_point_reference else
                  "near_reported_reference" if total >= int(zone_point_reference * 0.8) else
                  "below_reported_reference")
    warnings = []
    if unknown_count:
        warnings.append(f"Exact model-zone point count is unavailable for {unknown_count} map(s); no aggregate headroom is claimed.")
    if status == "at_or_above_reported_reference":
        warnings.append("Aggregate meets/exceeds the reported planning reference; this is not a verified engine limit.")
    elif status == "near_reported_reference":
        warnings.append("Aggregate has less than 20% headroom against the reported planning reference; this is not a verified engine limit.")
    return {
        "schema": "blackwing.geometry_zone_point_budget_aggregate/1",
        "target": str(target).casefold(),
        "map_count": len(source_rows),
        "maps_with_exact_point_counts": len(known),
        "maps_without_exact_point_counts": unknown_count,
        "model_zone_points": total,
        "known_partial_model_zone_points": sum(known) if known else None,
        "source_geometry_counts": source_totals,
        "reference_points": zone_point_reference,
        "reference_kind": "configurable_reported_safety_reference_unverified_not_engine_ceiling",
        "reference_evidence": ZONE_POINT_REFERENCE_EVIDENCE,
        "status": status,
        "headroom_points": max(0, headroom) if headroom is not None else None,
        "over_reference_by_points": max(0, -headroom) if headroom is not None else None,
        "runtime_verified": False,
        "warnings": warnings,
    }


def _prepare_source_conversion_reports(map_path: Path, output_dir: Path,
                                       cache_dir: Path | None = None) -> dict:
    """Run existing source-backed material/light analyzers when exact sidecars exist.

    This adds no inferred inputs: the converter is skipped when the project does
    not contain the corresponding named sidecar. Reports live under the output
    tree and remain offline analysis, never BO7 runtime proof.
    """
    material_input = map_path.with_suffix(".materials.json")
    light_input = map_path.with_suffix(".map_ents")
    result = {
        "material_report": {"status": "source_sidecar_missing", "source": str(material_input),
                             "runtime_verified": False},
        "lighting_report": {"status": "source_sidecar_missing", "source": str(light_input),
                            "runtime_verified": False},
        "runtime_verified": False,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    if material_input.is_file():
        report_path = output_dir / "materials_conversion.json"
        try:
            material_summary = BMC.convert_materials_file(str(material_input), str(report_path))
        except Exception as exc:  # preserve the other pipeline stages and surface the failure
            result["material_report"] = {
                "status": "failed", "source": str(material_input),
                "error": f"{type(exc).__name__}: {exc}", "runtime_verified": False,
            }
        else:
            result["material_report"] = {
                "status": "offline_source_material_report_ready",
                "source": str(material_input), "report": str(report_path),
                "summary": material_summary, "runtime_verified": False,
            }
    if light_input.is_file():
        report_path = output_dir / "lighting_conversion.json"
        try:
            light_summary = BLC.convert_lighting_from_map_ents(
                str(light_input), str(report_path), cache_root=cache_dir,
            )
        except Exception as exc:  # preserve the other pipeline stages and surface the failure
            result["lighting_report"] = {
                "status": "failed", "source": str(light_input),
                "error": f"{type(exc).__name__}: {exc}", "runtime_verified": False,
            }
        else:
            result["lighting_report"] = {
                "status": "offline_source_lighting_report_ready",
                "source": str(light_input), "report": str(report_path),
                "summary": light_summary, "runtime_verified": False,
            }
    return result


def run_project_pipeline(
    project_name: str,
    source_root: str | Path,
    client_workspace: str | Path,
    output_root: str | Path | None = None,
    src_game: str = "bo3",
    dst_game: str = "bo7",
    dependency_roots: list[str | Path] | None = None,
    mods_root: str | Path | None = None,
    kronos_root: str | Path | None = r"C:\\BO7 Kronos\\cod25\\kronos",
    coordinate_transform: dict | None = None,
    cancel=None,
    progress=None,
    zone_point_reference: int | None = None,
) -> dict:
    """Run the existing converters over a complete editable project.

    Copy/Paste performs the source-preserving batch conversion and creates one
    selector catalog record. This coordinator then runs asset, world, gameplay,
    and read-only runtime validation for every map. Native BO7 loading remains
    blocked unless the runtime probe independently reports verified support.
    """
    source = Path(source_root).expanduser().resolve(strict=True)
    workspace = Path(client_workspace).expanduser().resolve()
    target = CT.normalize_cod(dst_game)
    backend_route_plan = _backend_route_plan(target)
    point_reference = _resolve_zone_point_reference(zone_point_reference)
    roots = [Path(p).expanduser().resolve(strict=True) for p in (dependency_roots or [])]
    if source == workspace or source in workspace.parents or workspace in source.parents:
        raise ValueError("Source project and Client workspace must be separate folders.")

    _emit_progress(progress, 0, 1, "Copying editable project and resolving shared assets")
    copy_report = bw_map_copy_paste.copy_project(
        source, workspace, dependency_roots=roots or None, progress=progress,
        cancel=cancel, mods_root=mods_root,
    )
    batch_path = Path(copy_report["selector_registration"]["package_manifest"])
    batch = json.loads(batch_path.read_text(encoding="utf-8-sig"))
    roots = _merge_dependency_roots(source, roots, batch.get("dependency_roots", []))
    rows = [row for row in batch.get("maps", []) if row.get("status") in {"converted", "unchanged"}]
    base_out = Path(output_root).expanduser().resolve() if output_root else batch_path.parent / "pipeline"
    base_out.mkdir(parents=True, exist_ok=True)
    total = max(1, len(rows))
    map_results = []
    cancelled = False

    for index, row in enumerate(rows, 1):
        if _is_cancelled(cancel):
            cancelled = True
            break
        relative = Path(row.get("map", ""))
        map_path = (source / relative).resolve()
        # Refuse manifest paths that escape the selected original project.
        if map_path != source and source not in map_path.parents:
            map_results.append({"map": str(relative), "status": "failed", "error": "Manifest map path escaped source project."})
            continue
        map_out = base_out / relative.with_suffix("")
        map_out.mkdir(parents=True, exist_ok=True)
        result = {"map": str(relative), "source_map": str(map_path), "out_dir": str(map_out), "stages": {}}
        try:
            _emit_progress(progress, index, len(rows), f"Compiling original assets: {relative}")
            assets = compile_map_assets(
                map_path, map_out / "assets", source_roots=[source, *roots], target=target,
                # `roots` already contains the editable project roots and the
                # configured BO3 source subfolders discovered by Copy/Paste.
                # Re-reading `bw_paths.bo3_tools_root` here can add the entire
                # Steam Mod Tools tree, causing redundant scans and runaway
                # memory use. Keep this build scoped to the resolved manifest.
                include_configured=False, cancel=cancel,
                progress=lambda message, current=None, stage_total=None: _emit_progress(
                    progress, index, len(rows), f"{relative}: {message}"
                ),
            )
            result["stages"]["assets"] = {
                "status": assets.get("status"), "totals": assets.get("totals"),
                "unresolved_references": len(assets.get("unresolved_references", [])),
                "ambiguous_references": len(assets.get("ambiguous_references", [])),
                "package_path": assets.get("package_path"), "native_ready": False,
            }
            result["stages"]["source_materials_and_lighting"] = _prepare_source_conversion_reports(
                map_path, map_out / "source_conversion", cache_dir=base_out / ".cache" / "lighting",
            )
            if _is_cancelled(cancel):
                cancelled = True
                map_results.append({**result, "status": "cancelled_after_assets"})
                break

            _emit_progress(progress, index, len(rows), f"Compiling geometry, lighting and entities: {relative}")
            world_out = map_out / "world_zone"
            zone = build_zone_package(
                map_path.stem, map_path, world_out, target=target,
                search_roots=[source, *roots],
            )
            budget = _geometry_zone_budget_report(
                zone.get("world_summary"), [map_out / "assets", world_out],
                target=target, zone_point_reference=point_reference,
            )
            bwr_room = _prepare_bwr_room_artifacts(world_out, map_path, project_name,
                                                   coordinate_transform=coordinate_transform,
                                                   project_root=source)
            result["stages"]["world"] = {
                "status": "offline_world_package_ready", "summary": zone.get("world_summary"),
                "zone_source_file": zone.get("zone_source_file"), "runtime_ready": False,
                "bwr_room": bwr_room,
            }
            result["stages"]["geometry_zone_point_budget"] = budget

            _emit_progress(progress, index, len(rows), f"Preparing collision/navigation/gameplay inputs: {relative}")
            gameplay = compile_gameplay_contract(world_out, target=target)
            result["stages"]["gameplay"] = {
                "offline_valid": bool(gameplay.get("offline_gameplay_contract_valid")),
                "warnings": gameplay.get("warnings", []),
                "bo7_runtime_launchable": False,
                "missing_runtime_hooks": gameplay.get("missing_runtime_hooks", []),
            }

            _emit_progress(progress, index, len(rows), f"Checking supported runtime interface: {relative}")
            runtime = validate_and_probe_runtime(
                world_out, kronos_root=kronos_root if target == "bo7" else None, target=target,
            )
            result["stages"]["runtime"] = {
                "status": runtime.get("native_registration_status"), "runtime_ready": False,
                "verified_in_game": False,
                "missing_runtime_requirements": runtime.get("missing_runtime_requirements", []),
            }
            result.update({
                "status": "prepared_offline",
                "source_modified": False,
                "stock_substitution": False,
                "host_map_routing_used": False,
                "playable": False,
            })
        except Exception as exc:  # keep other project maps buildable after one source error
            result.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}",
                           "source_modified": False, "stock_substitution": False})
        map_results.append(result)

    successful = sum(row.get("status") == "prepared_offline" for row in map_results)
    failures = sum(row.get("status") == "failed" for row in map_results)
    all_runtime_reqs = {}
    for row in map_results:
        for req in row.get("stages", {}).get("runtime", {}).get("missing_runtime_requirements", []):
            req_id = req.get("id") if isinstance(req, dict) else str(req)
            all_runtime_reqs[req_id] = req
    report = {
        "schema": "blackwing_project_pipeline_report/1",
        "ran_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "project_name": project_name, "source_root": str(source), "client_workspace": str(workspace),
        "from": src_game, "to": target, "output_root": str(base_out),
        "dependency_roots": [str(path) for path in roots],
        "copy_paste_report": copy_report,
        "map_count": len(rows), "prepared_offline": successful, "failed": failures,
        "cancelled": cancelled or _is_cancelled(cancel), "maps": map_results,
        "selector_registration": copy_report.get("selector_registration"),
        "geometry_zone_point_budget": _aggregate_geometry_zone_budgets(
            [row.get("stages", {}).get("geometry_zone_point_budget") for row in map_results],
            target=target, zone_point_reference=point_reference,
        ),
        "backend_route_plan": backend_route_plan,
        "build_and_play_ready": False, "runtime_ready": False, "verified_in_game": False,
        "native_loading_verified": False, "missing_runtime_requirements": list(all_runtime_reqs.values()),
        "stock_substitution": False, "original_source_modified": False,
        "note": "Offline preparation is separate from native BO7 loading. Play remains disabled until a supported runtime is independently verified.",
    }
    report_path = base_out / "project_pipeline_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path)
    return report


def run_full_pipeline(
    project_name: str,
    map_path: str | Path,
    out_dir: str | Path,
    src_game: str = "bo3",
    dst_game: str = "bo7",
    search_roots: list[str | Path] | None = None,
    kronos_root: str | Path | None = r"C:\BO7 Kronos\cod25\kronos",
    coordinate_transform: dict | None = None,
    zone_point_reference: int | None = None,
) -> dict:
    """Execute the full Copy -> Paste -> Resolve -> Compile -> Gameplay -> Runtime Probe pipeline."""
    mp = Path(map_path).resolve()
    if not mp.is_file():
        raise FileNotFoundError(f"Source map not found: {mp}")
    tid = CT.normalize_cod(dst_game)
    point_reference = _resolve_zone_point_reference(zone_point_reference)
    backend_route_plan = _backend_route_plan(tid)
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    # Stage 0: Unified Copy & Paste (registers transfer in clipboard + checks compatibility)
    clip_item = CC.copy_asset("map", src_game, project_name, path=str(mp))
    paste_dir = out / "00_clipboard_paste"
    paste_rep = CC.paste_asset(tid, clip_id=clip_item["id"], out_dir=str(paste_dir), log=lambda _m: None)

    # Stage 1: Dependency Resolver (automatically include shared BO3 & staging asset directories)
    roots = list(search_roots or [])
    default_shared = [
        mp.parent,
        mp.parent.parent,
        Path(r"C:\Users\You\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak"),
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops III\model_export"),
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops III\share\raw"),
        Path(r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III\model_export"),
        Path(r"D:\zm_bo7_staging"),
    ]
    seen_roots = {Path(r).resolve() for r in roots if Path(r).is_dir()}
    for cand in default_shared:
        if cand.is_dir() and cand.resolve() not in seen_roots:
            roots.append(cand.resolve())
            seen_roots.add(cand.resolve())
    dep_rep = resolve_map_dependencies(mp, search_roots=roots)
    (out / "01_dependency_graph.json").write_text(json.dumps(dep_rep, indent=2), encoding="utf-8")

    # Stage 2: Asset Compiler (compile ALL locally resolved models — no sample cap)
    compiled_models = []
    for mdl_name, mdl_file in dep_rep.get("found_models", {}).items():
        mdl_p = Path(mdl_file)
        if mdl_p.suffix.lower() in (".glb", ".obj", ".xmodel_export"):
            mdir = out / "02_assets" / mdl_p.stem
            try:
                ar = compile_model_package(mdl_p.stem, mdl_p, mdir, target=tid)
                compiled_models.append({"model": mdl_name, "out": str(mdir), "status": ar["loader_contract"]["status"]})
            except Exception as exc:  # noqa: BLE001
                compiled_models.append({"model": mdl_name, "out": str(mdir), "status": f"error: {exc}"})

    # Stage 2b: BO3 -> BO7 Gameplay Script Compatibility Translation
    from bo7_native.script_compat_layer import translate_bo3_gsc_to_bo7
    translated_scripts = []
    script_dir = out / "02b_scripts"
    script_dir.mkdir(exist_ok=True)
    for gsc in sorted(mp.parent.glob("*.gsc"))[:20]:
        tr = translate_bo3_gsc_to_bo7(gsc.read_text(encoding="utf-8", errors="ignore"))
        (script_dir / gsc.name).write_text(tr["translated_gsc"], encoding="utf-8")
        translated_scripts.append({"file": gsc.name, "getzero_clean": tr["kronos_getzero_clean"], "warnings": len(tr["warnings"])})

    # Stage 3 + 4: World Compiler + Zone Package Builder
    world_dir = out / "03_world_zone"
    zone_rep = build_zone_package(project_name, mp, world_dir, target=tid, search_roots=roots)
    geometry_zone_point_budget = _geometry_zone_budget_report(
        zone_rep.get("world_summary"), [out / "02_assets", world_dir],
        target=tid, zone_point_reference=point_reference,
    )
    bwr_room = _prepare_bwr_room_artifacts(world_dir, mp, project_name,
                                           coordinate_transform=coordinate_transform,
                                           project_root=mp.parent)

    # Stage 5: Gameplay Compiler
    gameplay_rep = compile_gameplay_contract(world_dir, target=tid)

    # Stage 6: Runtime Loader Probe
    runtime_rep = validate_and_probe_runtime(world_dir, kronos_root=kronos_root if tid == "bo7" else None, target=tid)

    build_and_play_ready = bool(runtime_rep.get("runtime_ready")) and bool(gameplay_rep.get("bo7_runtime_launchable"))

    summary = {
        "schema": "blackwing_full_pipeline_report/1",
        "ran_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "project_name": project_name,
        "source_map": str(mp),
        "from": src_game,
        "to": tid,
        "out_dir": str(out),
        "backend_route_plan": backend_route_plan,
        "stages": {
            "clipboard_paste_ok": bool(paste_rep.get("ok")),
            "dependencies": dep_rep["totals"],
            "compiled_models": len(compiled_models),
            "translated_scripts": len(translated_scripts),
            "source_materials_and_lighting": _prepare_source_conversion_reports(
                mp, out / "source_conversion", cache_dir=out / ".cache" / "lighting",
            ),
            "world_summary": zone_rep["world_summary"],
            "geometry_zone_point_budget": geometry_zone_point_budget,
            "zone_file": zone_rep["zone_source_file"],
            "bwr_room": bwr_room,
            "offline_gameplay_valid": gameplay_rep["offline_gameplay_contract_valid"],
            "gameplay_warnings": gameplay_rep["warnings"],
            "runtime_status": runtime_rep["native_registration_status"],
        },
        "build_and_play_ready": build_and_play_ready,
        "verified_in_game": False,
        "host_map_routing_used": False,
        "stock_substitution": False,
        "missing_runtime_requirements": runtime_rep["missing_runtime_requirements"],
    }
    (out / "full_pipeline_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing 6-Stage Unified Map Porting Pipeline")
    ap.add_argument("--name", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--out", help="Output folder for a single map, or optional pipeline report root with --project.")
    ap.add_argument("--from", dest="src", default="bo3")
    ap.add_argument("--to", dest="dst", default="bo7")
    ap.add_argument("--search", action="append", default=[])
    ap.add_argument("--transform-config", help="Explicit blackwing.map-coordinate-transform/1 JSON; if omitted, a project/map sidecar is checked and missing anchors are left unconfigured.")
    ap.add_argument("--zone-point-reference", type=int, default=None,
                    help="Configurable BO7 planning reference for generated model-zone vertices (default 8,100,000; reported/unverified, not an engine ceiling).")
    ap.add_argument("--project", action="store_true", help="Treat --map as a complete editable project folder and run all existing batch/compiler stages.")
    ap.add_argument("--client-workspace", help="Required with --project; destination workspace for imported packages and one selector record.")
    ap.add_argument("--output-root", help="Optional output folder for per-map compiler results.")
    args = ap.parse_args(argv)
    if args.project:
        if not args.client_workspace:
            ap.error("--client-workspace is required with --project")
        transform = json.loads(Path(args.transform_config).read_text(encoding="utf-8-sig")) if args.transform_config else None
        rep = run_project_pipeline(args.name, args.map, args.client_workspace,
                                   output_root=args.output_root or args.out, src_game=args.src, dst_game=args.dst,
                                   dependency_roots=args.search or None,
                                   coordinate_transform=transform,
                                   zone_point_reference=args.zone_point_reference,
                                   progress=lambda i, n, label: print(f"[{i}/{n}] {label}", flush=True))
        print(json.dumps(rep, indent=2))
        return 0 if rep["failed"] == 0 and not rep["cancelled"] else 1
    if not args.out:
        ap.error("--out is required unless --project is selected")
    transform = json.loads(Path(args.transform_config).read_text(encoding="utf-8-sig")) if args.transform_config else None
    rep = run_full_pipeline(args.name, args.map, args.out, src_game=args.src, dst_game=args.dst,
                            search_roots=args.search, coordinate_transform=transform,
                            zone_point_reference=args.zone_point_reference)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
