"""Prepare deduplicated, isolated source asset packages from Blackwing dependency manifests.

This is an offline staging tool. File sizes are disk-package estimates only; they do not predict
resident RAM, VRAM, fastfile load cost, rendering performance, or BO7 runtime compatibility.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

SCHEMA = "blackwing.asset_package_plan/1"
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10))}


def _map_directories(manifests: dict[str, str | Path]) -> dict[str, str]:
    """Resolve map names before writing so Windows cannot merge two manifests."""
    directories = {}
    owners = {}
    for name in manifests:
        if not isinstance(name, str) or not name.strip() or "/" in name or "\\" in name:
            raise ValueError(f"Invalid map name: {name!r}")
        directory = _SAFE.sub("_", name)
        if (directory in {".", ".."} or directory.endswith(".")
                or directory.split(".", 1)[0].upper() in _WINDOWS_RESERVED):
            raise ValueError(f"Invalid map directory: {name!r}")
        key = directory.casefold()
        if key in owners:
            raise ValueError(f"Map directory collision: {owners[key]!r} and {name!r}")
        owners[key] = name
        directories[name] = directory
    return directories


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _category(row: dict, path: Path) -> str:
    """Use explicit manifest semantics first; infer only broad file families."""
    raw = str(row.get("category") or row.get("asset_type") or row.get("kind") or "").casefold()
    aliases = {
        "weapon": "weapon", "weapons": "weapon", "character": "character", "characters": "character",
        "operator": "character", "texture": "texture", "image": "texture", "material": "material",
        "model": "model", "mesh": "model", "animation": "animation", "script": "script",
    }
    if raw in aliases:
        return aliases[raw]
    suffix = path.suffix.casefold()
    if suffix in {".png", ".tga", ".dds", ".iwi", ".jpg", ".jpeg", ".webp"}:
        return "texture"
    if suffix in {".gdt", ".mtl", ".material"}:
        return "material"
    if suffix in {".gsc", ".csc", ".lua"}:
        return "script"
    if suffix in {".xanim_export", ".anim", ".atr"}:
        return "animation"
    if suffix in {".glb", ".gltf", ".obj", ".cast", ".xmodel_export", ".semodel"}:
        # Weapon/character semantics cannot be recovered reliably from an opaque filename.
        return "model"
    return "other"


def _rows(payload: dict) -> list[dict]:
    if isinstance(payload.get("dependencies"), list):
        return payload["dependencies"]
    # UCE's historical ledger stores aggregate counts instead of file rows. Do not invent paths.
    return []


def prepare_asset_packages(manifests: dict[str, str | Path], output: str | Path,
                           ram_budget_mb: int | None = None, vram_budget_mb: int | None = None,
                           copy_assets: bool = True) -> dict:
    """Copy each unique file once into shared/, then write per-map references into maps/."""
    out = Path(output).resolve()
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing package directory: {out}")
    if not manifests:
        raise ValueError("At least one MAP=manifest.json input is required")
    map_dirs = _map_directories(manifests)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + ".tmp")
    if temp.exists():
        raise FileExistsError(f"Refusing to overwrite staging directory: {temp}")
    temp.mkdir()
    file_index: dict[str, dict] = {}
    map_rows: dict[str, list[str]] = {}
    map_external: dict[str, list[dict]] = {}
    unresolved: list[dict] = []
    try:
        for map_name, manifest_path in sorted(manifests.items(), key=lambda x: x[0].casefold()):
            if not map_name.strip() or map_name in map_rows:
                raise ValueError(f"Invalid or duplicate map name: {map_name!r}")
            payload = json.loads(Path(manifest_path).read_text(encoding="utf-8-sig"))
            refs = []
            external = []
            for row in _rows(payload):
                if not isinstance(row, dict):
                    continue
                if row.get("include_in_package") is False:
                    external.append({"source_path": row.get("source_path") or row.get("path"),
                                     "kind": row.get("kind") or row.get("category"),
                                     "role": row.get("role", "external_dependency"),
                                     "exists": bool(row.get("exists"))})
                    continue
                raw = row.get("source_path") or row.get("path")
                if not raw:
                    continue
                source = Path(raw).expanduser().resolve()
                if not source.is_file():
                    unresolved.append({"map": map_name, "path": str(source), "reason": "missing_source_file"})
                    continue
                digest = _sha256(source)
                key = digest
                if key not in file_index:
                    name = _SAFE.sub("_", source.name).strip("._") or "asset"
                    package_path = f"shared/{digest[:20]}_{name}"
                    if copy_assets:
                        (temp / "shared").mkdir(parents=True, exist_ok=True)
                        shutil.copy2(source, temp / package_path)
                    file_index[key] = {"sha256": digest, "package_path": package_path,
                        "name": source.name, "bytes": source.stat().st_size,
                        "category": _category(row, source), "source_count": 0,
                        "source_paths": [], "maps_referencing": []}
                rec = file_index[key]
                if key not in refs:
                    rec["source_count"] += 1
                    rec["maps_referencing"].append(map_name)
                if str(source) not in rec["source_paths"]:
                    rec["source_paths"].append(str(source))
                refs.append(key)
            map_rows[map_name] = sorted(set(refs))
            map_external[map_name] = external

        assets = sorted(file_index.values(), key=lambda r: (r["category"], r["sha256"]))
        by_hash = {r["sha256"]: r for r in assets}
        map_reports = {}
        for map_name, hashes in map_rows.items():
            selected = [by_hash[h] for h in hashes]
            map_dir = temp / "maps" / map_dirs[map_name]
            map_dir.mkdir(parents=True, exist_ok=True)
            record = {"map": map_name, "assets": hashes, "external_dependencies": map_external[map_name],
                      "package_bytes": sum(r["bytes"] for r in selected),
                      "categories": {cat: sum(r["bytes"] for r in selected if r["category"] == cat)
                                     for cat in sorted({r["category"] for r in selected})}}
            (map_dir / "manifest.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            map_reports[map_name] = record
        duplicated = [r for r in assets if r["source_count"] > 1]
        source_copy_bytes = sum(r["bytes"] * r["source_count"] for r in assets)
        unique_bytes = sum(r["bytes"] for r in assets)
        report = {"schema": SCHEMA, "plan_only": not copy_assets,
            "schema_revision": 2, "map_count": len(map_rows), "unique_asset_count": len(assets),
            "duplicate_asset_count": len(duplicated), "source_copy_bytes": source_copy_bytes,
            "deduplicated_package_bytes": unique_bytes,
            "estimated_disk_bytes_saved": source_copy_bytes - unique_bytes,
            "assets": assets, "maps": map_reports, "unresolved": unresolved,
            "memory_budget": {"ram_mb": ram_budget_mb, "vram_mb": vram_budget_mb,
                "status": "not_measured", "note": "Disk bytes are not a valid RAM or VRAM residency estimate."},
            "runtime_capabilities": {"native_zone_composition": "unverified", "safe_unload": "unavailable",
                "map_streaming": "unverified", "fastfile_load_overhead": "unmeasured",
                "fps_60_plus": "uncertified", "claim": "offline package planning only"}}
        (temp / "package_plan.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        temp.rename(out)
        return report
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--map", action="append", default=[], metavar="NAME=DEPENDENCIES_JSON")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--ram-budget-mb", type=int)
    ap.add_argument("--vram-budget-mb", type=int)
    ap.add_argument("--plan-only", action="store_true", help="write dependency references and estimates without copying assets")
    args = ap.parse_args(argv)
    maps = {}
    for item in args.map:
        if "=" not in item:
            ap.error("--map must be NAME=DEPENDENCIES_JSON")
        name, path = item.split("=", 1)
        if name in maps:
            ap.error(f"duplicate map: {name}")
        maps[name] = path
    result = prepare_asset_packages(maps, args.out, args.ram_budget_mb, args.vram_budget_mb,
                                   copy_assets=not args.plan_only)
    print(json.dumps({k: result[k] for k in ("schema", "map_count", "unique_asset_count",
        "duplicate_asset_count", "estimated_disk_bytes_saved", "runtime_capabilities")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
