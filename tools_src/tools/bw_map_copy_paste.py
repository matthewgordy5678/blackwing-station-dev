"""Copy a complete editable BO3 map project into the Blackwing Client workspace.

This is source-preserving offline conversion plus additive selector metadata. It
does not edit/install Kronos mods, change original BO3 files, or make a BO7 map
playable. Original Map Mode stays blocked until a native loader is verified.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import bw_batch_convert
import bw_compat

# Universal Script Catalog integration (Blocker 2)
try:
    import map_maker_core as M
    _MAP_MAKER_CORE_AVAILABLE = True
except ImportError:
    _MAP_MAKER_CORE_AVAILABLE = False
    M = None


class CopyPasteError(RuntimeError):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9_.-]+", "_", value.casefold()).strip("_.-") or "imported_map"


def _enrich_with_universal_catalog(registration: dict, map_name: str) -> dict:
    """Enrich registration with EE data from universal script catalog (Blocker 2)."""
    if not _MAP_MAKER_CORE_AVAILABLE:
        return registration
    
    try:
        # Get EE data from universal catalog
        ee_catalog = M.ee_get_catalog()
        
        # Add step types for this map
        step_types = M.ee_get_map_step_types(map_name)
        if step_types:
            registration["ee_step_types"] = step_types
        
        # Add wonder weapon if available
        ww = M.ee_get_wonder_weapon(map_name)
        if ww:
            registration["wonder_weapon"] = ww
        
        # Add boss if available
        boss = M.ee_get_boss(map_name)
        if boss:
            registration["boss"] = boss
        
        # Add catalog reference
        registration["universal_catalog_available"] = True
        registration["catalog_version"] = "885_functions_35_steps_4_ww_4_bosses"
        
    except Exception as e:
        registration["universal_catalog_error"] = str(e)
    
    return registration


def _menu_metadata(name: str, workspace: Path, mods_root: Path | None):
    """Reuse existing Station/Mustafar card art and description when present."""
    lower = name.casefold()
    candidates = []
    if "station" in lower or "blackwing" in lower:
        candidates.append("blackwing_station")
    if "mustafar" in lower:
        candidates.append("mustafar_survival")
    for mod_id in candidates:
        folder = (mods_root / mod_id) if mods_root else None
        if not folder or not folder.is_dir():
            continue
        manifest_path = folder / "mod.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            manifest = {}
        lua_dir = folder / "lua"
        lua_text = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                               for p in sorted(lua_dir.glob("*.lua"))) if lua_dir.is_dir() else ""
        desc = re.search(r'local\s+DESC\s*=\s*["\']([^"\']+)', lua_text)
        host = re.search(r'local\s+MAP\s*=\s*["\']([^"\']+)', lua_text)
        card = next((p for p in sorted((folder / "images").glob("*_card.png")) if p.is_file()), None) if (folder / "images").is_dir() else None
        artwork = None
        artwork_hash = None
        if card:
            target = workspace / "maps" / "artwork" / f"{_slug(name)}{card.suffix.lower()}"
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or _sha(target) != _sha(card):
                shutil.copy2(card, target)
            artwork, artwork_hash = str(target), _sha(target)
        return {
            "description": desc.group(1) if desc else str(manifest.get("description", "")),
            "artwork_path": artwork,
            "artwork_source": "existing Kronos mod original" if card else "missing",
            "artwork_sha256": artwork_hash,
            "host_map_mode": {
                "status": "source_present_unverified_in_game",
                "host_maps": [host.group(1)] if host else [],
                "note": "Existing route uses a BO7 host map; this does not load the converted BO3 world.",
            },
        }
    return {"description": f"Imported editable BO3 project: {name}.", "artwork_path": None,
            "artwork_source": "missing", "artwork_sha256": None,
            "host_map_mode": {"status": "not_configured", "host_maps": [],
                               "note": "No existing host-map route was found."}}


def _backup_state(state_path: Path):
    if not state_path.exists():
        return None
    backup_dir = state_path.parent.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = "client_state_before_map_import_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
    target = backup_dir / name
    shutil.copy2(state_path, target)
    if _sha(state_path) != _sha(target):
        target.unlink(missing_ok=True)
        raise CopyPasteError("Client workspace backup verification failed; catalog was not changed.")
    return target


def _write_catalog(state_path: Path, registration: dict):
    state_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
    except (OSError, ValueError) as exc:
        raise CopyPasteError(f"Could not read Client map catalog: {exc}") from exc
    if not isinstance(state, dict):
        raise CopyPasteError("Client map catalog must contain a JSON object.")
    maps = state.setdefault("maps", [])
    if not isinstance(maps, list):
        raise CopyPasteError("Client map catalog 'maps' member must be a list.")
    _backup_state(state_path)
    record = dict(registration)
    record.update({
        "package_manifest": registration["package_manifest"],
        "selectable": True,
        "session_options": {"solo": True, "private_coop": True},
        "preserves_official_maps": True,
        "in_game_menu_visible": False,
        "playable": False,
        "native_loading_verified": False,
        "original_map_mode": {"status": "blocked_no_verified_native_loader", "playable": False},
    })
    maps = [row for row in maps if row.get("id") != record["id"]]
    maps.append(record)
    state["maps"] = maps
    tmp = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, state_path)
    return record


def register_converted(source, workspace, output, report, project_meta, mods_root=None):
    """Write the staged catalog entry for an already-converted project.

    Shared by copy_project and the Cross-Game Copy & Paste quick path. Writes only
    inside ``workspace`` (never the game folder) and refuses a partial batch."""
    rows = report.get("maps", [])
    successful = [r for r in rows if r.get("status") in {"converted", "unchanged"}]
    failures = [r for r in rows if r.get("status") not in {"converted", "unchanged"}]
    if not successful or failures:
        raise CopyPasteError(f"Conversion did not complete cleanly ({len(successful)} succeeded, {len(failures)} failed/cancelled). Packages are retained; catalog was not changed.")
    registration = dict(report.get("selector_registration") or project_meta)
    registration.update({
        "id": project_meta["id"],
        "name": project_meta["name"],
        "world": project_meta["world"],
        "selector": project_meta["selector"],
        "menu_styles": project_meta["menu_styles"],
        "source_root": str(source),
        "package_manifest": str(output / "batch_manifest.json"),
        "package_path": str(output / "batch_manifest.json"),
        "package_count": len(successful),
        "host_map_mode": {"status": "not_configured", "host_maps": [],
                          "note": "Host Map Mode is distinct from original BO3 asset loading."},
        "status": "Offline BO3 project packages prepared; in-game registration is unverified.",
        "loading_status": "Offline package ready. Original Map Mode is blocked pending a verified native loader.",
        "restart_required": False,
    })
    if mods_root is None:
        kronos = Path(os.environ.get("BLACKWING_KRONOS_ROOT", r"C:\BO7 Kronos\cod25\kronos"))
        if (kronos / "cod25" / "kronos" / "mods").is_dir():
            kronos = kronos / "cod25" / "kronos"
        mods_root = kronos / "mods"
    menu = _menu_metadata(registration["name"], workspace, Path(mods_root).expanduser().resolve())
    registration.update(menu)
    # Enrich with universal script catalog (Blocker 2)
    map_name = project_meta.get("name", "")
    registration = _enrich_with_universal_catalog(registration, map_name)
    host = registration.get("host_map_mode", {})
    registration["launch_modes"] = {
        "host_map": {"available": bool(host.get("host_maps")), "host_map": (host.get("host_maps") or [None])[0],
                     "status": host.get("note") or host.get("status", "No host map route configured")},
        "original_map": {"available": False, "status": "Blocked until a compatible native BO7 loader is verified"},
    }
    state_path = workspace / "data" / "client_state.json"
    _write_catalog(state_path, registration)
    report["selector_registration"] = registration
    report["client_state_path"] = str(state_path)
    report["original_source_modified"] = False
    report["native_loading_verified"] = False
    return report


def copy_project(source_root: str | Path, client_workspace: str | Path,
                 dependency_roots=None, progress=None, cancel=None,
                 mods_root: str | Path | None = None):
    """Convert all map sources and register exactly one selector entry for the project."""
    source = Path(source_root).expanduser().resolve(strict=True)
    workspace = Path(client_workspace).expanduser().resolve()
    if not source.is_dir():
        raise CopyPasteError("Choose an editable BO3 project folder.")
    if source == workspace or source in workspace.parents or workspace in source.parents:
        raise CopyPasteError("Source project and Client workspace must be separate folders.")
    inventory = bw_compat.discover_project(source)
    maps = inventory.get("maps", [])
    if not maps:
        raise CopyPasteError("No editable BO3 .map files were found. Compiled archives are not converted as source maps.")
    roots_to_use = bw_compat.auto_asset_roots(source) if dependency_roots is None else dependency_roots
    roots = [Path(p).resolve(strict=True) for p in roots_to_use]
    project_meta = bw_compat.selector_registration(source, maps)
    output = workspace / "maps" / "converted" / _slug(project_meta["id"])
    output.mkdir(parents=True, exist_ok=True)
    report = bw_batch_convert.convert_project(source, output, cancel=cancel, progress=progress,
                                              dependency_roots=roots)
    return register_converted(source, workspace, output, report, project_meta, mods_root)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # copy command (original behavior)
    copy_parser = subparsers.add_parser("copy", help="Copy and convert BO3 project")
    copy_parser.add_argument("source", type=Path)
    copy_parser.add_argument("client_workspace", type=Path)
    copy_parser.add_argument("--asset-root", action="append", default=[])
    copy_parser.add_argument("--mods-root", type=Path)
    
    # enrich command - add EE data from universal catalog to existing registration
    enrich_parser = subparsers.add_parser("enrich", help="Enrich existing registration with universal script catalog EE data")
    enrich_parser.add_argument("map_name", type=str, help="Map name to enrich (e.g., 'nacht', 'kino', 'origins')")
    enrich_parser.add_argument("--workspace", type=Path, help="Client workspace path (default: env BLACKWING_WORKSPACE)")
    
    # list-catalog command - show available EE data
    catalog_parser = subparsers.add_parser("list-catalog", help="List universal script catalog contents")
    catalog_parser.add_argument("--step-types", action="store_true", help="List EE step types")
    catalog_parser.add_argument("--wonder-weapons", action="store_true", help="List wonder weapons")
    catalog_parser.add_argument("--bosses", action="store_true", help="List bosses")
    catalog_parser.add_argument("--maps", action="store_true", help="List maps in catalog")
    
    args = parser.parse_args(argv)
    
    if args.command == "copy":
        print(json.dumps(copy_project(args.source, args.client_workspace, args.asset_root or None,
                                      progress=lambda i, n, label: print(f"[{i}/{n}] {label}", flush=True),
                                      mods_root=args.mods_root), indent=2))
    elif args.command == "enrich":
        workspace = Path(args.workspace).expanduser().resolve() if args.workspace else Path(os.environ.get("BLACKWING_WORKSPACE", r"C:\Blackwing_Client\workspace")).expanduser().resolve()
        state_path = workspace / "data" / "client_state.json"
        if not state_path.is_file():
            print(f"Error: Client state not found at {state_path}", file=sys.stderr)
            sys.exit(1)
        state = json.loads(state_path.read_text(encoding="utf-8"))
        maps = state.get("maps", [])
        found = False
        for m in maps:
            if m.get("name", "").lower() == args.map_name.lower() or m.get("id", "").lower() == args.map_name.lower():
                enriched = _enrich_with_universal_catalog(m, m.get("name", ""))
                m.update(enriched)
                found = True
                break
        if not found:
            print(f"Error: Map '{args.map_name}' not found in client catalog", file=sys.stderr)
            sys.exit(1)
        tmp = state_path.with_suffix(state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, state_path)
        print(json.dumps(enriched, indent=2))
    elif args.command == "list-catalog":
        if not _MAP_MAKER_CORE_AVAILABLE:
            print("Error: map_maker_core not available", file=sys.stderr)
            sys.exit(1)
        catalog = M.ee_get_catalog()
        if args.step_types:
            print(json.dumps(M.ee_get_step_types(), indent=2))
        elif args.wonder_weapons:
            # Extract map names from step_types
            maps = set()
            for step in M.ee_get_step_types():
                for m in step.get("maps_used", []):
                    maps.add(m)
            print(json.dumps({k: M.ee_get_wonder_weapon(k) for k in sorted(maps)}, indent=2))
        elif args.bosses:
            maps = set()
            for step in M.ee_get_step_types():
                for m in step.get("maps_used", []):
                    maps.add(m)
            print(json.dumps({k: M.ee_get_boss(k) for k in sorted(maps)}, indent=2))
        elif args.maps:
            maps = set()
            for step in M.ee_get_step_types():
                for m in step.get("maps_used", []):
                    maps.add(m)
            print(json.dumps(sorted(maps), indent=2))
        else:
            print(json.dumps(catalog, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
