r"""texture_core.py - Blackwing Texture Tool engine (12-01, claude-texture-tool).

Owner 12-01: "a texture tool, because we spent a lot of time on that for BO3". One place for everything we kept doing by
hand: batch import (PNG / TGA / TIF / DDS / JPG / BMP), role detection from the owner's names, power-of-two resize per
target, normal maps (DX <-> GL green flip, renormalise, generate from height / colour), gloss / roughness / specular /
metal conversion, AO, channel packing per target, alpha handling, colour space, compression hints, AUTO-WRITTEN GDT
entries (BO3 image + material entries copied from the owner's working APE entries; WaW / BO1 Asset Manager materials),
batch rename to the owner's naming, checks, and output to a folder or the asset library.

NEVER overwrites an original during texture processing: output goes to a chosen folder or the asset library; mode
'replace' first copies every original into <folder>\_texture_tool_backup\<timestamp>\ and only then writes beside it.
The separate explicit BO7 Camo Pack installer is limited to the existing Kronos Assets\Camos folder, refuses while
BO7 is running, and writes a verified backup/restore receipt before replacing files. Nothing modifies kronos\mods,
protected game binaries, Radiant or the linker.

Reused (not copied):
  asset_hub_core      image reading (_open_image), Frostbite _NAM rebuild, pow2_image (resize), licences, library
                      manifest format, build_credits / rebuild_hash_list, safe_name, role suffix tables
  texture_pow2_mips   pow2_size (nearest / floor / ceil sizing), mip sizes
  normal_fidelity     decode_normals / encode_normals / resample_normals (renormalised normal resizing)
  material_scalars    gloss_from_ns (MTL Ns -> gloss) for "flat value" gloss maps
  bo3_gdt_textures    index() of the BO3 project's GDTs (duplicate-name check against what is already registered)
  bo3_map_checker     image_size / is_pow2 / gdt_names, and the HUD-material count (512 limit) for the budget estimate
  bo3_project_fixer   (claude-bo3-fixer, when present) its resize function is preferred over pow2_image

Owner's naming (learned from ~\Desktop\zm_battlefront_outbreak\...\texture_assets, 7,128 PNGs, read only):
  <name>_c colour (5,551)   <name>_n normal (524)   <name>_g gloss (23)   <name>_e emissive
  images are registered as  i_<name>_c / i_<name>_n / i_<name>_g  and the material is  <name>
  baseImage paths are       texture_assets\<map folder>\<file>.png
Lessons baked in (owner's docs\claude_notes): mipBase must stay "1/1" (10-17: a copied template shipped every map
picture at half size); the BO3 converter accepts 8192 but 186 8K floors (13.3 GB xpak) crashed the load (10.2 GB
loads), so 8K is "allowed, warn"; 512 HUD materials per map (Blackwing safe line ~451) - 2D/UI pictures count, so
new UI pictures should replace, not add.

CLI:
  py -3.12 tools\texture_core.py check  <files/folders...> [--target bo3]
  py -3.12 tools\texture_core.py process <files/folders...> --out DIR [--target bo3] [--prefix zm_x_] [--max 2048]
            [--gdt-name my_textures] [--asset-folder zm_mymap] [--generate-normal] [--normal-in auto|gl|dx]
  py -3.12 tools\texture_core.py budget [<bo3 project>]
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import asset_hub_core as HUB  # noqa: E402
import texture_pow2_mips as TPM  # noqa: E402
import normal_fidelity as NF  # noqa: E402

APP = "Blackwing Texture Tool"
TEMPLATE_FILE = os.path.join(ROOT, "data", "texture_tool", "bo3_material_template.gdt")
IMAGE_EXT = (".png", ".tga", ".tif", ".tiff", ".dds", ".jpg", ".jpeg", ".bmp")
BACKUP_DIR = "_texture_tool_backup"
KRONOS_CAMO_EXTENSIONS = (".png", ".dds", ".tga")
CAMO_PACK_MANIFEST = "camo_pack_manifest.json"
CAMO_INSTALL_RECEIPT = "camo_install_receipt.json"


class TextureError(Exception):
    pass


def _log_default(msg):
    print(msg)


# ------------------------------------------------------------------------------------------------ targets
def _oldcod_limits(game):
    """WaW / BO1 limits live in data\\<game>_export\\model_map.json (written for the map port); read, never copied."""
    try:
        with open(os.path.join(ROOT, "data", "%s_export" % game, "model_map.json"), encoding="utf-8") as fh:
            return json.load(fh).get("limits", {})
    except (OSError, ValueError):
        return {}


def _targets():
    waw, bo1 = _oldcod_limits("waw"), _oldcod_limits("bo1")
    return {
        # BO3: converter accepts 8192 (owner trial 10-17); 4096 = our normal max, 2048 = recommended (VRAM, xpak size)
        "bo3": {"label": "Black Ops III (APE / linker)", "hard": 8192, "max": 4096, "recommended": 2048,
                "ext": ".png", "gdt": "ape", "normal_out": "gl", "packing": "separate",
                "texture_dir": "texture_assets\\{folder}",
                "note": "PNG; one image entry per map (_c sRGB3chAlpha, _n Normal, _g/_o Linear1ch, _s sRGB3ch)."},
        # T4 / T5: 2048 per side + power of two (data\waw_export\model_map.json, community-documented); 1024 is what
        # the stock world textures mostly use, so it is the recommended size.
        "waw": {"label": "World at War (Asset Manager)", "hard": int(waw.get("max_texture_side", 2048)),
                "max": int(waw.get("max_texture_side", 2048)), "recommended": 1024, "ext": ".tga", "gdt": "assman",
                "normal_out": "gl", "packing": "spec_rgb_gloss_a", "texture_dir": "texture_assets\\{folder}",
                "pow2": bool(waw.get("texture_power_of_two", True)),
                "note": "TGA; materials name the files directly; specular RGB + gloss in the spec alpha."},
        "bo1": {"label": "Black Ops 1 (Asset Manager)", "hard": int(bo1.get("max_texture_side", 2048)),
                "max": int(bo1.get("max_texture_side", 2048)), "recommended": 1024, "ext": ".tga", "gdt": "assman",
                "normal_out": "gl", "packing": "spec_rgb_gloss_a", "texture_dir": "texture_assets\\{folder}",
                "pow2": bool(bo1.get("texture_power_of_two", True)),
                "note": "TGA; materials name the files directly; specular RGB + gloss in the spec alpha."},
        "cod4": {"label": "Call of Duty 4 (IW3 Asset Manager)", "hard": 2048, "max": 2048, "recommended": 1024,
                 "ext": ".tga", "gdt": "assman", "normal_out": "gl", "packing": "spec_rgb_gloss_a",
                 "texture_dir": "texture_assets\\{folder}", "pow2": True,
                 "note": "TGA; IW3 Asset Manager material entries (UNVERIFIED: CoD4 Mod Tools not installed)."},
        "cod2": {"label": "Call of Duty 2 (IW2 Asset Manager)", "hard": 2048, "max": 1024, "recommended": 512,
                 "ext": ".tga", "gdt": "assman", "normal_out": "gl", "packing": "spec_rgb_gloss_a",
                 "texture_dir": "texture_assets\\{folder}", "pow2": True,
                 "note": "TGA; IW2 Asset Manager material entries, 512-1024 recommended (UNVERIFIED)."},
        # BO7 through Kronos: 2D UI image replacement by name only (no models, materials or world textures)
        "bo7": {"label": "BO7 (2D UI images only - Kronos image replacement)", "hard": 4096, "max": 2048,
                "recommended": 1024, "ext": ".png", "gdt": None, "normal_out": None, "packing": "ui",
                "texture_dir": "", "pow2": False,
                "note": "2D UI pictures only (HUD icons, menu art): PNG RGBA, replaced by name. World textures, "
                        "normal / gloss maps and materials cannot load in BO7 yet."},
    }


TARGETS = _targets()


def find_bo7_assets(query, kind="image", map_name=None, index_path=None, limit=40):
    """Search a local GrayWolf BO7 index without implying runtime replacement support.

    `bo7_zone_db` reports which indexed zone files contain a name. Presence in an
    index is not proof that a zone is loaded in a match, and it is not proof that
    Kronos can replace a world material. This helper deliberately returns
    read-only evidence labels with each hit.
    """
    from bo7_zone_db import ZoneDB

    if kind not in {"image", "material", "model", "anim"}:
        raise ValueError("kind must be image, material, model, or anim")
    if limit < 1 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    db = ZoneDB(index_path) if index_path else ZoneDB()
    hits = db.find(str(query or ""), kind=kind, on_map=map_name, limit=limit)
    rows = []
    for asset_type, name, zones in hits:
        rows.append({
            "asset_type": asset_type,
            "name": name,
            "zone_files": list(zones),
            "index_membership": "present",
            "runtime_loaded_verified": False,
            "custom_asset_registration": False,
            "world_texture_replacement_verified": False,
        })
    return {
        "schema": "blackwing_bo7_asset_name_search/1",
        "query": str(query or ""),
        "kind": kind,
        "map_filter": map_name,
        "index_path": str(db.path),
        "matches": rows,
        "note": "GrayWolf index membership only; it does not prove in-match loading or support for custom world texture replacement.",
    }


class CamoPackageError(TextureError):
    """Invalid camo pack or unsafe/unavailable installation target."""


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _camo_preview_info(path):
    try:
        from PIL import Image
        with Image.open(path) as image:
            size = list(image.size)
            mode = image.mode
            image.verify()
        return {"preview_available": True, "image_size": size, "image_mode": mode,
                "decode_status": "readable_by_pillow"}
    except Exception as exc:  # DDS decoders vary; keep bytes but disclose preview limits.
        return {"preview_available": False, "image_size": None, "image_mode": None,
                "decode_status": "not_previewable_by_current_image_stack", "decode_note": str(exc)[:240]}


def prepare_camo_package(files, output_dir, display_name="Blackwing Camo Pack"):
    """Copy supported image files into a checksummed, non-installed Kronos Camos pack.

    The local Kronos profile documents the Camos category and PNG/DDS/TGA
    extensions. A file pack does not establish that a particular camo name or
    weapon slot is consumed in a live match.
    """
    from pathlib import Path

    sources = [Path(p).expanduser().resolve(strict=True) for p in files]
    if not sources:
        raise CamoPackageError("Choose at least one camo image.")
    names = {}
    for source in sources:
        if not source.is_file():
            raise CamoPackageError(f"Camo source is not a file: {source}")
        if source.suffix.lower() not in KRONOS_CAMO_EXTENSIONS:
            raise CamoPackageError(f"Unsupported Kronos Camos extension: {source.name}")
        key = source.name.casefold()
        if key in names:
            raise CamoPackageError(f"Camo filename conflict: {names[key].name} and {source.name} have the same case-insensitive name.")
        names[key] = source
        if source.stat().st_size == 0:
            raise CamoPackageError(f"Empty camo image: {source.name}")

    out = Path(output_dir).expanduser().resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise CamoPackageError(f"Output folder must be new or empty; refusing to overwrite: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}.camo_stage_", dir=str(out.parent)))
    try:
        asset_dir = stage / "Camos"
        asset_dir.mkdir()
        records = []
        for source in sources:
            target = asset_dir / source.name
            shutil.copy2(source, target)
            source_hash = _sha256_file(source)
            if _sha256_file(target) != source_hash:
                raise CamoPackageError(f"Copied camo failed SHA-256 verification: {source.name}")
            records.append({
                "name": source.stem,
                "file": f"Camos/{source.name}",
                "extension": source.suffix.lower(),
                "bytes": source.stat().st_size,
                "sha256": source_hash,
                **_camo_preview_info(source),
            })
        manifest = {
            "schema": "blackwing_kronos_camo_pack/1",
            "display_name": str(display_name).strip() or "Blackwing Camo Pack",
            "target": "bo7",
            "asset_category": "Camos",
            "accepted_extensions": list(KRONOS_CAMO_EXTENSIONS),
            "package_prepared": True,
            "installed": False,
            "verified_in_game": False,
            "scope": "Kronos Camos image assets; weapon/slot application must be confirmed in-game; character and environment use are unverified.",
            "capability_evidence": {
                "folder_and_extensions": "Local Kronos capability profile lists Assets/Camos and PNG/DDS/TGA.",
                "live_camo_application": "not_verified_in_game",
                "custom_model_or_world_material_support": False,
            },
            "assets": records,
            "install_plan": {
                "destination_relative_to_kronos": "Assets/Camos",
                "requires_existing_destination_folder": True,
                "requires_game_closed": True,
                "backs_up_conflicting_files_before_replace": True,
                "restores_only_if_installed_hash_is_unchanged": True,
                "installation_status": "not_run",
            },
        }
        (stage / CAMO_PACK_MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (stage / "README.txt").write_text(
            "Blackwing Camo Pack (prepared only)\n"
            "\n"
            "Contents use the locally documented Kronos Assets/Camos extensions (PNG, DDS, TGA).\n"
            "This package has not been installed or verified in-game. The file category does not prove\n"
            "that a specific weapon camo slot consumes these names. Character/environment application\n"
            "is unverified. No BO7 model, material, or map loading is provided by this pack.\n",
            encoding="utf-8")
        if out.exists():
            out.rmdir()
        os.replace(stage, out)
        return validate_camo_package(out)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def validate_camo_package(package_dir):
    """Validate manifest, allowed extensions, package file set and hashes."""
    from pathlib import Path, PurePosixPath

    root = Path(package_dir).expanduser().resolve(strict=True)
    manifest_path = root / CAMO_PACK_MANIFEST
    if not manifest_path.is_file():
        raise CamoPackageError(f"Missing {CAMO_PACK_MANIFEST}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise CamoPackageError(f"Invalid camo pack manifest: {exc}") from exc
    if manifest.get("schema") != "blackwing_kronos_camo_pack/1" or manifest.get("asset_category") != "Camos":
        raise CamoPackageError("Unsupported camo pack schema or category.")
    rows = manifest.get("assets")
    if not isinstance(rows, list) or not rows:
        raise CamoPackageError("Camo pack manifest has no assets.")
    names, listed = set(), set()
    verified = []
    for row in rows:
        rel = PurePosixPath(str(row.get("file", "")))
        if len(rel.parts) != 2 or rel.parts[0] != "Camos" or ".." in rel.parts or rel.is_absolute():
            raise CamoPackageError(f"Unsafe camo package path: {row.get('file')}")
        name = rel.name
        if name.casefold() in names:
            raise CamoPackageError(f"Duplicate camo filename in manifest: {name}")
        names.add(name.casefold())
        if Path(name).suffix.lower() not in KRONOS_CAMO_EXTENSIONS:
            raise CamoPackageError(f"Unsupported camo extension in manifest: {name}")
        asset_path = (root / Path(*rel.parts)).resolve()
        try:
            asset_path.relative_to(root)
        except ValueError as exc:
            raise CamoPackageError(f"Camo package path escapes its root: {name}") from exc
        if not asset_path.is_file():
            raise CamoPackageError(f"Camo package file missing: {name}")
        actual_hash = _sha256_file(asset_path)
        if actual_hash != row.get("sha256") or asset_path.stat().st_size != row.get("bytes"):
            raise CamoPackageError(f"Camo package integrity mismatch: {name}")
        listed.add(asset_path.relative_to(root).as_posix())
        verified.append({"file": name, "sha256": actual_hash, "bytes": asset_path.stat().st_size,
                         "preview_available": bool(row.get("preview_available", False)),
                         "image_size": row.get("image_size"), "image_mode": row.get("image_mode"),
                         "decode_status": row.get("decode_status", "not_reported")})
    actual_files = {p.relative_to(root).as_posix() for p in (root / "Camos").rglob("*") if p.is_file()}
    if actual_files != listed:
        raise CamoPackageError("Camo directory has unlisted or missing files; refusing package validation.")
    return {
        "schema": "blackwing_kronos_camo_validation/1",
        "package_dir": str(root),
        "valid": True,
        "asset_count": len(verified),
        "assets": verified,
        "package_prepared": True,
        "installed": bool(manifest.get("installed", False)),
        "verified_in_game": bool(manifest.get("verified_in_game", False)),
        "runtime_scope": "camo category only; in-game slot application remains unverified",
    }


def plan_camo_install(package_dir, kronos_root):
    """Read-only conflict plan. It never creates the Kronos asset folder."""
    from pathlib import Path

    validation = validate_camo_package(package_dir)
    manifest = json.loads((Path(package_dir) / CAMO_PACK_MANIFEST).read_text(encoding="utf-8-sig"))
    root = Path(kronos_root).expanduser().resolve()
    target = root / "Assets" / "Camos"
    rows, conflicts = [], []
    for row in manifest["assets"]:
        file_path = target / Path(row["file"]).name
        if not target.is_dir():
            status = "target_folder_missing"
        elif not file_path.exists():
            status = "new_file"
        elif _sha256_file(file_path) == row["sha256"]:
            status = "already_identical"
        else:
            status = "same_name_different_content"
            conflicts.append(str(file_path))
        rows.append({"file": row["file"], "destination": str(file_path), "status": status})
    return {
        "schema": "blackwing_kronos_camo_install_plan/1",
        "package_valid": validation["valid"],
        "kronos_root": str(root),
        "destination": str(target),
        "destination_exists": target.is_dir(),
        "install_possible": target.is_dir(),
        "requires_bo7_closed": True,
        "conflicts": conflicts,
        "files": rows,
        "will_create_destination": False,
        "verified_in_game": False,
    }


def _bo7_is_running():
    """Fail-closed Windows process check for file install/restore operations."""
    if os.name != "nt":
        raise CamoPackageError("Camo install/restore is supported only on Windows; no files changed.")
    try:
        result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], check=True, capture_output=True,
                                text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        names = {row[0].casefold() for row in csv.reader(io.StringIO(result.stdout)) if row}
    except Exception as exc:  # fail closed if we cannot determine whether the game is running
        raise CamoPackageError(f"Could not confirm BO7 is closed; no files changed: {exc}") from exc
    return bool(names & {"cod.exe", "bo7.exe", "blackops7.exe", "blackops7-win64-shipping.exe"})


def install_camo_package(package_dir, kronos_root, game_running_check=None):
    """Install verified Camos files with backup and receipt; caller must confirm in the GUI."""
    from pathlib import Path

    validation = validate_camo_package(package_dir)
    plan = plan_camo_install(package_dir, kronos_root)
    if not plan["install_possible"]:
        raise CamoPackageError(f"Kronos Assets/Camos must already exist; refused to create unsupported destination: {plan['destination']}")
    running = (game_running_check or _bo7_is_running)()
    if running:
        raise CamoPackageError("BO7 is running; close it before installing or restoring camos. No files changed.")
    root = Path(kronos_root).expanduser().resolve()
    target = root / "Assets" / "Camos"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_dir = root / "BlackwingBackups" / "Camos" / stamp
    backup_dir.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((Path(package_dir) / CAMO_PACK_MANIFEST).read_text(encoding="utf-8-sig"))
    receipt_rows = []
    try:
        for row in manifest["assets"]:
            name = Path(row["file"]).name
            src = Path(package_dir) / "Camos" / name
            dst = target / name
            old_exists = dst.is_file()
            old_hash = _sha256_file(dst) if old_exists else None
            if old_exists and old_hash == row["sha256"]:
                receipt_rows.append({"name": name, "status": "already_identical", "installed_sha256": row["sha256"],
                                     "previous_exists": True, "previous_sha256": old_hash, "backup_file": None})
                continue
            backup_name = f"original_{len(receipt_rows):04d}_{name}" if old_exists else None
            backup_path = backup_dir / backup_name if backup_name else None
            if backup_path:
                shutil.copy2(dst, backup_path)
                if _sha256_file(backup_path) != old_hash:
                    raise CamoPackageError(f"Original camo backup failed SHA-256 verification: {name}")
            temp_dest = dst.with_name(dst.name + ".blackwing_installing")
            shutil.copy2(src, temp_dest)
            if _sha256_file(temp_dest) != row["sha256"]:
                temp_dest.unlink(missing_ok=True)
                raise CamoPackageError(f"Installed copy failed SHA-256 verification: {name}")
            os.replace(temp_dest, dst)
            receipt_rows.append({"name": name, "status": "replaced" if old_exists else "installed",
                                 "installed_sha256": row["sha256"], "previous_exists": old_exists,
                                 "previous_sha256": old_hash,
                                 "backup_file": backup_name})
        receipt = {
            "schema": "blackwing_kronos_camo_install_receipt/1",
            "installed_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "kronos_root": str(root),
            "destination": str(target),
            "backup_dir": str(backup_dir),
            "package_dir": str(Path(package_dir).resolve()),
            "package_valid": validation["valid"],
            "installed": True,
            "verified_in_game": False,
            "files": receipt_rows,
        }
        receipt_path = backup_dir / CAMO_INSTALL_RECEIPT
        receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        receipt["receipt_path"] = str(receipt_path)
        return receipt
    except Exception:
        # Best-effort rollback of files from this transaction before returning failure.
        for row in reversed(receipt_rows):
            if row["status"] == "already_identical":
                continue
            dst = target / row["name"]
            backup_path = backup_dir / row["backup_file"] if row.get("backup_file") else None
            if backup_path and backup_path.is_file():
                shutil.copy2(backup_path, dst)
            elif not row.get("previous_exists"):
                dst.unlink(missing_ok=True)
        raise


def restore_camo_install(receipt_path, game_running_check=None):
    """Restore previous Camos bytes only when current files still match the installed hashes."""
    from pathlib import Path

    receipt_path = Path(receipt_path).expanduser().resolve(strict=True)
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise CamoPackageError(f"Could not read camo install receipt: {exc}") from exc
    if receipt.get("schema") != "blackwing_kronos_camo_install_receipt/1":
        raise CamoPackageError("Unsupported camo install receipt.")
    root = Path(receipt.get("kronos_root", "")).resolve(strict=True)
    target = (root / "Assets" / "Camos").resolve(strict=True)
    if Path(receipt.get("destination", "")).resolve() != target or not target.is_dir():
        raise CamoPackageError("Receipt destination does not match the existing Kronos Assets/Camos folder.")
    if (game_running_check or _bo7_is_running)():
        raise CamoPackageError("BO7 is running; close it before restoring camos. No files changed.")
    backup_dir = Path(receipt.get("backup_dir", "")).resolve(strict=True)
    if backup_dir == root or root not in backup_dir.parents:
        raise CamoPackageError("Receipt backup directory is outside the Kronos root; refusing restore.")
    restored, conflicts = [], []
    for row in receipt.get("files", []):
        if row.get("status") == "already_identical":
            restored.append({"name": row["name"], "status": "unchanged"})
            continue
        name = Path(row.get("name", "")).name
        if not name or name != row.get("name"):
            raise CamoPackageError("Receipt contains an unsafe filename.")
        current = target / name
        if not current.is_file() or _sha256_file(current) != row.get("installed_sha256"):
            conflicts.append(name)
            continue
        backup_name = row.get("backup_file")
        if row.get("previous_exists"):
            if not backup_name:
                raise CamoPackageError(f"Receipt has no backup path for replaced camo: {name}")
            backup_file = (backup_dir / Path(backup_name or "")).resolve(strict=True)
            try:
                backup_file.relative_to(backup_dir)
            except ValueError as exc:
                raise CamoPackageError("Receipt backup path escapes backup folder.") from exc
            if _sha256_file(backup_file) != row.get("previous_sha256"):
                raise CamoPackageError(f"Original backup hash mismatch: {name}")
            temp = current.with_name(current.name + ".blackwing_restoring")
            shutil.copy2(backup_file, temp)
            os.replace(temp, current)
            restored.append({"name": name, "status": "original_restored"})
        else:
            current.unlink()
            restored.append({"name": name, "status": "new_file_removed"})
    report = {
        "schema": "blackwing_kronos_camo_restore_report/1",
        "receipt_path": str(receipt_path),
        "restored": restored,
        "conflicts_left_untouched": conflicts,
        "complete": not conflicts,
        "verified_in_game": False,
    }
    report_path = backup_dir / f"camo_restore_report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(report_path)
    return report

# ------------------------------------------------------------------------------------------------ roles
# role -> (owner's suffix, BO3 semantic, coreSemantic, colour space, material key)
ROLES = {
    "colour": ("_c", "diffuseMap", "sRGB3chAlpha", "srgb", "colorMap"),
    "normal": ("_n", "normalMap", "Normal", "linear", "normalMap"),
    "gloss": ("_g", "glossMap", "Linear1ch", "linear", "cosinePowerMap"),
    "specular": ("_s", "specularMap", "sRGB3ch", "srgb", "specColorMap"),
    "ao": ("_o", "occlusionMap", "Linear1ch", "linear", "occMap"),
    "emissive": ("_e", "diffuseMap", "sRGB3chAlpha", "srgb", "colorMap00"),
    "ui": ("", "2d", "Linear4ch", "srgb", "colorMap"),
    # inputs only: converted into the roles above
    "roughness": ("_r", None, None, "linear", None),
    "metal": ("_m", None, None, "linear", None),
    "height": ("_h", None, None, "linear", None),
    "opacity": ("_a", None, None, "linear", None),
}
OUTPUT_ROLES = ("colour", "normal", "gloss", "specular", "ao", "emissive", "ui")

# suffix -> role, longest first wins (owner's single letters + common exporter names)
_SUFFIXES = {
    "colour": HUB.COLOUR_SUFFIX + ("_c", "_cs", "_col", "_base", "_basecolour"),
    "normal": HUB.NORMAL_SUFFIX + ("_n", "_nam", "_normalmap", "_nrml"),
    "gloss": ("_g", "_gloss", "_glossiness", "_gls", "_smoothness", "_smooth"),
    "roughness": ("_r", "_rough", "_roughness", "_rgh"),
    "specular": ("_s", "_spec", "_specular", "_sp", "_specularity"),
    "metal": ("_m", "_metal", "_metallic", "_metalness", "_mtl"),
    "ao": ("_o", "_ao", "_occ", "_occlusion", "_ambientocclusion", "_cavity"),
    "height": ("_h", "_height", "_disp", "_displacement", "_bump", "_heightmap"),
    "emissive": ("_e", "_emissive", "_emit", "_emission", "_glow", "_illum", "_selfillum"),
    "opacity": ("_a", "_alpha", "_opacity", "_mask", "_cutout", "_transparency"),
    "ui": ("_ui", "_hud", "_icon", "_menu"),
}
_SUFFIX_LIST = sorted(((s, r) for r, ss in _SUFFIXES.items() for s in ss), key=lambda x: -len(x[0]))
_TRAIL = re.compile(r"(_\d+k|_\d{3,4}|_\d+)$")    # _2k, _4096, _01 after the role suffix

COMPRESSION = {"colour": "compressed no alpha", "colour_alpha": "compressed", "normal": "compressed",
               "gloss": "compressed", "specular": "compressed", "ao": "compressed", "emissive": "compressed no alpha",
               "ui": "compressed"}
COMPRESSION_HINT = {"compressed no alpha": "BC1 / DXT1 (opaque colour)", "compressed": "BC3 / BC5 / BC4 (alpha, "
                    "normal or one-channel)", "compressed high color": "BC7 (high-colour, 2x memory)",
                    "uncompressed": "RGBA8 (4x memory: only for tiny UI pictures that band)"}

BO3_SURFACES = ("<none>", "asphalt", "brick", "carpet", "ceramic", "cloth", "concrete", "dirt", "flesh", "foliage",
                "glass", "grass", "gravel", "ice", "metal", "mud", "paper", "plaster", "plastic", "rock", "rubber",
                "sand", "snow", "water", "wood", "cushion", "fruit", "paintedmetal", "tallgrass", "bark", "metalthin",
                "metalhollow", "metalcatwalk", "metalcar", "glasscar", "glassbulletproof", "watershallow", "bodyarmor")
BO3_USAGE = ("<not in editor>", "tools", "clip", "door", "floor", "ceiling", "roof", "interior wall", "interior trim",
             "exterior wall", "exterior trim", "window", "decal", "foliage", "terrain", "water", "sky", "background")
BO3_MATERIAL_TYPES = ("auto", "lit", "lit_plus", "lit_advanced_fullspec", "lit_alphatest", "lit_transparent",
                      "lit_emissive", "lit_nocull", "2d_blend")
WAW_MATERIAL_TYPES = ("auto", "world phong", "model phong", "world unlit", "model unlit", "2d")
_CATEGORY = {"lit_plus": "Geometry Plus", "lit_advanced_fullspec": "Geometry Advanced", "2d_blend": "2d"}
# words in a name -> a surface type guess (bullet impacts)
_SURFACE_WORDS = [("metal", "metal"), ("steel", "metal"), ("iron", "metal"), ("pipe", "metal"), ("floor_plate", "metal"),
                  ("wood", "wood"), ("plank", "wood"), ("crate", "wood"), ("concrete", "concrete"), ("cement", "concrete"),
                  ("brick", "brick"), ("rock", "rock"), ("stone", "rock"), ("lava", "rock"), ("glass", "glass"),
                  ("window", "glass"), ("cloth", "cloth"), ("fabric", "cloth"), ("carpet", "carpet"), ("dirt", "dirt"),
                  ("mud", "mud"), ("sand", "sand"), ("snow", "snow"), ("ice", "ice"), ("grass", "grass"),
                  ("leaf", "foliage"), ("foliage", "foliage"), ("plaster", "plaster"), ("tile", "ceramic"),
                  ("paper", "paper"), ("rubber", "rubber"), ("tyre", "rubber"), ("tire", "rubber"), ("water", "water"),
                  ("plastic", "plastic"), ("skin", "flesh"), ("flesh", "flesh"), ("body", "plastic")]


def split_role(stem):
    """'zm_floor_rough_2k' -> ('zm_floor', 'roughness'). Unknown -> (stem, None)."""
    s = stem.lower()
    tag = re.search(r"[_\-]?(directx|opengl|dx|gl)$", s)       # rock_normal_dx / rock_nor_gl: convention tag
    if tag and tag.start() > 0:
        base, role = split_role(stem[:tag.start()])
        if role == "normal":
            return base, role
    trail = _TRAIL.search(s)
    core = s[:trail.start()] if trail and any(s[:trail.start()].endswith(x) for x, _ in _SUFFIX_LIST) else s
    for suf, role in _SUFFIX_LIST:
        if core.endswith(suf) and len(core) > len(suf):
            return stem[:len(core) - len(suf)], role
    for word, role in (("normal", "normal"), ("albedo", "colour"), ("diffuse", "colour"), ("basecolor", "colour"),
                       ("roughness", "roughness"), ("gloss", "gloss"), ("metallic", "metal"), ("occlusion", "ao"),
                       ("height", "height"), ("emissive", "emissive"), ("opacity", "opacity")):
        if word in s:
            return re.sub(r"[_\- ]*" + word + r"[a-z]*", "", stem, flags=re.I) or stem, role
    return stem, None


def guess_surface(name):
    n = name.lower()
    for word, surf in _SURFACE_WORDS:
        if word in n:
            return surf
    return "plastic"   # the stock default (6,240 of 6,654 stock 'lit' materials)


def owner_name(base, prefix=""):
    """Owner's naming: lower case, [a-z0-9_], optional map prefix (zm_mus_), no role suffix."""
    n = HUB.safe_name(base).lower().strip("_")
    n = re.sub(r"_+", "_", n)
    if n.startswith("i_"):
        n = n[2:]
    p = HUB.safe_name(prefix).lower() if prefix else ""
    if p and not p.endswith("_"):
        p += "_"
    if p and not n.startswith(p):
        n = p + n
    return n or "texture"


