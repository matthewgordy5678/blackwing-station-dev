"""Blackwing Native Asset Bridge: capability scan and future adapter contracts.

Read-only against Kronos. No loading, mod installation, process memory access,
DLL inspection/modification, or game launch is provided by this module.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import mmap
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import shutil
import tempfile

def _owner_authorization_detail():
    try:
        import bw_owner_authorization as _A
        return _A.decision()[1]
    except Exception as exc:
        return {"authorized": False, "why": "authorization module unavailable: %s" % exc}


def _owner_authorized():
    return bool(_owner_authorization_detail().get("authorized"))


SCHEMA = "blackwing_native_asset_bridge_report/1"
DOCUMENTED_MOD_PATHS = {"mod.json", "scripts/*.gsc", "lua/*.lua", "images/*.png"}
KRONOS_MOD_WIKI = "https://github.com/Divity/kronos-data/wiki"
BLOCKED_FEATURES = {
    "custom_static_models": "No documented Kronos mod-file path or registration API for new world-model assets was found.",
    "world_materials": "No documented registration API for new world materials was found.",
    "world_geometry": "No documented custom map geometry/zone loader was found.",
    "collision": "No documented custom collision-map registration interface was found.",
    "navigation": "No documented custom zombie navigation-mesh registration interface was found.",
    "animations": "No documented custom animation registration interface was found.",
}


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_linker_bundle(linker, profile=None):
    """Read-only integrity preflight for a BO7 Linker folder; never launches it."""
    report = {
        "schema": "blackwing_linker_bundle_audit/1",
        "scope": "offline file/profile integrity only",
        "execution_performed": False,
        "authenticode_status": "not_checked",
        "native_runtime_status": "unverified",
        # UCE-1213 (AI Game Dev 2, owner-approved 2026-12-13): this used to be the constant False. It is now the
        # owner's own decision file read through tools/bw_owner_authorization.py -- fail-closed, expiring, and
        # revocable by deleting one file. Nothing here authorizes an install, an arming or a BO7 launch.
        "execution_authorized": _owner_authorized(),
        "authorization": _owner_authorization_detail(),
        "errors": [],
        "warnings": ["A matching profile hash does not prove publisher provenance, code safety, or live BO7 compatibility."],
        "files": [],
        "profile_references": [],
    }
    errors = report["errors"]
    linker = os.path.abspath(os.path.expanduser(str(linker or "")))
    exe = os.path.join(linker, "bo7-linker.exe") if os.path.isdir(linker) else linker
    report["linker"] = exe
    if os.path.basename(exe).lower() != "bo7-linker.exe":
        errors.append("Select the bo7-linker.exe file or its containing folder.")
    root = os.path.dirname(exe)
    required = ("bo7-linker.exe", "bo7-linker.dll", "Apothicon.Linker.Core.dll",
                "bo7-linker.deps.json", "bo7-linker.runtimeconfig.json")
    for name in required:
        path = os.path.join(root, name)
        row = {"name": name, "present": os.path.isfile(path)}
        if row["present"]:
            try:
                row["sha256"] = sha256(path).upper()
            except OSError as exc:
                row["present"] = False
                row["error"] = str(exc)
        else:
            errors.append("Required linker bundle file is missing: " + name)
        report["files"].append(row)

    profile_path = os.path.abspath(os.path.expanduser(profile)) if profile else os.path.join(
        root, "profiles", "bo7-cl29269900", "compiler-profile.json")
    report["profile"] = profile_path
    if not os.path.isfile(profile_path):
        errors.append("Compiler profile not found: " + profile_path)
    else:
        try:
            with open(profile_path, "rb") as fh:
                raw = fh.read()
            report["profile_sha256"] = hashlib.sha256(raw).hexdigest().upper()
            profile_obj = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(profile_obj, dict):
                errors.append("Compiler profile root must be a JSON object.")
                profile_obj = {}
            target = profile_obj.get("target")
            report["profile_target"] = target
            report["profile_version"] = profile_obj.get("version")
            report["profile_language"] = profile_obj.get("language")
            if target != "bo7-cod25-cl29269900":
                errors.append("Compiler profile target is not bo7-cod25-cl29269900.")
            profile_root = os.path.realpath(os.path.dirname(profile_path))
            records = []
            template = profile_obj.get("template")
            if not isinstance(template, dict):
                errors.append("Compiler profile template must be an object.")
            else:
                records.append(("template", template))
            companions = profile_obj.get("companions", [])
            if not isinstance(companions, list):
                errors.append("Compiler profile companions must be a list.")
                companions = []
            for index, item in enumerate(companions):
                if not isinstance(item, dict):
                    errors.append("Compiler profile companion %d must be an object." % index)
                    continue
                for key in ("template", "zone"):
                    if key not in item:
                        errors.append("Compiler profile companion %d is missing %s." % (index, key))
                    else:
                        records.append(("companion[%d].%s" % (index, key), item[key]))
            witnesses = profile_obj.get("witnesses", [])
            if not isinstance(witnesses, list):
                errors.append("Compiler profile witnesses must be a list.")
                witnesses = []
            witness_types = {}
            for index, item in enumerate(witnesses):
                if not isinstance(item, dict) or "data" not in item:
                    errors.append("Compiler profile witness %d must contain a data object." % index)
                    continue
                asset_type = item.get("type")
                if isinstance(asset_type, str) and asset_type.strip():
                    key = asset_type.strip().casefold()
                    witness_types[key] = witness_types.get(key, 0) + 1
                records.append(("witness[%d].data" % index, item["data"]))
            report["profile_witness_types"] = witness_types
            report["profile_witness_interpretation"] = (
                "Profile sample records only; they do not prove that the linker can write these assets or that BO7 can load them."
            )

            for label, record in records:
                row = {"label": label, "valid": False}
                report["profile_references"].append(row)
                if not isinstance(record, dict):
                    errors.append("Profile reference %s must be an object." % label)
                    continue
                rel = record.get("file")
                expected = record.get("sha256")
                if not isinstance(rel, str) or not rel.strip() or os.path.isabs(rel) or os.path.splitdrive(rel)[0]:
                    errors.append("Profile reference %s has an invalid relative file path." % label)
                    continue
                parts = rel.replace("\\", "/").split("/")
                if any(part in ("", ".", "..") for part in parts):
                    errors.append("Profile reference %s contains an unsafe path." % label)
                    continue
                if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
                    errors.append("Profile reference %s has an invalid SHA-256 value." % label)
                    continue
                path = os.path.realpath(os.path.join(profile_root, *parts))
                try:
                    inside = os.path.commonpath((profile_root, path)) == profile_root
                except ValueError:
                    inside = False
                if not inside:
                    errors.append("Profile reference %s escapes the profile directory." % label)
                    continue
                if not os.path.isfile(path):
                    errors.append("Profile reference file is missing: %s" % rel)
                    continue
                actual = sha256(path).lower()
                row.update({"file": rel, "expected_sha256": expected.lower(), "actual_sha256": actual,
                            "valid": actual == expected.lower()})
                if not row["valid"]:
                    errors.append("Profile reference hash mismatch: %s" % rel)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            errors.append("Could not read compiler profile: %s" % exc)

    runtime_path = os.path.join(root, "bo7-linker.runtimeconfig.json")
    if os.path.isfile(runtime_path):
        try:
            with open(runtime_path, "r", encoding="utf-8-sig") as fh:
                runtime = json.load(fh)
            options = runtime.get("runtimeOptions", {}) if isinstance(runtime, dict) else {}
            framework = options.get("framework", {}) if isinstance(options, dict) else {}
            report["runtime_requirement"] = {"tfm": options.get("tfm"), "framework": framework}
            if not isinstance(framework, dict) or framework.get("name") != "Microsoft.NETCore.App":
                errors.append("Linker runtime configuration does not identify Microsoft.NETCore.App.")
        except (OSError, UnicodeError, json.JSONDecodeError, AttributeError) as exc:
            errors.append("Could not read linker runtime configuration: %s" % exc)
    report["package_integrity_valid"] = not errors
    return report


def inspect_fastfile_structure(path):
    """Read-only BO7 fastfile framing check; never decodes or registers game assets."""
    source = Path(path).resolve(strict=True)
    if source.suffix.lower() != ".ff":
        raise ValueError("Choose a .ff file for structural inspection")
    reader_path = Path(__file__).resolve().parent / "re" / "bo7_ff_reader.py"
    spec = importlib.util.spec_from_file_location("_blackwing_bo7_ff_reader", reader_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("The existing BO7 fastfile reader is unavailable")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    if source.stat().st_size == 0:
        report = reader.validate_container(b"")
    else:
        with source.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mapped:
            report = reader.validate_container(mapped)
    report["source_file"] = str(source)
    report["source_sha256"] = sha256(source)
    report["dependency_inventory"] = "not_available_from_container_header_only"
    report["signature_verification"] = "not_performed"
    return report


def validate_native_asset_sample(package_dir):
    """Check an offline Native Asset Bridge sample's files and recorded dependencies."""
    root = Path(package_dir).resolve(strict=True)
    manifest_path = root / "native_asset_sample.json"
    report = {"valid": False, "package_dir": str(root), "errors": [],
              "native_bo7_registered": False, "runtime_tested": False,
              "validation_scope": "offline manifest and file integrity only"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report["errors"].append(f"Package manifest unavailable: {exc}")
        return report
    if not isinstance(manifest, dict):
        report["errors"].append("Package manifest must be a JSON object")
        return report
    if manifest.get("schema") != "blackwing_native_asset_sample/1":
        report["errors"].append("Unsupported offline sample manifest schema")
    if manifest.get("native_bo7_registered") is not False or manifest.get("runtime_tested") is not False:
        report["errors"].append("Sample manifest must keep native registration and runtime status false")

    def contained_file(rel, *, base=None, allow_parent=False):
        if not isinstance(rel, str) or not rel.strip():
            raise ValueError("empty or non-string package path")
        normalized = rel.replace("\\", "/")
        posix = PurePosixPath(normalized)
        if posix.is_absolute() or ":" in normalized or (not allow_parent and ".." in posix.parts):
            raise ValueError(f"unsafe package-relative path: {rel!r}")
        path = ((base or root) / Path(*posix.parts)).resolve(strict=True)
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"path escapes the sample package: {rel!r}") from exc
        if not path.is_file():
            raise ValueError(f"package dependency is not a file: {rel!r}")
        return path

    artifacts = manifest.get("artifacts", [])
    if not isinstance(artifacts, list):
        report["errors"].append("Artifact manifest must be a list")
        artifacts = []
    textures = manifest.get("textures", [])
    if not isinstance(textures, list):
        report["errors"].append("Texture dependency manifest must be a list")
        textures = []
    segment_data = manifest.get("mesh_segmentation", {})
    if segment_data is None:
        segment_data = {}
    elif not isinstance(segment_data, dict):
        report["errors"].append("Mesh segmentation manifest must be an object")
        segment_data = {}
    segment_rows = segment_data.get("outputs", [])
    if segment_rows is None:
        segment_rows = []
    if not isinstance(segment_rows, list):
        report["errors"].append("Mesh segmentation outputs must be a list")
        segment_rows = []
    mesh_payload = manifest.get("mesh_payload", {})
    if mesh_payload is None:
        mesh_payload = {}
    elif not isinstance(mesh_payload, dict):
        report["errors"].append("Mesh payload manifest must be an object")
        mesh_payload = {}
    seen = set()
    verified = []
    for artifact in artifacts:
        rel = artifact.get("path") if isinstance(artifact, dict) else None
        try:
            path = contained_file(rel)
            key = path.relative_to(root).as_posix()
            if key in seen:
                raise ValueError(f"duplicate artifact path: {rel!r}")
            seen.add(key)
            if path.stat().st_size != artifact.get("bytes"):
                raise ValueError(f"artifact size mismatch: {rel!r}")
            if sha256(path) != artifact.get("sha256"):
                raise ValueError(f"artifact SHA-256 mismatch: {rel!r}")
            verified.append(key)
        except (OSError, ValueError) as exc:
            report["errors"].append(str(exc))

    for dependency in textures:
        if not isinstance(dependency, dict):
            report["errors"].append("Malformed texture dependency record")
            continue
        if dependency.get("status") == "unresolved":
            report["errors"].append("Unresolved source texture dependency: %s" % dependency.get("role", "unknown"))
        rel = dependency.get("package_path")
        if dependency.get("status") == "resolved" and not rel:
            report["errors"].append("Resolved source texture is missing a packaged path: %s" %
                                     dependency.get("role", "unknown"))
        if dependency.get("status") == "embedded" and not rel:
            report["errors"].append("Embedded texture bytes were not materialized into the offline package: %s" %
                                     dependency.get("role", "unknown"))
        if rel:
            try:
                path = contained_file(rel)
                if sha256(path) != dependency.get("sha256"):
                    report["errors"].append("Texture dependency SHA-256 mismatch: %s" % rel)
            except (OSError, ValueError) as exc:
                report["errors"].append(str(exc))

    for required in ("model.obj", "material.mtl", "source_provenance.json"):
        if not (root / required).is_file():
            report["errors"].append(f"Required offline preview file is missing: {required}")
    obj_relpaths = ["model.obj"]
    for row in segment_rows:
        if not isinstance(row, dict):
            report["errors"].append("Malformed mesh segment dependency record")
            continue
        rel = row.get("path")
        if isinstance(rel, str) and rel.lower().endswith(".obj"):
            obj_relpaths.append(rel)
    for obj_file in [root / rel for rel in obj_relpaths]:
        if not obj_file.is_file():
            continue
        for line in obj_file.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.strip().split(maxsplit=1)
            if len(fields) != 2 or fields[0].casefold() != "mtllib":
                continue
            try:
                mtl_path = contained_file(fields[1], base=obj_file.parent, allow_parent=True)
                for mtl_line in mtl_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    row = mtl_line.strip().split(maxsplit=1)
                    if len(row) == 2 and row[0].casefold() in {"map_kd", "map_bump", "bump", "map_ks", "map_ke"}:
                        # Blackwing writes plain one-token map paths; an option-style path is reported
                        # unresolved instead of being guessed at by this validator.
                        if row[1].startswith("-") or len(row[1].split()) != 1:
                            report["errors"].append(f"Unsupported MTL map syntax in {mtl_path.name}: {row[1]}")
                            continue
                        contained_file(row[1], base=mtl_path.parent, allow_parent=True)
            except (OSError, ValueError) as exc:
                report["errors"].append(str(exc))
    if segment_data.get("chunk_count") == 1:
        segment_rows = [{"path": "model.obj", "triangle_count":
                         mesh_payload.get("triangle_count", 0)}]
    segment_triangle_sum = 0
    for segment in segment_rows:
        if not isinstance(segment, dict):
            report["errors"].append("Malformed mesh segment record")
            continue
        try:
            contained_file(segment.get("path"))
            segment_triangle_sum += int(segment.get("triangle_count", 0))
        except (OSError, ValueError, TypeError) as exc:
            report["errors"].append(str(exc))
    if segment_data.get("chunk_count", 0) > 1 and segment_triangle_sum != mesh_payload.get("triangle_count"):
        report["errors"].append("Segment triangle totals do not match the source mesh payload")
    report.update({"verified_artifact_count": len(verified), "verified_texture_dependency_count": sum(
        1 for row in textures if isinstance(row, dict) and row.get("package_path")),
        "mesh_segment_count": segment_data.get("chunk_count", 0),
        "publisher_signature_validation": "not_applicable_not_performed"})
    report["valid"] = not report["errors"]
    return report


