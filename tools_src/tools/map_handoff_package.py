"""Create a portable offline handoff ZIP for a Blackwing Map Maker project.

This packages the project data and any available source / visual conversion outputs. It does not build or install a
Kronos mod, and the converted model data is not currently loaded by BO7.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import struct
import sys
import zipfile
from urllib.parse import unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def resolve_path(value, project_path):
    if not value:
        return None
    value = os.path.expandvars(os.path.expanduser(str(value)))
    if os.path.isabs(value) and os.path.isfile(value):
        return os.path.abspath(value)
    candidates = (os.path.join(os.path.dirname(project_path), value), os.path.join(ROOT, value))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_scene_json(source):
    """Read the scene metadata without reading a GLB's binary geometry chunk."""
    with open(source, "rb") as stream:
        if source.lower().endswith(".gltf"):
            document = json.load(stream)
        else:
            header = stream.read(20)
            if len(header) != 20:
                raise ValueError("truncated GLB header")
            magic, version, size, json_size, kind = struct.unpack("<4sIII4s", header)
            if (magic, version, kind) != (b"glTF", 2, b"JSON"):
                raise ValueError("expected a glTF 2 GLB with a JSON chunk")
            if size != os.fstat(stream.fileno()).st_size or json_size > size - 20:
                raise ValueError("invalid GLB chunk size")
            document = json.loads(stream.read(json_size))
    if not isinstance(document, dict):
        raise ValueError("expected a glTF document object")
    return document


def inside_root(root, path):
    try:
        return os.path.commonpath((root, path)) == root
    except ValueError:
        return False


def scene_payloads(source, asset_root, missing, prefix="source", mesh_kind="source_mesh"):
    """Preserve scene dependencies within the source or selected asset folder."""
    source_dir = os.path.dirname(source)
    source_entry = (prefix + "/" + os.path.basename(source), source, mesh_kind)
    is_obj = source.lower().endswith(".obj")
    if not is_obj and not source.lower().endswith((".gltf", ".glb")):
        return [source_entry]

    root = source_dir
    if asset_root:
        selected = os.path.abspath(os.path.expandvars(os.path.expanduser(asset_root)))
        if inside_root(os.path.normcase(selected), os.path.normcase(source)):
            root = selected
    root_real = os.path.normcase(os.path.realpath(root))

    def entry(path, kind):
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        return (prefix + "/" + relative, path, kind)

    payloads = [entry(source, mesh_kind)]
    if is_obj:
        import visual_bundle as visuals

        def add_obj_reference(owner, reference, kind):
            if os.path.isabs(reference) or ":" in reference or "\0" in reference:
                missing.append("Expected a relative OBJ dependency: %s" % reference)
                return None
            path = visuals.wavefront_path(owner, reference)
            if (not inside_root(os.path.normcase(root), os.path.normcase(path))
                    or not inside_root(root_real, os.path.normcase(os.path.realpath(path)))):
                missing.append("OBJ dependency outside source folder: %s" % reference)
            elif not os.path.isfile(path):
                missing.append("OBJ dependency missing: %s" % reference)
            else:
                payloads.append(entry(path, kind))
                return path
            return None

        try:
            for reference in visuals.material_references(source):
                library = add_obj_reference(source, reference, "scene_material")
                if not library:
                    continue
                for material in visuals.read_mtl(library).values():
                    for _, texture in material["map_refs"].values():
                        add_obj_reference(library, texture, "scene_texture")
        except (OSError, ValueError) as exc:
            missing.append("Could not read OBJ dependencies: %s" % exc)
        return payloads

    try:
        document = read_scene_json(source)
    except (OSError, ValueError) as exc:
        missing.append("Could not read scene dependencies: %s" % exc)
        return payloads
    for section, kind in (("images", "scene_texture"), ("buffers", "scene_buffer")):
        records = document.get(section, [])
        if not isinstance(records, list):
            missing.append("Invalid glTF %s list in %s." % (section, os.path.basename(source)))
            continue
        for index, record in enumerate(records):
            label = "glTF %s[%d]" % (section, index)
            if not isinstance(record, dict):
                missing.append("Invalid %s record." % label)
                continue
            if "uri" not in record:
                continue  # Buffer or image data is already in the scene.
            uri = record["uri"]
            if isinstance(uri, str) and uri.lower().startswith("data:"):
                continue
            if not isinstance(uri, str) or not uri:
                missing.append("Invalid URI for %s." % label)
                continue
            try:
                parts = urlsplit(uri)
                relative = unquote(parts.path, errors="strict")
            except ValueError:
                missing.append("Invalid URI for %s." % label)
                continue
            if (parts.scheme or parts.netloc or parts.query or parts.fragment or not relative
                    or relative.startswith("/") or any(c in relative for c in ("\\", ":", "\0"))):
                missing.append("Expected a local relative file for %s." % label)
                continue
            path = os.path.abspath(os.path.join(source_dir, relative))
            if (not inside_root(os.path.normcase(root), os.path.normcase(path))
                    or not inside_root(root_real, os.path.normcase(os.path.realpath(path)))):
                missing.append("%s is outside the source folder: %s" % (label, relative))
            elif not os.path.isfile(path):
                missing.append("%s file missing: %s" % (label, relative))
            else:
                payloads.append(entry(path, kind))
    return payloads


