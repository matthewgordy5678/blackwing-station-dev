"""Component 1: BO7 Asset Compiler.

Compiles ONE original textured model (.glb / .xmodel_export / .obj) plus its textures and GDT
material definitions into a checksummed `blackwing_asset_package/1` package (reusing
tools/loader_contract.py and tools/prepare_handoff.py).

Rules:
  - Preserves original model geometry, UVs/normals, and material/texture bindings.
  - NEVER substitutes stock BO7 models (`stock_substitution: false`).
  - Explicitly marks `runtime_ready: false` until a verified BO7 runtime backend exists.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import mmap
import os
from pathlib import Path
from pathlib import PurePosixPath, PureWindowsPath
import re
import shutil
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import loader_contract as LC  # noqa: E402


def _cancelled(cancel) -> bool:
    if cancel is None:
        return False
    if callable(cancel):
        return bool(cancel())
    if hasattr(cancel, "is_set"):
        return bool(cancel.is_set())
    return bool(cancel)


def _progress(callback, message: str, current=None, total=None) -> None:
    if callback:
        try:
            callback(message, current, total)
        except TypeError:
            callback(message)


def _roots_covered(requested, indexed) -> bool:
    """True when each requested source root is equal to or nested under an indexed root."""
    for root in requested:
        candidate = Path(root)
        covered = False
        for base in indexed:
            try:
                if candidate == Path(base) or candidate.is_relative_to(Path(base)):
                    covered = True
                    break
            except (OSError, ValueError):
                continue
        if not covered:
            return False
    return True


def discover_source_roots(source_map: str | Path, asset_roots=None, include_configured=True) -> list[Path]:
    """Locate editable map/shared asset roots without scanning compiled BO3 game archives."""
    source = Path(source_map).expanduser().resolve()
    candidates = [source.parent]
    markers = {"map_source", "model_export", "texture_assets", "art_assets", "source_data",
               "sound_assets", "raw", "zone_source", "scripts"}
    for parent in source.parent.parents:
        if any((parent / marker).is_dir() for marker in markers):
            candidates.append(parent)
            break
    if isinstance(asset_roots, (str, os.PathLike)):
        asset_roots = [asset_roots]
    candidates.extend(Path(root).expanduser().resolve() for root in (asset_roots or ()) if root)
    if include_configured:
        try:
            import bw_paths
            for key in ("bo3_project", "bo3_tools_root"):
                value = bw_paths.get(key)
                if value:
                    candidates.append(Path(value).expanduser().resolve())
        except (ImportError, OSError, ValueError):
            pass
    roots, seen = [], set()
    for root in candidates:
        try:
            key = os.path.normcase(os.path.realpath(os.fspath(root)))
            if root.is_dir() and key not in seen:
                roots.append(root)
                seen.add(key)
        except OSError:
            continue
    return roots


def _source_index(roots, progress=None, cancel=None):
    import asset_index
    return asset_index.scan_source_assets(roots, progress=progress, cancel=cancel)


def _parse_source_gdt(path: Path) -> dict:
    """Read editable material/image definitions while retaining unknown field names verbatim."""
    header = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
    field = re.compile(r'^"([^"\s]+)"\s+"((?:\\.|[^"\\])*)"', re.I)
    entries = {"material": [], "image": []}
    active = None
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return entries
    for raw in lines:
        line = raw.strip()
        if line.startswith("}"):
            active = None
            continue
        match = header.fullmatch(line)
        if match:
            active = {"kind": match.group(2).casefold(), "name": match.group(1),
                      "path": str(path.resolve()), "fields": {}}
            entries[active["kind"]].append(active)
            continue
        if active and (match := field.match(line)):
            active["fields"].setdefault(match.group(1), []).append(
                match.group(2).replace("\\\\", "\\").replace("\\\"", '"'))
    return entries


def _resolve_gdt_image(value: str, roots: list[Path], assets: list[dict]) -> tuple[Path | None, str, list[Path]]:
    value = str(value or "").strip().replace("\\", "/")
    win, posix = PureWindowsPath(value), PurePosixPath(value)
    if value and not (win.is_absolute() or win.drive or posix.is_absolute()) and ".." not in posix.parts:
        exact = []
        for root in roots:
            try:
                candidate = (root / Path(*posix.parts)).resolve()
                if candidate.is_relative_to(root.resolve()) and candidate.is_file():
                    exact.append(candidate)
            except (OSError, ValueError):
                continue
        exact = sorted(set(exact), key=lambda p: str(p).casefold())
        if len(exact) == 1:
            return exact[0], "resolved_exact_path", exact
        if len(exact) > 1:
            return None, "ambiguous_exact_path", exact
    stem = Path(value).stem.casefold()
    matches = sorted({Path(row["path"]) for row in assets
                      if row.get("kind") == "texture" and row.get("stem") == stem},
                     key=lambda p: str(p).casefold())
    if len(matches) == 1:
        return matches[0], "resolved_unique_stem", matches
    return None, "not_found" if not matches else "ambiguous_stem", matches


def resolve_gdt_material_channels(material_names, roots, source_index=None) -> dict:
    """Resolve all explicit GDT material fields, not only a color texture.

    Known field names receive a portable slot hint. Unknown fields keep their
    original names and values, and no BO7 material meaning is inferred.
    """
    import asset_index
    roots = [Path(root).resolve() for root in roots]
    source_index = source_index or _source_index(roots)
    assets = source_index.get("assets", [])
    gdt_paths = sorted({Path(row["path"]).resolve() for row in assets
                        if row.get("extension") == ".gdt"}, key=lambda p: str(p).casefold())
    materials, images = {}, {}
    for gdt in gdt_paths:
        parsed = _parse_source_gdt(gdt)
        for row in parsed["material"]:
            materials.setdefault(row["name"].casefold(), []).append(row)
        for row in parsed["image"]:
            images.setdefault(row["name"].casefold(), []).append(row)

    slots = {"colormap": "base_color", "basemap": "base_color", "normalmap": "normal",
             "specularmap": "specular", "glossmap": "gloss", "alphamap": "alpha"}
    report = {}
    for name in dict.fromkeys(str(x) for x in (material_names or []) if x):
        definitions = materials.get(name.casefold(), [])
        signatures = {json.dumps(row["fields"], sort_keys=True) for row in definitions}
        conflict = len(signatures) > 1
        channels = []
        for definition in definitions:
            for field_name, values in definition["fields"].items():
                for value in values:
                    image_defs = images.get(value.casefold(), [])
                    if image_defs:
                        for image in image_defs:
                            image_values = []
                            for field, rows in image["fields"].items():
                                if field.casefold() == "baseimage":
                                    image_values.extend(rows)
                            if not image_values:
                                channels.append({"source_field": field_name, "source_value": value,
                                    "image_asset": image["name"], "source_path": None,
                                    "resolution": "image_definition_has_no_baseImage",
                                    "slot_hint": slots.get(field_name.casefold()),
                                    "definition_source": definition["path"], "native_mapping": "unverified"})
                            for image_value in image_values:
                                resolved, status, choices = _resolve_gdt_image(image_value, roots, assets)
                                channels.append({"source_field": field_name, "source_value": value,
                                    "image_asset": image["name"], "image_value": image_value,
                                    "source_path": str(resolved) if resolved else None,
                                    "resolution": status, "candidate_paths": [str(x) for x in choices],
                                    "slot_hint": slots.get(field_name.casefold()),
                                    "definition_source": definition["path"], "native_mapping": "unverified"})
                    else:
                        # A field can point directly at an image path in some GDTs.
                        resolved, status, choices = _resolve_gdt_image(value, roots, assets)
                        path_like = "/" in value or "\\" in value or bool(Path(value).suffix)
                        channels.append({"source_field": field_name, "source_value": value,
                            "image_asset": None, "image_value": value if path_like else None,
                            "source_path": str(resolved) if resolved else None,
                            "resolution": status if path_like else "unresolved_asset_reference",
                            "candidate_paths": [str(x) for x in choices],
                            "slot_hint": slots.get(field_name.casefold()),
                            "definition_source": definition["path"], "native_mapping": "unverified"})
        texture_paths = sorted({row["source_path"] for row in channels if row.get("source_path")}, key=str.casefold)
        report[name] = {
            "status": "ambiguous_definition" if conflict else ("resolved" if definitions and texture_paths else
                      "definition_found_channels_missing" if definitions else "missing_definition"),
            "definition_sources": sorted({row["path"] for row in definitions}, key=str.casefold),
            "definition_conflict": conflict,
            "channels": channels,
            "resolved_texture_paths": [] if conflict else texture_paths,
            "candidate_texture_paths": texture_paths if conflict else [],
            "channel_mapping_status": "source GDT fields preserved; BO7 channel semantics unverified",
        }
    return report


def compile_map_asset_package(
    source_map: str | Path,
    out_dir: str | Path,
    source_roots=None,
    asset_refs: list[dict | str] | None = None,
    target: str = "bo7",
    include_configured: bool = True,
    cancel=None,
    progress=None,
    source_index=None,
    dependency_index=None,
) -> dict:
    """Package original map-associated assets and all resolved GDT image channels.

    Uses the existing source map dependency scanner and loader-contract manifest
    format. Source files are copied unchanged; conversion/reporting is explicitly
    offline. Existing output directories are left untouched.
    """
    try:
        import storage_manager as _sm
        _sm.require_space(out_dir, _sm._SPACE_MINIMUMS["conversion_gb"], "asset compilation")
    except ImportError:
        pass
    import cod_targets as CT
    import asset_index
    import bo3_map_intermediate as MI

    source = Path(source_map).expanduser().resolve(strict=True)
    out = Path(out_dir).expanduser().resolve()
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing package: {out}")
    roots = discover_source_roots(source, source_roots, include_configured=include_configured)
    if not roots:
        raise ValueError("No editable source roots found")
    target_id = CT.normalize_cod(target)
    compat = CT.check_compatibility("map", "bo3", target_id)
    source_index_reused = source_index is not None
    source_idx = source_index or _source_index(roots, progress=progress, cancel=cancel)
    indexed_roots = [Path(root).resolve() for root in source_idx.get("roots", [])]
    required_roots = [root.resolve() for root in roots]
    if not _roots_covered(required_roots, indexed_roots):
        raise ValueError("Supplied source index does not cover every requested asset root")
    _progress(progress, "Parsing editable map and shared dependencies")
    parsed = MI.parse_map(source)
    dependency_index_reused = dependency_index is not None
    map_index = dependency_index or MI.build_dependency_index([source], roots)
    indexed_dependency_roots = [Path(root).resolve() for root in map_index.get("roots", [])]
    if dependency_index is not None and not _roots_covered(required_roots, indexed_dependency_roots):
        raise ValueError("Supplied map dependency index does not cover every requested asset root")
    dependency_report = MI.dependency_scan(source, source_root=roots, asset_index=map_index)

    # Start with the established dependency scanner's exact file selections.
    selected: set[Path] = {source.resolve()}
    missing = list(dependency_report.get("unresolved_references", []))
    ambiguous = []
    for row in dependency_report.get("dependencies", []):
        candidate = Path(row.get("source_path", ""))
        if candidate.is_file():
            selected.add(candidate.resolve())
    for row in dependency_report.get("resolved_references", []):
        for raw in row.get("files", []):
            candidate = Path(raw)
            if candidate.is_file():
                selected.add(candidate.resolve())
        for raw in row.get("definition_sources", []):
            candidate = Path(raw)
            if candidate.is_file():
                selected.add(candidate.resolve())

    # Explicit map model references are checked against the complete indexed
    # BO3 pool; a basename collision is reported and all candidates are kept.
    source_refs = []
    explicit_materials = []
    for row in parsed.get("model_refs", []):
        model = str(row.get("model") or "")
        if model:
            is_prefab = model.casefold().endswith(".map") or "_prefabs/" in model.replace("\\", "/").casefold()
            source_refs.append({"kind": "map" if is_prefab else "model", "reference": model})
    for row in asset_refs or []:
        if isinstance(row, str):
            source_refs.append({"kind": "unknown", "reference": row})
        elif isinstance(row, dict):
            ref = row.get("reference") or row.get("name") or row.get("path")
            if ref:
                kind = str(row.get("kind") or "unknown")
                if kind.casefold() in {"material", "radiant_material", "material_name"} and not Path(str(ref)).is_file():
                    explicit_materials.append(str(ref))
                else:
                    source_refs.append({"kind": kind, "reference": str(ref)})

    role_alias = {"xmodel": "model", "model_export": "model", "prefab": "map",
                  "prefab_map": "map", "sound": "audio", "anim": "animation",
                  "radiant_material": "material_definition", "texture_material": "material_definition"}
    refs_report = []
    for number, ref in enumerate(source_refs, 1):
        if _cancelled(cancel):
            raise InterruptedError("Asset package build cancelled")
        value = str(ref["reference"]).replace("\\", "/")
        direct = Path(value)
        if direct.is_absolute() and direct.is_file():
            matches = [direct.resolve()]
        else:
            stem = Path(value).stem.casefold()
            wanted = role_alias.get(str(ref["kind"]).casefold(), str(ref["kind"]).casefold())
            matches = [Path(row["path"]).resolve() for row in source_idx["assets"]
                       if row["stem"] == stem and (not wanted or wanted == "unknown" or row["kind"] == wanted)]
            rel = value.lstrip("/").casefold()
            exact = [Path(row["path"]).resolve() for row in source_idx["assets"]
                     if row["relative_path"].casefold() == rel and (not wanted or wanted == "unknown" or row["kind"] == wanted)]
            if len(exact) == 1:
                matches = exact
        matches = sorted(set(matches), key=lambda p: str(p).casefold())
        if len(matches) == 1:
            selected.update(matches)
            status = "resolved"
        elif matches:
            selected.update(matches)
            status = "ambiguous"
            ambiguous.append({"kind": ref["kind"], "reference": value, "candidates": [str(p) for p in matches]})
        else:
            status = "missing"
            missing.append({"kind": ref["kind"], "reference": value})
        refs_report.append({"kind": ref["kind"], "reference": value, "status": status,
                            "candidate_paths": [str(p) for p in matches]})
        if number % 40 == 0:
            _progress(progress, "Resolving model and prefab references", number, len(source_refs))

    material_names = list(parsed.get("materials", [])) + explicit_materials
    material_channels = resolve_gdt_material_channels(material_names, roots, source_idx)
    resolved_material_names = set()
    explicit_material_keys = {name.casefold() for name in explicit_materials}
    for name, material in material_channels.items():
        if material.get("definition_sources") and not material.get("definition_conflict"):
            resolved_material_names.add(name.casefold())
        if name.casefold() in explicit_material_keys:
            status = "ambiguous" if material.get("definition_conflict") else (
                "resolved" if material.get("definition_sources") else "missing")
            refs_report.append({"kind": "material", "reference": name, "status": status,
                                "candidate_paths": material.get("definition_sources", [])})
            if status == "missing":
                missing.append({"kind": "material", "reference": name})
            elif status == "ambiguous":
                ambiguous.append({"kind": "material", "reference": name,
                                  "candidates": material.get("definition_sources", [])})
    missing = [row for row in missing if not (
        str(row.get("kind", "")).casefold() in {"radiant_material", "material", "texture_material"}
        and str(row.get("reference", "")).casefold() in resolved_material_names)]
    for material in material_channels.values():
        selected.update(Path(p).resolve() for p in material.get("definition_sources", []) if Path(p).is_file())
        selected.update(Path(p).resolve() for p in material.get("resolved_texture_paths", []) if Path(p).is_file())
        selected.update(Path(p).resolve() for p in material.get("candidate_texture_paths", []) if Path(p).is_file())

    # Known source references from map scripts and dependency reports remain
    # records even when the format is unknown; do not turn unknown into a guess.
    selected = sorted({p.resolve() for p in selected if p.is_file()}, key=lambda p: str(p).casefold())
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=f".{out.name}.", suffix=".assetpkg.tmp", dir=out.parent))
    if temp.parent != out.parent:
        raise RuntimeError("Temporary package path escaped output directory")
    packaged, path_to_package = [], {}
    try:
        for number, source_file in enumerate(selected, 1):
            if _cancelled(cancel):
                raise InterruptedError("Asset package build cancelled")
            root_index = None
            relative = None
            for i, root in enumerate(roots):
                try:
                    relative = source_file.relative_to(root.resolve())
                    root_index = i
                    break
                except ValueError:
                    continue
            if root_index is None:
                rel = Path("linked_assets") / _sha256(source_file)[:12] / source_file.name
            else:
                rel = Path("source_assets") / f"root_{root_index:02d}" / relative
            rel = Path(rel.as_posix())
            if rel.is_absolute() or any(part in ("", ".", "..") for part in rel.parts):
                raise ValueError(f"Unsafe package output path for source asset: {source_file}")
            target_path = temp / rel
            target_path.parent.mkdir(parents=True, exist_ok=True)
            digest = _sha256(source_file)
            shutil.copy2(source_file, target_path)
            if _sha256(target_path) != digest:
                raise IOError(f"Original asset copy failed SHA-256 verification: {source_file}")
            record = {"source_path": str(source_file), "package_path": rel.as_posix(),
                      "role": _source_role(source_file), "bytes": source_file.stat().st_size,
                      "sha256": digest, "original_bytes_preserved": True}
            packaged.append(record)
            path_to_package[source_file.resolve()] = rel.as_posix()
            if number % 40 == 0 or number == len(selected):
                _progress(progress, "Copying original source assets", number, len(selected))

        # Build a graph compatible with the existing offline package API.
        assets_spec, file_ids, gdt_to_materials = [], {}, {}
        material_asset_ids = {}
        for name, data in material_channels.items():
            sources = [Path(p).resolve() for p in data.get("definition_sources", []) if Path(p).resolve() in path_to_package]
            tex_paths = [Path(p).resolve() for p in data.get("resolved_texture_paths", []) if Path(p).resolve() in path_to_package]
            if not sources:
                continue
            aid = _package_asset_id("material", name, sources[0])
            material_asset_ids[name.casefold()] = aid
            for source_file in sources:
                gdt_to_materials.setdefault(source_file, set()).add(aid)
            deps = []
            for tex in tex_paths:
                tid = file_ids.get(tex)
                if not tid:
                    tid = _package_asset_id("texture", tex.stem, tex)
                    file_ids[tex] = tid
                    assets_spec.append({"id": tid, "kind": "texture", "files": [path_to_package[tex]], "dependencies": [],
                                        "source_format": tex.suffix.casefold(), "runtime_ready": False})
                if tid not in deps:
                    deps.append(tid)
            assets_spec.append({"id": aid, "kind": "material",
                "files": list(dict.fromkeys(path_to_package[p] for p in sources)),
                "dependencies": deps, "source_material": name,
                "source_channels": data.get("channels", []),
                "definition_conflict": data.get("definition_conflict", False),
                "native_mapping": "unverified"})

        for record in packaged:
            file_path = Path(record["source_path"]).resolve()
            if file_path == source.resolve() or file_path in file_ids:
                continue
            if file_path.suffix.casefold() == ".gdt" and file_path in gdt_to_materials:
                continue
            kind = _contract_kind(record["role"])
            aid = _package_asset_id(kind, file_path.stem, file_path)
            file_ids[file_path] = aid
            assets_spec.append({"id": aid, "kind": kind, "files": [record["package_path"]],
                                "dependencies": [], "source_format": file_path.suffix.casefold(),
                                "runtime_ready": False})

        # Material GDT dependencies may refer to a texture file already added;
        # link the mapped textures without duplicating files or changing bytes.
        map_id = _package_asset_id("map", source.stem, source)
        map_path = path_to_package[source.resolve()]
        map_deps = []
        for aid in [*material_asset_ids.values()]:
            if aid not in map_deps:
                map_deps.append(aid)
        for ref in refs_report:
            for raw in ref.get("candidate_paths", []):
                aid = file_ids.get(Path(raw).resolve())
                if aid and aid != map_id and aid not in map_deps:
                    map_deps.append(aid)
        for record in packaged:
            path = Path(record["source_path"]).resolve()
            aid = file_ids.get(path)
            if aid and aid != map_id and aid not in map_deps:
                map_deps.append(aid)
        assets_spec.append({"id": map_id, "kind": "map", "files": [map_path],
                            "dependencies": map_deps, "source_format": "iwmap 4",
                            "geometry_owner": "world_compiler", "runtime_ready": False})

        lc_report = LC.build_asset_package(temp, {"assets": assets_spec})
        package_status = "source_package_ready" if not missing and not ambiguous else "source_package_ready_with_gaps"
        report = {
            "schema": "bo7_asset_compiler_report/2",
            "compiled_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "target": target_id,
            "target_compat": compat,
            "asset_name": source.stem,
            "out_dir": str(out),
            "package_path": str(out),
            "status": package_status,
            "native_ready": False,
            "mode": "source_preserving_map_asset_package",
            "source_map": {"path": str(source), "sha256": _sha256(source), "format": parsed.get("format")},
            "source_roots": [str(root) for root in roots],
            "source_asset_index": {"total": source_idx.get("total", 0), "counts": source_idx.get("counts", {})},
            "source_index_reused": source_index_reused,
            "dependency_index_reused": dependency_index_reused,
            "asset_count": len(assets_spec),
            "source_file_count": len(packaged),
            "source_files": packaged,
            "references": refs_report,
            "materials": material_channels,
            "unresolved_references": missing,
            "ambiguous_references": ambiguous,
            "loader_contract": lc_report,
            "stock_substitution": False,
            "runtime_ready": False,
            "verified_in_game": False,
            "native_format": "unverified; bundle contains original BO3 sources and portable metadata only",
            "native_registration": "blocked_missing_verified_bo7_writer_and_runtime_contract",
            "required_runtime_mappings": [
                "Supported BO7 model encoding and writer contract",
                "Material schema and per-channel texture registration semantics",
                "Asset package/zone schema, dependency order, and compiler interface",
                "Documented runtime registration/spawn-by-name interface",
                "Collision and navigation format contracts (separate from visual model data)",
            ],
            "note": "Offline package validation does not prove native loading. No BO7 proprietary writer was implemented.",
        }
        (temp / "asset_compiler_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        os.replace(temp, out)
        return report
    except BaseException:
        if temp.exists() and temp.parent == out.parent:
            shutil.rmtree(temp, ignore_errors=True)
        raise


def compile_map_assets(source_map, output_dir, source_roots=None, asset_refs=None,
                       target="bo7", include_configured=True, cancel=None, progress=None,
                       source_index=None, dependency_index=None) -> dict:
    """Stable project-orchestrator API for per-map source asset compilation.

    Returns the complete fidelity/dependency report and the published package
    path. The package is portable/offline; ``native_ready`` remains false until
    a verified BO7 writer and runtime registration contract are integrated.
    """
    report = compile_map_asset_package(
        source_map, output_dir, source_roots=source_roots, asset_refs=asset_refs,
        target=target, include_configured=include_configured, cancel=cancel, progress=progress,
        source_index=source_index, dependency_index=dependency_index)
    report["status"] = "source_package_ready" if not report["unresolved_references"] and not report["ambiguous_references"] else "source_package_ready_with_gaps"
    report["package_path"] = str(Path(output_dir).expanduser().resolve())
    report["native_ready"] = False
    return report


def _source_role(path: Path) -> str:
    import asset_index
    return asset_index.SOURCE_SUFFIX_KINDS.get(path.suffix.casefold(), "unknown")


def _contract_kind(role: str) -> str:
    return {"material_definition": "material", "map": "map", "model": "model",
            "texture": "texture", "animation": "animation", "audio": "audio",
            "script": "script", "collision": "collision", "navigation": "navigation"}.get(role, "prop")


def _package_asset_id(kind: str, name: str, path: Path) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.:-]+", "_", str(name)).strip("_:.") or "asset"
    identity = hashlib.sha256((os.path.normcase(str(path.resolve())) + "\0" + _sha256(path)).encode("utf-8")).hexdigest()[:10]
    return f"{kind}:{slug}:{identity}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _inspect_model(model_path: Path) -> dict:
    ext = model_path.suffix.lower()
    info = {"format": ext, "bytes": model_path.stat().st_size, "sha256": _sha256(model_path), "materials": {}}
    if ext == ".glb":
        try:
            import prepare_handoff as PH
            info["materials"] = PH.inspect_glb(model_path.read_bytes())
        except Exception as e:  # noqa: BLE001
            info["glb_inspect_note"] = str(e)
    elif ext == ".obj":
        text = model_path.read_text(encoding="utf-8", errors="ignore")
        verts = sum(1 for ln in text.splitlines() if ln.startswith("v "))
        faces = sum(1 for ln in text.splitlines() if ln.startswith("f "))
        uvs = sum(1 for ln in text.splitlines() if ln.startswith("vt "))
        norms = sum(1 for ln in text.splitlines() if ln.startswith("vn "))
        mtls = sorted({ln.split(None, 1)[1].strip() for ln in text.splitlines() if ln.startswith("usemtl ") and len(ln.split(None, 1)) > 1})
        info.update({"vertices": verts, "faces": faces, "uvs": uvs, "normals": norms, "material_slots": mtls})
    elif ext == ".xmodel_export":
        text = model_path.read_text(encoding="utf-8", errors="ignore")
        info["has_bones"] = "NUMBONES" in text
        info["has_verts"] = "NUMVERTS" in text
        info["has_faces"] = "NUMFACES" in text
    return info


def _source_geometry_counts(model_path: Path) -> dict:
    """Count source geometry for an offline budget estimate without changing the source.

    OBJ polygon faces are counted as the fan-triangulated triangle count (n - 2).
    GLB counts come from the declared POSITION/index accessor counts for triangle-list
    primitives. Unsupported GLB primitive modes are reported instead of guessed.
    These are source/package planning metrics, not rendered-triangle or BO7-runtime
    measurements.
    """
    ext = model_path.suffix.casefold()
    if ext == ".obj":
        vertices = faces = triangles = 0
        malformed_faces = 0
        with model_path.open("r", encoding="utf-8", errors="replace") as stream:
            for line in stream:
                row = line.partition("#")[0].strip()
                if not row:
                    continue
                fields = row.split()
                if fields[0] == "v":
                    vertices += 1
                elif fields[0] == "f":
                    faces += 1
                    corners = len(fields) - 1
                    if corners < 3:
                        malformed_faces += 1
                    else:
                        triangles += corners - 2
        return {
            "format": ext, "vertex_count": vertices,
            "face_count": faces, "triangle_count": triangles,
            "count_status": "estimated_from_obj_face_arity" if not malformed_faces else "partial_malformed_faces",
            "malformed_face_count": malformed_faces,
            "evidence": "source OBJ records; polygon fan-triangulation estimate",
        }
    if ext == ".glb":
        try:
            from bo7_native import xmodel_payload_adapter as XPA
            with model_path.open("rb") as stream:
                with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mapped:
                    document, binary = XPA._read_glb_json_and_bin(mapped)
                    try:
                        accessors = document.get("accessors") or []
                        meshes = document.get("meshes") or []
                        vertices = triangles = unsupported_modes = primitive_count = 0
                        mesh_triangles: list[int] = []
                        for mesh in meshes:
                            mesh_triangles.append(0)
                            for primitive in mesh.get("primitives") or []:
                                primitive_count += 1
                                mode = primitive.get("mode", 4)
                                attrs = primitive.get("attributes") or {}
                                pos_accessor = attrs.get("POSITION")
                                if not isinstance(pos_accessor, int) or not 0 <= pos_accessor < len(accessors):
                                    raise ValueError("GLB primitive has no valid POSITION accessor")
                                vertex_count = accessors[pos_accessor].get("count")
                                if not isinstance(vertex_count, int) or vertex_count < 0:
                                    raise ValueError("GLB POSITION accessor has an invalid count")
                                vertices += vertex_count
                                if mode == 4:
                                    index_accessor = primitive.get("indices")
                                    element_count = vertex_count
                                    if index_accessor is not None:
                                        if not isinstance(index_accessor, int) or not 0 <= index_accessor < len(accessors):
                                            raise ValueError("GLB primitive has an invalid index accessor")
                                        element_count = accessors[index_accessor].get("count")
                                    if not isinstance(element_count, int) or element_count < 0 or element_count % 3:
                                        raise ValueError("GLB triangle-list element count is invalid")
                                    mesh_triangles[-1] += element_count // 3
                                    triangles += element_count // 3
                                else:
                                    unsupported_modes += 1
                        mesh_reference_count = 0
                        instanced_triangles = 0
                        for node in document.get("nodes") or []:
                            mesh_index = node.get("mesh") if isinstance(node, dict) else None
                            if mesh_index is not None:
                                if not isinstance(mesh_index, int) or not 0 <= mesh_index < len(mesh_triangles):
                                    raise ValueError("GLB node has an invalid mesh reference")
                                mesh_reference_count += 1
                                instanced_triangles += mesh_triangles[mesh_index]
                        return {
                            "format": ext, "vertex_count": vertices,
                            "triangle_count": triangles,
                            "node_mesh_reference_count": mesh_reference_count,
                            "node_referenced_triangle_count": instanced_triangles,
                            "primitive_count": primitive_count,
                            "unsupported_primitive_mode_count": unsupported_modes,
                            "count_status": "accessor_counts" if not unsupported_modes else "partial_unsupported_primitive_modes",
                            "evidence": "embedded GLB accessor counts; node references reported separately",
                        }
                    finally:
                        binary.release()
        except Exception as exc:  # malformed or unsupported source stays packageable, but uncounted
            return {"format": ext, "vertex_count": None, "triangle_count": None,
                    "count_status": "unavailable", "reason": str(exc),
                    "evidence": "offline structural count unavailable; no geometry inferred"}
    return {"format": ext, "vertex_count": None, "triangle_count": None,
            "count_status": "unsupported_source_format",
            "evidence": "no count inferred for this source format"}


def _geometry_budget_report(model_path: Path, profile_name: str = "balanced", lod0_triangle_budget: int | None = None) -> dict:
    """Build a deterministic offline per-model budget and LOD target estimate.

    LOD counts are projections of the existing model_convert profile ratios. This
    asset packager does not generate or simplify LOD geometry; actual output counts
    belong to the model conversion report.
    """
    geometry = _source_geometry_counts(model_path)
    try:
        import model_convert as MC
        profile = MC.quality_preset_settings(profile_name)
    except Exception as exc:
        raise ValueError(f"Cannot load existing model-converter LOD profile {profile_name!r}: {exc}") from exc
    source_triangles = geometry.get("triangle_count")
    lod_estimates = []
    if isinstance(source_triangles, int):
        for index, ratio in enumerate(profile["lods"]):
            lod_estimates.append({
                "lod": index, "configured_ratio": float(ratio),
                "estimated_triangle_target": max(1, math.ceil(source_triangles * float(ratio))) if source_triangles else 0,
            })
    if lod0_triangle_budget is not None:
        if isinstance(lod0_triangle_budget, bool) or not isinstance(lod0_triangle_budget, int) or lod0_triangle_budget <= 0:
            raise ValueError("lod0_triangle_budget must be a positive integer")
        budget_status = "unknown_source_count" if source_triangles is None else (
            "over_budget" if source_triangles > lod0_triangle_budget else "within_budget")
        remaining = None if source_triangles is None else max(0, lod0_triangle_budget - source_triangles)
    else:
        budget_status, remaining = "not_configured", None
    return {
        "schema": "blackwing_geometry_budget_report/1",
        "evidence_level": "offline_source_estimate",
        "model_source": str(model_path),
        "source_geometry": geometry,
        "lod_profile": profile["name"],
        "lod_profile_ratios_source": "tools/model_convert.py quality_preset_settings",
        "estimated_lod_targets": lod_estimates,
        "lod_geometry_generated": False,
        "lod0_triangle_budget": lod0_triangle_budget,
        "lod0_budget_status": budget_status,
        "lod0_triangles_remaining": remaining,
        "runtime_measurement": False,
        "native_bo7_verified": False,
        "limitations": "LOD targets are ratio projections from source counts, not simplified output or BO7 draw-call/runtime counts.",
    }


def compile_model_package(
    asset_name: str,
    model_path: str | Path,
    out_dir: str | Path,
    textures: list[str | Path] | None = None,
    gdt_path: str | Path | None = None,
    target: str = "bo7",
    lod_profile: str = "balanced",
    lod0_triangle_budget: int | None = None,
) -> dict:
    """Compile one original textured model + textures + optional GDT for any of the 9 supported CoD targets."""
    try:
        import storage_manager as _sm
        _sm.require_space(out_dir, _sm._SPACE_MINIMUMS["conversion_gb"], "model compilation")
    except ImportError:
        pass
    import cod_targets as CT
    tid = CT.normalize_cod(target)
    compat = CT.check_compatibility("model", "bo3", tid)
    model_p = Path(model_path).resolve()
    if not model_p.is_file():
        raise FileNotFoundError(f"Original model file not found: {model_p}")

    # Validate/profile the source before creating or modifying an output package.
    geometry_budget = _geometry_budget_report(model_p, lod_profile, lod0_triangle_budget)
    if (not str(asset_name).strip() or str(asset_name) in (".", "..")
            or any(ch in str(asset_name) for ch in '/\\:')):
        raise ValueError("asset_name must be a single filename component")
    texture_paths = [Path(t).resolve() for t in (textures or [])]
    for tp in texture_paths:
        if not tp.is_file():
            raise FileNotFoundError(f"Texture file not found: {tp}")
    # Package paths use the basename and asset ids use the stem, so either
    # collision would silently overwrite a texture / duplicate an id.
    for label, keys in (("basename", [p.name.casefold() for p in texture_paths]),
                        ("stem", [p.stem.casefold() for p in texture_paths])):
        if len(keys) != len(set(keys)):
            raise ValueError(f"Duplicate texture {label} would collide in the package")

    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "models").mkdir(exist_ok=True)
    (out / "textures").mkdir(exist_ok=True)
    (out / "materials").mkdir(exist_ok=True)

    # Copy original model (never substitute a stock BO7 model)
    rel_model = f"models/{model_p.name}"
    shutil.copy2(model_p, out / rel_model)
    model_info = _inspect_model(out / rel_model)

    assets_spec: list[dict] = []
    tex_ids: list[str] = []
    for tp in texture_paths:
        rel_tex = f"textures/{tp.name}"
        shutil.copy2(tp, out / rel_tex)
        tex_id = f"tex:{asset_name}:{tp.stem}"
        tex_ids.append(tex_id)
        assets_spec.append({"id": tex_id, "kind": "texture", "files": [rel_tex], "dependencies": []})

    mat_deps = list(tex_ids)
    mat_files: list[str] = []
    if gdt_path:
        gp = Path(gdt_path).resolve()
        if not gp.is_file():
            raise FileNotFoundError(f"GDT file not found: {gp}")
        rel_gdt = f"materials/{gp.name}"
        shutil.copy2(gp, out / rel_gdt)
        mat_files.append(rel_gdt)

    mat_desc = {
        "schema": "bo7_compiled_material/1",
        "asset_name": asset_name,
        "textures": tex_ids,
        "gdt_source": Path(gdt_path).name if gdt_path else None,
        "model_material_info": model_info.get("materials") or model_info.get("material_slots") or [],
        "stock_substitution": False,
    }
    rel_mat = f"materials/{asset_name}.material.json"
    (out / rel_mat).write_text(json.dumps(mat_desc, indent=2), encoding="utf-8")
    mat_files.append(rel_mat)

    mat_id = f"mat:{asset_name}"
    assets_spec.append({"id": mat_id, "kind": "material", "files": mat_files, "dependencies": mat_deps})

    model_id = f"model:{asset_name}"
    assets_spec.append({"id": model_id, "kind": "model", "files": [rel_model], "dependencies": [mat_id]})

    lc_report = LC.build_asset_package(out, {"assets": assets_spec})

    report = {
        "schema": "bo7_asset_compiler_report/1",
        "compiled_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "target": tid,
        "target_compat": compat,
        "asset_name": asset_name,
        "out_dir": str(out),
        "model_info": model_info,
        "geometry_budget": geometry_budget,
        "loader_contract": lc_report,
        "stock_substitution": False,
        "runtime_ready": False,
        "verified_in_game": False,
        "note": (
            f"Original textured model compiled and SHA-256 validated offline for {tid.upper()}; "
            + ("requires Mod Tools linking & in-game test." if compat["limits"]["models"] else "target cannot load custom 3D models at runtime.")
        ),
    }
    (out / "asset_compiler_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Component 1: BO7 Native Asset Compiler (1 original textured model)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--texture", action="append", default=[])
    ap.add_argument("--gdt", default=None)
    ap.add_argument("--lod-profile", choices=("original_fidelity", "balanced", "performance"), default="balanced",
                    help="Use an existing model-converter LOD ratio profile for offline target-count estimates only.")
    ap.add_argument("--lod0-triangle-budget", type=int, default=None,
                    help="Optional project budget for source LOD0 triangles; not a verified BO7 limit.")
    args = ap.parse_args(argv)
    r = compile_model_package(args.name, args.model, args.out, textures=args.texture, gdt_path=args.gdt,
                              lod_profile=args.lod_profile, lod0_triangle_budget=args.lod0_triangle_budget)
    print(json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