# ------------------------------------------------------------------------------------------------ scanning / sets
def scan(paths, depth=4):
    """-> sorted list of image files under the given files / folders (backup folders skipped)."""
    out = []
    for p in paths if isinstance(paths, (list, tuple)) else [paths]:
        p = os.path.abspath(p)
        if os.path.isfile(p) and p.lower().endswith(IMAGE_EXT):
            out.append(p)
        elif os.path.isdir(p):
            base = p.rstrip("\\/").count(os.sep)
            for dp, dns, fns in os.walk(p):
                dns[:] = [d for d in dns if not d.startswith((".", "_texture_tool")) and d != "__pycache__"]
                if dp.count(os.sep) - base >= depth:
                    dns[:] = []
                out += [os.path.join(dp, f) for f in fns if f.lower().endswith(IMAGE_EXT)]
    return sorted(set(out), key=lambda x: x.lower())


def group_sets(files, roles=None):
    """files -> {base: {"name": base, "maps": {role: path}, "unknown": [paths]}}. roles: {path: role} overrides."""
    roles = roles or {}
    sets = {}
    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0]
        base, role = split_role(stem)
        role = roles.get(f, role)
        key = base.lower()
        s = sets.setdefault(key, {"name": base, "maps": {}, "unknown": [], "extra": []})
        if role is None:
            if "colour" not in s["maps"]:
                s["maps"]["colour"] = f          # a bare name is the colour map (how most packs ship)
            else:
                s["unknown"].append(f)
        elif role in s["maps"]:
            s["extra"].append(f)                 # a second normal for the same base: reported as duplicate
        else:
            s["maps"][role] = f
    return sets