def payload_files(project_path, project, asset_root=None):
    """Return file payloads, missing input notes, and any separate visual scene reference."""
    payloads = [("project/" + os.path.basename(project_path), project_path, "map_project")]
    missing = []
    visual_reference = None
    imp = project.get("import") or {}
    source = resolve_path(imp.get("source"), project_path)
    markers = resolve_path(imp.get("markers"), project_path)
    try:
        import visual_bundle as visual_bundle_tool
        source = visual_bundle_tool.handoff_file(project, project_path, "source_mesh") or source
        markers = visual_bundle_tool.handoff_file(project, project_path, "source_markers") or markers
        if source is None:
            candidate = visual_bundle_tool.source_mesh(project, project_path=project_path)
            if os.path.isfile(candidate):
                source = os.path.abspath(candidate)
    except Exception as exc:  # optional lookup for non-import projects
        visual_bundle_tool = None
        missing.append("Could not resolve source mesh: %s" % exc)

    if source and not os.path.isfile(source):
        source = None
    if markers and not os.path.isfile(markers):
        markers = None
    if source:
        payloads.extend(scene_payloads(source, asset_root, missing))
        if visual_bundle_tool is not None:
            try:
                scene = visual_bundle_tool.visual_scene_for_layout(project, source, project_path=project_path)
                if scene and os.path.isfile(scene["path"]):
                    art = scene_payloads(scene["path"], asset_root, missing,
                                         prefix="visual_source", mesh_kind="visual_source_scene")
                    payloads.extend(art)
                    visual_reference = {key: scene[key] for key in ("units", "up", "scale", "mirror_y", "keep_sky")}
                    visual_reference["path"] = art[0][0]
                elif scene:
                    missing.append("Recorded visual scene not found: %s" % scene["path"])
            except (OSError, ValueError) as exc:
                missing.append("Could not read visual scene settings: %s" % exc)
    elif imp.get("source"):
        missing.append("Recorded source mesh not found: %s" % imp["source"])

    if markers:
        payloads.append(("markers/" + os.path.basename(markers), markers, "source_markers"))
    elif imp.get("markers"):
        missing.append("Marker file not found: %s" % imp.get("markers"))

    if source:
        try:
            if visual_bundle_tool is None:
                import visual_bundle as visual_bundle_tool
            bundle_dir = visual_bundle_tool.default_out(project, source)
        except Exception as exc:  # optional tool discovery; do not fail the handoff
            bundle_dir = None
            missing.append("Could not locate visual bundle outputs: %s" % exc)
        if bundle_dir and os.path.isdir(bundle_dir):
            for current, dirs, files in os.walk(bundle_dir):
                dirs.sort(key=str.casefold)
                for filename in sorted(files, key=str.casefold):
                    local = os.path.join(current, filename)
                    rel = os.path.relpath(local, bundle_dir).replace("\\", "/")
                    payloads.append(("visual_bundle/" + rel, local, "visual_bundle"))
        else:
            missing.append("No visual_bundle found; run the Map Maker 3D export first to include source visuals.")
        try:
            import bw_paths
            map_key = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(project.get("map") or "")).strip("._") or "map"
            real_art_dir = os.path.join(bw_paths.map_export(), map_key, "real_art")
            real_art_manifest = os.path.join(real_art_dir, "real_art_manifest.json")
            if os.path.isfile(real_art_manifest):
                payloads.append(("real_art/real_art_manifest.json", real_art_manifest, "bo3_real_art_manifest"))
                with open(real_art_manifest, encoding="utf-8") as stream:
                    real_art = json.load(stream)
                root_real = os.path.normcase(os.path.realpath(real_art_dir))
                for model in real_art.get("models", []):
                    local = model.get("output_glb")
                    if not local or not os.path.isfile(local) or os.path.islink(local):
                        continue
                    identity = os.path.normcase(os.path.realpath(local))
                    try:
                        if os.path.commonpath((root_real, identity)) != root_real:
                            continue
                    except ValueError:
                        continue
                    rel = os.path.relpath(local, real_art_dir).replace("\\", "/")
                    payloads.append(("real_art/" + rel, local, "bo3_real_art_preview"))
            else:
                missing.append("No real-art preview export found; use the BO3 assets tab's GLB preview action if desired.")
        except Exception as exc:
            missing.append("Could not locate BO3 real-art previews: %s" % exc)
    else:
        missing.append("No import source mesh is recorded; only project data can be packaged for this project.")

    # Stable paths and no duplicates if a project references the same file more than once.
    unique = {}
    for archive_name, local, kind in payloads:
        unique.setdefault(archive_name, (local, kind))
    return [(name, local, kind) for name, (local, kind) in sorted(unique.items())], missing, visual_reference


