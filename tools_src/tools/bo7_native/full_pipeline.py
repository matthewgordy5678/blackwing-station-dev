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
import bw_map_copy_paste  # noqa: E402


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
                cancel=cancel,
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
            bwr_room = _prepare_bwr_room_artifacts(world_out, map_path, project_name,
                                                   coordinate_transform=coordinate_transform,
                                                   project_root=source)
            result["stages"]["world"] = {
                "status": "offline_world_package_ready", "summary": zone.get("world_summary"),
                "zone_source_file": zone.get("zone_source_file"), "runtime_ready": False,
                "bwr_room": bwr_room,
            }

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
        "copy_paste_report": copy_report,
        "map_count": len(rows), "prepared_offline": successful, "failed": failures,
        "cancelled": cancelled or _is_cancelled(cancel), "maps": map_results,
        "selector_registration": copy_report.get("selector_registration"),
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
) -> dict:
    """Execute the full Copy -> Paste -> Resolve -> Compile -> Gameplay -> Runtime Probe pipeline."""
    mp = Path(map_path).resolve()
    if not mp.is_file():
        raise FileNotFoundError(f"Source map not found: {mp}")
    tid = CT.normalize_cod(dst_game)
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
        "stages": {
            "clipboard_paste_ok": bool(paste_rep.get("ok")),
            "dependencies": dep_rep["totals"],
            "compiled_models": len(compiled_models),
            "translated_scripts": len(translated_scripts),
            "world_summary": zone_rep["world_summary"],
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
                                   progress=lambda i, n, label: print(f"[{i}/{n}] {label}", flush=True))
        print(json.dumps(rep, indent=2))
        return 0 if rep["failed"] == 0 and not rep["cancelled"] else 1
    if not args.out:
        ap.error("--out is required unless --project is selected")
    transform = json.loads(Path(args.transform_config).read_text(encoding="utf-8-sig")) if args.transform_config else None
    rep = run_full_pipeline(args.name, args.map, args.out, src_game=args.src, dst_game=args.dst,
                            search_roots=args.search, coordinate_transform=transform)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