# ------------------------------------------------------------------------------------------------ image helpers
def load(path):
    """PIL image (DDS / TGA / TIF / JPG via Pillow through asset_hub_core). Frostbite _NAM rebuilt to a normal."""
    try:
        im = HUB._open_image(path)
    except Exception as e:  # noqa: BLE001
        raise TextureError("cannot read %s (%s): re-save it as PNG / TGA" % (os.path.basename(path), e))
    if im.mode in ("I;16", "I;16B", "I", "F"):
        a = np.asarray(im, dtype=np.float64)
        a = a / max(1.0, float(a.max()))
        from PIL import Image
        im = Image.fromarray((a * 255 + 0.5).astype(np.uint8), "L")
    elif im.mode not in ("RGB", "RGBA", "L", "LA"):
        im = im.convert("RGBA" if ("A" in im.mode or im.mode == "P") else "RGB")
    if os.path.splitext(path)[0].lower().endswith("_nam"):
        im = HUB.nam_to_normal(im)
    return im


def to_array(im, mode="RGBA"):
    return np.asarray(im.convert(mode), dtype=np.float64) / 255.0


def from_array(a, mode=None):
    from PIL import Image
    a = np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        return Image.fromarray(a, "L")
    return Image.fromarray(a, mode or ("RGBA" if a.shape[2] == 4 else "RGB"))