def source_asset_report(project, asset_root):
    """Build a filename-only dependency index from the optional source folder scan."""
    if not asset_root:
        return None
    asset_root = os.path.abspath(os.path.expandvars(os.path.expanduser(asset_root)))
    if not os.path.isdir(asset_root):
        raise ValueError("Source asset scan folder no longer exists: %s" % asset_root)
    import map_maker_core as M

    formats = {
        ".xmodel_export": ("model", "xmodel_export"), ".obj": ("model", "obj"),
        ".glb": ("model", "glb"), ".gltf": ("model", "gltf"), ".cast": ("model", "cast"),
        ".mtl": ("material", "mtl"), ".png": ("texture", "png"),
        ".tga": ("texture", "tga"), ".dds": ("texture", "dds"),
    }
    index = {}
    for current, dirs, files in os.walk(asset_root):
        dirs.sort(key=str.casefold)
        for filename in files:
            stem, ext = os.path.splitext(filename)
            ext = ext.casefold()
            if ext not in formats:
                continue
            kind, fmt = formats[ext]
            entry = {"kind": kind, "format": fmt, "path": os.path.join(current, filename)}
            index.setdefault(stem.casefold(), []).append(entry)
    for entries in index.values():
        entries.sort(key=lambda item: (item["format"], item["path"].casefold()))

    fields = ("map", "host_map", "dependency_scope", "source_model", "placements", "route_now", "bo7_standin",
              "source_model_status", "source_model_paths", "source_texture_count", "source_texture_paths",
              "source_material_paths", "limitation")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    matched_assets = {}
    for asset in M.bo3_assets(project):
        files = index.get(str(asset.get("bo3", "")).casefold(), [])
        models = [item for item in files if item["kind"] == "model"]
        textures = [item for item in files if item["kind"] == "texture"]
        materials = [item for item in files if item["kind"] == "material"]
        for item in files:
            path = os.path.abspath(item["path"])
            if os.path.isfile(path):
                matched_assets[path] = item["kind"]
        route = asset.get("path", "future")
        writer.writerow({
            "map": project.get("title") or project.get("map", ""),
            "host_map": project.get("bo7_title") or project.get("bo7map", ""),
            "dependency_scope": "placed BO3 prop models from Map Maker asset list",
            "source_model": asset.get("bo3", ""),
            "placements": asset.get("count", 0),
            "route_now": route,
            "bo7_standin": asset.get("override") or asset.get("bo7_name", ""),
            "source_model_status": "candidate file found" if models else "not found",
            "source_model_paths": "; ".join(item["path"] for item in models),
            "source_texture_count": len(textures),
            "source_texture_paths": "; ".join(item["path"] for item in textures),
            "source_material_paths": "; ".join(item["path"] for item in materials),
            "limitation": "BO7 stand-in; not the source model" if route == "substitute" else
                          "source asset retained for a future supported loader",
        })
    return output.getvalue().encode("utf-8-sig"), sorted(matched_assets.items(), key=lambda item: item[0].casefold())


