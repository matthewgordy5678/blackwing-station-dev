"""Create a non-installing test ZIP from the existing Blackwing Station/Mustafar menu mods.

The package contains the existing host-map menu route and artwork. It does not load
the converted BO3 maps, change installed files, or prove that BO7 displays the rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path


DEFAULT_MODS = ("blackwing_station", "mustafar_survival")
ALLOWED_ROOT_FILES = {"mod.json"}
ALLOWED_DIRS = {"scripts": {".gsc"}, "lua": {".lua"}, "images": {".png"}}
README = """# Blackwing Zombies menu test package

This is a staging package only. It is not installed into Kronos and BO7 was not launched.

## Host Map Mode

The included Station/Mustafar playlist scripts describe a host-map route through existing BO7 maps (`zm_sat_firefly` and `zm_sat_ruby`). This is separate from loading the converted BO3 room packages. The package preserves the existing mod scripts and card artwork. Actual Zombies menu visibility and launch behavior still need an in-game check.

## Original Map Mode

Blocked. This package does not load original BO3 geometry, models, materials, collision, or navigation. Do not mark the converted maps playable until a compatible native loader is demonstrated.

## Restart

Lua changes are read at game/mod startup. Restart BO7 after changing or enabling these Lua mods. No live reload or live menu update interface was verified.

Official BO7 files and menus are not included or edited. The custom rows are additive mod sources; this ZIP does not install them.
"""


class PackageError(ValueError):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _source_files(mod_root: Path):
    found = []
    for path in sorted(mod_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(mod_root)
        parts = rel.parts
        if rel.as_posix() in ALLOWED_ROOT_FILES:
            found.append((path, rel.as_posix()))
        elif len(parts) >= 2 and parts[0] in ALLOWED_DIRS and path.suffix.casefold() in ALLOWED_DIRS[parts[0]]:
            found.append((path, rel.as_posix()))
    if not any(rel == "mod.json" for _, rel in found):
        raise PackageError(f"Missing mod.json: {mod_root}")
    if not any(rel.startswith("lua/") for _, rel in found):
        raise PackageError(f"No supported Lua menu hook found: {mod_root}")
    if not any(rel.startswith("images/") and "card" in Path(rel).name.casefold() for _, rel in found):
        raise PackageError(f"Original map-card artwork is missing: {mod_root}")
    return found


def _inspect_mod(mod_id: str, mod_root: Path, files):
    try:
        metadata = json.loads((mod_root / "mod.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PackageError(f"Invalid mod.json in {mod_root}: {exc}") from exc
    lua_paths = [p for p, rel in files if rel.startswith("lua/")]
    map_names = set()
    titles, descriptions, images = set(), set(), set()
    for path in lua_paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        map_names.update(re.findall(r'local\s+MAP\s*=\s*["\']([^"\']+)', text))
        titles.update(re.findall(r'local\s+TITLE\s*=\s*["\']([^"\']+)', text))
        descriptions.update(re.findall(r'local\s+DESC\s*=\s*["\']([^"\']+)', text))
        images.update(re.findall(r'local\s+IMAGE\s*=\s*["\']([^"\']+)', text))
    artwork = [rel for _, rel in files if rel.startswith("images/") and "card" in Path(rel).name.casefold()]
    return {
        "mod_id": mod_id,
        "name": next(iter(titles), metadata.get("name", mod_id)),
        "description": next(iter(descriptions), metadata.get("description", "")),
        "package_description": metadata.get("description", ""),
        "host_map_mode": {
            "status": "source_present_unverified_in_game",
            "host_maps": sorted(map_names),
            "note": "Uses existing BO7 host-map/mod route; does not load converted BO3 map geometry.",
        },
        "menu_art_asset_name": next(iter(images), None),
        "session_options": {"solo": "present_in_existing_playlist_source_unverified", "private_coop": "not_verified"},
        "original_map_mode": {"status": "blocked_no_verified_native_loader", "playable": False},
        "restart_required": True,
        "artwork": artwork,
        "files": [{"path": rel, "bytes": p.stat().st_size, "sha256": _sha(p)} for p, rel in files],
    }


def build_package(mods_root: Path | str, output_zip: Path | str, mod_ids=DEFAULT_MODS):
    mods_root = Path(mods_root).resolve(strict=True)
    output_zip = Path(output_zip).resolve()
    mods_dir = mods_root / "mods" if (mods_root / "mods").is_dir() else mods_root
    kronos_mods = (mods_dir / "blackwing_station").parent.resolve()
    if output_zip == kronos_mods or kronos_mods in output_zip.parents:
        raise PackageError("Refusing to write the ZIP inside the live Kronos mods directory.")
    if output_zip.exists():
        raise FileExistsError(output_zip)
    inventories = {}
    before = {}
    for mod_id in mod_ids:
        if mod_id not in DEFAULT_MODS:
            raise PackageError(f"Unsupported test mod id: {mod_id}")
        root = mods_dir / mod_id
        if not root.is_dir():
            raise PackageError(f"Required menu mod not found: {root}")
        files = _source_files(root)
        inventories[mod_id] = (root, files)
        before.update({str(path): _sha(path) for path, _ in files})

    records = [_inspect_mod(mod_id, *inventories[mod_id]) for mod_id in mod_ids]
    manifest = {
        "schema": "blackwing_kronos_menu_test/1",
        "package_kind": "non_installing_menu_test_staging",
        "mods": records,
        "restart_required": True,
        "live_update_verified": False,
        "official_game_files_included": False,
        "official_game_files_modified": False,
        "bo7_menu_visibility_verified": False,
        "native_original_map_loading_verified": False,
        "host_map_mode": "existing BO7 host map route, source present but game behavior unverified",
        "original_map_mode": "blocked until a compatible native loading backend is verified",
    }

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(output_zip, "x", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("README.md", README)
            zf.writestr("blackwing_menu_test_manifest.json", json.dumps(manifest, indent=2))
            for mod_id, (root, files) in inventories.items():
                for path, rel in files:
                    zf.write(path, f"mods/{mod_id}/{rel}")
        with zipfile.ZipFile(output_zip) as zf:
            bad = zf.testzip()
            if bad:
                raise PackageError(f"ZIP integrity check failed: {bad}")
        after = {str(path): _sha(path) for _, files in inventories.values() for path, _ in files}
        if before != after:
            raise PackageError("Source mod files changed during packaging.")
        return {"output": str(output_zip), "mods": len(records),
                "files": sum(len(x["files"]) for x in records), "restart_required": True,
                "source_mods_unchanged": True, "official_game_files_modified": False,
                "menu_visibility_verified": False, "original_map_playable": False,
                "manifest": manifest}
    except Exception:
        output_zip.unlink(missing_ok=True)
        raise


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mods_root", type=Path, help="Kronos root or mods folder; read-only input")
    p.add_argument("output", type=Path, help="Staging ZIP outside the live mods directory")
    p.add_argument("--mods", nargs="+", choices=DEFAULT_MODS, default=list(DEFAULT_MODS))
    args = p.parse_args(argv)
    print(json.dumps(build_package(args.mods_root, args.output, args.mods), indent=2))


if __name__ == "__main__":
    main()
