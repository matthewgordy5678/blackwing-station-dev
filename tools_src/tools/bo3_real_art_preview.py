"""Export matched BO3 map props as textured GLB previews for a future BO7 asset linker.

This is an offline conversion/handoff step. It does not build a BO7 model, material, zone, or game mod.
Only exact-name source models under the folder explicitly selected in the Map Maker are considered.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bo3_asset_port as BAP
import bw_paths
import map_maker_core as M
import prop_match as PM

MODEL_EXTS = (".cast", ".xmodel_export", ".obj", ".glb")
TEXTURE_EXTS = (".png", ".tga", ".dds")


def index_source(root):
    root = os.path.abspath(os.path.expandvars(os.path.expanduser(root)))
    if not os.path.isdir(root):
        raise ValueError("Source asset folder is missing: %s" % root)
    models, textures = {}, {}
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted((d for d in dirs if d.casefold() not in (".git", "node_modules", "__pycache__")), key=str.casefold)
        for filename in files:
            stem, ext = os.path.splitext(filename)
            ext = ext.casefold()
            path = os.path.abspath(os.path.join(current, filename))
            if ext in MODEL_EXTS:
                models.setdefault(stem.casefold(), []).append((ext, path))
            elif ext in TEXTURE_EXTS:
                if _inside(root, path):
                    textures.setdefault(filename.casefold(), path)
                    if ext == ".png":
                        textures.setdefault(stem.casefold(), path)
    priority = {ext: i for i, ext in enumerate(MODEL_EXTS)}
    for entries in models.values():
        entries.sort(key=lambda item: (priority[item[0]], item[1].casefold()))
    return root, models, textures


def _inside(root, path):
    if os.path.islink(path):
        return False
    try:
        return os.path.commonpath((os.path.normcase(os.path.realpath(root)),
                                   os.path.normcase(os.path.realpath(path)))) == os.path.normcase(os.path.realpath(root))
    except ValueError:
        return False


def _read_model(path, ext):
    if ext == ".xmodel_export":
        meshes = BAP.read_xmodel_export(path)
    elif ext == ".cast":
        meshes = PM.read_cast(path)
    elif ext == ".obj":
        meshes = PM.read_obj(path)
    else:
        return None
    # Cast uses one UV per vertex; the GLB writer accepts explicit UV triangle indices.
    for mesh in meshes:
        if "tuv" not in mesh:
            mesh["tuv"] = mesh.get("tris", [])
    return meshes


def export(project_path, source_root, log=print):
    project_path = os.path.abspath(project_path)
    with open(project_path, encoding="utf-8") as stream:
        project = json.load(stream)
    if not isinstance(project, dict):
        raise ValueError("Map project must be a JSON object")
    root, models, textures = index_source(source_root)
    # BO3 text model exports store albedo filenames in MATERIAL records. Make that lookup
    # resolve against the selected source folder, not the default BO3 project directory.
    BAP._TEXIDX = textures
    map_key = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(project.get("map") or "map")).strip("._") or "map"
    out = os.path.join(bw_paths.map_export(), map_key, "real_art")
    model_out = os.path.join(out, "models")
    os.makedirs(model_out, exist_ok=True)

    rows = []
    assets = [a for a in M.bo3_assets(project) if a.get("bo3")]
    for asset in assets:
        name = str(asset["bo3"])
        candidates = models.get(name.casefold(), [])
        row = {"source_model": name, "placements": asset.get("count", 0), "status": "missing_source",
               "source": None, "output_glb": None, "textures_embedded": [], "textures_missing": [], "notes": []}
        if not candidates:
            row["notes"].append("no exact-stem .cast/.xmodel_export/.obj/.glb match in selected folder")
            rows.append(row)
            log("MISSING  %s" % name)
            continue
        ext, source = candidates[0]
        if not _inside(root, source):
            row["status"] = "rejected_outside_source_root"
            row["notes"].append("source path resolves outside the selected folder or is a symlink")
            rows.append(row)
            log("REJECT  %s" % name)
            continue
        row["source"], row["source_format"] = source, ext.lstrip(".")
        row["coordinate_space"] = "BO3 model local space, X forward, Y left, Z up, inches"
        row["units_to_metres"] = 0.0254
        dest = os.path.join(model_out, name + ".glb")
        try:
            if ext == ".glb":
                shutil.copy2(source, dest)
                row["notes"].append("copied existing GLB as-is; image embedding was not inspected")
            else:
                meshes = _read_model(source, ext)
                if not meshes:
                    raise ValueError("source contains no readable triangles")
                for mesh in meshes:
                    tex = mesh.get("tex")
                    if tex and os.path.isfile(tex) and tex.lower().endswith(".png"):
                        row["textures_embedded"].append(os.path.abspath(tex))
                    elif tex:
                        row["textures_missing"].append(str(tex))
                row["textures_embedded"] = sorted(set(row["textures_embedded"]))
                row["textures_missing"] = sorted(set(row["textures_missing"]))
                BAP.write_glb(meshes, dest, embed_textures=True)
            row["status"], row["output_glb"] = "preview_glb_written", dest
            if not row["textures_embedded"] and ext != ".glb":
                row["notes"].append("no PNG albedo was embedded; preview uses material color only")
            log("EXPORTED %s (%s)" % (name, ext.lstrip(".")))
        except Exception as exc:  # report per-model errors and continue the batch
            row["status"] = "conversion_error"
            row["notes"].append(str(exc))
            log("ERROR    %s: %s" % (name, exc))
        rows.append(row)

    manifest = {
        "format": "blackwing_bo3_real_art_preview",
        "version": 1,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "map": map_key,
        "title": project.get("title"),
        "source_asset_root": root,
        "output_root": out,
        "source_asset_scope": "exact filename stem matches for placed BO3 prop models in Map Maker",
        "limitations": [
            "GLB is a visual preview/handoff format, not a BO7 XModel or ZoneTool fastfile.",
            "The current reader preserves positions, triangles, UVs, and PNG base-colour maps only.",
            "Normals, rigs/animations, complete material graphs, non-PNG textures, world zones, and BO7 loading are not provided.",
        ],
        "summary": {
            "placed_model_types": len(assets),
            "preview_glbs": sum(r["status"] == "preview_glb_written" for r in rows),
            "missing_sources": sum(r["status"] == "missing_source" for r in rows),
            "conversion_errors": sum(r["status"] == "conversion_error" for r in rows),
            "textureless_previews": sum(r["status"] == "preview_glb_written" and
                                         r.get("source_format") != "glb" and not r["textures_embedded"] for r in rows),
        },
        "models": rows,
    }
    os.makedirs(out, exist_ok=True)
    manifest_path = os.path.join(out, "real_art_manifest.json")
    tmp = manifest_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    os.replace(tmp, manifest_path)
    log("SUMMARY: %d model types; %d GLBs; %d missing source; %d conversion errors; %d with no embedded PNG textures" % (
        manifest["summary"]["placed_model_types"], manifest["summary"]["preview_glbs"],
        manifest["summary"]["missing_sources"], manifest["summary"]["conversion_errors"],
        manifest["summary"]["textureless_previews"]))
    log("OUTPUT_DIR=" + out)
    log("MANIFEST=" + manifest_path)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert exact-match BO3 map props to offline GLB previews")
    parser.add_argument("project", help="Map Maker project JSON")
    parser.add_argument("--source-root", required=True, help="Previously scanned/extracted source asset folder")
    args = parser.parse_args(argv)
    try:
        export(args.project, args.source_root)
    except Exception as exc:
        print("ERROR: %s" % exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
