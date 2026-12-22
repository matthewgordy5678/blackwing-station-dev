"""Prepare the verified Kronos camo-on-world-weapon hybrid surface workflow.

This is a shared helper for existing Blackwing editors, not a native BO3 model or
material loader.  BO7 supplies the AK-27 weapon mesh; the BO3 image is loaded via
Kronos' Assets/Camos slots and shown on that stock weapon mesh.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import optimize_camo_wall_packing as PACK
import sys  # CCD-LINKER-LOCK-1213: for the one warning line below
try:  # CCD-LINKER-LOCK-1213: acts.exe / bo7-linker.exe run under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour (NO lock), said once
    _acts_run = subprocess.run
    try:
        sys.stderr.write("WARNING: bo7_hybrid_surface.py: bw_acts_lock could not be imported; acts.exe / bo7-linker.exe run WITHOUT the acts lock\n")
    except Exception:  # no usable stderr
        pass

PROFILE_ID = "kronos_world_weapon_camo_v1"
COLOR_SLOTS = tuple(range(0, 7))
GLOW_SLOT = 21
GLOW_SLOTS = tuple(range(21, 28))
TESTED_GLOW_PCT = 5
MAX_CARRIERS = 32
TESTED_HOST_MAP = "zm_sat_firefly"
COLLISION_BRUSH_SIZE = (70, 116, 147)
COLLISION_BRUSH_SCORE_TOLERANCE = 10
WORLD_WEAPON_CALL = "function_2535619d314c1099(weapon withcamo, origin, angles)"
TESTED_WEAPON = ("sat_ar_kite_mp+sat_ammo_762s+sat_bar_ar_kite+sat_grip_ar_kite+"
                 "sat_ironsights_ar_kite+sat_mag_ar_kite+sat_rec_ar_kite+sat_selectsemi_ar_kite+"
                 "sat_stock_ar_kite+sat_zm_ar_kite")
DEFAULT_VERIFIED_CARRIER = "ak27_baseline"
PARENT_SCALING_ENABLED = False
TURRET_CARRIER_STATUS = "blocked_no_verified_identifier_or_dimensions"

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
KINO_PACK_ROOT = _PROJECT_ROOT / "data" / "hybrid_surface" / "kino_resolution_pack" / "source"
ARCHITECTURAL_SLAB_CATALOG = _PROJECT_ROOT / "data" / "hybrid_surface" / "bo7_5map_flat_slabs_catalog.json"
KINO_SELECTOR_REGISTRY = _PROJECT_ROOT / "data" / "world_selector_hybrid_maps.json"


def architectural_slab_catalog_options(host_map: str, *, catalog_path: str | os.PathLike | None = None,
                                       exclude_fx: bool = True) -> dict:
    """Return host-scoped slab candidates with catalog provenance, never a placement guarantee.

    The catalog describes stock models already listed in a host map's asset set. It does
    not prove that a script can stream, scale, or assign a material to those models.
    """
    source = Path(catalog_path or ARCHITECTURAL_SLAB_CATALOG).resolve(strict=True)
    with source.open("r", encoding="utf-8-sig") as stream:
        document = json.load(stream)
    if document.get("schema") != "blackwing.bo7-5map-flat-slabs/2":
        raise ValueError("unsupported architectural slab catalog schema")
    host = str(host_map or "").strip()
    rows = document.get("maps", {}).get(host)
    if not isinstance(rows, list):
        raise ValueError("no slab catalog rows for host map %r" % host)
    result = []
    for row in rows:
        dims = row.get("dims_in")
        if not isinstance(dims, list) or len(dims) != 3:
            continue
        if exclude_fx and row.get("is_fx_or_decal"):
            continue
        result.append({
            "model": str(row.get("model", "")),
            "dims_in": [float(x) for x in dims],
            "area_sqin": float(row.get("area_sqin", 0.0)),
            "triangles": int(row.get("tris", 0)),
            "in_own_map_ff": bool(row.get("in_own_map_ff", False)),
            "is_fx_or_decal": bool(row.get("is_fx_or_decal", False)),
            "catalog_claim": "listed in host-map flat slab catalog",
            "live_placement_verified": False,
            "material_rebinding_verified": False,
            "scaling_verified": False,
        })
    result.sort(key=lambda row: (-row["area_sqin"], row["triangles"], row["model"]))
    return {"schema": "blackwing.architectural-slab-options/1", "host_map": host,
            "catalog_path": str(source), "catalog_sha256": sha256_file(source),
            "catalog_schema": document["schema"], "candidate_count": len(result),
            "candidates": result,
            "limitations": ["Catalog membership is not proof of live model placement.",
                            "Scale, collision, and material rebinding must be verified independently."]}


def inspect_kino_blocker_pack(pack_root: str | os.PathLike | None = None,
                              slab_catalog_path: str | os.PathLike | None = None) -> dict:
    """Audit Antigravity's Kino input bundle against its detailed blueprint records."""
    root = Path(pack_root or KINO_PACK_ROOT).resolve(strict=True)
    manifest_path = root / "kino_blocker_resolution_manifest.json"
    blueprint_path = root / "kino_spawn_room_bo7_blueprint.json"
    gsc_path = root / "kino_spawn_room_bwbm_gsc_snippet.gsc"
    probe_path = root / "kino_12tri_probe.obj"
    for path in (manifest_path, blueprint_path, gsc_path, probe_path):
        if not path.is_file():
            raise FileNotFoundError("Kino blocker pack input is missing: " + str(path))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    blueprint = json.loads(blueprint_path.read_text(encoding="utf-8-sig"))
    if blueprint.get("schema") != "blackwing.kino-spawn-room-bo7-blueprint/1":
        raise ValueError("unsupported Kino room blueprint schema")
    layers = blueprint.get("independent_layers") or {}
    visuals = layers.get("visual_pieces") or []
    collision = layers.get("collision_primitives") or []
    nav = blueprint.get("blocker5_bwbm_go_nav") or {}
    waypoints = nav.get("waypoints") or []
    source_summary = manifest.get("blockers345_kino_spawn_room", {})
    stated_budget = source_summary.get("entity_budget", {})
    actual_budget = blueprint.get("entity_budget", {})
    waypoint_ids = {int(row.get("id", -1)) for row in waypoints}
    invalid_links = []
    for row in waypoints:
        for link in row.get("links", []):
            if int(link) not in waypoint_ids:
                invalid_links.append({"from": row.get("id"), "to": link, "reason": "missing waypoint"})
    disconnected = []
    if waypoints:
        by_id = {int(row["id"]): row for row in waypoints}
        visited = set()
        pending = [min(waypoint_ids)]
        while pending:
            idx = pending.pop()
            if idx in visited or idx not in by_id:
                continue
            visited.add(idx)
            pending.extend(int(link) for link in by_id[idx].get("links", []) if int(link) not in visited)
        disconnected = sorted(waypoint_ids - visited)
    obj_vertices = obj_faces = obj_triangles = 0
    for line in probe_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("v "):
            obj_vertices += 1
        elif line.startswith("f "):
            obj_faces += 1
            obj_triangles += max(0, len(line.split()) - 3)
    texture_manifest = manifest.get("blocker2_texture_pack", {})
    texture_rows = {}
    for channel, record in texture_manifest.items():
        filename = Path(str(record.get("output_file", ""))).name
        path = root / "kino_blocker2_texture_pack" / filename
        texture_rows[channel] = {
            "file": filename,
            "present": path.is_file(),
            "sha256": sha256_file(path) if path.is_file() else None,
            "size": record.get("size"),
            "carrier": record.get("carrier"),
            "carrier_live_status": "unverified" if record.get("carrier") else None,
            "reported_test_note": record.get("bo7_test_note"),
            "reported_live_status": ("reported_live" if channel in {"color", "emissive"} else "unverified"),
            "independently_verified_this_build": False,
        }
    slab_options = architectural_slab_catalog_options(
        blueprint.get("host_map_target", "zm_sat_firefly").split(" ")[0],
        catalog_path=slab_catalog_path)
    slab_by_name = {row["model"]: row for row in slab_options["candidates"]}
    role_slabs = [row for row in visuals if row.get("role") != "original_bo3_camo_accent"]
    slab_references = []
    for row in role_slabs:
        entry = slab_by_name.get(str(row.get("model", "")))
        recorded_dims = [float(x) for x in (row.get("dims_in") or [])]
        catalog_dims = list(entry["dims_in"]) if entry else None
        exact_dimension_match = bool(catalog_dims and len(recorded_dims) == 3 and
                                     sorted(round(x, 2) for x in recorded_dims) ==
                                     sorted(round(x, 2) for x in catalog_dims))
        slab_references.append({"id": row.get("id"), "role": row.get("role"),
                                "model": row.get("model"), "catalog_match": bool(entry),
                                "catalog_dims_in": catalog_dims,
                                "blueprint_dims_in": recorded_dims,
                                "exact_dimension_match": exact_dimension_match,
                                "scale_or_clipping_required_unverified": bool(entry and not exact_dimension_match),
                                "placement_live_verified": False})
    summary_visual = int(stated_budget.get("total_visual_entities", len(visuals)) or 0)
    summary_collision = int(stated_budget.get("independent_collision_primitives", len(collision)) or 0)
    discrepancies = []
    if summary_visual != len(visuals):
        discrepancies.append({"field": "visual_piece_count", "summary_value": summary_visual,
                              "blueprint_rows": len(visuals), "chosen_source_of_truth": "detailed blueprint rows"})
    if summary_collision != len(collision):
        discrepancies.append({"field": "collision_primitive_count", "summary_value": summary_collision,
                              "blueprint_rows": len(collision), "chosen_source_of_truth": "detailed blueprint rows"})
    report = {
        "schema": "blackwing.kino-blocker-pack-audit/1",
        "source_root": str(root),
        "source_files": {p.name: sha256_file(p) for p in (manifest_path, blueprint_path, gsc_path, probe_path)},
        "map_id": blueprint.get("map_id"),
        "registration_mode": blueprint.get("registration_mode"),
        "host_map_target": blueprint.get("host_map_target"),
        "native_bo7_certified": False,
        "runtime_verified": False,
        "visual_piece_count": len(visuals),
        "collision_primitive_count": len(collision),
        "door_aware_waypoint_count": len(waypoints),
        "door_flags": nav.get("door_flags", {}),
        "waypoint_graph": {"invalid_links": invalid_links, "disconnected_waypoints": disconnected,
                           "connected": bool(waypoints) and not invalid_links and not disconnected,
                           "live_navigation_verified": False},
        "entity_budget": {"host_cap": actual_budget.get("ashes_cap"),
                          "visual_entities_from_blueprint": len(visuals),
                          "collision_entities_from_blueprint": len(collision),
                          "visual_entity_headroom_from_detailed_blueprint": (
                              int(actual_budget.get("ashes_cap", 0)) - len(visuals)),
                          "collision_budget_tracked_separately": True,
                          "reported_summary": stated_budget,
                          "reported_summary_discrepancies": discrepancies,
                          "over_visual_entity_budget": len(visuals) > int(actual_budget.get("ashes_cap", 0) or 0)},
        "probe_model": {"vertices": obj_vertices, "faces": obj_faces, "triangles": obj_triangles,
                        "manifest_claim": (manifest.get("blocker1_12tri_probe", {}) or {}).get("triangles"),
                        "native_model_registration_verified": False},
        "texture_channels": texture_rows,
        "architectural_slab_options": slab_options,
        "blueprint_slab_references": slab_references,
        "warnings": ["The room is a BO7 hybrid reconstruction using host-map stock models, not original Kino geometry.",
                     "Blueprint geometry, collision primitives, and waypoint navigation have not been live verified.",
                     "GSC source was inspected and staged only; it was not compiled or executed.",
                     "Camo strip on sat_la_fang_mp remains experimental; UV and placement require live confirmation.",
                     "Texture live evidence is attributed to Antigravity's manifest and was not independently reproduced."],
    }
    report["pack_inputs_valid"] = (not invalid_links and not disconnected and
                                   all(row["present"] for row in texture_rows.values()) and
                                   obj_triangles == report["probe_model"]["manifest_claim"])
    return report


def _atomic_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    temp.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def register_hybrid_selector_entry(entry: dict, registry_path: str | os.PathLike | None = None) -> dict:
    """Idempotently stage hybrid selector metadata; never enables Play or native loading."""
    registry = Path(registry_path or KINO_SELECTOR_REGISTRY).resolve()
    if entry.get("registration_kind") != "hybrid_bo7_carrier_map":
        raise ValueError("selector registration must be explicitly typed as a BO7 hybrid map")
    if entry.get("native_loading_verified") or entry.get("playable"):
        raise ValueError("hybrid catalog entries cannot claim native loading or Play readiness")
    current = {"schema": "blackwing.world-selector-hybrid-registry/1", "maps": []}
    if registry.exists():
        current = json.loads(registry.read_text(encoding="utf-8-sig"))
        if current.get("schema") != "blackwing.world-selector-hybrid-registry/1" or not isinstance(current.get("maps"), list):
            raise ValueError("existing hybrid selector registry has an unsupported schema")
    rows = current["maps"]
    ident = str(entry.get("id", "")).strip()
    if not ident:
        raise ValueError("selector entry is missing its map id")
    indexes = [i for i, row in enumerate(rows) if str(row.get("id", "")) == ident]
    merged = dict(rows[indexes[0]]) if indexes else {}
    merged.update(entry)
    merged["id"] = ident
    merged["playable"] = False
    merged["native_loading_verified"] = False
    merged["launch_modes"] = {
        "host_map": {"available": False, "host_map": entry.get("host_map"),
                     "status": "Hybrid host target staged; live menu routing and launch not verified"},
        "original_map": {"available": False,
                         "status": "Blocked until original model/world registration is verified inside BO7"},
    }
    merged["loading_status"] = "Hybrid package prepared offline; in-game visibility and playability are unverified."
    rows[:] = [row for i, row in enumerate(rows) if i not in indexes]
    rows.append(merged)
    if registry.exists() and json.loads(registry.read_text(encoding="utf-8-sig")) != current:
        backup_root = _PROJECT_ROOT / "backups" / "selector_registry"
        backup_root.mkdir(parents=True, exist_ok=True)
        backup = backup_root / (registry.stem + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + registry.suffix)
        shutil.copy2(registry, backup)
    _atomic_json(registry, current)
    return merged


