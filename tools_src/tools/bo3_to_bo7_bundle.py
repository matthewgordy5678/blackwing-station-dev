#!/usr/bin/env python3
"""Assemble existing BO3-to-BO7 adapter outputs into a reviewable offline bundle.

This script only copies files into a new output directory. It does not run the
map converter, write into the live Kronos install, or convert BO3 models.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30


ROOT = Path(__file__).resolve().parents[1]
KRONOS = Path(bw_paths.kronos())
MAPS = ("blackwing", "mustafar", "harvest_feast")
OP_LABELS = {
    "ambr": "Chewbacca", "brie": "Emperor", "carv": "Luke Skywalker",
    "grey": "Leia Organa", "iris": "Ahsoka Tano", "maya": "Mace Windu",
    "mgnt": "Yoda", "prpl": "Han Solo", "rave": "Darth Maul",
    "scar": "Anakin Skywalker", "voss": "Obi-Wan Kenobi", "weav": "Darth Vader",
}


class BundleError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_bundle(path: Path) -> int:
    """Read-only verify manifest sizes/hashes in a bundle folder or ZIP."""
    path = path.expanduser().resolve()
    required = {"README.md", "INSTALL.md", "manifest.json"}
    missing: list[str] = []
    mismatched: list[str] = []
    invalid: list[str] = []

    def hash_stream(stream) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
        return size, digest.hexdigest()

    try:
        if path.is_dir():
            manifest_path = path / "manifest.json"
            missing.extend(name for name in required if not (path / name).is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

            def inspect(name: str):
                pure = PurePosixPath(name)
                if pure.is_absolute() or ".." in pure.parts:
                    invalid.append(name)
                    return None
                file_path = path.joinpath(*pure.parts)
                if not file_path.is_file():
                    missing.append(name)
                    return None
                with file_path.open("rb") as stream:
                    return hash_stream(stream)
        elif path.is_file():
            with ZipFile(path) as archive:
                names = set(archive.namelist())
                missing.extend(name for name in required if name not in names)
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))

                def inspect(name: str):
                    pure = PurePosixPath(name)
                    if pure.is_absolute() or ".." in pure.parts:
                        invalid.append(name)
                        return None
                    if name not in names:
                        missing.append(name)
                        return None
                    with archive.open(name) as stream:
                        return hash_stream(stream)
        else:
            print(f"ERROR: bundle path does not exist: {path}", file=sys.stderr)
            return 2

        rows = manifest.get("files")
        if not isinstance(rows, list):
            print("ERROR: manifest has no files list", file=sys.stderr)
            return 2
        seen: set[str] = set()
        for row in rows:
            name = row.get("path") if isinstance(row, dict) else None
            if not isinstance(name, str) or not name:
                invalid.append(str(name))
                continue
            if name in seen:
                invalid.append(name + " (duplicate manifest path)")
                continue
            seen.add(name)
            actual = inspect(name)
            if actual is not None and (actual[0] != row.get("bytes") or actual[1] != row.get("sha256")):
                mismatched.append(name)
    except (OSError, UnicodeError, json.JSONDecodeError, BadZipFile, KeyError) as exc:
        print(f"ERROR: could not read bundle: {exc}", file=sys.stderr)
        return 2

    print(f"Bundle: {path}")
    print(f"Payloads: {len(rows)}; missing: {len(missing)}; hash/size mismatches: {len(mismatched)}; unsafe/duplicate paths: {len(invalid)}")
    if missing:
        print("Missing: " + ", ".join(missing[:10]))
    if mismatched:
        print("Mismatched: " + ", ".join(mismatched[:10]))
    if invalid:
        print("Invalid: " + ", ".join(invalid[:10]))
    return 1 if missing or mismatched or invalid else 0


def copy_file(src: Path, dst: Path, files: list[dict], target: str, component: str, bundle_root: Path) -> None:
    if not src.is_file():
        raise BundleError(f"Missing {component} input: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    files.append({
        "path": dst.relative_to(bundle_root).as_posix(), "component": component, "source": str(src),
        "bytes": dst.stat().st_size, "sha256": sha256(dst),
        "suggested_game_path": target,
    })


def copy_tree(src: Path, dst: Path, files: list[dict], component: str, target_prefix: str, bundle_root: Path) -> None:
    if not src.is_dir():
        raise BundleError(f"Missing {component} directory: {src}")
    for item in sorted(src.rglob("*")):
        if item.is_file():
            rel = item.relative_to(src)
            copy_file(item, dst / rel, files, f"{target_prefix}/{rel.as_posix()}", component, bundle_root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="New destination directory; it must not already exist")
    parser.add_argument("--verify", type=Path, help="Read-only verify a bundle ZIP or extracted bundle directory")
    parser.add_argument("--map", dest="maps", action="append", choices=MAPS, help="Map overlay to include; repeat. Default: all three")
    parser.add_argument("--op", dest="ops", action="append", choices=sorted(OP_LABELS), help="Selectable operator portrait/voice pack to include; repeat")
    args = parser.parse_args()

    if args.verify:
        return verify_bundle(args.verify)
    if not args.out:
        parser.error("--out is required unless --verify is used")

    out = args.out.expanduser().resolve()
    if out.exists():
        raise BundleError(f"Output already exists; choose a new folder to avoid overwriting: {out}")
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "asset bundle output")
    except ImportError:
        pass
    maps = args.maps or list(MAPS)
    ops = args.ops or []
    files: list[dict] = []

    try:
        for key in maps:
            script = KRONOS / "mods" / "blackwing_rooms" / "scripts" / f"zm_blackwing_{key}.gsc"
            plan = ROOT / "data" / f"{key}_layer2_plan.json"
            preview = ROOT / f"{key}_layout.png"
            copy_file(script, out / "maps" / key / "scripts" / script.name, files,
                      f"mods/blackwing_rooms/scripts/{script.name}", "map overlay script", out)
            copy_file(plan, out / "maps" / key / "data" / plan.name, files,
                      f"blackwing_bo7_prototype/data/{plan.name}", "map layout plan", out)
            copy_file(preview, out / "maps" / key / "preview.png", files,
                      "review only", "map preview", out)

        weapon_map = ROOT / "data" / "weapons_map.json"
        weapon_review = ROOT / "data" / "weapons_review.md"
        weapon_gsc = ROOT / "staged" / "weapons" / "scripts" / "zm_blackwing_weapons.gsc"
        weapon_lua = ROOT / "staged" / "weapons" / "lua" / "blackwing_weapons_post.lua"
        copy_file(weapon_gsc, out / "weapons" / "scripts" / weapon_gsc.name, files,
                  f"mods/blackwing_menu/scripts/{weapon_gsc.name}", "weapon stand-in script", out)
        copy_file(weapon_lua, out / "weapons" / "lua" / weapon_lua.name, files,
                  f"mods/blackwing_menu/lua/{weapon_lua.name}", "weapon menu script", out)
        copy_file(weapon_map, out / "weapons" / "data" / weapon_map.name, files,
                  "review only", "weapon mapping data", out)
        copy_file(weapon_review, out / "weapons" / "data" / weapon_review.name, files,
                  "review only", "weapon mapping review", out)

        for op in ops:
            portrait_src = Path(bw_paths.portraits()) / "packs" / op
            copy_tree(portrait_src, out / "operators" / op / "portraits", files,
                      "operator portrait assets", "cod25/kronos/Assets/Images", out)
            voice_src = Path(bw_paths.voices()) / op
            copy_tree(voice_src, out / "operators" / op / "voice", files,
                      "operator voice pack (unverified in game)", f"Kronos voice pack for {op}", out)

        out.mkdir(parents=True, exist_ok=True)
        manifest = {
            "format": "bo3-to-bo7-review-bundle-v1",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "maps": maps,
            "operators": [{"code": op, "character": OP_LABELS[op]} for op in ops],
            "files": files,
            "limitations": [
                "Map content is a BO7-prop overlay on an existing map, not a native BO3 map port; no new navmesh is included.",
                "Weapon entries use BO7 stand-ins; BO3 weapon models are not loaded by this package.",
                "Portraits change operator images only; BO3 character bodies are reference-only and not converted.",
                "Voice aliases/packs require in-game verification before release.",
                "No files are installed into the live Kronos directory by this tool.",
            ],
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        readme = [
            "# BO3 to BO7 adapter bundle",
            "",
            "This is an offline staging bundle made from existing generated outputs. It does not install itself.",
            "See `INSTALL.md` for manual destinations and the one-at-a-time smoke-check sequence.",
            "Review `manifest.json` and the included map/weapon/operator files before copying anything into Kronos.",
            "",
            "## What's represented",
            "",
            "- Maps: scripted BO7-prop room overlays anchored to existing BO7 maps; collision/navmesh are not new BO3 geometry.",
            "- Weapons: BO7 weapon stand-ins with mapping/review files.",
            "- Operator portraits: selected BO7 portrait assets; these do not change the 3D body.",
            "- Operator voices: selected pack files; test in a private match before wider use.",
            "- BO3 `.xmodel_export` bodies, animations, and materials are not converted by this bundle.",
            "",
            "## Included selections",
            "",
            "Maps: " + (", ".join(maps) if maps else "none"),
            "Operators: " + (", ".join(f"{op} ({OP_LABELS[op]})" for op in ops) if ops else "none"),
            "",
            "Suggested sequence: inspect one map preview, compile/load one overlay, then test one operator portrait/voice at a time.",
        ]
        (out / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
        install = [
            "# Manual install and smoke check",
            "",
            "Close BO7 before copying assets. Keep a backup of any existing destination file. This bundle has no installer.",
            "Do one component at a time so a failure is easy to trace.",
            "",
            "## Map overlays",
            "",
            "Copy `maps/<key>/scripts/zm_blackwing_<key>.gsc` to `<your BO7 Kronos folder>/cod25/kronos/mods/blackwing_rooms/scripts/`.",
            "Keep the matching `data/*_layer2_plan.json` and `preview.png` for reference; they are not game assets.",
            "Load its documented host map, then enable only the floor preview with `bw_<key> 1` (key is blackwing, mustafar, or harvest_feast).",
            "Each overlay is a BO7 prop approximation on an existing map, not a standalone map. The playable layer has additional dependencies; see the prototype's `tools/BO3_TO_BO7.md` before enabling it.",
            "Host maps: Blackwing uses `zm_sat_ruby`; Mustafar uses `zm_sat_hornet`; Harvest Feast uses `zm_sat_firefly`.",
            "",
            "## Weapon scripts",
            "",
            "Copy `weapons/scripts/zm_blackwing_weapons.gsc` and `weapons/lua/blackwing_weapons_post.lua` into the matching `scripts/` and `lua/` folders of `mods/blackwing_menu/`.",
            "The mapping JSON and review Markdown are documentation. These are BO7 stand-ins, not imported BO3 weapon models.",
            "",
            "## Operator portraits",
            "",
            "Copy the PNG files directly inside `operators/<code>/portraits/` to `<your BO7 Kronos folder>/cod25/kronos/Assets/Images/`.",
            "Do not copy the optional `skins/` subfolder unless you intend to replace those skin icons too. Back up originals first.",
            "Portrait replacement changes the UI image only; it does not replace the operator's 3D body.",
            "",
            "## Operator voice packs",
            "",
            "For each selected operator, read `operators/<code>/voice/pack.json` and copy the folder named by its `folder` field (for example `bw_vo_luke/`) into `<your BO7 Kronos folder>/cod25/kronos/Assets/Audio/`.",
            "Do not copy `pack.json` itself into the Audio folder. Voice replacements are not verified in-game; test one operator and a few events before adding more.",
            "",
            "## Rollback and verification",
            "",
            "Restore backed-up files/folders if the game fails to load or assets are missing. Check `poi_reg.log` for script link errors and image/audio load errors.",
            "The manifest contains SHA-256 hashes for every bundled payload file. No BO3 character bodies or materials are converted by this bundle.",
            "Run `py -3.12 \"tools\\bo3_to_bo7_bundle.py\" --verify <bundle.zip-or-folder>` to verify every payload against its manifest without extracting or changing it.",
        ]
        (out / "INSTALL.md").write_text("\n".join(install) + "\n", encoding="utf-8")
    except Exception:
        # A failed copy should not leave a partial bundle that looks complete.
        if out.exists():
            shutil.rmtree(out)
        raise

    total = sum(record["bytes"] for record in files)
    print(f"Bundle created: {out}")
    print(f"Files: {len(files)}; payload: {total:,} bytes; maps: {', '.join(maps)}; operators: {', '.join(ops) or 'none'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BundleError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