def is_pow2(n):
    return n > 0 and (n & (n - 1)) == 0


def analyse(path, im=None):
    """Facts about one picture: size, mode, alpha use, greyscale, normal-likeness, convention guess."""
    im = im or load(path)
    w, h = im.size
    info = {"file": path, "name": os.path.basename(path), "size": [w, h], "mode": im.mode,
            "format": os.path.splitext(path)[1].lower()[1:], "pow2": is_pow2(w) and is_pow2(h),
            "mult4": w % 4 == 0 and h % 4 == 0, "bytes": os.path.getsize(path) if os.path.isfile(path) else 0}
    small = im.copy()
    small.thumbnail((256, 256))
    a = to_array(small)
    alpha = a[..., 3]
    info["alpha"] = "none" if alpha.min() > 0.995 else (
        "cutout" if np.mean((alpha > 0.02) & (alpha < 0.98)) < 0.02 else "blend")
    rgb = a[..., :3]
    info["grey"] = bool(np.abs(rgb[..., 0] - rgb[..., 1]).max() < 0.02 and np.abs(rgb[..., 1] - rgb[..., 2]).max() < 0.02)
    n = rgb * 2 - 1
    length = np.sqrt((n ** 2).sum(-1))
    info["normal_like"] = bool(rgb[..., 2].mean() > 0.7 and abs(rgb[..., 0].mean() - 0.5) < 0.12
                               and abs(rgb[..., 1].mean() - 0.5) < 0.12 and abs(length.mean() - 1) < 0.25)
    info["normal_length"] = round(float(length.mean()), 3)
    info["mean"] = [round(float(x), 3) for x in rgb.mean((0, 1))]
    return info


def guess_normal_convention(path, source_hint=""):
    """'gl' (green up), 'dx' (green down) or 'unknown'. From the name / the exporter; images alone can't tell."""
    s = os.path.basename(path).lower()
    if re.search(r"(normal|nor|nrm|_n)_?dx|directx", s) or source_hint in ("fmodel", "unreal", "frosty"):
        return "dx"
    if re.search(r"(normal|nor|nrm|_n)_?gl|opengl", s) or source_hint in ("blender", "polyhaven"):
        return "gl"
    return "unknown"


# ------------------------------------------------------------------------------------------------ resize
def _fixer_resize():
    """claude-bo3-fixer's resize (tools\\bo3_project_fixer.py) when it exists: one resize code path for both tools."""
    try:
        import bo3_project_fixer as FIX  # noqa: F401
    except Exception:  # noqa: BLE001 - not written yet / broken: fall back to asset_hub_core.pow2_image
        return None
    for name in ("resize_texture_pow2", "resize_pow2", "resize_texture", "resize_image"):
        fn = getattr(FIX, name, None)
        if callable(fn):
            return fn
    return None


