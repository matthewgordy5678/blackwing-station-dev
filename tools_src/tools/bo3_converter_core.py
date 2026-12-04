"""Offline inventory and fidelity reporting for the BO3 to BO7 converter.

This module scans user-provided exports only. It does not unpack fastfiles,
load game assets, install mods, or assert native BO7 compatibility.
"""
from __future__ import annotations

from pathlib import Path

ASSET_TYPES = {
    ".obj": "geometry", ".glb": "geometry", ".gltf": "geometry", ".map": "radiant_map_source",
    ".xmodel_export": "model_source", ".cast": "model_source", ".semodel": "model_source",
    ".png": "texture", ".tga": "texture", ".dds": "texture", ".mtl": "material",
    ".gdt": "material", ".ff": "opaque_fastfile", ".xpak": "opaque_xpak",
    ".gsc": "script", ".gscc": "compiled_script", ".gscbin": "compiled_script",
    ".gscobj": "compiled_script", ".atr": "animation", ".xanim_export": "animation",
    ".nav": "navigation", ".aabb": "collision", ".colmap": "collision",
}


def scan_source_folder(folder, limit=50000):
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a BO3 map source folder")
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in ASSET_TYPES:
            continue
        if len(files) >= limit:
            raise ValueError(f"Source folder exceeds the {limit:,}-file scan limit")
        try:
            rel = path.relative_to(root).as_posix()
            size = path.stat().st_size
        except OSError as exc:
            files.append({"path": str(path), "kind": ASSET_TYPES[path.suffix.lower()], "status": "unreadable", "error": str(exc)})
            continue
        files.append({"path": rel, "name": path.name, "stem": path.stem.casefold(),
                      "kind": ASSET_TYPES[path.suffix.lower()], "bytes": size,
                      "status": "opaque_archive" if path.suffix.lower() in (".ff", ".xpak") else "source_file"})
    files.sort(key=lambda row: (row["kind"], row["path"].casefold()))
    counts = {}
    for row in files:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return {"root": str(root), "files": files, "counts": counts,
            "geometry_candidates": [x["path"] for x in files if x["kind"] == "geometry"],
            "fastfile_archives_are_opaque": any(x["kind"] in ("opaque_fastfile", "opaque_xpak") for x in files)}


def project_fidelity(project, scan=None):
    """Expose exact BO3->BO7 look-alike substitutions and unresolved source references."""
    props = project.get("props", []) if isinstance(project, dict) else []
    mappings = []
    source_models = set()
    for prop in props if isinstance(props, list) else []:
        if not isinstance(prop, dict):
            continue
        original = str(prop.get("bo3_model") or prop.get("source_model") or prop.get("model") or "").strip()
        replacement = str(prop.get("bo7_model") or "").strip()
        if original:
            source_models.add(Path(original.replace("\\", "/")).stem.casefold())
        if original and replacement and original.casefold() != replacement.casefold():
            mappings.append({"source_asset": original, "substitute_asset": replacement,
                             "status": "explicit_stock_substitute", "silent_substitution": False})
    indexed = {}
    for entry in (scan or {}).get("files", []):
        indexed.setdefault(entry.get("stem", ""), []).append(entry)
    matches = []
    missing = []
    for ref in sorted(source_models):
        found = indexed.get(ref, [])
        (matches if found else missing).append({"source_model": ref, "files": [x["path"] for x in found]})
    return {"original_geometry_preserved_in_project": bool(project.get("rooms")),
            "source_model_references": len(source_models), "source_files_matched": matches,
            "source_files_missing": missing, "stock_substitutions": mappings,
            "source_fastfiles_decoded": False, "fidelity_verified_in_game": False,
            "notes": ["A name match is not proof that the file was decoded or rendered.",
                      "BO7 stock stand-ins are listed explicitly and are not original BO3 assets."]}


def compatibility_report(project, scan=None):
    scan = scan or {"files": [], "counts": {}}
    counts = scan.get("counts", {})
    supported = ["saved Map Maker project geometry to offline room/model intermediates",
                 "PNG source textures and material references in the offline handoff",
                 "host-map scripted overlay source with existing BO7 collision/navigation"]
    unsupported = ["direct .ff/.xpak decoding by this converter", "native BO7 world-model/material registration",
                   "new BO7 collision or zombie navigation mesh", "in-game lighting/animation conversion verification"]
    missing = []
    for kind in ("geometry", "texture", "material", "collision", "animation", "script", "navigation"):
        if not counts.get(kind):
            missing.append(kind)
    fidelity = project_fidelity(project, scan)
    return {"schema": "blackwing_bo3_conversion_compatibility/1", "supported_offline_preparation": supported,
            "unsupported_or_unverified": unsupported, "missing_asset_categories": missing,
            "asset_counts": counts, "fidelity": fidelity,
            "playable_native_bo7_verified": False,
            "result_boundary": "Offline conversion success and in-game loading are separate milestones."}