def scan_kronos(root):
    """Inventory documented mod paths, local docs/examples, and available assets read-only."""
    root = Path(root).resolve(strict=True)
    mods = root / "mods"
    assets = root / "Assets"
    if not mods.is_dir() and (root / "cod25" / "kronos").is_dir():
        return scan_kronos(root / "cod25" / "kronos")
    if not mods.is_dir():
        raise ValueError("Select the Kronos folder containing mods and Assets")
    extension_counts = {}
    mod_count = 0
    for mod in mods.iterdir():
        if not mod.is_dir():
            continue
        mod_count += 1
        for path in mod.rglob("*"):
            if path.is_file():
                ext = path.suffix.lower() or "[no extension]"
                extension_counts[ext] = extension_counts.get(ext, 0) + 1
    local_doc_paths = []
    for base in (root / "tools", root / "docs", root / "Assets"):
        if base.is_dir():
            for p in base.rglob("*"):
                if p.is_file() and p.suffix.lower() in {".md", ".txt", ".json", ".lua", ".gsc"}:
                    try:
                        sample = p.read_text(encoding="utf-8", errors="ignore")[:2_000_000].casefold()
                    except OSError:
                        continue
                    if any(term in sample for term in ("registermaterial", "registermodel", "custom model", "stock mod zone", "mapent", "xmodel", "map geometry")):
                        local_doc_paths.append(str(p))
    supported_paths = []
    for mod in mods.iterdir():
        if not mod.is_dir():
            continue
        for rel in DOCUMENTED_MOD_PATHS:
            directory = mod / rel.split("/")[0]
            if rel == "mod.json":
                if (mod / "mod.json").is_file():
                    supported_paths.append("mod.json")
            elif directory.is_dir() and any(directory.glob(rel.split("/")[1])):
                supported_paths.append(rel)
    asset_categories = sorted(p.name for p in assets.iterdir() if p.is_dir()) if assets.is_dir() else []
    return {
        "schema": SCHEMA,
        "kronos_root": str(root),
        "installation_version": _read_version(root),
        "mods_folder_present": True,
        "installed_mod_count": mod_count,
        "observed_mod_extensions": dict(sorted(extension_counts.items())),
        "documented_mod_file_paths": sorted(set(supported_paths)),
        "asset_folders": asset_categories,
        "local_docs_or_examples_matching_asset_terms": sorted(set(local_doc_paths)),
        "features": {key: {"supported": False, "status": "not_documented_or_exposed", "reason": reason}
                     for key, reason in BLOCKED_FEATURES.items()},
        "supported_interfaces": {
            "lua_and_gsc_mod_scripts": {"supported": True, "scope": "scripts/gameplay and UI extension points; does not register world models"},
            "png_image_assets": {"supported": True, "scope": "Kronos image/UI path; game lookup/name semantics constrain which references can be replaced"},
            "stock_mod_zones": {"supported": False, "scope": "No local documented zone builder/registration contract found"},
        },
        "documentation_sources": [{"url": KRONOS_MOD_WIKI,
            "finding": "Kronos Workshop wiki limits per-mod payloads to mod.json, scripts/*.gsc, lua/*.lua, and images/*.png; other files are rejected; images are documented as loading like Kronos Images.",
            "effect": "No custom model, world-material, map-zone, collision, navigation or animation registration path is exposed by this mod interface."}],
        "read_only": True,
        "dlls_read_or_modified": False,
        "game_launched": False,
        "next_developer_interface_requirements": [
            "Versioned documented API or official tool to register a new static model asset by name.",
            "Accepted model, material, image and zone package formats with sample assets.",
            "Documented collision and navigation registration, separate from render geometry.",
            "Dependency ordering, asset lifetime, limits, diagnostics and unload behavior.",
            "Supported test harness that reports missing asset and material-resolution errors.",
        ],
    }