def target_size(w, h, target, max_side=None, mode="nearest"):
    t = TARGETS[target]
    cap = int(max_side or t["max"])
    cap = min(cap, t["hard"])
    if t.get("pow2", True) is False:   # BO7 UI: keep aspect, only cap the longest side, multiple of 4
        f = min(1.0, cap / float(max(w, h)))
        return (max(4, int(round(w * f / 4.0)) * 4), max(4, int(round(h * f / 4.0)) * 4))
    if mode == "ceil":
        def up(n):
            p = 4
            while p < n:
                p *= 2
            return min(p, cap)
        return up(w), up(h)
    (w2, h2), _info = TPM.pow2_size(w, h, "floor" if mode == "floor" else "nearest", cap)
    return w2, h2


def resize(im, role, size):
    if tuple(im.size) == tuple(size):
        return im
    fix = _fixer_resize()
    if fix is not None:
        try:
            out = fix(im, size, role=role)
            if out is not None and tuple(out.size) == tuple(size):
                return out
        except TypeError:
            pass
        except Exception:  # noqa: BLE001 - never let the other tool's bug stop a batch
            pass
    if role == "normal":
        return NF.resample_normals(im.convert("RGB"), size)
    from PIL import Image
    return im.resize(size, Image.LANCZOS)


# ------------------------------------------------------------------------------------------------ normal maps
def flip_green(im):
    a = np.asarray(im.convert("RGB")).copy()
    a[..., 1] = 255 - a[..., 1]
    from PIL import Image
    return Image.fromarray(a, "RGB")


def renormalise(im):
    """Decode, make every vector unit length (+Z hemisphere), encode (normal_fidelity's codec)."""
    xyz = NF.decode_normals(np.asarray(im.convert("RGB")))
    xyz[..., 2] = np.abs(xyz[..., 2])
    from PIL import Image
    return Image.fromarray(NF.encode_normals(xyz), "RGB")