def prepare_kino_hybrid_package(output_dir: str | os.PathLike, *,
                                pack_root: str | os.PathLike | None = None,
                                slab_catalog_path: str | os.PathLike | None = None,
                                register_selector: bool = True) -> dict:
    """Build a reusable, offline Kino hybrid package from Antigravity's existing pack.

    This copies the source assets and separate visual/collision/navigation layers. It
    does not install files, start the game, compile GSC, or mark a native backend ready.
    """
    output = Path(output_dir).resolve()
    if output.exists():
        raise FileExistsError("refusing to overwrite an existing Kino package: " + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    source_root = Path(pack_root or KINO_PACK_ROOT).resolve(strict=True)
    slab_source = Path(slab_catalog_path or ARCHITECTURAL_SLAB_CATALOG).resolve(strict=True)
    audit = inspect_kino_blocker_pack(source_root, slab_source)
    if not audit.get("pack_inputs_valid"):
        raise ValueError("Kino source pack failed integrity/connectivity checks; see its audit result")
    staging = output.with_name(output.name + ".building-" + uuid.uuid4().hex)
    staging.mkdir(parents=True)
    try:
        (staging / "source").mkdir(parents=True, exist_ok=True)
        (staging / "textures").mkdir(parents=True, exist_ok=True)
        source_names = ("kino_blocker_resolution_manifest.json", "kino_spawn_room_bo7_blueprint.json",
                        "kino_spawn_room_bwbm_gsc_snippet.gsc", "kino_12tri_probe.obj", "kino_12tri_probe.mtl")
        for name in source_names:
            shutil.copy2(source_root / name, staging / "source" / name)
        texture_source = source_root / "kino_blocker2_texture_pack"
        for source in texture_source.iterdir():
            if source.is_file():
                shutil.copy2(source, staging / "textures" / source.name)
        shutil.copy2(slab_source, staging / "architectural_slab_catalog.json")
        blueprint = json.loads((source_root / "kino_spawn_room_bo7_blueprint.json").read_text(encoding="utf-8-sig"))
        layers = blueprint["independent_layers"]
        nav = blueprint["blocker5_bwbm_go_nav"]
        slab_audit = audit["architectural_slab_options"]
        slab_names = {row["model"] for row in slab_audit["candidates"]}
        used_models = sorted({str(row.get("model", "")) for row in layers.get("visual_pieces", [])
                              if row.get("role") != "original_bo3_camo_accent"})
        model_rows = {row["model"]: row for row in slab_audit["candidates"]}
        surface_catalog = {
            "schema": "blackwing.hybrid-architectural-surfaces/1",
            "host_map": blueprint["host_map_target"].split(" ")[0],
            "visual_piece_count": len(layers.get("visual_pieces", [])),
            "stock_model_assignments": [
                {"model": model, "host_catalog_match": model in slab_names,
                 "catalog_record": model_rows.get(model),
                 "runtime_registration": "existing stock asset reference only",
                 "placement_and_scale_verified": False}
                for model in used_models],
            "visual_pieces": layers.get("visual_pieces", []),
            "native_original_geometry": False,
        }
        collision_blueprint = {
            "schema": "blackwing.hybrid-collision-blueprint/1",
            "coordinate_frame": "blueprint-relative inches; host-anchor transform not live verified",
            "independent_from_visual_geometry": True,
            "primitive_count": len(layers.get("collision_primitives", [])),
            "primitives": layers.get("collision_primitives", []),
            "runtime_collision_verified": False,
        }
        navigation_blueprint = {
            "schema": "blackwing.door-aware-waypoint-graph/1",
            "coordinate_frame": "blueprint-relative inches; host-anchor transform not live verified",
            "ignoreme_disabled_required": nav.get("ignoreme_disabled_required", True),
            "door_flags": nav.get("door_flags", {}),
            "waypoints": nav.get("waypoints", []),
            "source_script": "source/kino_spawn_room_bwbm_gsc_snippet.gsc",
            "graph_connected_offline": audit["waypoint_graph"]["connected"],
            "door_aware_runtime_verified": False,
            "script_compile_status": "not_run",
        }
        _atomic_json(staging / "architectural_surfaces.json", surface_catalog)
        _atomic_json(staging / "collision_blueprint.json", collision_blueprint)
        _atomic_json(staging / "navigation_blueprint.json", navigation_blueprint)
        _atomic_json(staging / "source_pack_audit.json", audit)
        texture_assignment = {
            "schema": "blackwing.hybrid-texture-channels/1",
            "channels": audit["texture_channels"],
            "slot_assignments": {"base_color_slot_0": "01_color_kino_brick_c.png",
                                 "emissive_slot_21": "04_emissive_kino_console_e.png",
                                 "emissive_strength_percent": 5,
                                 "fang_strip": {"file": "01b_color_kino_brick_fang_1to1_uv.png",
                                                "carrier": "sat_la_fang_mp",
                                                "status": "experimental; live carrier/UV not verified"}},
            "normal_map_runtime_assignment": "unverified",
            "alpha_runtime_assignment": "unverified",
            "texture_conversion_performed": False,
        }
        _atomic_json(staging / "texture_channel_assignments.json", texture_assignment)
        kino_entry = {
            "id": "kino", "name": "Kino der Toten", "lat": 52.5, "lon": 13.4,
            "world": "Earth", "selector": "earth", "selector_style": "BO2 World",
            "description": "Kino der Toten hybrid room package. Uses stock Ashes of the Damned assets as architectural carriers; original BO3 geometry and native loading are not included.",
            "registration_kind": "hybrid_bo7_carrier_map",
            "hybrid_host_map": "zm_sat_firefly",
            "package_path": str(output / "kino_hybrid_package.zip"),
            "artwork_path": None,
            "selectable": True, "playable": False, "native_loading_verified": False,
            "launch_modes": {
                "host_map": {"available": False, "host_map": "zm_sat_firefly",
                             "status": "Prepared host metadata only; live routing not verified"},
                "original_map": {"available": False,
                                 "status": "Original model/world registration remains unverified"}},
            "session_options": {"solo": True, "private_coop": True},
            "status": "Hybrid selector metadata prepared; in-game menu and gameplay remain unverified",
            "loading_status": "Offline hybrid package; original BO3 geometry is not loaded.",
        }
        _atomic_json(staging / "selector_entry.json", kino_entry)
        readme = (
            "# Kino hybrid room package\n\n"
            "Classification: **hybrid BO7 host reconstruction**. This package references stock assets from "
            "`zm_sat_firefly` and includes source images, an independent collision blueprint and a door-aware "
            "waypoint graph. It is not original BO3 Kino geometry and is not a native BO7 map.\n\n"
            "The detailed blueprint is authoritative: it contains %d visual placements, %d independent collision "
            "primitives and %d waypoints. The source summary disagrees with those counts; see "
            "`source_pack_audit.json`. The original color and emissive image slots are marked as reported by "
            "Antigravity, not independently re-tested here. Normal/alpha assignments, carrier UVs, collision, "
            "navigation, GSC compilation, menu visibility, gameplay and launch remain unverified.\n\n"
            "No game files were installed or changed. Play is disabled.\n" % (
                len(layers.get("visual_pieces", [])), len(layers.get("collision_primitives", [])),
                len(nav.get("waypoints", [])))
        )
        (staging / "README.md").write_text(readme, encoding="utf-8")
        live_handoff = (
            "# Kino hybrid live-test handoff\n\n"
            "Status: **prepared offline only; not installed, compiled, launched, or verified in-game**.\n\n"
            "Coordinate a live-test slot with Claude and Kilo before any deployment. Keep the current BO7 session closed during installation and preserve a rollback copy of the selected mod files.\n\n"
            "## Required evidence\n\n"
            "- Untouched host-map control screenshot and modified result screenshot under the same view and lighting.\n"
            "- Color-slot-0 result for the original Kino brick image; record carrier, slot, package hash, and whether the texture is visible on the architectural surface.\n"
            "- Emissive-slot-21 at 5 percent as a separate test; do not combine with the color test when diagnosing.\n"
            "- Do not mark Fang strip, normal, alpha, carrier scaling, collision, waypoint movement, or GSC behavior verified without isolated live evidence.\n"
            "- Confirm object counts and FPS; the source summary says 54 visuals/42 collision, while the detailed blueprint contains 47/35. Use detailed rows and track visual and collision budgets separately.\n"
            "- Check doorway clearance and walkable floor independently. The blueprint uses host-relative placements and the host slab dimensions do not match the requested 120x120x4 floor without an unverified scaling/clipping step.\n"
            "- Capture script/compiler and runtime logs. Record zombie movement/attacks only if the test session actually includes them; these package files do not prove gameplay.\n\n"
            "## Rollback and classification\n\n"
            "Restore the backed-up host mod files if the selector, material, collision, navigation, or session behavior regresses. This remains a **hybrid BO7 host reconstruction** using existing stock Ashes assets plus original BO3 texture images. It is not original Kino geometry. Original-model registration, native map registration, and Play remain blocked until separately verified.\n"
        )
        (staging / "LIVE_TEST_HANDOFF.md").write_text(live_handoff, encoding="utf-8")
        file_rows = []
        for path in sorted(p for p in staging.rglob("*") if p.is_file()):
            rel = path.relative_to(staging).as_posix()
            file_rows.append({"path": rel, "size": path.stat().st_size, "sha256": sha256_file(path)})
        build_manifest = {
            "schema": "blackwing.kino-hybrid-package/1",
            "map_id": "kino", "display_name": "Kino der Toten",
            "classification": "hybrid_bo7_host_reconstruction",
            "host_map": "zm_sat_firefly", "selector_style": "BO2 World",
            "files": file_rows,
            "counts": {"visual_stock_carrier_placements": len(layers.get("visual_pieces", [])),
                       "independent_collision_primitives": len(layers.get("collision_primitives", [])),
                       "door_aware_waypoints": len(nav.get("waypoints", []))},
            "runtime": {"gsc_compiled": False, "installed": False, "in_game_menu_verified": False,
                        "hybrid_playable_verified": False, "native_bo7_certified": False,
                        "original_bo3_model_registration_verified": False, "play_enabled": False},
            "source_pack_audit": "source_pack_audit.json",
            "selector_registration": {"prepared": True, "registered": False,
                                       "registry_path": str(KINO_SELECTOR_REGISTRY)},
            "warnings": audit["warnings"],
        }
        _atomic_json(staging / "hybrid_package_manifest.json", build_manifest)
        zip_path = staging / "kino_hybrid_package.zip"
        with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(p for p in staging.rglob("*") if p.is_file() and p != zip_path):
                archive.write(path, path.relative_to(staging).as_posix())
        with zipfile.ZipFile(zip_path) as archive:
            bad_member = archive.testzip()
            if bad_member:
                raise ValueError("Kino hybrid ZIP failed CRC check at " + bad_member)
        build_manifest["package_zip_sha256"] = sha256_file(zip_path)
        build_manifest["package_zip_size"] = zip_path.stat().st_size
        if register_selector:
            register_hybrid_selector_entry(kino_entry)
            build_manifest["selector_registration"]["registered"] = True
        _atomic_json(staging / "hybrid_package_manifest.json", build_manifest)
        os.replace(staging, output)
        return {"output_dir": str(output), "package_zip": str(output / "kino_hybrid_package.zip"),
                "manifest": build_manifest, "audit": audit,
                "selector_entry": kino_entry, "native_bo7_certified": False,
                "play_enabled": False, "deployment_performed": False}
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise


def carrier_options():
    """Return the Antigravity catalog with explicit evidence labels for GUI use."""
    return [{
        "id": p.profile_id,
        "label": "%s [%s; dimensions %s; texture %s]" % (
            p.display_name,
            "LIVE VERIFIED" if p.verified_live else "EXPERIMENTAL",
            p.dimension_status,
            p.texture_compat_status),
        "weapon_string": p.weapon_string,
        "live_verified": p.verified_live,
        "dimension_status": p.dimension_status,
        "texture_compat_status": p.texture_compat_status,
        "production_enabled": p.production_enabled,
        "parent_scaling": p.parent_scaling,
        "buildable": bool(p.weapon_string and p.tile_length_in and p.tile_height_in and not p.parent_scaling),
        "estimated_face_in": [p.tile_length_in, p.tile_height_in] if p.tile_length_in and p.tile_height_in else None,
        "configurable": p.profile_id.startswith("custom_"),
    } for p in PACK.all_profiles()]


def resolve_carrier(identifier: str | None, *, allow_experimental: bool = False) -> dict:
    """Resolve a caller-selected profile strictly; unresolved names never fall back to AK-27."""
    raw = str(identifier or "").strip().lower()
    if not raw:
        raise ValueError("select a carrier profile explicitly; no automatic AK-27 fallback is allowed")
    aliases = {
        "ak27": "ak27_baseline", "sat_ar_kite_mp": "ak27_baseline",
        "sat_lm_hades": "lmg_hades", "sat_lm_hades_zm": "lmg_hades",
        "sat_lm_hades_mp": "lmg_hades", "sat_lm_zeus_mp": "lmg_zeus",
        "sat_lm_typhon_mp": "lmg_typhon", "sat_la_fang_mp": "launcher_fang",
        "sat_sn_drake_mp": "sniper_drake", "sat_sh_shepherd_mp": "shotgun_shepherd",
    }
    key = aliases.get(raw, raw)
    try:
        profile = PACK.profile_by_id(key)
    except ValueError:
        # Exact weapon IDs are accepted only when the catalog contains them.
        matches = [p for p in PACK.all_profiles() if p.weapon_string == raw]
        if len(matches) != 1:
            raise ValueError("unknown carrier %r; no AK-27 fallback was applied" % identifier)
        profile = matches[0]
    if profile.parent_scaling:
        raise ValueError("parent scaling remains disabled pending Claude's live verification")
    if not profile.weapon_string or profile.tile_length_in is None or profile.tile_height_in is None:
        raise ValueError("carrier profile %s has no verified identifier/dimensions and cannot be built" % profile.profile_id)
    if not profile.verified_live and not allow_experimental:
        raise ValueError("carrier %s is experimental; explicitly allow an experimental test package" % profile.profile_id)
    resolved, alias_corrected = PACK.resolve_weapon_identifier(profile.weapon_string.split("+", 1)[0])
    weapon_string = profile.weapon_string
    if profile.profile_id == "lmg_hades":
        weapon_string = resolved
    return {
        "profile": profile,
        "profile_id": profile.profile_id,
        "display_name": profile.display_name,
        "weapon_string": weapon_string,
        "alias_corrected": alias_corrected,
        "live_verified": profile.verified_live,
        "production_enabled": profile.production_enabled,
        "dimension_status": profile.dimension_status,
        "texture_compat_status": profile.texture_compat_status,
        "estimated_face_in": [profile.tile_length_in, profile.tile_height_in],
        "estimated_dimensions_only": profile.dimension_status != "measured_live",
    }


def plan_doorway(width_in: float, height_in: float, opening_width_in: float,
                 opening_height_in: float, carrier_id: str, *, allow_experimental: bool = False,
                 cap: int = MAX_CARRIERS) -> dict:
    """Pack side jambs and lintel while keeping the opening free; coverage is an estimate."""
    carrier = resolve_carrier(carrier_id, allow_experimental=allow_experimental)
    profile = carrier["profile"]
    count, parts = PACK.pack_doorway_wall(float(width_in), float(height_in), float(opening_width_in),
                                          float(opening_height_in), profile)
    hard_cap = min(int(cap), MAX_CARRIERS)
    placements = []
    surfaces = []
    for region, part in parts.items():
        sw, sh = part["rect_in"]
        surfaces.append({"name": region, "width_in": sw, "height_in": sh})
        for p in part.get("placements", []):
            placements.append({"surface": region, "x": p["x"], "y": p["y"],
                               "bounds_in": p["bounds_in"], "roll_deg": p["roll_deg"], "estimated": True})
    return {
        "schema": "blackwing.doorway-carrier-plan/1",
        "carrier_id": profile.profile_id,
        "weapon_string": carrier["weapon_string"],
        "parts": parts,
        "wall_size_in": [float(width_in), float(height_in)],
        "opening_size_in": [float(opening_width_in), float(opening_height_in)],
        "surfaces": surfaces,
        "placements": placements,
        "estimated_minimum_objects": count,
        "safety_cap": hard_cap,
        "fits_safety_cap": count <= hard_cap,
        "opening_preserved": True,
        "dimension_status": carrier["dimension_status"],
        "texture_compatibility_status": carrier["texture_compat_status"],
        "parent_scaling_enabled": False,
        "runtime_verified": False,
        "status": "estimated_fit" if count <= hard_cap else "exceeds_safety_cap",
        "recommended_test_budget": 24,
        "performance_warning": ("more than 24 objects; FPS has not been measured" if count > 24
                                 else "FPS is unmeasured; retained hard cap is not a performance guarantee"),
    }


def plan_surface_coverage(surfaces: list[dict], carrier_id: str = "auto", *,
                          include_experimental: bool = False, cap: int = MAX_CARRIERS) -> dict:
    """Compute estimated minimum grid coverage, with verified-only default selection."""
    if not surfaces:
        raise ValueError("provide at least one rectangular wall or floor surface")
    hard_cap = min(int(cap), MAX_CARRIERS)
    if carrier_id == "auto":
        result = PACK.recommend_profile(surfaces, include_experimental=include_experimental, cap=hard_cap)
        result.update({"selection_mode": "minimum_estimated_objects",
                       "only_live_verified_profiles": not include_experimental,
                       "safety_cap": hard_cap, "runtime_verified": False,
                       "recommended_test_budget": 24,
                       "performance_warning": ("more than 24 objects; FPS has not been measured" if result.get("estimated_count", 0) > 24
                                                else "FPS is unmeasured; retained hard cap is not a performance guarantee")})
        return result
    resolved = resolve_carrier(carrier_id, allow_experimental=include_experimental)
    plan = PACK.pack_surfaces(surfaces, resolved["profile"])
    fits = plan.get("count") is not None and plan["count"] <= hard_cap
    return {
        "selected": resolved["profile_id"] if fits else None,
        "recommended": resolved["profile_id"],
        "status": "estimated_fit" if fits else "no_profile_fits_hard_cap",
        "estimated_count": plan.get("count"), "safety_cap": hard_cap,
        "profile_live_verified": resolved["live_verified"],
        "dimensions_status": resolved["dimension_status"],
        "texture_compat_status": resolved["texture_compat_status"],
        "selection_mode": "explicit_carrier",
        "only_live_verified_profiles": not include_experimental,
        "plan": plan, "runtime_verified": False,
        "recommended_test_budget": 24,
        "performance_warning": ("more than 24 objects; FPS has not been measured" if plan.get("count", 0) > 24
                                 else "FPS is unmeasured; retained hard cap is not a performance guarantee"),
    }


def _shared_project_coordinate_transform(project: dict, *, source_map: str | None = None,
                                         anchor_source: str = "explicit map project host anchor",
                                         rotation_source: str = "map project yaw") -> dict:
    """Serialize the same project transform used by Map Maker and Startroom."""
    from map_maker_core import _project_coordinate_transform

    document = _project_coordinate_transform(project).to_dict()
    document.update({
        "runtime_anchor_source": anchor_source,
        "runtime_rotation_source": rotation_source,
        "host_anchor_is_reference_only": True,
    })
    if source_map:
        document["source_map"] = os.path.abspath(source_map)
    return document


def prepare_mustafar_room_package(texture_root: str, output_dir: str, *,
                                  carrier_id: str = DEFAULT_VERIFIED_CARRIER) -> dict:
    """Stage a Mustafar texture overlay for the existing Startroom host-room dependency."""
    if carrier_id not in ("ak27_baseline", "ak27", "sat_ar_kite_mp"):
        raise ValueError("the first Mustafar room package requires the live-verified AK-27 profile")
    report = scan_texture_directory(texture_root)
    filename = "zm_mus_mus1_bldg_hall_1_c.png"
    source = next((row["source"] for row in report["rows"]
                   if row["file"].lower() == filename
                   and row.get("live_fixture_content_verified")), None)
    if not source:
        raise FileNotFoundError("the exact live-fixture Mustafar hall texture was not found by SHA-256 in " + texture_root)
    map_source = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "data", "maps", "imp_mustafar_start_zm_sat_firefly.json")
    with open(map_source, "r", encoding="utf-8-sig") as stream:
        map_data = json.load(stream)
    if not (isinstance(map_data.get("anchor_bo3"), list) and len(map_data["anchor_bo3"]) == 3
            and isinstance(map_data.get("anchor_bo7"), list) and len(map_data["anchor_bo7"]) == 3):
        raise ValueError("Mustafar map project lacks explicit BO3 and BO7 anchor coordinates")
    from bo7_native import modular_room_adapter as MRA
    map_transform = _shared_project_coordinate_transform(
        map_data, source_map=map_source, anchor_source="level.gp_imp_startroom_base",
        rotation_source="geo_imp_startroom_yaw")
    alignment_rows = []
    audit_paths = [map_source, os.path.join(os.path.dirname(map_source), "imp_mustafar.json")]
    for audit_path in dict.fromkeys(audit_paths):
        if not os.path.isfile(audit_path):
            continue
        with open(audit_path, "r", encoding="utf-8-sig") as stream:
            audit_project = json.load(stream)
        src_anchor = audit_project.get("anchor_bo3")
        dst_anchor = audit_project.get("anchor_bo7")
        if not (isinstance(src_anchor, list) and len(src_anchor) == 3
                and isinstance(dst_anchor, list) and len(dst_anchor) == 3):
            alignment_rows.append({"source_map": os.path.abspath(audit_path),
                                   "status": "unknown_missing_explicit_anchors", "runtime_verified": False})
            continue
        transform_document = _shared_project_coordinate_transform(
            audit_project, source_map=audit_path)
        transform = MRA.MapCoordinateTransform.from_dict(transform_document)
        transformed_copy = MRA.transform_map_maker_project(audit_project, transform)
        counts = {key: len(audit_project.get(key, [])) for key in (
            "rooms", "walls", "floors", "ceilings", "doors", "player_spawns", "zombie_spawns",
            "navigation_waypoints", "perks", "buys", "props", "lights", "triggers")
                  if isinstance(audit_project.get(key), list)}
        alignment_rows.append({"source_map": os.path.abspath(audit_path),
                               "source_sha256": sha256_file(audit_path), "counts": counts,
                               "transform": transform.to_dict(),
                               "alignment_audit": transformed_copy["coordinate_preview"]["alignment_audit"],
                               "original_project_modified": False, "runtime_verified": False})
    alignment_bundle = {"schema": "blackwing_source_coordinate_alignment_bundle/1",
                        "status": "offline_estimates_only", "runtime_verified": False,
                        "source_projects": alignment_rows}
    result = prepare_package(
        source, output_dir, pack_name="bw_mustafar_startroom_hybrid",
        camo_name=VERIFIED_TEXTURES[filename]["camo"],
        carrier_count=24, glow_pct=TESTED_GLOW_PCT, carrier_id=DEFAULT_VERIFIED_CARRIER,
        startroom_variant="imp_mustafar_start_zm_sat_firefly",
        map_transform=map_transform,
    )
    alignment_path = os.path.join(output_dir, "source_coordinate_alignment_audit.json")
    with open(alignment_path, "w", encoding="utf-8") as fh:
        json.dump(alignment_bundle, fh, indent=2, ensure_ascii=False)
    result["room_integration"]["room_role"] = "host-anchor texture overlay test candidate; not yet playable-verified"
    result["room_integration"]["source_texture_sha256_exact"] = result["source"]["sha256"]
    result["room_integration"]["room_map_source"] = (
        r"C:\BO7 Kronos\blackwing_bo7_prototype\data\maps\imp_mustafar_start_zm_sat_firefly.json")
    result["room_integration"]["host_room_playable_live_verified"] = False
    result["room_integration"]["source_coordinate_alignment_audit_required"] = True
    result["files"]["coordinate_alignment_audit"] = "source_coordinate_alignment_audit.json"
    result["files"]["coordinate_alignment_audit_sha256"] = sha256_file(alignment_path)
    with open(os.path.join(output_dir, "hybrid_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    validation = validate_package(output_dir)
    with open(os.path.join(output_dir, "validation_report.json"), "w", encoding="utf-8") as fh:
        json.dump(validation, fh, indent=2)
    if not validation["valid"]:
        raise RuntimeError("Mustafar room package failed offline validation: " + "; ".join(validation["errors"]))
    acceptance = write_mustafar_live_acceptance(output_dir, result)
    result["files"].update({
        "live_acceptance": os.path.relpath(acceptance["acceptance_plan"], output_dir).replace(os.sep, "/"),
        "live_acceptance_sha256": sha256_file(acceptance["acceptance_plan"]),
        "script_reference_audit": os.path.relpath(acceptance["reference_audit"], output_dir).replace(os.sep, "/"),
        "script_reference_audit_sha256": sha256_file(acceptance["reference_audit"]),
        "gsc_compile_report": os.path.relpath(acceptance["compiler_report"], output_dir).replace(os.sep, "/"),
        "gsc_compile_report_sha256": sha256_file(acceptance["compiler_report"]),
    })
    with open(os.path.join(output_dir, "hybrid_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    validation = validate_package(output_dir)
    with open(os.path.join(output_dir, "validation_report.json"), "w", encoding="utf-8") as fh:
        json.dump(validation, fh, indent=2)
    if not validation["valid"]:
        raise RuntimeError("Mustafar acceptance package failed offline validation: " + "; ".join(validation["errors"]))
    return result


def write_mustafar_live_acceptance(output_dir: str, manifest: dict) -> dict:
    """Attach an evidence-preserving live test plan; it never installs or runs BO7."""
    audit = {"status": "not_run", "compiler": "ACTS gscc -g bo7 -p pc",
             "curated_reference_audit": "not_run", "unconfirmed_in_curated_reference_roots": [],
             "evidence": {}, "runtime_verified": False}
    script_path = os.path.join(output_dir, manifest["files"]["script"])
    try:
        import bo3_room_to_bo7_geo as geo
        unknown, banned, details = geo.builtin_audit(script_path)
        audit.update({"curated_reference_audit": details.get("status", "unknown"),
                      "reference_roots": geo.PROVEN_DIRS,
                      "reference_roots_exist": [os.path.isdir(p) for p in geo.PROVEN_DIRS],
                      "unconfirmed_in_curated_reference_roots": sorted(unknown),
                      "banned_calls": sorted(banned),
                      "audit_scope": "Forge/Phantom reference scripts only; this is not the engine linker"})
    except Exception as exc:
        audit["curated_reference_audit_error"] = str(exc)
    compiler_report = compile_gsc_offline(script_path)
    compiler_report_path = os.path.join(output_dir, "gsc_compile_report.json")
    with open(compiler_report_path, "w", encoding="utf-8") as fh:
        json.dump(compiler_report, fh, indent=2)
    audit["evidence"] = {
        "function_2535619d314c1099": {
            "generated_call_signature": "function_2535619d314c1099(weapon_with_camo, origin, angles)",
            "argument_count": 3,
            "local_source": r"C:\BO7 Kronos\cod25\kronos\mods\bw_exp_camotest\scripts\zm_blackwing_camotest.gsc:485",
            "independent_evidence": r"G:\My Drive\Blackwing\tools\docs\antigravity_bo7_investigation\CLAUDE_TOP5_FLAT_CAMO_CANDIDATES_2026-12-03.md",
            "evidence_status": "live world-camo use reported for three repeated matches; this package itself is not live-tested",
            "scope_limit": "stock script_weapon geometry and camo rendering only; not BO3 model/material registration",
        },
        "dontinterpolate": {
            "generated_call_signature": "entity dontinterpolate()",
            "argument_count": 0,
            "local_source": r"C:\BO7 Kronos\cod25\kronos\mods\rex_arena\scripts\zm_rex_arena.gsc:507",
            "additional_source": r"C:\BO7 Kronos\blackwing_bo7_prototype\docs\thin_walls_research.md:97",
            "evidence_status": "found in existing BO7 mod/source references; this package call is not isolated in a new live test",
            "scope_limit": "method exists in local script corpus; compiler reference audit scope does not include that corpus",
        },
    }
    audit["status"] = ("compiler_reference_warnings_remain" if audit.get("unconfirmed_in_curated_reference_roots")
                       else "curated_reference_audit_clear")
    with open(os.path.join(output_dir, "script_reference_audit.json"), "w", encoding="utf-8") as fh:
        json.dump(audit, fh, indent=2)

    plan = r'''# Mustafar hall carrier acceptance package — Claude handoff

## What this package tests

- Host: `zm_sat_firefly` / Ashes of the Damned, in the separate `blackwing_startroom` host implementation.
- Variant gate: `imp_mustafar_start_zm_sat_firefly`, and `gp_imp_startroom_anchored == 1`.
- Source image: the original Mustafar `zm_mus_mus1_bldg_hall_1_c.png`, SHA-256 recorded in `hybrid_manifest.json`.
- Carrier: the live-camo-confirmed stock AK-27 only, 24 world weapon entities (hard cap 32; no FPS result is implied).
- This package is an original-texture-on-stock-weapon overlay. It does not load original BO3 geometry or map materials.

## Known room and host facts from local files

`data/maps/imp_mustafar_start_zm_sat_firefly.json` describes a two-room start-room slice with 25 wall records, one mystery-box buy, four perk records, four exported zombie spawn records, one player spawn, and no dynamic door records. The installed `blackwing_startroom` GSC variant v6 defines two room rectangles, one eight-unit `gap` connection, no dynamic door rows, four perks, Mystery Box, Pack-a-Punch and eight host zombie relocation positions. Its zombie helper can teleport eligible existing AI to those positions; the underlying BO7 round system remains the host's. The overlay does not change player or zombie origins, waves, purchases, doors, or room geometry.

The carrier script uses the Startroom shared base anchor (`level.gp_imp_startroom_base`) and `geo_imp_startroom_yaw`, and now fails closed unless both match the package's fixed expected host anchor and map yaw. A player-relative fallback is rejected. The configured position offset is added to the shared base and the unit scale is applied to carrier offsets. The package records the BO3 source anchor, reference BO7 anchor, unit conversion and each carrier's source/reference coordinates. The fixture's small carrier grid is still an estimated test layout, not a reconstruction of the original hall walls; exact wall placement, texture UV alignment and doorway clearance remain **unverified**. Do not treat this package as a complete or playable original Mustafar room.

## Shared coordinate contract and alignment scope

The shared transform contract is `blackwing.map-coordinate-transform/1`: subtract the original BO3 anchor, apply the configured uniform unit scale, rotate around the Radiant Z axis by the map yaw, then add the host anchor and position offset. For live Startroom overlays, the runtime anchor source is `level.gp_imp_startroom_base`, and the rotation source is `geo_imp_startroom_yaw`; the numeric `anchor_bo7` in the map project is a reference value, not a live-observed location. Map Maker's host conversions and 3D alignment preview, World Compiler room plans, the full pipeline's optional per-map transform manifest, and this overlay placement now use the same transform implementation.

`source_coordinate_alignment_audit.json` contains offline reports for the two-room Startroom import and the 135-room Mustafar project, including source-layer counts and bounds-based findings. Missing collision/navigation evidence remains unknown; these reports are not BO7 acceptance results.

This package contains only carrier placements. It does **not** import BO3 walls, floors, ceilings, doors, collision, navigation, player/zombie spawns, perks, power systems, quests, lighting or effects. Those layers can be transformed by the shared SDK when provided, but this overlay does not stage them into BO7. The current Mustafar Startroom JSON fixture has two room rectangles, 25 wall records and zero dynamic door rows. Door purchase/open/close is therefore **not testable from this fixture**; mark it N/A rather than passed. Any perks, box, Pack-a-Punch, rounds, collision and zombies observed in this test are host-map systems and must not be described as converted Mustafar gameplay.

Map Maker's alignment audit uses source bounds and reports possible AABB overlaps, floor-height estimates, missing layers, out-of-bounds points and disconnected room IDs. Its results are offline estimates; it does not certify BO7 collision, navigation, reachability or player safety.

## Preserved script-reference warnings

- `function_2535619d314c1099(weapon_with_camo, origin, angles)` — 3 arguments. Local example: `C:\BO7 Kronos\cod25\kronos\mods\bw_exp_camotest\scripts\zm_blackwing_camotest.gsc:485`. Prior evidence reports its use for world-space camo weapons, but this staged package has not been tested live. Scope is stock weapon geometry/camo only.
- `entity dontinterpolate()` — 0 arguments. Local example: `C:\BO7 Kronos\cod25\kronos\mods\rex_arena\scripts\zm_rex_arena.gsc:507`; additional source: `docs\thin_walls_research.md:97`. Present in local script references, but not isolated live by this package's compiler-reference audit.

Neither warning is suppressed. ACTS syntax compilation and local source references do not establish engine linking or runtime behavior.

## Required live procedure

1. Close BO7 before staging the package. Back up the current `blackwing_startroom` and camo directories. Do not edit them while the game is open.
2. In a private solo test on `zm_sat_firefly`, enable the existing Startroom host (`geo_imp_startroom=1`) and this package (`bw_hybrid_surface_enable=1`). Keep `bw_zombie_spawns=1` for the host gameplay check. Confirm its state reports the exact Mustafar variant, `level.gp_imp_startroom_base` equals the fixed package anchor within one unit, and `geo_imp_startroom_yaw` matches the package yaw. The script exits with an anchor-mismatch status if the host ever falls back to a dynamic/player position.
3. Record an untouched room/control screenshot before enabling the overlay. Then capture the room at spawn, a close-up of the hall texture, a side view showing coverage, and a screenshot of the 24-object count/state. Include the host's untouched control surface in at least one comparison.
4. Walk the room perimeter and both sides of the single gap. Record wall push/penetration and whether the gap remains traversable. The texture carriers are not collision geometry; collision is supplied by the host room.
5. Test the four perk machines, Mystery Box, Pack-a-Punch, player spawn, wave start/end and spawn/reset behavior. Observe at least four active zombies for traversal, pursuit, attacks and kills. Record rounds and any host relocation messages. If doors are present through another host profile, test purchase/open/close/rollback separately; this Mustafar v6 variant has no dynamic door rows.
6. Measure a 60-second baseline and a 60-second enabled pass at the same location and view with PresentMon. Report average FPS, 1% low, p95 frame time, object count, and any script error. Do not infer an FPS ceiling from the 32-object cap.
7. Capture runtime logs and before/after screenshots. Disable the overlay, verify cleanup, then close BO7 and restore the backups. Report any changed file hashes.

### Expected evidence filenames

- `01_control_untouched.png`
- `02_overlay_spawn_view.png`
- `03_hall_texture_closeup.png`
- `04_gap_from_both_sides.png`
- `05_collision_push_results.json`
- `06_four_zombie_traversal_combat.mp4` (or timestamped screenshots plus log)
- `07_perks_box_pap_interactions.png`
- `08_fps_baseline.csv` and `09_fps_overlay_24.csv`
- `10_runtime_log.txt` and `11_cleanup_restore_hashes.json`

## Stop conditions and rollback

Stop the test on a crash, script error, missing host variant, unanchored room, blocked player passage, broken perk/box/PAP interaction, zombie spawn failure, or unexpected file change. Do not try another carrier in the same run. Close BO7, restore the backup snapshot, and keep this staged package unchanged for diagnosis.

## Offline status

`validation_report.json` verifies package paths, hashes, slot images, limits and manifest honesty. `gsc_compile_report.json` records ACTS syntax compilation and disassembly, while `script_reference_audit.json` preserves the curated audit warnings and local evidence. Neither is proof this package works in-game. Original geometry, exact BO3 UV/material alignment, overlay collision, zombie traversal/combat, host interactions, FPS, multiplayer and Play readiness remain unverified. Do not enable Original Map Mode.
'''
    plan_path = os.path.join(output_dir, "LIVE_ACCEPTANCE.md")
    with open(plan_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(plan)
    return {"acceptance_plan": plan_path,
    "reference_audit": os.path.join(output_dir, "script_reference_audit.json"),
            "compiler_report": compiler_report_path,
            "runtime_verified": False}


def compile_gsc_offline(script_path: str) -> dict:
    """Syntax-compile and disassemble a staged GSC using local ACTS; never links or launches BO7."""
    acts = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
    if not os.path.isfile(acts):
        return {"status": "skipped", "reason": "local ACTS executable not found",
                "syntax_compiled": False, "engine_linked": False, "runtime_verified": False}
    work = tempfile.mkdtemp(prefix="bw_hybrid_gsc_compile_")
    base = os.path.join(work, os.path.splitext(os.path.basename(script_path))[0])
    compile_result = _acts_run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, script_path],
                                    capture_output=True, text=True, cwd=os.path.dirname(acts))
    gscc = base + ".gscc"
    compiled = compile_result.returncode == 0 and os.path.isfile(gscc)
    report = {"status": "syntax_compiled" if compiled else "compile_failed",
              "compiler": acts, "command": ["-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, script_path],
              "source_sha256": sha256_file(script_path), "exit_code": compile_result.returncode,
              "output_tail": (compile_result.stdout + compile_result.stderr)[-4000:],
              "gscc_size_bytes": os.path.getsize(gscc) if os.path.isfile(gscc) else None,
              "syntax_compiled": compiled, "engine_linked": False, "runtime_verified": False,
              "getzero_count": None, "disassembly_exit_code": None}
    if compiled:
        asm_dir = base + "_asm"
        os.makedirs(asm_dir, exist_ok=True)
        dis = _acts_run([acts, "-t", "gscd", "-a", "-o", asm_dir, gscc],
                             capture_output=True, text=True, cwd=os.path.dirname(acts))
        zero_count = 0
        for root, _dirs, files in os.walk(asm_dir):
            for filename in files:
                with open(os.path.join(root, filename), encoding="utf-8", errors="replace") as fh:
                    zero_count += len(re.findall(r"\bGetZero\b", fh.read()))
        report.update({"disassembly_exit_code": dis.returncode, "getzero_count": zero_count,
                       "disassembly_output_tail": (dis.stdout + dis.stderr)[-2000:]})
        if dis.returncode != 0 or zero_count:
            report["status"] = "compiled_but_disassembly_check_failed"
    return report


def render_doorway_preview(plan: dict, output_path: str, *, width_px: int = 1000, height_px: int = 700) -> str:
    """Render the wall cutout and estimated carriers; this is a plan preview only."""
    from PIL import Image, ImageDraw
    wall_w, wall_h = plan["wall_size_in"]
    door_w, door_h = plan["opening_size_in"]
    image = Image.new("RGB", (width_px, height_px), (24, 27, 34))
    draw = ImageDraw.Draw(image)
    scale = min((width_px - 100) / wall_w, (height_px - 130) / wall_h)
    left = (width_px - wall_w * scale) / 2
    top = 55
    wall_box = (left, top, left + wall_w * scale, top + wall_h * scale)
    draw.rectangle(wall_box, fill=(48, 59, 70), outline=(190, 205, 215), width=3)
    door_left = left + ((wall_w - door_w) / 2) * scale
    door_top = top + (wall_h - door_h) * scale
    draw.rectangle((door_left, door_top, door_left + door_w * scale, top + wall_h * scale),
                   fill=(12, 15, 20), outline=(235, 190, 90), width=2)
    for placement in plan.get("placements", []):
        bounds = placement.get("bounds_in")
        if bounds:
            x1, y1, x2, y2 = bounds
            draw.rectangle((left + x1 * scale, top + y1 * scale,
                            left + x2 * scale, top + y2 * scale),
                           fill=(42, 112, 156), outline=(100, 205, 255), width=1)
        else:
            x = left + float(placement["x"]) * scale
            y = top + float(placement["y"]) * scale
            draw.rectangle((x - 3, y - 3, x + 3, y + 3), fill=(56, 189, 248))
    draw.text((40, height_px - 48), "%s: %d estimated carriers / cap %d" %
              (plan["carrier_id"], plan["estimated_minimum_objects"], plan["safety_cap"]), fill=(235, 240, 245))
    draw.text((40, height_px - 25), "ESTIMATED layout only; carrier size, UV coverage, collision and gameplay unverified",
              fill=(255, 195, 80))
    image.save(output_path)
    return output_path

# Exact BO3 source-image matches from the repeated live fixtures. Other names are
# reported as untested candidates and are never silently called verified.
VERIFIED_TEXTURES = {
    "zm_mus_mus1_bldg_control011_floor_c.png": {
        "camo": "sat_camo_base_01_zm", "label": "Mustafar control011 floor",
        "sha256": "440ef001767c64043b349f22feea34aaf460074b3dd7c139b46c765c3642bae6"},
    "zm_mus_mus1_bldg_grate_1_c.png": {
        "camo": "sat_camo_base_02_zm", "label": "Mustafar grate 1",
        "sha256": "8cdb704a54ffe56c00da1699af3827574c38a841f0959b81b4073c0150f379cf"},
    "zm_mus_mus1_bldg_hall_1_c.png": {
        "camo": "sat_camo_base_03_zm", "label": "Mustafar hall 1",
        "sha256": "1d9459286f85aebf0ec5cbdf2ceaa5dc2f8114edc38773b20c984ba5cd6fa739"},
    "zm_mus_mus1_bldg_control07_c.png": {
        "camo": "sat_camo_base_04_zm", "label": "Mustafar control 07 screens",
        "sha256": "f625872e976d73f131bb2dcc457051b59b2f21f91e597dd9e3a71e09873aa06d"},
    "zm_mus_mus1_main_2_c.png": {
        "camo": "sat_camo_base_05_zm", "label": "Mustafar lava main 2",
        "sha256": "351b38ccb26e0eb21d46971050e87a97d94e01e10692fb04b83e6984394794e9"},
    "zm_mus_mus1_bldg_hall_2_c.png": {
        "camo": "sat_camo_base_07_zm", "label": "Mustafar hall 2",
        "sha256": "7ba72c3e500cf7d9069adacff9cb3986ccb331aa1f156c01cb83b9a8baa3895d"},
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def suggest_camo(texture_path: str) -> dict:
    """Return a tested filename mapping, but do not call it an exact source match without SHA-256."""
    base = os.path.basename(texture_path).lower()
    row = VERIFIED_TEXTURES.get(base)
    if row:
        exact = bool(os.path.isfile(texture_path) and row.get("sha256")
                     and sha256_file(texture_path) == row["sha256"])
        return {"status": "exact_live_fixture_source_match" if exact else "texture_name_match_from_live_fixture",
                "live_fixture_content_verified": exact, **row,
                "carrier": "stock BO7 AK-27 world weapon", "geometry_is_original_bo3": False}
    words = set(re.findall(r"[a-z0-9]+", base))
    category = "surface"
    if words & {"lava", "emissive", "glow"}:
        category = "emissive_surface"
    elif words & {"floor", "ground", "tile"}:
        category = "floor_surface"
    elif words & {"wall", "hall", "panel", "metal"}:
        category = "wall_surface"
    return {"status": "candidate_not_live_verified", "camo": None, "label": category,
            "carrier": "stock BO7 AK-27 world weapon (only tested carrier)",
            "geometry_is_original_bo3": False}


def scan_texture_directory(folder: str) -> dict:
    """Match original Mustafar files by content hash; filename-only hits stay candidates."""
    if not os.path.isdir(folder):
        raise NotADirectoryError(folder)
    extensions = {".png", ".tga", ".tif", ".tiff", ".dds", ".jpg", ".jpeg", ".bmp"}
    rows = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for filename in sorted(files):
            if os.path.splitext(filename)[1].lower() not in extensions:
                continue
            full_path = os.path.join(root, filename)
            row = suggest_camo(full_path)
            rows.append({"source": full_path, "file": filename, **row,
                         "mapping_basis": "exact source SHA-256 from live-tested Mustafar fixture" if row.get("live_fixture_content_verified") else "filename/category candidate only"})
    return {"schema": "blackwing.hybrid-texture-candidates/1", "source_folder": os.path.abspath(folder),
            "scanned_count": len(rows),
            "exact_live_fixture_name_matches": sum(bool(r.get("live_fixture_content_verified")) for r in rows),
            "filename_only_candidates": sum(r["status"] == "texture_name_match_from_live_fixture" and not r.get("live_fixture_content_verified") for r in rows),
            "rows": rows,
            "warning": "Matches suggest a verified stock BO7 AK-27 camo carrier. They do not rebind a BO7 world material or preserve BO3 UV/geometry."}


def _safe_slug(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9_.-]+", "_", str(value).lower()).strip("_.-")
    if not slug or slug in {".", ".."}:
        return fallback
    return slug[:64]


def _rgba_texture(path: str, size: int, alignment: str = "crop"):
    try:
        from PIL import Image, ImageEnhance, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is required for verified camo preparation") from exc
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    with Image.open(path) as im:
        source_size = im.size
        source = im.convert("RGB")
        if alignment == "crop":
            # Existing default: fill the square by a centered crop.
            im = ImageOps.fit(source, (size, size), method=Image.Resampling.LANCZOS).convert("RGBA")
        elif alignment == "stretch":
            im = source.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA")
        elif alignment == "contain":
            fitted = ImageOps.contain(source, (size, size), method=Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (size, size), (0, 0, 0))
            canvas.paste(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
            im = canvas.convert("RGBA")
        else:
            raise ValueError("texture alignment must be crop, stretch, or contain")
    im.putalpha(255)
    return im, source_size


def _gsc_num(value: float) -> str:
    """Format GSC numeric literals while preserving the established GetZero workaround."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("GSC numeric literals must be finite")
    return 'int("0")' if number == 0.0 else "%g" % number


def _gsc_vec(values) -> str:
    return ", ".join(_gsc_num(value) for value in values)


def _gsc(camo: str, carrier_count: int, wall_count: int, cols: int, rows: int, lifetime: int,
         weapon_string: str = TESTED_WEAPON, tile_w: float = 25.0, tile_h: float = 2.6,
         startroom_variant: str | None = None, floor_camo: str | None = None,
         map_transform: dict | None = None) -> str:
    # This script deliberately uses level-scoped state, matching the tested
    # Kronos GSC convention. The material/weapon mechanism is proven; this
    # generated small-room orchestration still requires a live test.
    floor_count = carrier_count - wall_count
    floor_camo = floor_camo or camo
    transform = map_transform or {}
    source_origin = transform.get("source_origin", transform.get("source_anchor", (0.0, 0.0, 0.0)))
    source_origin = tuple(float(x) for x in source_origin)
    if len(source_origin) != 3:
        raise ValueError("map transform source_origin must have three coordinates")
    source_unit = str(transform.get("source_unit", "in"))
    target_unit = str(transform.get("target_unit", "game_unit"))
    unit_scale = float(transform.get("unit_scale", 1.0))
    host_anchor = transform.get("host_anchor", transform.get("host_origin", (0.0, 0.0, 0.0)))
    position_offset = transform.get("position_offset", transform.get("offset", (0.0, 0.0, 0.0)))
    yaw_degrees = float(transform.get("yaw_degrees", transform.get("yaw", 0.0)))
    if not math.isfinite(unit_scale) or unit_scale <= 0:
        raise ValueError("map transform unit_scale must be positive and finite")
    try:
        host_anchor = tuple(float(x) for x in host_anchor)
        position_offset = tuple(float(x) for x in position_offset)
    except (TypeError, ValueError) as exc:
        raise ValueError("map transform host_anchor and position_offset must be finite 3D vectors") from exc
    if (len(host_anchor) != 3 or len(position_offset) != 3
            or not all(math.isfinite(x) for x in host_anchor + position_offset)
            or not math.isfinite(yaw_degrees)):
        raise ValueError("map transform host_anchor, position_offset and yaw must be finite")
    if startroom_variant and not transform.get("host_anchor_configured", True):
        raise ValueError("Startroom package requires an explicitly configured host anchor")
    expected_anchor_guard = ""
    if startroom_variant:
        expected_anchor_guard = f'''        if (distance(level.gp_imp_startroom_base, ({_gsc_vec(host_anchor)})) > 1.0)
        {{
            setdvar("bw_hybrid_surface_state", "inactive: fixed map anchor mismatch; dynamic/player anchor rejected");
            return;
        }}
        if (abs(float(getdvar("geo_imp_startroom_yaw", "0")) - {_gsc_num(yaw_degrees)}) > 0.01)
        {{
            setdvar("bw_hybrid_surface_state", "inactive: host rotation differs from map transform");
            return;
        }}
'''
    # The current fixture grid is specified in source-map local coordinates
    # relative to source_origin. The selected Startroom anchor and yaw are read
    # from the same fields the existing Startroom geometry uses.
    return f'''// Experimental Blackwing hybrid surface fixture. Stock AK-27 geometry only.
// Original BO3 geometry/material rebinding is NOT performed by this script.
// Coordinates: source origin ({source_origin[0]:g} {source_origin[1]:g} {source_origin[2]:g}) {source_unit};
// runtime anchor: Startroom base; rotation: geo_imp_startroom_yaw; scale: {unit_scale:g} {source_unit}->{target_unit}.
// This is a shared map anchor transform. Player origin is never used as the fixture origin.
#using scripts\\common\\utility;

autoexec bw_hybrid_surface_init()
{{
    level thread bw_hybrid_surface_main();
}}

bw_hybrid_surface_main()
{{
    while (!isdefined(level.gamemodebundle)) {{ waitframe(); }}
    wait 2;
    if (!utility::iszm() || getdvar("bw_hybrid_surface_enable") != "1") return;
    if (getdvar("mapname") != "{TESTED_HOST_MAP}") return;
    if ("{startroom_variant}" != "")
    {{
        level.bw_hs_wait_startroom = int("0");
        while ((!isdefined(level.gp_imp_startroom_v) || level.gp_imp_startroom_v == "") && level.bw_hs_wait_startroom < 30)
        {{
            wait 1;
            level.bw_hs_wait_startroom = level.bw_hs_wait_startroom + 1;
        }}
        if (!isdefined(level.gp_imp_startroom_v) || level.gp_imp_startroom_v != "{startroom_variant}" ||
            !isdefined(level.gp_imp_startroom_anchored) || level.gp_imp_startroom_anchored != 1)
        {{
            setdvar("bw_hybrid_surface_state", "inactive: matching Blackwing Startroom variant/anchor not detected");
            return;
        }}
    }}
    level.bw_hs_zero = int("0");
    while (!isdefined(level.players) || level.players.size < 1 || !isalive(level.players[level.bw_hs_zero])) wait 1;
    if ("{startroom_variant}" != "")
    {{
        if (!isdefined(level.gp_imp_startroom_base) || !isdefined(level.gp_imp_startroom_anchored) || level.gp_imp_startroom_anchored != 1)
        {{
            setdvar("bw_hybrid_surface_state", "inactive: shared Startroom map anchor unavailable");
            return;
        }}
{expected_anchor_guard}        level.bw_hs_home = level.gp_imp_startroom_base + ({_gsc_vec(position_offset)});
        level.bw_hs_yaw = float(getdvar("geo_imp_startroom_yaw", "0"));
    }}
    else
    {{
        level.bw_hs_anchor_text = getdvar("bw_hybrid_surface_anchor", "");
        level.bw_hs_anchor_parts = strtok(level.bw_hs_anchor_text, " ");
        if (!isdefined(level.bw_hs_anchor_parts) || level.bw_hs_anchor_parts.size < 3)
        {{
            setdvar("bw_hybrid_surface_state", "inactive: set bw_hybrid_surface_anchor to three host coordinates");
            return;
        }}
        level.bw_hs_home = (float(level.bw_hs_anchor_parts[int("0")]), float(level.bw_hs_anchor_parts[1]), float(level.bw_hs_anchor_parts[2])) + ({_gsc_vec(position_offset)});
        level.bw_hs_yaw = float(getdvar("bw_hybrid_surface_yaw", "0"));
    }}
    level.bw_hs_cos = cos(level.bw_hs_yaw);
    level.bw_hs_sin = sin(level.bw_hs_yaw);
    level.bw_hs_weapon = makeweaponfromstring("{weapon_string}");
    if (!isdefined(level.bw_hs_weapon) || isnullweapon(level.bw_hs_weapon))
    {{
        setdvar("bw_hybrid_surface_state", "error: requested carrier {weapon_string} unavailable; no AK-27 fallback applied");
        return;
    }}
    level.bw_hs_wall_camo = level.bw_hs_weapon withcamo("{camo}");
    level.bw_hs_floor_camo = level.bw_hs_weapon withcamo("{floor_camo}");
    level.bw_hs_entities = [];
    level.bw_hs_i = level.bw_hs_zero;
    // A compact decorative wall band: {wall_count} stock weapon carriers, capped at {MAX_CARRIERS}.
    for (level.bw_hs_i = level.bw_hs_zero; level.bw_hs_i < {wall_count}; level.bw_hs_i++)
    {{
        level.bw_hs_row = int(level.bw_hs_i / {cols});
        level.bw_hs_col = level.bw_hs_i - level.bw_hs_row * {cols};
        level.bw_hs_side = level.bw_hs_col * {tile_w} - ({cols} - 1) * {tile_w / 2};
        level.bw_hs_up = 18 + level.bw_hs_row * {tile_h};
        level.bw_hs_dx = 130 * {unit_scale:g};
        level.bw_hs_dy = (int("0") - level.bw_hs_side) * {unit_scale:g};
        level.bw_hs_dz = level.bw_hs_up * {unit_scale:g};
        bw_hybrid_surface_world();
        level.bw_hs_surface_pos = level.bw_hs_world;
        level.bw_hs_ent = function_2535619d314c1099(level.bw_hs_wall_camo,
            level.bw_hs_surface_pos,
            (level.bw_hs_zero, level.bw_hs_yaw + 90, level.bw_hs_zero));
        if (isdefined(level.bw_hs_ent)) level.bw_hs_entities[level.bw_hs_entities.size] = level.bw_hs_ent;
        wait 0.05;
    }}
    // A short floor strip, not a tiled replacement floor.
    for (level.bw_hs_i = level.bw_hs_zero; level.bw_hs_i < {floor_count}; level.bw_hs_i++)
    {{
        level.bw_hs_row = int(level.bw_hs_i / 4);
        level.bw_hs_col = level.bw_hs_i - level.bw_hs_row * 4;
        level.bw_hs_side = level.bw_hs_col * {tile_w} - 37.5;
        level.bw_hs_ahead = 112 - level.bw_hs_row * {tile_h * 2.7};
        level.bw_hs_dx = level.bw_hs_ahead * {unit_scale:g};
        level.bw_hs_dy = (int("0") - level.bw_hs_side) * {unit_scale:g};
        level.bw_hs_dz = int("0");
        bw_hybrid_surface_world();
        level.bw_hs_surface_pos = level.bw_hs_world;
        level.bw_hs_ent = function_2535619d314c1099(level.bw_hs_floor_camo,
            level.bw_hs_surface_pos,
            (level.bw_hs_zero, level.bw_hs_yaw + 90, 90));
        if (isdefined(level.bw_hs_ent)) level.bw_hs_entities[level.bw_hs_entities.size] = level.bw_hs_ent;
        wait 0.05;
    }}
    // In Startroom mode, room collision, doors, spawn points and host waves are
    // supplied by that separate existing mod. This overlay adds no duplicate
    // collision or navigation. Generic mode keeps the separately tested probes.
    if ("{startroom_variant}" == "")
    {{
        level.bw_hs_collision = bw_hybrid_surface_clone_host_brush();
        level.bw_hs_dx = 165 * {unit_scale:g};
        level.bw_hs_dy = int("0");
        level.bw_hs_dz = 60 * {unit_scale:g};
        bw_hybrid_surface_world();
        level.bw_hs_nav_pos = level.bw_hs_world;
        level.bw_hs_nav = createnavobstaclebybounds(level.bw_hs_nav_pos,
            (40, 60, 80), (level.bw_hs_zero, level.bw_hs_yaw, level.bw_hs_zero));
        if (isdefined(level.bw_hs_collision))
            setdvar("bw_hybrid_surface_state", "active: " + level.bw_hs_entities.size + " carriers; host brush + nav probe");
        else
            setdvar("bw_hybrid_surface_state", "warning: carriers active; safe host collision brush not found");
    }}
    else
    {{
        level.bw_hs_collision = undefined;
        level.bw_hs_nav = undefined;
        setdvar("bw_hybrid_surface_state", "texture overlay active; room collision and doors supplied by Startroom host package");
    }}
    wait {lifetime};
    if (isdefined(level.bw_hs_nav)) destroynavobstacle(level.bw_hs_nav);
    for (level.bw_hs_i = level.bw_hs_zero; level.bw_hs_i < level.bw_hs_entities.size; level.bw_hs_i++)
        if (isdefined(level.bw_hs_entities[level.bw_hs_i])) level.bw_hs_entities[level.bw_hs_i] delete();
    if (isdefined(level.bw_hs_collision)) level.bw_hs_collision delete();
    setdvar("bw_hybrid_surface_state", "cleaned");
}}

bw_hybrid_surface_world()
{{
    // Exact same 2D yaw rotation used by gp_imp_startroom_world().
    level.bw_hs_world = level.bw_hs_home + (level.bw_hs_dx * level.bw_hs_cos - level.bw_hs_dy * level.bw_hs_sin,
        level.bw_hs_dx * level.bw_hs_sin + level.bw_hs_dy * level.bw_hs_cos, level.bw_hs_dz);
}}

bw_hybrid_surface_clone_host_brush()
{{
    level.bw_hs_brushes = getentarray("script_brushmodel", "classname");
    level.bw_hs_best = undefined;
    level.bw_hs_best_score = 9999;
    for (level.bw_hs_i = level.bw_hs_zero; level.bw_hs_i < level.bw_hs_brushes.size; level.bw_hs_i++)
    {{
        level.bw_hs_half = level.bw_hs_brushes[level.bw_hs_i] getboundshalfsize();
        if (!isdefined(level.bw_hs_half)) continue;
        level.bw_hs_score = abs(level.bw_hs_half[level.bw_hs_zero] * 2 - 70) + abs(level.bw_hs_half[1] * 2 - 116) + abs(level.bw_hs_half[2] * 2 - 147);
        if (isdefined(level.bw_hs_brushes[level.bw_hs_i].angles) && distance(level.bw_hs_brushes[level.bw_hs_i].angles, (level.bw_hs_zero, level.bw_hs_zero, level.bw_hs_zero)) > 0.5)
            level.bw_hs_score = level.bw_hs_score + 500;
        if (level.bw_hs_score < level.bw_hs_best_score)
        {{
            level.bw_hs_best_score = level.bw_hs_score;
            level.bw_hs_best = level.bw_hs_brushes[level.bw_hs_i];
        }}
    }}
    if (!isdefined(level.bw_hs_best) || level.bw_hs_best_score > {COLLISION_BRUSH_SCORE_TOLERANCE}) return undefined;
    
    // COLLABORATOR BREAKTHROUGH: Forge zs_clip_make + midpoint fix
    // CRITICAL FIX: getboundsmidpoint() returns origin-relative offset. DO NOT subtract donor.origin again.
    level.bw_hs_half = level.bw_hs_best getboundshalfsize();
    level.bw_hs_donor_mid = level.bw_hs_best getboundsmidpoint();  // Already origin-relative!
    level.bw_hs_yaw_rad = level.bw_hs_yaw;
    
    // Rotate donor midpoint by yaw
    level.bw_hs_fwd = anglestoforward((level.bw_hs_zero, level.bw_hs_yaw_rad, level.bw_hs_zero));
    level.bw_hs_off = (level.bw_hs_donor_mid[level.bw_hs_zero] * level.bw_hs_fwd[level.bw_hs_zero] - level.bw_hs_donor_mid[1] * level.bw_hs_fwd[1],
                        level.bw_hs_donor_mid[level.bw_hs_zero] * level.bw_hs_fwd[1] + level.bw_hs_donor_mid[1] * level.bw_hs_fwd[level.bw_hs_zero],
                        level.bw_hs_donor_mid[2]);
    
    // Calculate final position (planned position minus rotated donor pivot offset)
    bw_hybrid_surface_world();
    level.bw_hs_wall_pos = level.bw_hs_world - level.bw_hs_off;
    
    level.bw_hs_wall = spawn("script_model", level.bw_hs_wall_pos);
    level.bw_hs_wall dontinterpolate();
    level.bw_hs_wall.angles = level.bw_hs_best.angles + (level.bw_hs_zero, level.bw_hs_yaw, level.bw_hs_zero);
    level.bw_hs_wall clonebrushmodeltoscriptmodel(level.bw_hs_best);
    level.bw_hs_wall solid();
    return level.bw_hs_wall;
}}
'''


def prepare_package(texture_path: str, output_dir: str, *, pack_name: str = "bw_hybrid_mustafar",
                    camo_name: str | None = None, carrier_count: int = 24, glow_pct: int = TESTED_GLOW_PCT,
                    columns: int = 4, lifetime_seconds: int = 180,
                    carrier_id: str | None = None, allow_experimental: bool = False,
                    surface_slots: dict[int | str, str] | None = None,
                    surface_materials: dict[str, dict] | None = None,
                    texture_alignment: str = "crop",
                    glow_texture_path: str | None = None,
                    startroom_variant: str | None = None,
                    map_transform: dict | None = None) -> dict:
    """Stage a stock-weapon texture fixture using a caller-selected catalog carrier."""
    carrier = resolve_carrier(carrier_id, allow_experimental=allow_experimental)
    profile = carrier["profile"]
    if not 1 <= int(carrier_count) <= MAX_CARRIERS:
        raise ValueError("carrier_count must be 1..%d; larger room-wide weapon tiling is intentionally refused" % MAX_CARRIERS)
    if not 1 <= int(columns) <= 4:
        raise ValueError("columns must be 1..4")
    if not 0 <= int(glow_pct) <= 12:
        raise ValueError("live-tested glow range is 0..12 percent")
    if not 30 <= int(lifetime_seconds) <= 600:
        raise ValueError("fixture lifetime must be 30..600 seconds")
    room_variant = str(startroom_variant or "").strip()
    if room_variant and not re.fullmatch(r"[a-z0-9_]+", room_variant):
        raise ValueError("Startroom variant must be a known lowercase map key")
    if map_transform is not None:
        if not isinstance(map_transform, dict) or map_transform.get("schema") != "blackwing.map-coordinate-transform/1":
            raise ValueError("map_transform must use blackwing.map-coordinate-transform/1")
        from bo7_native.modular_room_adapter import MapCoordinateTransform
        coordinate_transform = MapCoordinateTransform.from_dict(map_transform)
    else:
        from bo7_native.modular_room_adapter import MapCoordinateTransform
        coordinate_transform = MapCoordinateTransform((0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
                                                      yaw_degrees=0.0, unit_scale=1.0,
                                                      source_unit="in", target_unit="game_unit")
        map_transform = {**coordinate_transform.to_dict(),
                         "runtime_anchor_source": ("level.gp_imp_startroom_base" if room_variant else "bw_hybrid_surface_anchor dvar"),
                         "runtime_rotation_source": ("geo_imp_startroom_yaw" if room_variant else "bw_hybrid_surface_yaw dvar"),
                         "host_anchor_is_reference_only": True}
    out = os.path.abspath(output_dir)
    if os.path.exists(out):
        raise FileExistsError("output exists; choose a new folder to preserve prior packages: " + out)
    suggestion = suggest_camo(texture_path)
    camo = _safe_slug(camo_name or suggestion.get("camo") or "sat_camo_base_05_zm", "sat_camo_base_05_zm")
    pack = _safe_slug(pack_name, "bw_hybrid_mustafar")
    if not re.fullmatch(r"[a-z0-9_.-]{1,64}", camo):
        raise ValueError("invalid camo name")

    from PIL import Image, ImageEnhance
    if texture_alignment not in {"crop", "stretch", "contain"}:
        raise ValueError("texture_alignment must be crop, stretch, or contain")
    image, source_size = _rgba_texture(texture_path, 512, texture_alignment)
    base = os.path.basename(texture_path).lower()
    verified = VERIFIED_TEXTURES.get(base)
    source_hash = sha256_file(texture_path)
    if verified and verified.get("sha256") and source_hash != verified["sha256"]:
        verified = None
    matched = bool(verified and verified.get("sha256") == source_hash and verified["camo"] == camo)

    assignments = {}
    for raw_slot, path in (surface_slots or {}).items():
        try:
            slot = int(raw_slot)
        except (TypeError, ValueError) as exc:
            raise ValueError("surface slot keys must be integers 0..6") from exc
        if slot not in COLOR_SLOTS:
            raise ValueError("only live-tested base-color slots 0..6 accept image inputs here")
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        assignments[slot] = os.path.abspath(path)
    if glow_texture_path is not None and not os.path.isfile(glow_texture_path):
        raise FileNotFoundError(glow_texture_path)
    if not isinstance(surface_materials, (dict, type(None))):
        raise ValueError("surface_materials must map wall/floor surfaces to texture assignments")
    surface_materials = surface_materials or {}
    unknown_surfaces = set(surface_materials) - {"wall", "floor"}
    if unknown_surfaces:
        raise ValueError("surface material assignment supports wall and floor keys only: %s" % sorted(unknown_surfaces))
    surface_configs = {}
    for surface_name in ("wall", "floor"):
        row = surface_materials.get(surface_name, {})
        if not isinstance(row, dict):
            raise ValueError("%s material assignment must be an object" % surface_name)
        surface_source = os.path.abspath(row.get("texture_path", texture_path))
        if not os.path.isfile(surface_source):
            raise FileNotFoundError(surface_source)
        surface_camo = _safe_slug(row.get("camo_name") or camo, camo)
        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", surface_camo):
            raise ValueError("invalid %s camo name" % surface_name)
        alignment = str(row.get("alignment", texture_alignment)).strip().lower()
        if alignment not in {"crop", "stretch", "contain"}:
            raise ValueError("%s alignment must be crop, stretch, or contain" % surface_name)
        surface_configs[surface_name] = {"camo_name": surface_camo, "texture_path": surface_source,
                                         "alignment": alignment}
    if surface_configs["wall"]["camo_name"] != camo:
        camo = surface_configs["wall"]["camo_name"]

    camo_root = os.path.join(out, "Assets", "Camos", pack)
    camo_dirs = {name: os.path.join(camo_root, row["camo_name"]) for name, row in surface_configs.items()}
    for surface_name in ("wall", "floor"):
        for other_name in ("wall", "floor"):
            if surface_name >= other_name:
                continue
            if surface_configs[surface_name]["camo_name"] == surface_configs[other_name]["camo_name"]:
                if surface_configs[surface_name]["texture_path"] != surface_configs[other_name]["texture_path"]:
                    raise ValueError("wall and floor cannot share one camo name with different source textures")
                if surface_configs[surface_name]["alignment"] != surface_configs[other_name]["alignment"]:
                    raise ValueError("wall and floor cannot share one camo name with different texture alignment")
    unique_camos = {}
    for surface_name, row in surface_configs.items():
        unique_camos.setdefault(row["camo_name"], row["texture_path"])
    camo_dir = camo_dirs["wall"]
    script_dir = os.path.join(out, "scripts")
    os.makedirs(camo_root)
    os.makedirs(script_dir)
    black = Image.new("RGBA", (512, 512), (0, 0, 0, 255))
    slot_sources = {}
    slot_hashes_by_camo = {}
    surface_sources = {}
    for camo_key, surface_source in unique_camos.items():
        target_dir = os.path.join(camo_root, camo_key)
        os.makedirs(target_dir)
        slot_hashes = {}
        for slot in COLOR_SLOTS:
            slot_src = assignments.get(slot, surface_source)
            slot_image = _rgba_texture(slot_src, 512, surface_configs["wall"]["alignment"] if camo_key == surface_configs["wall"]["camo_name"] else
                                       surface_configs["floor"]["alignment"])[0]
            path = os.path.join(target_dir, "%d.png" % slot)
            slot_image.save(path)
            slot_hashes[str(slot)] = sha256_file(path)
            slot_sources.setdefault(camo_key, {})[str(slot)] = {
                "path": slot_src,
                "sha256": sha256_file(slot_src),
                "exact_live_fixture_texture": bool(suggest_camo(slot_src).get("live_fixture_content_verified")),
            }
        glow_source = os.path.abspath(glow_texture_path or surface_source)
        surface_alignment = next((row["alignment"] for row in surface_configs.values()
                                  if row["camo_name"] == camo_key), texture_alignment)
        glow_image = _rgba_texture(glow_source, 512, surface_alignment)[0]
        glow = ImageEnhance.Brightness(glow_image).enhance(int(glow_pct) / 100.0) if glow_pct else black
        for slot in GLOW_SLOTS:
            path = os.path.join(target_dir, "%d.png" % slot)
            (glow if slot == GLOW_SLOT and glow_pct else black).save(path)
            slot_hashes[str(slot)] = sha256_file(path)
        slot_hashes_by_camo[camo_key] = slot_hashes
        surface_sources[camo_key] = {"path": surface_source, "sha256": sha256_file(surface_source)}

    script_name = "zm_bw_hybrid_%s.gsc" % pack.replace("-", "_")
    script_path = os.path.join(script_dir, script_name)
    wall_count = min(int(carrier_count), 16)
    rows = (wall_count + int(columns) - 1) // int(columns)
    carrier_placements = []
    for index in range(wall_count):
        row = index // int(columns)
        col = index - row * int(columns)
        side = col * profile.tile_length_in - (int(columns) - 1) * profile.tile_length_in / 2.0
        local = (130.0, -side, 18.0 + row * profile.tile_height_in)
        source_point = tuple(coordinate_transform.source_origin[i] + local[i] for i in range(3))
        carrier_placements.append({"surface": "wall_visual_strip", "index": index,
                                  "source_position": list(source_point), "source_local_offset": list(local),
                                  "host_reference_position_at_project_yaw": list(coordinate_transform.transform_point(source_point)),
                                  "runtime_anchor_relative": True})
    for index in range(int(carrier_count) - wall_count):
        row = index // 4
        col = index - row * 4
        side = col * profile.tile_length_in - 37.5
        ahead = 112.0 - row * profile.tile_height_in * 2.7
        local = (ahead, -side, 0.0)
        source_point = tuple(coordinate_transform.source_origin[i] + local[i] for i in range(3))
        carrier_placements.append({"surface": "floor_visual_strip", "index": index,
                                  "source_position": list(source_point), "source_local_offset": list(local),
                                  "host_reference_position_at_project_yaw": list(coordinate_transform.transform_point(source_point)),
                                  "runtime_anchor_relative": True})
    with open(script_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_gsc(camo, int(carrier_count), wall_count, int(columns), rows, int(lifetime_seconds),
                      weapon_string=carrier["weapon_string"], tile_w=profile.tile_length_in,
                      tile_h=profile.tile_height_in, startroom_variant=room_variant,
                      floor_camo=surface_configs["floor"]["camo_name"], map_transform=map_transform))
    script_hash = sha256_file(script_path)

    wall_cols = min(int(columns), max(1, wall_count))
    wall_rows = (wall_count + wall_cols - 1) // wall_cols
    floor_cols = min(4, max(1, int(carrier_count) - wall_count))
    floor_rows = (int(carrier_count) - wall_count + floor_cols - 1) // floor_cols if carrier_count > wall_count else 0
    packing_surfaces = []
    if wall_count:
        packing_surfaces.append({"name": "wall_visual_strip",
                                 "width_in": wall_cols * profile.tile_length_in,
                                 "height_in": wall_rows * profile.tile_height_in})
    if floor_rows:
        packing_surfaces.append({"name": "floor_visual_strip",
                                 "width_in": floor_cols * profile.tile_length_in,
                                 "height_in": floor_rows * profile.tile_height_in})
    packing_plan = PACK.pack_surfaces(packing_surfaces, profile)
    packing_plan.update({
        "requested_carriers": int(carrier_count),
        "cap": MAX_CARRIERS,
        "status": "layout_estimate_only",
        "effective_face_dimensions_verified": False,
        "uv_alignment_verified": False,
        "texture_to_carrier_uv": "unverified",
    })
    preview_path = os.path.join(out, "carrier_coverage_preview.png")
    PACK.render_coverage_preview(packing_plan, preview_path)

    manifest = {
        "schema": "blackwing.hybrid-world-camo/1",
        "package_name": pack,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": {"path": os.path.abspath(texture_path), "file": os.path.basename(texture_path),
                   "sha256": source_hash, "dimensions": list(source_size), "converted_dimensions": [512, 512],
                   "live_fixture_match": matched,
                   "live_fixture_label": verified["label"] if matched else None,
                   "adaptation": "%s to square then Lanczos resize; RGBA opaque; UV alignment remains unverified" % texture_alignment},
        "carrier": {
            "profile_id": carrier["profile_id"],
            "display_name": carrier["display_name"],
            "weapon_string": carrier["weapon_string"],
            "live_world_camo_verified": carrier["live_verified"],
            "production_enabled": carrier["production_enabled"],
            "dimension_status": carrier["dimension_status"],
            "estimated_face_dimensions_in": carrier["estimated_face_in"],
            "estimated_dimensions_only": carrier["estimated_dimensions_only"],
            "texture_compatibility_status": carrier["texture_compat_status"],
            "identifier_alias_corrected": carrier["alias_corrected"],
            "silent_fallback": False,
            "parent_scaling_enabled": PARENT_SCALING_ENABLED,
        },
        "texture_slot_assignments": {
            "base_color_slots": slot_sources[camo],
            "surface_materials": {name: {"camo_name": row["camo_name"],
                                          "texture_path": row["texture_path"],
                                          "texture_sha256": sha256_file(row["texture_path"]),
                                          "alignment": row["alignment"],
                                          "separate_world_assignment_live_verified": False}
                                  for name, row in surface_configs.items()},
            "distinct_wall_floor_camos": surface_configs["wall"]["camo_name"] != surface_configs["floor"]["camo_name"],
            "multiple_surface_camo_application_live_verified": False,
            "distinct_slot_variation_live_verified": False,
            "same_image_in_slots_0_6_live_verified": (
                carrier["profile_id"] == "ak27_baseline"
                and len({slot_sources[camo][str(slot)]["sha256"] for slot in COLOR_SLOTS}) == 1),
            "texture_alignment": texture_alignment,
            "uv_alignment_live_verified": False,
            "glow_slot_21": {"source": os.path.abspath(glow_texture_path or texture_path),
                             "sha256": sha256_file(glow_texture_path or texture_path),
                             "brightness_percent": int(glow_pct), "live_verified_on_carrier": carrier["live_verified"]},
            "glow_slots_22_27_black": True,
        },
        "coverage_plan": packing_plan,
        "coordinate_transform": {**coordinate_transform.to_dict(),
                                 "runtime_anchor_source": map_transform.get("runtime_anchor_source"),
                                 "runtime_rotation_source": map_transform.get("runtime_rotation_source"),
                                 "host_anchor_is_reference_only": bool(map_transform.get("host_anchor_is_reference_only", True)),
                                 "source_map": map_transform.get("source_map"),
                                 "runtime_anchor_guard": {
                                     "mode": "fixed_host_anchor_and_yaw_match" if room_variant else "explicit_host_anchor_dvar",
                                     "expected_host_anchor": list(coordinate_transform.host_anchor),
                                     "expected_yaw_degrees": float(coordinate_transform.yaw_degrees),
                                     "position_offset": list(coordinate_transform.position_offset),
                                     "rejects_dynamic_or_player_relative_anchor": bool(room_variant),
                                     "runtime_verified": False,
                                 },
                                 "component_alignment": {
                                     "visual_carriers": "shared host anchor + source-map rotation",
                                     "host_collision_doors_spawns_and_wave_system": "not imported by this texture-overlay package; existing host systems remain in host coordinates",
                                     "texture_uv_alignment": "unverified",
                                     "runtime_transform_verified": False,
                                 }},
        "carrier_placements": carrier_placements,
        "doorway_generation": {"supported": True, "runtime_door_added": False,
                               "note": "Use plan_doorway() for cutout-aware packing. This package does not create a functional door."},
        "room_integration": ({
            "mode": "existing_blackwing_startroom_overlay",
            "required_host_map": TESTED_HOST_MAP,
            "required_variant": room_variant,
            "required_existing_mod": "blackwing_startroom",
            "required_source": r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_startroom\scripts\zm_blackwing_startroom_rooms.gsc",
            "host_room_geometry_collision_doors_and_gameplay": "provided by separate existing mod; not packaged here",
            "presence_status": "source located locally",
            "this_overlay_playable_verified": False,
            "native_original_bo3_geometry": False,
            "zombie_movement_combat_verified": False,
        } if room_variant else None),
        "runtime_method": {"status": "verified_texture_on_stock_world_weapon" if carrier["live_verified"] else "experimental_carrier_requires_live_test",
                           "evidence": "Claude live matches 4-11; repeated wall/floor tests 9-11" if carrier["live_verified"] else "Antigravity catalog candidate only; no matching Claude live evidence found",
                           "world_weapon_call": WORLD_WEAPON_CALL,
                           "camo_slots": {"base_color": list(COLOR_SLOTS), "low_glow_slot": GLOW_SLOT,
                                           "glow_slots_black_except_optional_21": list(GLOW_SLOTS),
                                           "glow_percent": int(glow_pct)},
                           "carrier_asset": carrier["display_name"] + "; BO7 stock geometry, not original BO3 geometry",
                           "normal_props_retextured": False, "bo3_model_registered": False},
        "hybrid_fixture": {"host_map_tested": TESTED_HOST_MAP, "carrier_count": int(carrier_count),
                           "carrier_budgets": {
                               "visual_texture_carriers": int(carrier_count),
                               "collision_proxy_carriers_in_this_package": 0,
                               "host_collision_is_external": True,
                               "collision_and_visual_budgets_are_separate": True,
                               "collision_proxy_count_must_come_from_geo_plan": True,
                           },
                           "carrier_cap": MAX_CARRIERS, "wall_carriers": wall_count,
                           "floor_strip_carriers": int(carrier_count) - wall_count,
                           "wall_columns": int(columns), "wall_rows": rows,
                           "host_collision": ("reuses the separate Startroom host collision" if room_variant else
                                              "one cloned stock brush; only clone if dimensions score within %d and source angles are unrotated" % COLLISION_BRUSH_SCORE_TOLERANCE),
                           "collision_brush_target": list(COLLISION_BRUSH_SIZE),
                           "collision_brush_dimension_score_tolerance": COLLISION_BRUSH_SCORE_TOLERANCE,
                           "collision_verified_for_this_package": False,
                           "host_navigation": ("provided by host Startroom; this overlay adds no nav obstacle" if room_variant else
                                               "createnavobstaclebybounds (40,60,80), known path query delta 260->328"),
                           "zombie_movement_and_combat_verified": False,
                           "requires_live_test": True, "play_button_enabled": False},
        "performance_budget": {
            "safety_cap": MAX_CARRIERS,
            "recommended_test_budget": 24,
            "warning": (">24 carriers is within the retained hard cap but lacks FPS evidence" if carrier_count > 24
                        else "FPS for this package is unmeasured; object-count cap is not an FPS guarantee"),
            "fps_measured": False,
            "cap_change_authorized_by_live_evidence": False,
        },
        "files": {"camo_dir": os.path.relpath(camo_dir, out).replace(os.sep, "/"),
                  "script": os.path.relpath(script_path, out).replace(os.sep, "/"),
                  "script_sha256": script_hash, "slot_sha256": slot_hashes_by_camo[camo],
                  "surface_material_sets": {name: {
                      "camo_name": row["camo_name"],
                      "camo_dir": os.path.relpath(camo_dirs[name], out).replace(os.sep, "/"),
                      "slot_sha256": slot_hashes_by_camo[row["camo_name"]],
                  } for name, row in surface_configs.items()},
                  "source_texture_hashes": surface_sources,
                  "coverage_preview": os.path.relpath(preview_path, out).replace(os.sep, "/"),
                  "coverage_preview_sha256": sha256_file(preview_path)},
        "original_bo3_geometry": False,
        "native_xmodel_registration": "blocked/unverified",
        "package_is_installed": False,
    }
    with open(os.path.join(out, "hybrid_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# Blackwing hybrid world-camo fixture\n\n")
        fh.write("This uses the selected stock BO7 carrier profile as temporary visual carriers for source imagery. ")
        fh.write("It does not import or retexture BO3 geometry/materials and is not a complete map.\n\n")
        fh.write("The source texture is prepared in the live-tested base-color slots 0-6; glow uses slot 21 at %d%%, "
                 "and glow slots 22-27 remain black. This fixture uses %d world weapon objects (hard cap %d).\n\n"
                 % (int(glow_pct), int(carrier_count), MAX_CARRIERS))
        fh.write("Carrier: %s (%s). Face dimensions are %s; UV alignment is unverified. See carrier_coverage_preview.png for an estimated grid.\n\n"
                 % (carrier["display_name"], "live verified" if carrier["live_verified"] else "experimental",
                    carrier["dimension_status"]))
        if room_variant:
            fh.write("Startroom dependency: %s on %s. Its room collision, doors and gameplay are separate and this overlay has not been tested with it in-game.\n\n"
                     % (room_variant, TESTED_HOST_MAP))
        fh.write("The generated GSC is experimental orchestration. Its collision and navigation workaround must be ")
        fh.write("live-tested in a Zombies match; automated package tests do not establish zombie movement/combat.\n\n")
        fh.write("Enable only in a controlled private test on `%s` with `bw_hybrid_surface_enable=1`.\n" % TESTED_HOST_MAP)
    validation = validate_package(out)
    with open(os.path.join(out, "validation_report.json"), "w", encoding="utf-8") as fh:
        json.dump(validation, fh, indent=2)
    if not validation["valid"]:
        raise RuntimeError("prepared package failed offline validation: " + "; ".join(validation["errors"]))
    return manifest


def validate_package(package_dir: str) -> dict:
    """Validate a staged camo fixture without installing or claiming runtime support."""
    root = os.path.realpath(package_dir)
    manifest_path = os.path.join(root, "hybrid_manifest.json")
    errors, warnings = [], ["GSC compilation and in-game runtime behavior require a separate live test."]
    checks = {}
    try:
        with open(manifest_path, "r", encoding="utf-8-sig") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError) as exc:
        return {"valid": False, "errors": ["manifest could not be read: %s" % exc], "warnings": warnings, "checks": checks}

    def inside(rel):
        candidate = os.path.realpath(os.path.join(root, str(rel).replace("/", os.sep)))
        try:
            return os.path.commonpath([root, candidate]) == root
        except ValueError:
            return False

    checks["schema"] = manifest.get("schema") == "blackwing.hybrid-world-camo/1"
    if not checks["schema"]:
        errors.append("unsupported package schema")
    checks["offline_only_flags"] = manifest.get("package_is_installed") is False and manifest.get("original_bo3_geometry") is False
    if not checks["offline_only_flags"]:
        errors.append("package must explicitly remain staged and mark original BO3 geometry false")
    fixture = manifest.get("hybrid_fixture", {})
    count = fixture.get("carrier_count")
    checks["carrier_budget"] = isinstance(count, int) and 1 <= count <= MAX_CARRIERS and fixture.get("carrier_cap") == MAX_CARRIERS
    if not checks["carrier_budget"]:
        errors.append("carrier count is missing or exceeds the hard limit")
    carrier = manifest.get("carrier", {})
    try:
        selected_profile = PACK.profile_by_id(carrier.get("profile_id", ""))
        checks["carrier_catalog_match"] = (
            carrier.get("weapon_string") == selected_profile.weapon_string
            and carrier.get("live_world_camo_verified") == bool(selected_profile.verified_live)
            and carrier.get("dimension_status") == selected_profile.dimension_status
        )
    except ValueError:
        checks["carrier_catalog_match"] = False
    if not checks["carrier_catalog_match"]:
        errors.append("carrier does not match the integrated evidence catalog")
    checks["no_silent_fallback"] = carrier.get("silent_fallback") is False
    if not checks["no_silent_fallback"]:
        errors.append("package must explicitly disable silent carrier fallback")
    checks["parent_scaling_disabled"] = carrier.get("parent_scaling_enabled") is False
    if not checks["parent_scaling_disabled"]:
        errors.append("parent scaling must stay disabled pending live verification")
    if carrier.get("live_world_camo_verified") is not True and manifest.get("runtime_method", {}).get("status") == "verified_texture_on_stock_world_weapon":
        errors.append("an experimental carrier was mislabeled as live verified")
    checks["runtime_gates_closed"] = fixture.get("requires_live_test") is True and fixture.get("zombie_movement_and_combat_verified") is False and fixture.get("collision_verified_for_this_package") is False
    if not checks["runtime_gates_closed"]:
        errors.append("runtime/gameplay gates were incorrectly marked verified")

    coordinate = manifest.get("coordinate_transform", {})
    anchor_guard = coordinate.get("runtime_anchor_guard", {})
    checks["coordinate_transform_contract"] = (
        coordinate.get("schema") == "blackwing.map-coordinate-transform/1"
        and isinstance(coordinate.get("source_origin"), list) and len(coordinate["source_origin"]) == 3
        and isinstance(coordinate.get("host_anchor"), list) and len(coordinate["host_anchor"]) == 3
        and math.isfinite(float(coordinate.get("unit_scale", 0))) and float(coordinate.get("unit_scale", 0)) > 0
        and coordinate.get("runtime_anchor_source") == ("level.gp_imp_startroom_base" if manifest.get("room_integration") else "bw_hybrid_surface_anchor dvar")
    )
    if not checks["coordinate_transform_contract"]:
        errors.append("package lacks an explicit shared source-origin/host-anchor/unit transform")
    room_integration = manifest.get("room_integration") or {}
    script_expected_anchor = coordinate.get("host_anchor")
    script_expected_offset = coordinate.get("position_offset")
    script_expected_yaw = coordinate.get("yaw_degrees")
    placements = manifest.get("carrier_placements", [])
    checks["carrier_coordinates_share_anchor"] = (
        isinstance(placements, list) and len(placements) == count
        and all(row.get("runtime_anchor_relative") is True
                and len(row.get("source_position", [])) == 3
                and len(row.get("host_reference_position_at_project_yaw", [])) == 3 for row in placements)
    )
    if not checks["carrier_coordinates_share_anchor"]:
        errors.append("visual carriers are missing source/host coordinates in the shared map frame")

    files = manifest.get("files", {})
    audit_rel = files.get("coordinate_alignment_audit")
    audit_hash = files.get("coordinate_alignment_audit_sha256")
    audit_path = os.path.join(root, str(audit_rel).replace("/", os.sep)) if audit_rel else ""
    audit_required = bool((manifest.get("room_integration") or {}).get("source_coordinate_alignment_audit_required"))
    checks["coordinate_alignment_audit"] = not audit_required and not audit_rel
    if audit_rel:
        checks["coordinate_alignment_audit"] = bool(
            inside(audit_rel) and os.path.isfile(audit_path)
            and re.fullmatch(r"[0-9a-f]{64}", str(audit_hash or ""))
            and sha256_file(audit_path) == audit_hash)
    if audit_rel and not checks["coordinate_alignment_audit"]:
        errors.append("offline source coordinate alignment audit is missing or its hash does not match")
    elif checks["coordinate_alignment_audit"] and audit_rel:
        try:
            with open(audit_path, "r", encoding="utf-8-sig") as fh:
                alignment_bundle = json.load(fh)
            checks["coordinate_alignment_audit_status"] = (
                alignment_bundle.get("schema") == "blackwing_source_coordinate_alignment_bundle/1"
                and alignment_bundle.get("runtime_verified") is False
                and all(row.get("runtime_verified") is False for row in alignment_bundle.get("source_projects", [])))
            if not checks["coordinate_alignment_audit_status"]:
                errors.append("source coordinate alignment audit must remain explicitly offline/unverified")
        except (OSError, ValueError):
            checks["coordinate_alignment_audit_status"] = False
            errors.append("source coordinate alignment audit could not be parsed")

    source = manifest.get("source", {})
    checks["source_hash_recorded"] = bool(re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256", ""))))
    if not checks["source_hash_recorded"]:
        errors.append("source texture SHA-256 is missing or malformed")
    for key, hash_key in (("live_acceptance", "live_acceptance_sha256"),
                          ("script_reference_audit", "script_reference_audit_sha256"),
                          ("gsc_compile_report", "gsc_compile_report_sha256")):
        rel = files.get(key)
        if rel:
            valid_file = inside(rel) and os.path.isfile(os.path.join(root, rel.replace("/", os.sep)))
            valid_hash = valid_file and sha256_file(os.path.join(root, rel.replace("/", os.sep))) == files.get(hash_key)
            checks[key + "_hash"] = bool(valid_hash)
            if not valid_hash:
                errors.append("%s is missing, unsafe, or has a SHA-256 mismatch" % key)
    if source.get("live_fixture_match") is True:
        known = VERIFIED_TEXTURES.get(str(source.get("file", "")).lower())
        checks["live_source_match"] = bool(known and source.get("sha256") == known.get("sha256"))
        if not checks["live_source_match"]:
            errors.append("source is marked live-matched but does not match the pinned original file hash")
    camo_rel, script_rel, preview_rel = files.get("camo_dir"), files.get("script"), files.get("coverage_preview")
    checks["relative_paths_safe"] = bool(camo_rel and script_rel and preview_rel and inside(camo_rel) and inside(script_rel) and inside(preview_rel))
    if not checks["relative_paths_safe"]:
        errors.append("manifest file path escapes package or is missing")
    else:
        expected_slots = {"%d.png" % slot for slot in (*COLOR_SLOTS, *GLOW_SLOTS)}
        material_sets = files.get("surface_material_sets") or {
            "wall": {"camo_dir": camo_rel, "slot_sha256": files.get("slot_sha256", {})}}
        material_errors = []
        for surface_name, material in material_sets.items():
            material_rel = material.get("camo_dir", "")
            if not material_rel or not inside(material_rel):
                material_errors.append("%s camo path is missing or unsafe" % surface_name)
                continue
            material_dir = os.path.join(root, material_rel.replace("/", os.sep))
            actual_slots = {name for name in os.listdir(material_dir)
                            if re.fullmatch(r"\d+\.png", name.lower())} if os.path.isdir(material_dir) else set()
            if actual_slots != expected_slots:
                material_errors.append("%s camo slot set is incomplete" % surface_name)
                continue
            expected_hashes = material.get("slot_sha256", {})
            for name in sorted(expected_slots):
                slot = name[:-4]
                path = os.path.join(material_dir, name)
                if not os.path.isfile(path) or sha256_file(path) != expected_hashes.get(slot):
                    material_errors.append("%s slot hash mismatch: %s" % (surface_name, name))
                    continue
                try:
                    from PIL import Image
                    with Image.open(path) as im:
                        if im.size != (512, 512) or im.mode != "RGBA":
                            material_errors.append("%s slot must be 512x512 RGBA: %s" % (surface_name, name))
                except Exception as exc:
                    material_errors.append("%s slot image is invalid (%s): %s" % (surface_name, name, exc))
        checks["slot_set_complete"] = not material_errors
        checks["slot_hashes_and_images"] = not material_errors
        checks["multi_surface_material_sets"] = bool(material_sets) and set(material_sets).issubset({"wall", "floor"})
        if material_errors:
            errors.extend(material_errors)
        if not checks["multi_surface_material_sets"]:
            errors.append("surface material assignments must contain wall/floor camo sets")
        script_path = os.path.join(root, script_rel.replace("/", os.sep))
        preview_path = os.path.join(root, preview_rel.replace("/", os.sep))
        checks["coverage_preview_hash"] = (
            os.path.isfile(preview_path)
            and sha256_file(preview_path) == files.get("coverage_preview_sha256")
        )
        if not checks["coverage_preview_hash"]:
            errors.append("coverage preview is missing or has a SHA-256 mismatch")
        try:
            with open(script_path, "r", encoding="utf-8") as fh:
                script = fh.read()
            checks["script_hash"] = sha256_file(script_path) == files.get("script_sha256")
            if not checks["script_hash"]:
                errors.append("script hash mismatch")
            required = ("function_2535619d314c1099", "withcamo(", "bw_hybrid_surface_enable",
                        TESTED_HOST_MAP, "createnavobstaclebybounds", "destroynavobstacle", "clonebrushmodeltoscriptmodel")
            checks["script_contract"] = (
                all(token in script for token in required)
                and "setscale" not in script.lower()
                and carrier.get("weapon_string", "") in script
                and "no AK-27 fallback applied" in script
            )
            if not checks["script_contract"]:
                errors.append("script does not match the gated, cleanup-capable stock-weapon fixture contract")
            checks["no_player_relative_anchor"] = (
                "bw_hs_p.origin" not in script and "bw_hs_p.angles" not in script
                and "level.gp_imp_startroom_base" in script
                and "geo_imp_startroom_yaw" in script
                and "bw_hybrid_surface_world(" in script
            )
            if not checks["no_player_relative_anchor"]:
                errors.append("generated visual overlay is not anchored to the shared map transform")
            if room_integration:
                try:
                    anchor = tuple(float(x) for x in script_expected_anchor)
                    offset = tuple(float(x) for x in script_expected_offset)
                    yaw = float(script_expected_yaw)
                    fixed_anchor_guard = (
                        anchor_guard.get("mode") == "fixed_host_anchor_and_yaw_match"
                        and anchor_guard.get("rejects_dynamic_or_player_relative_anchor") is True
                        and anchor_guard.get("runtime_verified") is False
                        and all(abs(float(a) - float(b)) < 1e-6
                                for a, b in zip(anchor_guard.get("expected_host_anchor", []), anchor))
                        and "distance(level.gp_imp_startroom_base, (%s)) > 1.0" % _gsc_vec(anchor) in script
                        and "dynamic/player anchor rejected" in script
                        and 'abs(float(getdvar("geo_imp_startroom_yaw", "0")) - %s) > 0.01' % _gsc_num(yaw) in script
                        and "level.bw_hs_home = level.gp_imp_startroom_base + (%s);" % _gsc_vec(offset) in script
                    )
                except (TypeError, ValueError):
                    fixed_anchor_guard = False
                checks["fixed_anchor_guard"] = fixed_anchor_guard
                if not fixed_anchor_guard:
                    errors.append("Startroom overlay must fail closed unless its fixed host anchor and map yaw match the shared transform")
            else:
                checks["fixed_anchor_guard"] = (
                    anchor_guard.get("mode") == "explicit_host_anchor_dvar"
                    and 'getdvar("bw_hybrid_surface_anchor", "")' in script
                    and "set bw_hybrid_surface_anchor" in script
                    and anchor_guard.get("runtime_verified") is False
                )
                if not checks["fixed_anchor_guard"]:
                    errors.append("generic overlay must require an explicit host-anchor dvar")
            assignments = manifest.get("texture_slot_assignments", {}).get("surface_materials", {})
            if not all(material.get("camo_name") in script for material in assignments.values()):
                errors.append("script does not reference each configured surface camo")
        except OSError as exc:
            errors.append("script could not be read: %s" % exc)
    return {"valid": not errors, "errors": errors, "warnings": warnings, "checks": checks,
            "runtime_verified": False, "package_is_installed": False}


HYBRID_MATERIAL_CLASSIFICATIONS = (
    "solid_supported_hybrid",
    "transparent_unverified_in_bo7",
    "alpha_test_unverified_in_bo7",
    "emissive_unverified_in_bo7",
    "animated_unverified_in_bo7",
)


def classify_hybrid_material(material_info: dict | None) -> dict:
    """Honestly classify a material for the offline hybrid carrier workflow.

    Separates opaque/solid materials supported by the hybrid camo carrier from
    transparent, alpha-test, emissive, and animated materials that remain
    unverified in BO7. Always reports ``bo7_native_material_verified: False``.
    """
    info = dict(material_info) if isinstance(material_info, dict) else {}
    name = str(info.get("name") or info.get("material_name") or "").strip()
    blend_mode = str(info.get("blend_mode") or info.get("blend") or "").strip().lower()
    shader = str(info.get("shader") or info.get("surface_type") or info.get("type") or "").strip().lower()
    combined_tokens = " ".join(part for part in (name.lower(), blend_mode, shader) if part)

    def _as_float(key: str, default: float) -> float:
        val = info.get(key)
        if val is None:
            return default
        try:
            return float(val)
        except (TypeError, ValueError):
            return default

    is_animated = bool(
        info.get("animated")
        or info.get("is_animated")
        or info.get("flipbook")
        or info.get("scroll")
        or _as_float("frame_count", 1.0) > 1.0
        or any(tok in combined_tokens for tok in ("anim", "flipbook", "scroll"))
    )
    is_transparent = bool(
        info.get("transparent")
        or info.get("is_transparent")
        or info.get("alpha_blend")
        or info.get("translucent")
        or _as_float("opacity", 1.0) < 1.0
        or any(tok in combined_tokens for tok in ("transparent", "translucent", "alpha_blend", "glass", "additive"))
    )
    is_alpha_test = bool(
        info.get("alpha_test")
        or info.get("is_alpha_test")
        or info.get("cutout")
        or _as_float("alpha_cutoff", 0.0) > 0.0
        or _as_float("alpha_ref", 0.0) > 0.0
        or any(tok in combined_tokens for tok in ("alpha_test", "alphatest", "cutout", "masked"))
    )
    is_emissive = bool(
        info.get("emissive")
        or info.get("is_emissive")
        or info.get("glow")
        or _as_float("emissive_strength", 0.0) > 0.0
        or _as_float("glow_pct", 0.0) > 0.0
        or any(tok in combined_tokens for tok in ("emissive", "glow", "neon"))
    )

    traits: list[str] = []
    if is_animated:
        traits.append("animated")
    if is_transparent:
        traits.append("transparent")
    if is_alpha_test:
        traits.append("alpha_test")
    if is_emissive:
        traits.append("emissive")

    if is_animated:
        classification = "animated_unverified_in_bo7"
    elif is_transparent:
        classification = "transparent_unverified_in_bo7"
    elif is_alpha_test:
        classification = "alpha_test_unverified_in_bo7"
    elif is_emissive:
        classification = "emissive_unverified_in_bo7"
    else:
        classification = "solid_supported_hybrid"

    limitations = [
        "Offline classification only; native BO7 material loading is not verified.",
    ]
    if classification != "solid_supported_hybrid":
        limitations.append(
            "Material trait(s) [%s] are unverified in BO7 hybrid carriers and must not be claimed as supported."
            % ", ".join(traits)
        )

    return {
        "schema": "blackwing.hybrid-material-classification/1",
        "material_name": name,
        "classification": classification,
        "hybrid_carrier_supported": classification == "solid_supported_hybrid",
        "bo7_native_material_verified": False,
        "runtime_verified": False,
        "detected_traits": traits,
        "limitations": limitations,
    }


def compute_surface_uv_alignment(
    width: float,
    height: float,
    yaw_deg: float = 0.0,
    tex_scale: float = 1.0,
) -> dict:
    """Compute deterministic UV scale and rotation alignment for hybrid surface carriers.

    Produces an orthonormal 2D rotation matrix and world-aligned UV corner
    coordinates so angled walls and floors (non-axis-aligned yaw) preserve
    true edge lengths and orthogonality without UV stretching or skew.
    """
    w = float(width)
    h = float(height)
    scale = float(tex_scale)
    if w <= 0.0 or h <= 0.0:
        raise ValueError("width and height must be positive numbers")
    if scale <= 0.0:
        raise ValueError("tex_scale must be a positive number")

    yaw = float(yaw_deg) % 360.0
    rad = math.radians(yaw)
    cos_y = math.cos(rad)
    sin_y = math.sin(rad)
    # Snap near-zero trig values for clean deterministic output at 0/90/180/270 deg.
    if abs(cos_y) < 1e-12:
        cos_y = 0.0
    if abs(sin_y) < 1e-12:
        sin_y = 0.0

    u_scale = w / scale
    v_scale = h / scale

    local_corners = [
        [0.0, 0.0],
        [round(u_scale, 9), 0.0],
        [round(u_scale, 9), round(v_scale, 9)],
        [0.0, round(v_scale, 9)],
    ]
    aligned_corners = [
        [0.0, 0.0],
        [round(u_scale * cos_y, 9), round(u_scale * sin_y, 9)],
        [round(u_scale * cos_y - v_scale * sin_y, 9), round(u_scale * sin_y + v_scale * cos_y, 9)],
        [round(-v_scale * sin_y, 9), round(v_scale * cos_y, 9)],
    ]

    return {
        "schema": "blackwing.hybrid-surface-uv-alignment/1",
        "width": w,
        "height": h,
        "yaw_deg": round(yaw, 9),
        "tex_scale": scale,
        "u_scale": round(u_scale, 9),
        "v_scale": round(v_scale, 9),
        "aspect_ratio": round(w / h, 9),
        "uv_rotation_deg": round(yaw, 9),
        "uv_matrix_2x2": [
            [round(cos_y, 9), round(-sin_y, 9)],
            [round(sin_y, 9), round(cos_y, 9)],
        ],
        "tangent_u": [round(cos_y, 9), round(sin_y, 9), 0.0],
        "bitangent_v": [round(-sin_y, 9), round(cos_y, 9), 0.0],
        "local_uv_corners": local_corners,
        "aligned_uv_corners": aligned_corners,
        "skew_corrected": True,
        "bo7_native_uv_verified": False,
    }


