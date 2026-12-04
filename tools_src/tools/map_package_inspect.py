"""List map archive contents or identify the format of an unpacked fastfile."""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import sys
import zipfile


SCENE_FORMATS = {
    ".obj", ".glb", ".gltf", ".cast", ".fbx", ".dae", ".psk", ".pskx",
    ".usd", ".usda", ".usdc", ".blend",
}
COMPANION_SUFFIXES = ("_art.ff", "_load.ff")
PACKED_FORMATS = {".pak", ".xpak", ".ipak", ".xsub", ".sabl", ".sabs"}
# AuroraMod x64-zt, src/games/iw7/zone/zone.cpp, defines version 1619 and the IW7 magic.
IW7_FASTFILE_VERSION = 1619


def archive_members(path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            return [member.filename for member in archive.infolist() if not member.is_dir()]
    if path.suffix.lower() not in {".rar", ".7z"}:
        raise ValueError("Choose a ZIP, RAR, or 7z archive.")
    if sys.platform == "win32":
        tar = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "tar.exe"
        tar = str(tar) if tar.is_file() else None
    else:
        tar = shutil.which("bsdtar")
    if not tar:
        raise ValueError("RAR and 7z inspection requires bsdtar (Windows includes it as tar).")
    result = subprocess.run([tar, "-tf", str(path)], stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Could not list archive members.")
    return [name for name in result.stdout.splitlines() if name and not name.endswith("/")]


def inspect(names, log=print):
    groups = {
        "Editable level source": [],
        "Scene meshes": [],
        "Gameplay scripts and markers": [],
        "Build or map metadata": [],
        "Possible main fastfiles": [],
        "Fastfile companions": [],
        "Localized fastfile companions": [],
        "Packed resources": [],
    }
    members = {PurePosixPath(name.replace("\\", "/")) for name in names}
    member_paths = {str(member).casefold() for member in members}
    companion_main_paths = set()
    for member in sorted(members, key=lambda path: (str(path).casefold(), str(path))):
        filename = member.name.casefold()
        suffix = member.suffix.casefold()
        if suffix == ".map":
            group = "Editable level source"
        elif suffix in SCENE_FORMATS:
            group = "Scene meshes"
        elif suffix in {".gsc", ".csc", ".ents", ".map_ents"} or filename.endswith("markers.json"):
            group = "Gameplay scripts and markers"
        elif suffix in {".arena", ".zone", ".gdt"} or (suffix == ".csv" and "zone_source" in member.parts):
            group = "Build or map metadata"
        elif filename.endswith(COMPANION_SUFFIXES):
            group = "Fastfile companions"
            sidecar_suffix = next(item for item in COMPANION_SUFFIXES if filename.endswith(item))
            companion_main_paths.add(str(member.with_name(filename[:-len(sidecar_suffix)] + ".ff")))
        elif suffix == ".ff":
            group = "Possible main fastfiles"
            if filename.startswith("eng_"):
                main = member.with_name(filename.removeprefix("eng_"))
                if main.stem == member.parent.name.casefold() or str(main).casefold() in member_paths:
                    group = "Localized fastfile companions"
                    companion_main_paths.add(str(main))
        elif suffix in PACKED_FORMATS:
            group = "Packed resources"
        else:
            continue
        groups[group].append(member)

    log("Archive entries listed: %d" % len(names))
    for label, members in groups.items():
        log("%s: %d" % (label, len(members)))
        for member in members[:8]:
            log("  %s" % member)
        if len(members) > 8:
            log("  ... %d more" % (len(members) - 8))

    main_paths = {str(member).casefold() for member in groups["Possible main fastfiles"]}
    missing_main = sorted({path.casefold() for path in companion_main_paths} - main_paths)
    if missing_main:
        log("Companions with no same-folder main fastfile: %d" % len(missing_main))
        for main in missing_main[:8]:
            log("  %s" % main)

    if groups["Scene meshes"] or groups["Editable level source"]:
        log("Source candidates found. Open a supported scene format in Map Maker, or export the level source as a scene.")
    elif main_paths or companion_main_paths or groups["Packed resources"]:
        log("Compiled assets found. After unpacking, select the main .ff here to check its format.")
    log("Archive file names indicate possible roles. Verify the format using the main fastfile header.")


def inspect_fastfile(path, log=print):
    with path.open("rb") as stream:
        header = stream.read(12)
    if len(header) != 12:
        raise ValueError("Fastfile header is truncated.")
    magic, version = struct.unpack("<8sI", header)
    log("Fastfile: %s" % path.name)
    if magic[:4] != b"IWff" or magic[5:] != b"100":
        log("Unrecognized fastfile signature: %s" % magic.hex(" "))
        return

    log("Header: %s, version 0x%x" % (magic.decode("ascii", errors="replace"), version))
    if version == IW7_FASTFILE_VERSION and magic in (b"IWffu100", b"IWffs100"):
        log("Format: IW7 (Infinite Warfare). BO7 expects a different version.")
        log("For an original map, try exporting the geometry with GrayWolf (IW game profile).")
        log("Bring the resulting scene and map entities into Map Maker with From game tool.")
        log("Export success depends on the zone and its dependencies.")
    elif version == 0x19:
        log("Format: shared BO6/BO7 container version. This header alone cannot identify the game or verify loading.")
        tool_dir = str(Path(__file__).resolve().parent)
        if tool_dir not in sys.path:
            sys.path.insert(0, tool_dir)
        from native_asset_bridge import inspect_fastfile_structure
        report = inspect_fastfile_structure(path)
        log("Read-only structure: %s; blocks=%s; compression=%s; secure framing present=%s" % (
            "valid" if report["valid"] else "invalid",
            report.get("block_count", "unknown"),
            report.get("compression_name", "unknown"),
            report.get("secure_header_present", "unknown")))
        for error in report["errors"]:
            log("Structure error: %s" % error)
        log("Signature validation: not performed; internal dependencies: unavailable from header-only inspection; runtime loading: not tested.")
    else:
        log("Format: IW fastfile with an unrecognized engine version.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="ZIP, RAR, 7z, or an unpacked .ff file")
    args = parser.parse_args()
    try:
        path = args.package.resolve()
        if path.suffix.lower() == ".ff":
            inspect_fastfile(path)
        else:
            inspect(archive_members(path))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print("Map package inspection failed: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