def height_from_colour(im):
    """Rough height from a colour map: luminance, high-passed so big light / dark areas don't tilt the surface."""
    rgb = to_array(im, "RGB")
    lum = rgb @ np.array([0.299, 0.587, 0.114])
    return lum - _blur(lum, max(2, min(lum.shape) // 32)) * 0.8


def _blur(a, r):
    """Box blur (separable, wraps: textures tile)."""
    r = int(max(1, r))
    out = a.copy()
    for axis in (0, 1):
        c = np.cumsum(np.concatenate([out.take(range(-r - 1, 0), axis=axis), out, out.take(range(0, r), axis=axis)],
                                     axis=axis), axis=axis)
        n = out.shape[axis]
        hi = c.take(range(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = c.take(range(0, n), axis=axis)
        out = (hi - lo) / (2 * r + 1)
    return out


def normal_from_height(height, strength=4.0, convention="gl"):
    """height: 2-D array 0..1 (or a PIL image). Central differences, tiling. GL = green up."""
    if not isinstance(height, np.ndarray):
        height = to_array(height, "L")
    hgt = height.astype(np.float64)
    dx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * 0.5
    dy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * 0.5   # +row = down the image
    scale = strength * max(1.0, max(hgt.shape) / 256.0)
    nx, ny = -dx * scale, dy * scale                          # GL: +Y points up the image
    if convention == "dx":
        ny = -ny
    n = np.stack([nx, ny, np.ones_like(hgt)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    from PIL import Image
    return Image.fromarray(NF.encode_normals(n), "RGB")


# ------------------------------------------------------------------------------------------------ gloss / spec / AO
def one_channel(im):
    """Greyscale 0..1 from any picture (L, RGB average, or a 1-channel-in-R pack)."""
    if im.mode in ("L", "LA"):
        return to_array(im, "L")
    a = to_array(im, "RGB")
    if np.abs(a[..., 0] - a[..., 1]).max() > 0.05 and a[..., 1:].max() < 0.02:
        return a[..., 0]
    return a.mean(-1)


def roughness_to_gloss(r):
    return 1.0 - r


def gloss_to_roughness(g):
    return 1.0 - g


def specular_to_gloss(spec_rgb):
    """Old spec-only packs: brighter spec = shinier. Square-root curve keeps mid values usable."""
    lum = spec_rgb @ np.array([0.299, 0.587, 0.114]) if spec_rgb.ndim == 3 else spec_rgb
    return np.clip(np.sqrt(np.clip(lum, 0, 1)) * 0.9, 0, 1)


def flat_gloss(shape, ns=None, value=0.35):
    """A flat gloss map; from an MTL Ns when given (material_scalars.gloss_from_ns)."""
    if ns is not None:
        try:
            import material_scalars as MS
            value = float(MS.gloss_from_ns(ns))
        except Exception:  # noqa: BLE001
            pass
    return np.full(shape, value)


def metal_to_spec(colour_rgb, metal, base_f0=0.04):
    """Metal/rough PBR -> BO3 / CoD spec/gloss: spec colour = lerp(F0 0.04, albedo, metal); diffuse = albedo*(1-metal)."""
    m = metal[..., None]
    spec = base_f0 * (1 - m) + colour_rgb * m
    diffuse = colour_rgb * (1 - m)
    return diffuse, spec


def ao_from_height(height, radius=None, strength=1.0):
    """Cheap cavity AO: how far below its blurred neighbourhood each pixel sits."""
    r = radius or max(2, min(height.shape) // 64)
    diff = _blur(height, r) - height
    ao = 1.0 - np.clip(diff * 4.0 * strength, 0, 1)
    return np.clip(ao, 0, 1)


def bake_ao_into_colour(colour_rgb, ao, amount=0.6):
    """WaW / BO1 have no occlusion slot on most material types: multiply it into the colour instead."""
    return colour_rgb * (1 - amount + amount * ao[..., None])


# ------------------------------------------------------------------------------------------------ colour space
def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


# ------------------------------------------------------------------------------------------------ processing one set
DEFAULT_OPTIONS = {
    "target": "bo3", "max_side": None, "pow2_mode": "nearest", "prefix": "", "asset_folder": "",
    "normal_in": "auto", "normal_out": None, "renormalise": True, "generate_normal": True, "normal_strength": 4.0,
    "generate_gloss": True, "default_gloss": 0.35, "generate_ao": False, "bake_ao_into_colour": None,
    "metal_workflow": True, "input_linear": False, "alpha": "auto",            # auto | keep | drop | cutout
    "material_type": "auto", "surface_type": "auto", "usage": "<not in editor>", "ui": False,
    "write_gdt": True, "gdt_name": "", "source_hint": "",
}


def _role_name(base, role, target):
    if role == "ui":
        return base
    return base + ROLES[role][0]


def process_set(s, out_dir, options=None, log=_log_default):
    """One texture set (group_sets row) -> written files + the GDT rows describing them.
    Returns {"name", "files": {role: path}, "images": [...], "material": {...}, "notes": [...]}"""
    o = dict(DEFAULT_OPTIONS)
    o.update(options or {})
    t = o["target"]
    spec = TARGETS[t]
    base = owner_name(s["name"], o["prefix"])
    maps = dict(s["maps"])
    notes = []
    res = {"name": base, "source_name": s["name"], "files": {}, "images": [], "material": None, "notes": notes,
           "target": t}
    os.makedirs(out_dir, exist_ok=True)

    if t == "bo7" or o["ui"]:
        return _process_ui(s, base, maps, out_dir, o, res, log)

    if "colour" not in maps:
        raise TextureError("%s: no colour map (needs *_c / albedo / diffuse / a bare name)" % s["name"])
    col_im = load(maps["colour"])
    src_w, src_h = col_im.size
    size = target_size(src_w, src_h, t, o["max_side"], o["pow2_mode"])
    if size != (src_w, src_h):
        notes.append("resized %dx%d -> %dx%d" % (src_w, src_h, size[0], size[1]))
    col = to_array(col_im)
    if o["input_linear"]:
        col[..., :3] = linear_to_srgb(col[..., :3])
        notes.append("colour converted linear -> sRGB")

    def other(role):
        if role not in maps:
            return None
        im = load(maps[role])
        if im.size != (src_w, src_h):
            from PIL import Image
            im = im.resize((src_w, src_h), Image.LANCZOS) if role != "normal" else NF.resample_normals(
                im.convert("RGB"), (src_w, src_h))
            notes.append("%s map was %dx%d: matched to the colour map" % (role, im.size[0], im.size[1]))
        return im

    # alpha: from the colour map, or a separate opacity map
    alpha = col[..., 3]
    op = other("opacity")
    if op is not None:
        alpha = one_channel(op)
    has_alpha = alpha.min() < 0.995
    amode = o["alpha"]
    if amode == "auto":
        if not has_alpha:
            amode = "drop"
        else:
            amode = "cutout" if np.mean((alpha > 0.02) & (alpha < 0.98)) < 0.02 else "keep"
    if amode == "cutout":
        alpha = (alpha >= 0.5).astype(np.float64)
    elif amode == "drop":
        alpha = np.ones_like(alpha)
    res["alpha"] = amode

    # metal workflow -> spec colour + darker diffuse
    rgb = col[..., :3]
    spec_rgb = None
    metal_im = other("metal")
    if metal_im is not None and o["metal_workflow"]:
        rgb, spec_rgb = metal_to_spec(rgb, one_channel(metal_im))
        notes.append("metal map converted: diffuse darkened on metal, specular colour made (CoD spec/gloss)")
    sp_im = other("specular")
    if sp_im is not None:
        spec_rgb = to_array(sp_im, "RGB")

    # gloss
    gloss = None
    if "gloss" in maps:
        gloss = one_channel(other("gloss"))
    elif "roughness" in maps:
        gloss = roughness_to_gloss(one_channel(other("roughness")))
        notes.append("gloss made from roughness (1 - roughness)")
    elif spec_rgb is not None and metal_im is None:
        gloss = specular_to_gloss(spec_rgb)
        notes.append("gloss made from the specular map")
    elif o["generate_gloss"]:
        gloss = flat_gloss(rgb.shape[:2], value=float(o["default_gloss"]))
        notes.append("no gloss / roughness map: flat gloss %.2f written" % float(o["default_gloss"]))

    # height (for normal + AO generation)
    height = one_channel(other("height")) if "height" in maps else None

    # normal
    normal = None
    if "normal" in maps:
        normal = other("normal").convert("RGB")
        conv_in = o["normal_in"]
        if conv_in == "auto":
            conv_in = guess_normal_convention(maps["normal"], o["source_hint"])
        conv_out = o["normal_out"] or spec["normal_out"]
        if conv_in in ("gl", "dx") and conv_out and conv_in != conv_out:
            normal = flip_green(normal)
            notes.append("normal green flipped %s -> %s" % (conv_in.upper(), conv_out.upper()))
        elif conv_in == "unknown":
            notes.append("normal convention unknown (name has no _gl/_dx): kept as is - if bumps look inverted "
                         "in game, run again with 'normal in' set to the other one")
    elif o["generate_normal"]:
        hsrc = height if height is not None else height_from_colour(from_array(rgb, "RGB"))
        normal = normal_from_height(hsrc, float(o["normal_strength"]), o["normal_out"] or spec["normal_out"] or "gl")
        notes.append("normal map generated from the %s" % ("height map" if height is not None else "colour map"))

    # AO
    ao = one_channel(other("ao")) if "ao" in maps else None
    if ao is None and o["generate_ao"]:
        hsrc = height if height is not None else height_from_colour(from_array(rgb, "RGB"))
        ao = ao_from_height(hsrc)
        notes.append("AO generated from the %s" % ("height map" if height is not None else "colour map"))
    bake = o["bake_ao_into_colour"]
    if bake is None:
        bake = spec["packing"] != "separate"
    if ao is not None and bake:
        rgb = bake_ao_into_colour(rgb, ao)
        notes.append("AO multiplied into the colour (target has no occlusion slot)")
        ao = None

    emissive = other("emissive")

    # ---------- write
    ext = spec["ext"]
    written = {}

    def save(role, im):
        im = resize(im, "normal" if role == "normal" else role, size)
        fn = _role_name(base, role, t) + ext
        p = os.path.join(out_dir, fn)
        if os.path.exists(p) and o.get("_originals") and os.path.normcase(os.path.abspath(p)) in o["_originals"]:
            raise TextureError("refusing to overwrite an original: %s" % p)
        HUB.save_texture(im, p)
        written[role] = p
        return p

    if amode == "drop":
        save("colour", from_array(rgb, "RGB"))
    else:
        save("colour", from_array(np.dstack([rgb, alpha]), "RGBA"))
    if normal is not None:
        im = normal
        if o["renormalise"]:
            im = renormalise(im)
        save("normal", im)
    if spec["packing"] == "separate":
        if gloss is not None:
            save("gloss", from_array(gloss))
        if spec_rgb is not None:
            save("specular", from_array(spec_rgb, "RGB"))
        if ao is not None:
            save("ao", from_array(ao))
    else:   # WaW / BO1: spec RGB + gloss in alpha
        if spec_rgb is None and gloss is not None:
            spec_rgb = np.repeat((gloss * 0.25)[..., None], 3, -1)
            notes.append("no specular map: a dim one (gloss x 0.25) made for the spec slot")
        if spec_rgb is not None:
            g = gloss if gloss is not None else np.full(spec_rgb.shape[:2], 0.35)
            save("specular", from_array(np.dstack([spec_rgb, g]), "RGBA"))
            notes.append("spec packed: RGB specular colour, A gloss")
    if emissive is not None:
        save("emissive", emissive.convert("RGB"))
    res["files"] = written
    res["size"] = list(size)

    # material type
    mtype = o["material_type"]
    if mtype == "auto":
        if spec["gdt"] == "ape":
            if emissive is not None:
                mtype = "lit_emissive"
            elif amode == "cutout":
                mtype = "lit_alphatest"
            elif amode == "keep":
                mtype = "lit_transparent"
            elif "specular" in written:
                mtype = "lit_advanced_fullspec"
            else:
                mtype = "lit"
        else:
            mtype = "world phong"
    surf = o["surface_type"] if o["surface_type"] != "auto" else guess_surface(base)
    res["material"] = {"name": base, "type": mtype, "surface": surf, "usage": o["usage"]}
    log("  %s: %s (%s)" % (base, ", ".join("%s %s" % (r, os.path.basename(p)) for r, p in written.items()), mtype))
    return res


def _process_ui(s, base, maps, out_dir, o, res, log):
    """2D UI picture (BO3 2d_blend material / BO7 Kronos image replacement): RGBA PNG, longest side capped."""
    t = o["target"]
    src = maps.get("colour") or maps.get("ui") or next(iter(maps.values()), None)
    if not src:
        raise TextureError("%s: no picture" % s["name"])
    skipped = [r for r in maps if r not in ("colour", "ui") and maps[r] != src]
    if skipped and t == "bo7":
        res["notes"].append("BO7 = 2D UI images only: %s map(s) skipped" % ", ".join(sorted(skipped)))
    im = load(src).convert("RGBA")
    if t == "bo7":
        size = target_size(im.size[0], im.size[1], "bo7", o["max_side"])
    else:
        size = target_size(im.size[0], im.size[1], t, o["max_side"], o["pow2_mode"])
    from PIL import Image
    if size != im.size:
        im = im.resize(size, Image.LANCZOS)
        res["notes"].append("resized to %dx%d" % size)
    fn = base + ".png"
    p = os.path.join(out_dir, fn)
    if o.get("_originals") and os.path.normcase(os.path.abspath(p)) in o["_originals"]:
        raise TextureError("refusing to overwrite an original: %s" % p)
    im.save(p)
    res["files"] = {"ui": p}
    res["size"] = list(size)
    res["alpha"] = "keep"
    if t == "bo7":
        res["notes"].append("copy to Kronos Assets\\Images (or mods\\<mod>\\images) under the stock image's name "
                            "to replace it - this tool never writes into kronos\\mods")
    else:
        res["material"] = {"name": base, "type": "2d_blend", "surface": "<none>", "usage": "<not in editor>"}
        res["notes"].append("HUD picture: counts toward the 512 HUD-material limit when #precache'd")
    log("  %s: UI %s %dx%d" % (base, fn, size[0], size[1]))
    return res


# ------------------------------------------------------------------------------------------------ GDT writing
def _gdt_escape(path):
    return path.replace("\\", "\\\\")


def load_templates(path=TEMPLATE_FILE):
    """{"img", "img2d", "lit", "2d"} -> [(key, value)] from the owner's working APE entries (data\\texture_tool)."""
    out, cur = {}, None
    kv = re.compile(r'^\t\t"([^"]+)" "(.*)"$')
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if line.startswith("//@"):
                    cur = line[3:].strip()
                    out[cur] = []
                elif cur:
                    m = kv.match(line)
                    if m:
                        out[cur].append((m.group(1), m.group(2)))
    except OSError:
        pass
    return out


def _entry(name, gdf, pairs, overrides):
    keys = dict(pairs)
    keys.update(overrides)
    order = [k for k, _ in pairs] + sorted(k for k in overrides if k not in dict(pairs))
    rows = ['\t"%s" ( "%s.gdf" )' % (name, gdf), "\t{"]
    rows += ['\t\t"%s" "%s"' % (k, keys[k]) for k in order]
    rows.append("\t}")
    return rows


def bo3_image_overrides(role, file_rel, alpha="drop"):
    _suf, sem, core, _cs, _key = ROLES[role]
    comp = COMPRESSION["colour_alpha" if role == "colour" and alpha in ("keep", "cutout") else role]
    return {"baseImage": _gdt_escape(file_rel), "semantic": sem, "coreSemantic": core, "compressionMethod": comp,
            "colorSRGB": "0", "mipBase": "1/1", "imageType": "Texture", "type": "image",
            "streamable": "0" if role == "ui" else "1"}


def bo3_entries(results, folder, templates=None):
    """-> GDT text (image + material entries) for BO3 APE. folder = texture_assets\\<folder> where the files go."""
    tpl = templates or load_templates()
    img_t, img2d_t = tpl.get("img", []), tpl.get("img2d") or tpl.get("img", [])
    lit_t, ui_t = tpl.get("lit", []), tpl.get("2d") or tpl.get("lit", [])
    rows = ["{"]
    for r in results:
        if not r.get("files"):
            continue
        img_names = {}
        for role, p in r["files"].items():
            rel = os.path.join(TARGETS["bo3"]["texture_dir"].format(folder=folder or "blackwing"), os.path.basename(p))
            iname = "i_" + os.path.splitext(os.path.basename(p))[0]
            img_names[role] = iname
            rows += _entry(iname, "image", img2d_t if role == "ui" else img_t,
                           bo3_image_overrides(role, rel, r.get("alpha", "drop")))
        m = r.get("material")
        if not m:
            continue
        if m["type"] == "2d_blend":
            ov = {"materialType": "2d_blend", "materialCategory": "2d", "colorMap": img_names.get("ui", ""),
                  "usage": "<not in editor>", "surfaceType": "<none>"}
            rows += _entry(m["name"], "material", ui_t, ov)
            continue
        ov = {"materialType": m["type"], "materialCategory": _CATEGORY.get(m["type"], "Geometry"),
              "surfaceType": m["surface"], "usage": m["usage"], "template": "material.template",
              "sort": "<default>*", "colorMap": img_names.get("colour", ""), "normalMap": img_names.get("normal", ""),
              "cosinePowerMap": img_names.get("gloss", ""), "specColorMap": img_names.get("specular", ""),
              "occMap": img_names.get("ao", ""), "colorMap00": img_names.get("emissive", "")}
        # `materialType` and `alphaTexture` are separate GDT controls. Set
        # the texture-alpha flag for every retained alpha channel, including
        # cutout foliage and emissive materials with alpha. Previously only
        # `lit_transparent` enabled this flag, so generated `lit_alphatest`
        # images could contain alpha while the material template left
        # alphaTexture disabled. This is an authoring/export correction for
        # BO3 APE; it does not imply that BO7 accepts the material.
        if r.get("alpha", "drop") in ("keep", "cutout"):
            ov["alphaTexture"] = "1"
        if m["type"] == "lit_emissive":
            ov["emissiveIncompetence"] = "1"
        if "gloss" not in img_names:
            ov["glossSurfaceType"] = m["surface"] if m["surface"] in BO3_GLOSS_RANGES else "plastic"
        rows += _entry(m["name"], "material", lit_t, ov)
    rows.append("}")
    return "\n".join(rows) + "\n"


BO3_GLOSS_RANGES = ("asphalt", "brick", "carpet", "ceramic", "cloth", "concrete", "dirt", "skin", "foliage", "glass",
                    "gravel", "ice", "metal", "mud", "paint", "paper", "plaster", "plastic", "rock", "rubber", "sand",
                    "snow", "water", "wood", "bark")


def assman_entries(results, folder, target="waw"):
    """WaW / BO1 Asset Manager material entries: the material names the texture FILES (no image assets).
    Field names follow the Asset Manager material.gdf (same caveat as asset_hub_core._gdt_stub: open it in Asset
    Manager and re-pick anything it complains about)."""
    rows = ["{"]
    tdir = TARGETS[target]["texture_dir"].format(folder=folder or "blackwing")
    for r in results:
        m = r.get("material")
        f = r.get("files") or {}
        if not m or not f:
            continue
        rel = lambda role: _gdt_escape(os.path.join(tdir, os.path.basename(f[role]))) if role in f else ""  # noqa: E731
        surf = m["surface"] if m["surface"] in BO3_SURFACES else "<none>"
        rows += ['\t"%s" ( "material.gdf" )' % m["name"], "\t{",
                 '\t\t"materialType" "%s"' % (m["type"] if m["type"] != "auto" else "world phong"),
                 '\t\t"surfaceType" "%s"' % surf, '\t\t"usage" "%s"' % m["usage"],
                 '\t\t"colorMap" "%s"' % rel("colour"), '\t\t"normalMap" "%s"' % rel("normal"),
                 '\t\t"specColorMap" "%s"' % rel("specular"),
                 '\t\t"blendFunc" "%s"' % ("Blend" if r.get("alpha") == "keep" else "Replace*"),
                 '\t\t"alphaTest" "%s"' % ("GE128" if r.get("alpha") == "cutout" else "Always*"),
                 '\t\t"cullFace" "Back*"', '\t\t"tileColor" "tile both*"', '\t\t"tileNormal" "tile both*"',
                 '\t\t"tileSpecular" "tile both*"', "\t}"]
    rows.append("}")
    return "\n".join(rows) + "\n"


def write_gdt(results, out_dir, target, gdt_name="", folder=""):
    if TARGETS[target]["gdt"] is None:
        return None
    name = HUB.safe_name(gdt_name or "blackwing_textures").lower()
    text = bo3_entries(results, folder) if TARGETS[target]["gdt"] == "ape" else assman_entries(results, folder, target)
    p = os.path.join(out_dir, name + ".gdt")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return p


# ------------------------------------------------------------------------------------------------ checks
def check(files, target="bo3", options=None, bo3_project=None):
    """-> list of findings {level red|yellow|info, set, file, msg, fix}. Nothing written."""
    o = dict(DEFAULT_OPTIONS)
    o.update(options or {})
    t = TARGETS[target]
    out = []

    def add(level, set_name, f, msg, fix=""):
        out.append({"level": level, "set": set_name, "file": f or "", "msg": msg, "fix": fix})

    sets = group_sets(files, o.get("roles"))
    names = {}
    for key, s in sets.items():
        base = owner_name(s["name"], o["prefix"])
        names.setdefault(base, []).append(s["name"])
        maps = s["maps"]
        for f in s["extra"]:
            add("yellow", s["name"], f, "a second %s map for this name - only the first is used" % split_role(
                os.path.splitext(os.path.basename(f))[0])[1], "Rename or remove the spare file.")
        for f in s["unknown"]:
            add("info", s["name"], f, "role not recognised from the name", "Pick its role in the list (right-click).")
        if target != "bo7" and not o["ui"]:
            if "colour" not in maps:
                add("red", s["name"], "", "no colour map (*_c) - the material has nothing to show",
                    "Add the colour / albedo picture.")
            if "normal" not in maps:
                add("info" if o["generate_normal"] else "yellow", s["name"], maps.get("colour", ""),
                    "no normal map (*_n)%s" % (": one will be generated" if o["generate_normal"] else ""),
                    "Add one, or tick 'generate missing normal'.")
            if not any(r in maps for r in ("gloss", "roughness", "specular")) and target == "bo3":
                add("info", s["name"], maps.get("colour", ""), "no gloss / roughness map: a flat gloss is written",
                    "Add *_g / *_rough for a better surface.")
            if "colour" not in maps and len(maps) > 0:
                pass
        for role, f in maps.items():
            try:
                im = load(f)
            except TextureError as e:
                add("red", s["name"], f, str(e), "Re-save as PNG.")
                continue
            w, h = im.size
            ext = os.path.splitext(f)[1].lower()
            if ext in (".jpg", ".jpeg"):
                add("yellow" if role in ("normal", "gloss", "roughness") else "info", s["name"], f,
                    "JPG is lossy%s" % (": blocky artefacts in a %s map" % role if role != "colour" else ""),
                    "Use the PNG / TGA original if there is one.")
            if ext == ".dds":
                add("info", s["name"], f, "DDS input: decoded and written as %s (the linker re-compresses)" % t["ext"])
            if w > t["hard"] or h > t["hard"]:
                add("red", s["name"], f, "%dx%d is over %s's limit %d" % (w, h, target.upper(), t["hard"]),
                    "It will be resized to %d (or your max)." % t["max"])
            elif w > t["max"] or h > t["max"]:
                add("yellow", s["name"], f, "%dx%d is over the normal max %d for %s%s" % (
                    w, h, t["max"], target.upper(), " (8K: 186 floors at 8K crashed the map load, 10-18)"
                    if max(w, h) >= 8192 else ""), "It will be resized; raise 'max size' if you really need it.")
            elif max(w, h) > t["recommended"]:
                add("info", s["name"], f, "%dx%d: bigger than the recommended %d" % (w, h, t["recommended"]))
            if target != "bo7" and not (is_pow2(w) and is_pow2(h)):
                add("yellow", s["name"], f, "%dx%d is not a power of two%s" % (
                    w, h, " and not a multiple of 4 (block compression fails)" if (w % 4 or h % 4) else ""),
                    "It will be resized to %dx%d." % target_size(w, h, target, o["max_side"], o["pow2_mode"]))
            if role == "normal":
                a = analyse(f, im)
                if not a["normal_like"]:
                    add("yellow", s["name"], f, "does not look like a tangent-space normal map (mean RGB %s)" % a["mean"],
                        "Is it a height / bump map? Set its role to height and a normal is generated from it.")
                elif abs(a["normal_length"] - 1) > 0.08:
                    add("info", s["name"], f, "normal vectors are not unit length (avg %.2f): will be renormalised"
                        % a["normal_length"])
            if role == "colour" and "colour" in maps and "normal" in maps:
                try:
                    if load(maps["normal"]).size != im.size:
                        add("info", s["name"], maps["normal"], "normal map size differs from the colour map: matched")
                except TextureError:
                    pass
    for base, srcs in names.items():
        if len(srcs) > 1:
            add("red", base, "", "%d different sets become the same name %s" % (len(srcs), base),
                "Rename one, or use a different prefix.")
    if target == "bo3" and bo3_project:
        try:
            have = registered_bo3_names(bo3_project)
            for base in names:
                hits = [n for n in (base, "i_%s_c" % base, "i_%s_n" % base) if n.lower() in have]
                if hits:
                    add("yellow", base, "", "name already registered in the BO3 project: %s" % ", ".join(hits),
                        "Use 'replace' only if you mean to update that material; otherwise rename / prefix.")
        except Exception as e:  # noqa: BLE001
            add("info", "", "", "could not read the BO3 project's GDTs (%s)" % e)
    return out


def registered_bo3_names(project):
    """Lower-case asset names in the project's GDTs (bo3_map_checker.gdt_names over source_data + root)."""
    import glob
    import bo3_map_checker as CHK
    names = set()
    for g in glob.glob(os.path.join(project, "source_data", "*.gdt")) + glob.glob(os.path.join(project, "*.gdt")):
        try:
            names.update(n for n, _k in CHK.gdt_names(g))
        except OSError:
            pass
    return names


def material_budget(project=None, new_ui=0, log=None):
    """HUD-material count via bo3_map_checker (same numbers as its 'HUD materials (512 limit)' check)."""
    import bo3_map_checker as CHK
    try:
        import bw_paths
        project = project or bw_paths.bo3_project()
    except Exception:  # noqa: BLE001
        pass
    if not project or not os.path.isdir(project):
        raise TextureError("BO3 project folder not found: %s" % project)
    c = CHK.Checker(project, log=log)
    c.discover()
    c.read_zones()
    c.texts = c.script_closure()
    c.check_hud()
    n = int(c.r.stats.get("hud_materials", 0))
    after = n + int(new_ui)
    level = "red" if after > CHK.HUD_SAFE else ("yellow" if after >= CHK.HUD_NEAR else "green")
    return {"project": project, "map": c.map_name, "hud_materials": n, "new_ui": int(new_ui), "after": after,
            "safe": CHK.HUD_SAFE, "hard": CHK.HUD_HARD, "left": CHK.HUD_SAFE - after, "level": level,
            "note": "World materials (lit_*) do not count toward the 512 HUD list; only #precache'd 2D pictures do."}


# ------------------------------------------------------------------------------------------------ batch
def _backup(files, folder):
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bdir = os.path.join(folder, BACKUP_DIR, stamp)
    os.makedirs(bdir, exist_ok=True)
    for f in files:
        if os.path.isfile(f):
            shutil.copy2(f, os.path.join(bdir, os.path.basename(f)))
    return bdir


def process(files, out_dir=None, options=None, mode="folder", meta=None, lib_root=None, log=_log_default,
            hash_file=None):
    """Batch. mode: 'folder' (out_dir), 'library' (asset_hub_core library + manifest), 'replace' (next to the
    originals, after a backup). Originals are never overwritten without a backup copy.
    -> {"results", "errors", "gdt", "out_dir", "backup", "manifest"}"""
    o = dict(DEFAULT_OPTIONS)
    o.update(options or {})
    files = scan(files)
    if not files:
        raise TextureError("no pictures found")
    originals = {os.path.normcase(os.path.abspath(f)) for f in files}
    sets = group_sets(files, o.get("roles"))
    out = {"results": [], "errors": [], "gdt": None, "out_dir": None, "backup": None, "manifest": None}
    edir = None
    if mode == "library":
        meta = dict(meta or {})
        meta.setdefault("source", "own")
        meta.setdefault("licence", HUB.SOURCES.get(meta["source"], {}).get("licence", "own"))
        HUB.check_meta(meta)
        lib_root = lib_root or HUB.DEFAULT_LIB
        name = HUB.safe_name(meta.get("name") or o["gdt_name"] or owner_name(next(iter(sets.values()))["name"],
                                                                              o["prefix"]))
        edir = HUB._entry_dir(lib_root, meta["source"], name)
        out_dir = os.path.join(edir, "targets", o["target"])
    elif mode == "replace":
        out["backup"] = _backup(files, os.path.dirname(files[0]))
        log("originals backed up to %s" % out["backup"])
        o["_originals"] = set()   # replace mode: allowed to write over (a backup exists)
    else:
        if not out_dir:
            raise TextureError("pick an output folder")
        o["_originals"] = originals
        if os.path.normcase(os.path.abspath(out_dir)) in {os.path.normcase(os.path.dirname(f)) for f in files}:
            log("note: output folder is a source folder - files with the same name are refused, never overwritten")
    for key in sorted(sets):
        s = sets[key]
        try:
            d = out_dir if mode != "replace" else os.path.dirname(next(iter(s["maps"].values())))
            r = process_set(s, d, o, log)
            out["results"].append(r)
        except TextureError as e:
            out["errors"].append({"set": s["name"], "error": str(e)})
            log("  ERROR %s" % e)
    gdt_dir = out_dir or (os.path.dirname(files[0]) if mode == "replace" else None)
    if o["write_gdt"] and out["results"] and gdt_dir:
        out["gdt"] = write_gdt(out["results"], gdt_dir, o["target"], o["gdt_name"], o["asset_folder"])
        if out["gdt"]:
            log("GDT written: %s" % out["gdt"])
    out["out_dir"] = gdt_dir
    with open(os.path.join(gdt_dir, "texture_tool_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"tool": APP, "date": datetime.datetime.now().isoformat(timespec="seconds"), "options": {
            k: v for k, v in o.items() if not k.startswith("_")}, "results": out["results"], "errors": out["errors"],
            "gdt": out["gdt"], "backup": out["backup"]}, fh, indent=1, default=str)
    if mode == "library":
        out["manifest"] = _write_manifest(edir, files, out, meta, o, lib_root, hash_file)
        log("library entry: %s" % edir)
    return out


def _write_manifest(edir, files, out, meta, o, lib_root, hash_file=None):
    """asset_hub_core manifest format, so the Asset Hub, CREDITS.txt and publish_safety see these textures too."""
    lic = meta["licence"]
    man = {"format": HUB.MANIFEST_FORMAT, "version": 1, "name": os.path.basename(edir), "kind": "texture",
           "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "source": {"key": meta["source"], "label": HUB.SOURCES[meta["source"]]["label"],
                      "tool": HUB.SOURCES[meta["source"]]["tool"] or APP,
                      "game_or_site": meta.get("where") or HUB.SOURCES[meta["source"]]["where"]},
           "licence": {"id": lic, "author": (meta.get("author") or "").strip(), "url": (meta.get("url") or "").strip(),
                       "title": (meta.get("title") or os.path.basename(edir)).strip()},
           "local_only": lic in HUB.LOCAL_ONLY, "publish": HUB.LICENCES[lic]["publish"], "inputs": [], "outputs": [],
           "targets": {o["target"]: {"status": "written", "sets": len(out["results"]),
                                     "gdt": os.path.relpath(out["gdt"], edir) if out["gdt"] else None}},
           "cleanup": {"texture_tool": True}, "notes": [n for r in out["results"] for n in r["notes"]]}
    for f in files:
        full, head, n = HUB.sha256_file(f)
        man["inputs"].append({"file": f, "sha256": full, "head_sha256": head, "bytes": n})
    if lic == "CC-BY":
        with open(os.path.join(edir, "CREDITS.txt"), "w", encoding="utf-8") as fh:
            fh.write(HUB.credit_line(man) + "\n")
    for dp, _d, fns in os.walk(edir):
        for fn in fns:
            if fn == HUB.MANIFEST_NAME:
                continue
            p = os.path.join(dp, fn)
            full, head, n = HUB.sha256_file(p)
            man["outputs"].append({"file": os.path.relpath(p, edir), "sha256": full, "head_sha256": head, "bytes": n})
    mp = os.path.join(edir, HUB.MANIFEST_NAME)
    with open(mp, "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1)
    HUB.build_credits(lib_root)
    HUB.rebuild_hash_list(lib_root, hash_file)
    return mp


def rename_plan(files, prefix=""):
    """[(old path, new file name)] in the owner's naming: <prefix><name>_<c|n|g|s|o|e>.<ext>"""
    plan = []
    for key, s in group_sets(files).items():
        base = owner_name(s["name"], prefix)
        for role, f in s["maps"].items():
            suf = ROLES[role][0] if role in ROLES else ""
            plan.append((f, base + suf + os.path.splitext(f)[1].lower()))
    return plan


def rename_copy(files, out_dir, prefix=""):
    """Batch rename = COPY under the new names into out_dir (originals untouched)."""
    os.makedirs(out_dir, exist_ok=True)
    done = []
    for f, new in rename_plan(files, prefix):
        dst = os.path.join(out_dir, new)
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(f)):
            continue
        if os.path.exists(dst):
            raise TextureError("%s already exists in the output folder" % new)
        shutil.copy2(f, dst)
        done.append((f, dst))
    return done


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=APP)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "process"):
        p = sub.add_parser(name)
        p.add_argument("paths", nargs="+")
        p.add_argument("--target", default="bo3", choices=sorted(TARGETS))
        p.add_argument("--prefix", default="")
        p.add_argument("--max", type=int, default=None)
        p.add_argument("--normal-in", default="auto", choices=("auto", "gl", "dx"))
        p.add_argument("--generate-normal", action="store_true")
        p.add_argument("--ui", action="store_true")
        if name == "process":
            p.add_argument("--out", required=True)
            p.add_argument("--gdt-name", default="")
            p.add_argument("--asset-folder", default="")
        else:
            p.add_argument("--project", default=None)
    b = sub.add_parser("budget")
    b.add_argument("project", nargs="?")
    b.add_argument("--new-ui", type=int, default=0)
    a = ap.parse_args(argv)
    if a.cmd == "budget":
        print(json.dumps(material_budget(a.project, a.new_ui), indent=1))
        return 0
    opts = {"target": a.target, "prefix": a.prefix, "max_side": a.max, "normal_in": a.normal_in,
            "generate_normal": a.generate_normal, "ui": a.ui}
    files = scan(a.paths)
    if a.cmd == "check":
        f = check(files, a.target, opts, a.project)
        for x in f:
            print("%-6s %-28s %s %s" % (x["level"], x["set"][:28], x["msg"], ("-> " + x["fix"]) if x["fix"] else ""))
        return 2 if any(x["level"] == "red" for x in f) else (1 if any(x["level"] == "yellow" for x in f) else 0)
    opts.update({"gdt_name": a.gdt_name, "asset_folder": a.asset_folder})
    r = process(files, a.out, opts)
    print(json.dumps({"written": len(r["results"]), "errors": r["errors"], "gdt": r["gdt"]}, indent=1))
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