def _read_version(root):
    manifest = root / "launcher_manifest.txt"
    if not manifest.is_file():
        return "unknown"
    try:
        for line in manifest.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("version "):
                return line.split(None, 1)[1]
    except OSError:
        pass
    return "unknown"


def validate_adapter_contract(path):
    """Future adapter stays disabled unless versioned provider documentation is supplied."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    expected = {"schema": "blackwing_native_asset_adapter/1", "offline_only": True}
    if any(data.get(k) != v for k, v in expected.items()):
        raise ValueError("Adapter contract must be a documented blackwing_native_asset_adapter/1 offline declaration")
    for key in ("provider", "version", "documentation", "accepted_formats", "capabilities"):
        if not data.get(key):
            raise ValueError(f"Adapter contract is missing {key}")
    if not isinstance(data["accepted_formats"], list) or not isinstance(data["capabilities"], list):
        raise ValueError("accepted_formats and capabilities must be lists")
    return {"status": "contract_present_adapter_review_required", "contract": data,
            "native_load_attempted": False, "game_files_modified": False}


def validate_runtime_backend_candidate(path):
    """Read a future backend declaration without trusting it as a live loader.

    Candidate manifests are data only. Blackwing does not import or execute
    adapter code based on a JSON file, and a manifest cannot self-certify a
    runtime as supported.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "blackwing_runtime_backend/1":
        raise ValueError("Unsupported runtime backend manifest schema")
    required = ("backend_id", "provider", "version", "target", "documentation",
                "accepted_formats", "capabilities", "registration_api")
    for key in required:
        if not data.get(key):
            raise ValueError(f"Runtime backend manifest is missing {key}")
    if data["target"] != "bo7":
        raise ValueError("Runtime backend candidate must explicitly target bo7")
    if not isinstance(data["accepted_formats"], list) or not isinstance(data["capabilities"], list):
        raise ValueError("accepted_formats and capabilities must be lists")
    return {
        "status": "candidate_requires_independent_review",
        "candidate": data,
        "registration_enabled": False,
        "runtime_verified": False,
        "native_load_attempted": False,
        "reason": "A provider declaration is not proof of a compatible BO7 runtime loader. Validate the documented API and verify one original model+texture in-game before enabling registration.",
    }