def make_package(project_path, output_path, asset_root=None, include_source_assets=False):
    project_path = os.path.abspath(project_path)
    output_path = os.path.abspath(output_path)
    if not os.path.isfile(project_path):
        raise FileNotFoundError("Map Maker project not found: %s" % project_path)
    with open(project_path, encoding="utf-8") as stream:
        project = json.load(stream)
    if not isinstance(project, dict):
        raise ValueError("Map Maker project JSON must contain an object")

    payloads, missing, visual_reference = payload_files(project_path, project, asset_root)
    dependency_csv, matched_assets = source_asset_report(project, asset_root) if asset_root else (None, [])
    if include_source_assets and asset_root:
        root = os.path.abspath(os.path.expandvars(os.path.expanduser(asset_root)))
        root_real = os.path.normcase(os.path.realpath(root))
        seen_source_assets = set()
        for local, kind in matched_assets:
            identity = os.path.normcase(os.path.realpath(local))
            if os.path.islink(local):
                continue
            try:
                if os.path.commonpath((root_real, identity)) != root_real:
                    continue
            except ValueError:
                continue
            if identity in seen_source_assets:
                continue
            seen_source_assets.add(identity)
            rel = os.path.relpath(local, root).replace("\\", "/")
            payloads.append(("source_assets/" + rel, local, "matched_source_" + kind))
    elif include_source_assets and not asset_root:
        missing.append("Matched source assets requested but no source folder scan is available.")
    manifest_files = []
    for archive_name, local, kind in payloads:
        manifest_files.append({
            "path": archive_name,
            "kind": kind,
            "size": os.path.getsize(local),
            "sha256": file_hash(local),
        })
    if dependency_csv is not None:
        manifest_files.append({
            "path": "source_asset_dependencies.csv", "kind": "filename_only_dependency_report",
            "size": len(dependency_csv), "sha256": hashlib.sha256(dependency_csv).hexdigest(),
        })
    manifest = {
        "format": "blackwing_map_handoff",
        "version": 1,
        "project": project.get("map"),
        "title": project.get("title"),
        "host_map": project.get("bo7map"),
        "builder": project.get("builder"),
        "source_reference": (project.get("import") or {}).get("source"),
        "visual_scene": visual_reference,
        "marker_reference": (project.get("import") or {}).get("markers"),
        "payload_files": manifest_files,
        "source_asset_scan_root": os.path.abspath(asset_root) if asset_root else None,
        "not_included_or_missing": missing,
        "runtime": "offline handoff only; does not compile or load native BO7 geometry or models",
    }
    readme = """BLACKWING MAP HANDOFF BUNDLE

This archive collects Map Maker project data and any available source mesh, markers, visual_bundle, converted
bw_models outputs, and `real_art/` GLB previews from the BO3 assets tab. If selected at export time, `source_assets/` contains only files whose names match placed source
model dependencies. `bundle_manifest.json` lists every payload file's size and SHA-256.

For an OBJ, GLB or glTF source, look for the source_mesh entry in the manifest. The source/ tree keeps its
relative paths to local material libraries, textures and buffers. Missing or external references are listed in the manifest.
If From game tool generated a layout OBJ and recorded an original scene, visual_source/ carries that scene and
its linked files. The manifest's visual_scene field stores the scene's path within the ZIP and its import settings.

To continue: extract the ZIP and open project/<project file> in Blackwing Map Maker. Build pack uses the saved
project geometry for the host-map overlay. 3D export uses the packaged sources listed in the manifest. Keep the
extracted folders and the manifest together.
Source and visual assets are offline handoff inputs. Current BO7/Kronos workflow does not link these files into native
BO7 world geometry or load the converted models in-game. A filename scan from the Map Maker is not included unless
you ran the source folder scan; when available, its filename-only dependency CSV is included. The report stores source
file paths. If you accepted the optional asset-copy prompt, only matched model, texture and material files are copied;
the rest of the scanned folder is never included.

This archive contains no game files, mod install, or zone linker.
"""

    try:
        import storage_manager as _sm
        _sm.require_space(os.path.dirname(output_path) or ".", _sm._SPACE_MINIMUMS["conversion_gb"], "map handoff package")
    except ImportError:
        pass
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    tmp_path = output_path + ".tmp"
    compression_stored = {".bin", ".cast", ".dds", ".png", ".jpg", ".jpeg", ".zip"}
    try:
        with zipfile.ZipFile(tmp_path, "w", allowZip64=True) as archive:
            archive.writestr("README.txt", readme, compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr("bundle_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                             compress_type=zipfile.ZIP_DEFLATED)
            if dependency_csv is not None:
                archive.writestr("source_asset_dependencies.csv", dependency_csv, compress_type=zipfile.ZIP_DEFLATED)
            for archive_name, local, _kind in payloads:
                suffix = os.path.splitext(local)[1].lower()
                compression = zipfile.ZIP_STORED if suffix in compression_stored else zipfile.ZIP_DEFLATED
                archive.write(local, archive_name, compress_type=compression)
        os.replace(tmp_path, output_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="Map Maker project JSON")
    parser.add_argument("--out", required=True, help="output .zip path")
    parser.add_argument("--asset-root", help="include filename-only dependency report from this scanned source folder")
    parser.add_argument("--include-source-assets", action="store_true",
                        help="copy only model/texture/material files matched to this project's asset list")
    args = parser.parse_args(argv)
    try:
        manifest = make_package(args.project, args.out, args.asset_root, args.include_source_assets)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print("package failed: %s" % exc, file=sys.stderr)
        return 1
    print("map handoff package: %s" % os.path.abspath(args.out))
    print("payload files: %d" % len(manifest["payload_files"]))
    print("source/visual items missing: %d" % len(manifest["not_included_or_missing"]))
    for note in manifest["not_included_or_missing"]:
        print("note: %s" % note)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