def build_runtime_registration_request(package_dir, backend_id="bo7_native_assets", target="bo7", output_path=None):
    """Expose the shared backend's package-to-runtime handoff through the Bridge."""
    try:
        from tools import asset_loading_backends
    except ImportError:
        import asset_loading_backends
    return asset_loading_backends.build_runtime_registration_request(
        package_dir, backend_id=backend_id, target=target, output_path=output_path
    )


def register_native_package(package_dir, backend_id="bo7_native_assets", target="bo7"):
    """Use the shared backend interface; the current native route fails closed."""
    try:
        from tools import asset_loading_backends
    except ImportError:
        import asset_loading_backends
    return asset_loading_backends.register_native_package(
        package_dir, backend_id=backend_id, target=target
    )


def _safe_sample_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return (name or "source_mesh")[:80]


def _write_payload_obj(payload, obj_path: Path, mtl_name: str) -> None:
    """Write the already prepared source-preserving buffers as an offline OBJ preview."""
    with obj_path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(f"# Blackwing source mesh preview; not a BO7 model or zone\n")
        stream.write("# Positions retain GLB scene units (meters), Y-up, with node transforms applied.\n")
        stream.write("# UV V is flipped here only for OBJ's conventional bottom-origin preview.\n")
        stream.write(f"mtllib {mtl_name}\no {payload.name}\nusemtl {_safe_sample_name(payload.material_name)}\n")
        for i in range(0, len(payload.positions_xyz), 3):
            stream.write("v %.9g %.9g %.9g\n" % tuple(payload.positions_xyz[i:i + 3]))
        for i in range(0, len(payload.uvs_st), 2):
            stream.write("vt %.9g %.9g\n" % (payload.uvs_st[i], 1.0 - payload.uvs_st[i + 1]))
        for i in range(0, len(payload.normals_xyz), 3):
            stream.write("vn %.9g %.9g %.9g\n" % tuple(payload.normals_xyz[i:i + 3]))
        for i in range(0, len(payload.indices), 3):
            corners = []
            for raw_index in payload.indices[i:i + 3]:
                value = int(raw_index) + 1
                corners.append(f"{value}/{value}/{value}")
            stream.write("f " + " ".join(corners) + "\n")


def _prepare_gltf_mesh_sample(model: Path, output_dir: Path, *, asset_id: str, node_name: str,
                              primitive_index: int, texture_paths, source_manifest_path=None,
                              max_chunk_vertices: int = 6000, max_chunk_triangles: int = 8000) -> dict:
    try:
        from tools.bo7_native.xmodel_payload_adapter import (pack_gltf_primitive_for_xmodel,
                                                              split_static_xmodel_payload)
    except ImportError:
        from bo7_native.xmodel_payload_adapter import (pack_gltf_primitive_for_xmodel,
                                                        split_static_xmodel_payload)
    payload = pack_gltf_primitive_for_xmodel(
        asset_id, model, node_name, primitive_index=primitive_index,
        source_manifest_path=source_manifest_path,
    )
    manual_textures = [Path(item).resolve(strict=True) for item in (texture_paths or [])]
    if any(path.suffix.lower() not in {".png", ".tga", ".dds", ".iwi"} for path in manual_textures):
        raise ValueError("Additional source textures must be PNG, TGA, DDS or IWI files")
    out = output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    sample_name = _safe_sample_name(asset_id)
    final = out / sample_name
    if final.exists():
        raise FileExistsError(final)
    stage = Path(tempfile.mkdtemp(prefix=".bw_native_sample_", dir=out))
    try:
        (stage / "textures").mkdir()
        texture_rows = []
        copied_by_hash = {}
        source_rows = list(payload.texture_sources)
        for source_path in manual_textures:
            source_rows.append({"role": "operator_supplied_original_texture", "source_file": str(source_path),
                                "status": "resolved", "bytes": source_path.stat().st_size,
                                "sha256": sha256(source_path), "source_selected_by_operator": True})
        for row in source_rows:
            record = dict(row)
            path_text = record.get("source_file")
            if record.get("status") == "resolved" and path_text:
                source_texture = Path(path_text).resolve(strict=True)
                digest = record.get("sha256") or sha256(source_texture)
                if digest in copied_by_hash:
                    record["package_path"] = copied_by_hash[digest]
                else:
                    role = _safe_sample_name(str(record.get("role") or "texture"))
                    suffix = source_texture.suffix.lower() if source_texture.suffix else ".bin"
                    dest_rel = Path("textures") / f"{role}_{source_texture.stem[:50]}{suffix}"
                    destination = stage / dest_rel
                    shutil.copy2(source_texture, destination)
                    if sha256(destination) != digest:
                        raise IOError(f"Texture copy hash mismatch for {source_texture}")
                    record["package_path"] = dest_rel.as_posix()
                    copied_by_hash[digest] = dest_rel.as_posix()
            texture_rows.append(record)
        if not any(row.get("status") in {"resolved", "embedded"} for row in texture_rows):
            raise ValueError("The selected original material has no resolved texture channels; select an original texture explicitly")
        material = _safe_sample_name(payload.material_name)
        mtl_path = stage / "material.mtl"
        role_maps = {}
        for row in texture_rows:
            role = row.get("role")
            if row.get("package_path") and role not in role_maps:
                role_maps[role] = row["package_path"]
        with mtl_path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write("# Offline preview material; channels reflect source references, not BO7 shader compatibility.\n")
            stream.write(f"newmtl {material}\nKd 1.0 1.0 1.0\nKa 0.0 0.0 0.0\n")
            if role_maps.get("albedo"):
                stream.write(f"map_Kd {role_maps['albedo']}\n")
            if role_maps.get("normal"):
                stream.write(f"map_Bump {role_maps['normal']}\n")
            if role_maps.get("specular"):
                stream.write(f"map_Ks {role_maps['specular']}\n")
            if role_maps.get("emissive"):
                stream.write(f"map_Ke {role_maps['emissive']}\n")
            for role in ("roughness", "metallic_roughness", "occlusion", "source_channel"):
                if role_maps.get(role):
                    stream.write(f"# {role}_source {role_maps[role]}\n")
        obj_path = stage / "model.obj"
        _write_payload_obj(payload, obj_path, "material.mtl")
        chunks = split_static_xmodel_payload(payload, max_vertices=max_chunk_vertices,
                                             max_triangles=max_chunk_triangles)
        segment_rows = []
        if len(chunks) > 1:
            segment_dir = stage / "segments"
            segment_dir.mkdir()
            segment_mtl = segment_dir / "material.mtl"
            with segment_mtl.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write("# Offline segmented preview material; not a BO7 shader contract.\n")
                stream.write(f"newmtl {material}\nKd 1.0 1.0 1.0\nKa 0.0 0.0 0.0\n")
                for role, key in (("albedo", "map_Kd"), ("normal", "map_Bump"),
                                  ("specular", "map_Ks"), ("emissive", "map_Ke")):
                    if role_maps.get(role):
                        stream.write(f"{key} ../{role_maps[role]}\n")
                for role in ("roughness", "metallic_roughness", "occlusion", "source_channel"):
                    if role_maps.get(role):
                        stream.write(f"# {role}_source ../{role_maps[role]}\n")
            for index, chunk in enumerate(chunks):
                name = f"segment_{index:04d}.obj"
                _write_payload_obj(chunk, segment_dir / name, "material.mtl")
                segment_rows.append({"path": f"segments/{name}", "vertex_count": chunk.vertex_count,
                                     "triangle_count": chunk.triangle_count,
                                     "source_triangle_range": chunk.source_provenance["offline_mesh_segment"]})
        provenance = dict(payload.source_provenance or {})
        provenance["texture_channels"] = texture_rows
        provenance["preview_conversion"] = {
            "format": "OBJ/MTL for desktop preview and Blackwing handoff only",
            "source_uv_values_preserved_in_payload": True,
            "obj_v_origin_adjustment": "1-v for OBJ preview convention",
            "native_bo7_registered": False,
            "offline_segmentation": {"chunk_count": len(chunks), "limits": {
                "max_vertices": max_chunk_vertices, "max_triangles": max_chunk_triangles,
                "limits_are_bo7_verified": False}, "outputs": segment_rows},
        }
        (stage / "source_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        artifacts = []
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            artifacts.append({"path": path.relative_to(stage).as_posix(), "bytes": path.stat().st_size,
                              "sha256": sha256(path)})
        report = {
            "schema": "blackwing_native_asset_sample/1",
            "status": "prepared_offline_not_loadable",
            "asset_id": asset_id,
            "source_classification": "original BO3 map-export surface excerpt; not a complete original XModel",
            "source_model": {"path": str(model), "sha256": sha256(model),
                             "node_name": node_name, "primitive_index": primitive_index,
                             "material_name": payload.material_name},
            "mesh_payload": payload.receipt(),
            "mesh_segmentation": provenance["preview_conversion"]["offline_segmentation"],
            "textures": texture_rows,
            "artifacts": artifacts,
            "native_bo7_registered": False,
            "runtime_tested": False,
            "reason": "No authorized BO7 static model/material registration interface is available; the OBJ is a preview/handoff artifact only.",
        }
        (stage / "native_asset_sample.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        validation = validate_native_asset_sample(stage)
        report["package_validation"] = validation
        if not validation["valid"]:
            raise ValueError("Offline sample package failed dependency/integrity validation: "
                             + "; ".join(validation["errors"]))
        (stage / "native_asset_sample.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        os.replace(stage, final)
        report["output_dir"] = str(final)
        return report
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def prepare_single_asset(model_path, texture_paths, output_dir, *, mesh_name: str | None = None,
                         primitive_index: int = 0, asset_id: str | None = None,
                         source_manifest_path: str | Path | None = None,
                         max_chunk_vertices: int = 6000, max_chunk_triangles: int = 8000):
    """Prepare one offline asset sample; optional GLB selector preserves a named source primitive."""
    model = Path(model_path).resolve(strict=True)
    if model.suffix.lower() not in {".xmodel_export", ".obj", ".glb", ".gltf", ".semodel"}:
        raise ValueError("Choose an editable model source (xmodel_export, OBJ, GLB/glTF, or SEModel)")
    textures = [Path(p).resolve(strict=True) for p in (texture_paths or [])]
    if any(p.suffix.lower() not in {".png", ".tga", ".dds", ".iwi"} for p in textures):
        raise ValueError("Choose at least one original texture")
    out = Path(output_dir).resolve()
    if mesh_name is not None:
        if model.suffix.lower() != ".glb":
            raise ValueError("Named mesh selection currently requires an uncompressed glTF 2.0 GLB")
        if not asset_id:
            asset_id = "bw_" + _safe_sample_name(mesh_name.replace("/", "_"))
        return _prepare_gltf_mesh_sample(model, out, asset_id=asset_id, node_name=mesh_name,
                                         primitive_index=primitive_index, texture_paths=textures,
                                         source_manifest_path=source_manifest_path,
                                         max_chunk_vertices=max_chunk_vertices,
                                         max_chunk_triangles=max_chunk_triangles)
    if not textures:
        raise ValueError("Choose at least one original texture")
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for kind, source in [("original_model", model), *(('original_texture', p) for p in textures)]:
        files.append({"kind": kind, "path": str(source), "bytes": source.stat().st_size, "sha256": sha256(source),
                      "copied": False, "source_preserved": True})
    manifest = {"schema": "blackwing_native_asset_sample/1", "status": "prepared_offline_not_loadable",
                "model": model.name, "textures": [p.name for p in textures], "files": files,
                "adapter": None, "registered": False, "runtime_tested": False,
                "reason": "Kronos does not document a supported custom world-model/material registration interface."}
    dest = out / "native_asset_sample.json"
    if dest.exists():
        raise FileExistsError(dest)
    dest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
