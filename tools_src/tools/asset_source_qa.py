"""Thin adapters that expose existing source analyzers through Asset Hub.

All modes are local/offline. They do not install assets or register anything in BO7.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import json
import tempfile
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ensure_report_outside_trees(output: Path, *trees: Path) -> None:
    """Refuse report destinations anywhere within any selected input tree."""
    output = output.resolve()
    for tree in trees:
        tree = tree.resolve(strict=True)
        if output == tree or tree in output.parents:
            raise ValueError("Report destination must be outside selected input directories")


def run_animation_batch_qa(source_dir: str, report_path: str) -> dict[str, Any]:
    """Recursively inspect GLBs; write reports elsewhere and never mutate source assets."""
    root = Path(source_dir).expanduser().resolve(strict=True)
    output = Path(report_path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Animation batch source must be a directory")
    _ensure_report_outside_trees(output, root)

    import bw_animation_converter
    import bw_glb_skin_audit

    rows = []
    counts = {
        "glb_files": 0, "structurally_valid": 0, "structural_failures": 0,
        "skinned_files": 0, "files_with_animation_clips": 0, "skinned_without_clips": 0,
        "skin_weight_pass": 0, "skin_weight_fail": 0, "attachment_marker_files": 0,
        "lod_named_candidate_files": 0, "lod_extension_files": 0,
    }
    for path in sorted(root.rglob("*.glb"), key=lambda item: str(item).casefold()):
        counts["glb_files"] += 1
        row: dict[str, Any] = {"source": str(path), "relative_path": path.relative_to(root).as_posix()}
        try:
            resolved_path = path.resolve(strict=True)
            if resolved_path != root and root not in resolved_path.parents:
                raise ValueError("discovered GLB resolves outside selected source directory")
            row["size_bytes"] = resolved_path.stat().st_size
            row["source_sha256"] = _sha256(resolved_path)
            document = bw_animation_converter._read_glb_json(path)
            validation = bw_animation_converter._validate_document(document)
            skins = document.get("skins") if isinstance(document.get("skins"), list) else []
            animations = document.get("animations") if isinstance(document.get("animations"), list) else []
            row.update({
                "structural_validation": {"valid": validation["valid"], "errors": validation["errors"],
                                           "warnings": validation["warnings"]},
                "skin_count": len(skins),
                "joint_count": validation["skin_joint_count"],
                "animation_count": len(animations),
                "animation_names": [a.get("name") for a in animations if isinstance(a, dict)],
                "unmapped_joint_count": validation["unmapped_joint_count"],
                "attachment_marker_nodes": validation["attachment_marker_nodes"],
                "lod_named_nodes": validation["lod_named_nodes"],
                "lod_extension_groups": validation["lod_extension_groups"],
                "first_person_third_person_compatibility": "not_evaluated_requires_explicit_pair",
                "runtime_animation_verified": False,
                "deformed_pose_verified": False,
            })
            if validation["valid"]:
                counts["structurally_valid"] += 1
            else:
                counts["structural_failures"] += 1
            if len(skins):
                counts["skinned_files"] += 1
                if animations:
                    counts["files_with_animation_clips"] += 1
                else:
                    counts["skinned_without_clips"] += 1
                if validation["valid"]:
                    try:
                        skin_data = bw_glb_skin_audit.audit_glb(path)
                        row["skin_data_validation"] = skin_data
                        if skin_data.get("valid"):
                            counts["skin_weight_pass"] += 1
                        else:
                            counts["skin_weight_fail"] += 1
                    except (OSError, ValueError, TypeError) as exc:
                        counts["skin_weight_fail"] += 1
                        row["skin_data_validation"] = {"valid": False, "status": "failed",
                                                        "issues": ["skin audit error: %s" % exc]}
                else:
                    row["skin_data_validation"] = {"valid": None, "status": "not_evaluated_invalid_structure"}
            if validation["attachment_marker_nodes"]:
                counts["attachment_marker_files"] += 1
            if validation["lod_named_nodes"]:
                counts["lod_named_candidate_files"] += 1
            if validation["lod_extension_groups"]:
                counts["lod_extension_files"] += 1
        except (OSError, ValueError, TypeError, KeyError) as exc:
            counts["structural_failures"] += 1
            row["structural_validation"] = {"valid": False, "errors": ["inspection failed: %s" % exc]}
        rows.append(row)

    hashes = [row["source_sha256"] for row in rows if row.get("source_sha256") and row.get("skin_count", 0)]
    inventory_hash = hashlib.sha256()
    for row in sorted(rows, key=lambda item: item["relative_path"].casefold()):
        inventory_hash.update(row["relative_path"].encode("utf-8"))
        inventory_hash.update(b"\0")
        inventory_hash.update(row.get("source_sha256", "UNHASHED").encode("ascii"))
        inventory_hash.update(b"\n")
    unique_hashes = set(hashes)
    report = {
        "schema": "blackwing.asset_animation_batch_qa/1",
        "mode": "offline_read_only_project_glb_container_json_node_skin_animation_checks_and_skin_attribute_audit",
        "validation_scope": "GLB container/JSON parsing and selected node, skin and animation reference checks; not full glTF schema or binary conformance",
        "source_root": str(root),
        "report_path": str(output),
        "counts": counts,
        "unique_skinned_file_hashes": len(unique_hashes),
        "duplicate_skinned_file_instances": len(hashes) - len(unique_hashes),
        "inventory_sha256": inventory_hash.hexdigest(),
        "lod_visual_quality_verified": False,
        "attachment_runtime_verified": False,
        "first_person_third_person_compatibility_verified": False,
        "native_bo7_animation_verified": False,
        "rows": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(output.parent), prefix=".%s." % output.name,
                                         suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return {"kind": "animation_batch", "source": str(root), "report": str(output), **counts,
            "unique_skinned_file_hashes": len(unique_hashes), "mode": report["mode"],
            "native_bo7_verified": False}


def _glb_joint_parent_map(document: dict) -> dict[str, str | None]:
    nodes = document.get("nodes") if isinstance(document.get("nodes"), list) else []
    skins = document.get("skins") if isinstance(document.get("skins"), list) else []
    joint_indices = {joint for skin in skins if isinstance(skin, dict)
                     for joint in (skin.get("joints") or [])
                     if isinstance(joint, int) and 0 <= joint < len(nodes)}
    if not joint_indices:
        raise ValueError("GLB has no valid skin joint nodes")
    parents: dict[int, int] = {}
    for parent_index, node in enumerate(nodes):
        if isinstance(node, dict):
            for child in node.get("children") or []:
                if isinstance(child, int) and 0 <= child < len(nodes):
                    parents[child] = parent_index
    names: dict[int, str] = {}
    reverse: dict[str, int] = {}
    for joint in joint_indices:
        node = nodes[joint]
        name = node.get("name") if isinstance(node, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Skin joint node %s has no name" % joint)
        name = name.strip()
        if name in reverse:
            raise ValueError("Duplicate skin joint name %r is ambiguous" % name)
        names[joint] = name
        reverse[name] = joint
    result = {}
    for joint, name in names.items():
        parent = parents.get(joint)
        visited = {joint}
        while parent is not None and parent not in joint_indices:
            if parent in visited:
                raise ValueError("Cycle while resolving nearest skin-joint parent")
            visited.add(parent)
            parent = parents.get(parent)
        result[name] = names.get(parent) if parent is not None else None
    return result


def _animation_channel_inventory(validation: dict) -> dict[str, list[tuple[str, str, str]]]:
    inventory = {}
    for index, clip in enumerate(validation.get("animation_summaries") or []):
        base = clip.get("name") or "animation_%d" % index
        name = base if base not in inventory else "%s#%d" % (base, index)
        channels = clip.get("channels") or []
        inventory[name] = sorted((str(channel.get("target_name") or "<unnamed>"),
                                  str(channel.get("path") or ""),
                                  str(channel.get("interpolation") or ""))
                                 for channel in channels)
    return inventory


def _glb_node_world_matrices(document: dict) -> list[Any]:
    """Return glTF node rest-pose world matrices, rejecting ambiguous graphs."""
    import numpy as np

    nodes = document.get("nodes") if isinstance(document.get("nodes"), list) else []
    parents: dict[int, int] = {}
    for parent_index, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise ValueError("node %d is not an object" % parent_index)
        children = node.get("children") or []
        if not isinstance(children, list):
            raise ValueError("node %d children is not an array" % parent_index)
        for child in children:
            if not isinstance(child, int) or isinstance(child, bool) or not 0 <= child < len(nodes):
                raise ValueError("node %d has an invalid child index" % parent_index)
            if child in parents:
                raise ValueError("node %d has multiple parents" % child)
            parents[child] = parent_index

    local_matrices = []
    for index, node in enumerate(nodes):
        matrix = node.get("matrix")
        if matrix is not None:
            if any(key in node for key in ("translation", "rotation", "scale")):
                raise ValueError("node %d combines matrix with TRS" % index)
            values = np.asarray(matrix, dtype=np.float64)
            if values.shape != (16,) or not np.all(np.isfinite(values)):
                raise ValueError("node %d matrix is invalid" % index)
            local = values.reshape((4, 4), order="F")
        else:
            translation = np.asarray(node.get("translation", [0, 0, 0]), dtype=np.float64)
            rotation = np.asarray(node.get("rotation", [0, 0, 0, 1]), dtype=np.float64)
            scale = np.asarray(node.get("scale", [1, 1, 1]), dtype=np.float64)
            if translation.shape != (3,) or rotation.shape != (4,) or scale.shape != (3,):
                raise ValueError("node %d TRS component has invalid length" % index)
            if not all(np.all(np.isfinite(values)) for values in (translation, rotation, scale)):
                raise ValueError("node %d TRS contains nonfinite values" % index)
            norm = float(np.linalg.norm(rotation))
            if norm <= 1e-12:
                raise ValueError("node %d rotation quaternion has zero length" % index)
            x, y, z, w = rotation / norm
            rot = np.array([
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ], dtype=np.float64)
            local = np.eye(4, dtype=np.float64)
            local[:3, :3] = rot @ np.diag(scale)
            local[:3, 3] = translation
        local_matrices.append(local)

    world: list[Any | None] = [None] * len(nodes)
    visiting: set[int] = set()

    def resolve(index: int):
        if world[index] is not None:
            return world[index]
        if index in visiting:
            raise ValueError("node hierarchy contains a cycle")
        visiting.add(index)
        parent = parents.get(index)
        result = local_matrices[index] if parent is None else resolve(parent) @ local_matrices[index]
        visiting.remove(index)
        world[index] = result
        return result

    return [resolve(index) for index in range(len(nodes))]


def _attachment_transform_comparison(source_doc: dict, candidate_doc: dict,
                                     source_markers: list[dict], candidate_markers: list[dict],
                                     tolerance: float = 1e-4) -> dict[str, Any]:
    """Compare same-name tag rest-pose transforms; does not certify runtime attachment behavior."""
    import numpy as np

    source_by_name: dict[str, list[int]] = {}
    candidate_by_name: dict[str, list[int]] = {}
    for table, markers in ((source_by_name, source_markers), (candidate_by_name, candidate_markers)):
        for marker in markers:
            name, index = marker.get("name"), marker.get("node_index")
            if isinstance(name, str) and isinstance(index, int) and not isinstance(index, bool):
                table.setdefault(name, []).append(index)
    if not source_by_name and not candidate_by_name:
        return {"status": "not_evaluated_no_markers", "transforms_verified": False,
                "markers": [], "tolerance": tolerance}
    if any(len(indices) != 1 for indices in (*source_by_name.values(), *candidate_by_name.values())):
        return {"status": "not_evaluated_ambiguous_duplicate_marker", "transforms_verified": False,
                "markers": [], "tolerance": tolerance}
    missing = sorted(source_by_name.keys() - candidate_by_name.keys())
    extra = sorted(candidate_by_name.keys() - source_by_name.keys())
    if missing or extra:
        return {"status": "names_differ", "transforms_verified": False, "missing_candidate_names": missing,
                "extra_candidate_names": extra, "markers": [], "tolerance": tolerance}
    try:
        source_world = _glb_node_world_matrices(source_doc)
        candidate_world = _glb_node_world_matrices(candidate_doc)
        rows = []
        for name in sorted(source_by_name):
            source_index = source_by_name[name][0]
            candidate_index = candidate_by_name[name][0]
            if source_index >= len(source_world) or candidate_index >= len(candidate_world):
                raise ValueError("attachment marker node index is out of range")
            source_matrix = source_world[source_index]
            candidate_matrix = candidate_world[candidate_index]
            max_abs_error = float(np.max(np.abs(source_matrix - candidate_matrix)))
            rows.append({"name": name, "source_node_index": source_index,
                         "candidate_node_index": candidate_index,
                         "source_world_matrix_row_major": source_matrix.tolist(),
                         "candidate_world_matrix_row_major": candidate_matrix.tolist(),
                         "max_abs_matrix_error": max_abs_error,
                         "within_tolerance": max_abs_error <= tolerance})
        matched = all(row["within_tolerance"] for row in rows)
        return {"status": "rest_pose_transforms_match" if matched else "rest_pose_transforms_differ",
                "transforms_verified": matched, "markers": rows, "tolerance": tolerance,
                "coordinate_space": "glTF scene world space",
                "scope": "default rest-pose node transforms only; no animated poses or runtime attachment test"}
    except (ValueError, TypeError, OverflowError) as exc:
        return {"status": "not_evaluated_invalid_node_transforms", "transforms_verified": False,
                "markers": [], "tolerance": tolerance, "reason": str(exc)}


def run_animation_pair_qa(source_path: str, candidate_path: str, report_path: str) -> dict[str, Any]:
    """Compare two selected GLB hierarchies and channel inventories without claiming playback."""
    source = Path(source_path).expanduser().resolve(strict=True)
    candidate = Path(candidate_path).expanduser().resolve(strict=True)
    output = Path(report_path).expanduser().resolve()
    if not source.is_file() or not candidate.is_file():
        raise ValueError("Source and candidate must both be GLB files")
    _ensure_report_outside_trees(output, source.parent, candidate.parent)

    import bw_animation_converter
    import bw_glb_skin_audit
    import skeleton_compat

    documents = [bw_animation_converter._read_glb_json(path) for path in (source, candidate)]
    validations = [bw_animation_converter._validate_document(document) for document in documents]
    hierarchy = {"status": "not_evaluated", "source": None, "candidate": None,
                 "comparison": None, "rest_pose_transform_comparison": "not_evaluated",
                 "retargeting_verified": False}
    if all(validation["valid"] and validation["skin_summaries"] for validation in validations):
        try:
            source_map = _glb_joint_parent_map(documents[0])
            candidate_map = _glb_joint_parent_map(documents[1])
            compared = skeleton_compat.compare_skeletons(source_map, candidate_map)
            hierarchy.update({"source": source_map, "candidate": candidate_map,
                              "comparison": compared,
                              "status": "exact_hierarchy_match" if compared["hierarchy_match"] else "hierarchy_mismatch"})
        except ValueError as exc:
            hierarchy.update({"status": "not_evaluated_ambiguous", "reason": str(exc)})

    source_channels = _animation_channel_inventory(validations[0])
    candidate_channels = _animation_channel_inventory(validations[1])
    animation_status = "not_evaluated_no_embedded_clips"
    missing_clips = sorted(source_channels.keys() - candidate_channels.keys())
    extra_clips = sorted(candidate_channels.keys() - source_channels.keys())
    changed_channels = sorted(name for name in source_channels.keys() & candidate_channels.keys()
                              if source_channels[name] != candidate_channels[name])
    if source_channels or candidate_channels:
        animation_status = "matching_channel_structure" if not (missing_clips or extra_clips or changed_channels) else "channel_structure_mismatch"

    skin_reports = []
    for path, document, validation in zip((source, candidate), documents, validations):
        if not document.get("skins"):
            skin_reports.append({"file": str(path), "status": "not_applicable", "valid": None})
        elif not validation["valid"]:
            skin_reports.append({"file": str(path), "status": "not_evaluated_invalid_structure", "valid": None})
        else:
            try:
                result = bw_glb_skin_audit.audit_glb(path)
                skin_reports.append({"file": str(path), "status": "passed" if result["valid"] else "failed",
                                     "valid": bool(result["valid"]), "vertices": result.get("vertex_count"),
                                     "issues": result.get("issues", [])})
            except (OSError, ValueError, TypeError) as exc:
                skin_reports.append({"file": str(path), "status": "failed", "valid": False,
                                     "issues": ["skin audit failed: %s" % exc]})

    source_markers = validations[0]["attachment_marker_nodes"]
    candidate_markers = validations[1]["attachment_marker_nodes"]
    source_tags = sorted({row["name"] for row in source_markers})
    candidate_tags = sorted({row["name"] for row in candidate_markers})
    attachment_comparison = _attachment_transform_comparison(
        documents[0], documents[1], source_markers, candidate_markers)
    tag_status = attachment_comparison["status"]
    report = {
        "schema": "blackwing.animation_pair_qa/1",
        "mode": "offline_source_candidate_glb_structure_comparison",
        "source": {"file": str(source), "structurally_valid": validations[0]["valid"]},
        "candidate": {"file": str(candidate), "structurally_valid": validations[1]["valid"]},
        "skeleton_hierarchy": hierarchy,
        "animation_channels": {"status": animation_status, "source_clips": source_channels,
                               "candidate_clips": candidate_channels, "missing_candidate_clips": missing_clips,
                               "extra_candidate_clips": extra_clips, "changed_channel_sets": changed_channels,
                               "keyframe_time_value_comparison": "not_evaluated"},
        "skin_data_integrity": {"files": skin_reports,
                                 "weight_equivalence": "not_compared_requires_vertex_correspondence"},
        "attachment_markers": {"status": tag_status, "source_names": source_tags,
                               "candidate_names": candidate_tags, "runtime_transform_verified": False,
                               **attachment_comparison},
        "lod_compatibility": {"status": "not_evaluated", "visual_quality_verified": False},
        "first_person_third_person_compatibility": {
            "status": "not_evaluated",
            "reason": "a same-role source/candidate comparison is not proof of separate first-/third-person compatibility",
        },
        "runtime_animation_verified": False,
        "native_bo7_verified": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(output.parent), prefix=".%s." % output.name,
                                         suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return {"kind": "animation_pair", "source": str(source), "candidate": str(candidate),
            "report": str(output), "skeleton_status": hierarchy["status"],
            "animation_status": animation_status, "attachment_marker_status": tag_status,
            "native_bo7_verified": False}


def run_animation_role_pair_qa(source_first_person: str, candidate_first_person: str,
                               source_third_person: str, candidate_third_person: str,
                               report_path: str) -> dict[str, Any]:
    """Compare source/candidate GLBs independently for explicitly assigned FP and TP roles."""
    paths = [Path(value).expanduser().resolve(strict=True) for value in
             (source_first_person, candidate_first_person, source_third_person, candidate_third_person)]
    if any(not path.is_file() for path in paths):
        raise ValueError("All first-person and third-person inputs must be files")
    output = Path(report_path).expanduser().resolve()
    _ensure_report_outside_trees(output, *(path.parent for path in paths))
    output.parent.mkdir(parents=True, exist_ok=True)

    role_reports: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix=".bw_animation_role_pair_", dir=str(output.parent)) as temp_dir:
        temp_root = Path(temp_dir)
        for role, source, candidate in (
            ("first_person", paths[0], paths[1]),
            ("third_person", paths[2], paths[3]),
        ):
            result_path = temp_root / (role + ".json")
            run_animation_pair_qa(str(source), str(candidate), str(result_path))
            pair = json.loads(result_path.read_text(encoding="utf-8"))
            role_reports[role] = {
                "source": {"file": str(source), "sha256": _sha256(source)},
                "candidate": {"file": str(candidate), "sha256": _sha256(candidate)},
                "skeleton_hierarchy": pair["skeleton_hierarchy"],
                "animation_channels": pair["animation_channels"],
                "skin_data_integrity": pair["skin_data_integrity"],
                "attachment_markers": pair["attachment_markers"],
                "source_valid": pair["source"]["structurally_valid"],
                "candidate_valid": pair["candidate"]["structurally_valid"],
            }

    report = {
        "schema": "blackwing.animation_role_pair_qa/1",
        "mode": "offline_role_explicit_source_candidate_pair_checks",
        "roles": role_reports,
        "source_candidate_role_pairs_compared": ["first_person", "third_person"],
        "cross_role_skeleton_equivalence": "not_evaluated_role_specific_rigs_are_allowed",
        "cross_role_animation_sync": "not_evaluated_requires_time_aligned_animation_data",
        "first_person_third_person_compatibility_verified": False,
        "native_bo7_verified": False,
        "runtime_animation_verified": False,
        "limitations": [
            "Role assignments are explicit inputs and are not inferred from filenames or node names.",
            "Each role is compared to its own source model; first-person and third-person skeletons need not be identical.",
            "These offline structure, skin-attribute, channel and rest-pose marker checks do not establish gameplay compatibility or playback.",
        ],
    }
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(output.parent), prefix=".%s." % output.name,
                                         suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return {"kind": "animation_role_pair", "report": str(output),
            "first_person_skeleton_status": role_reports["first_person"]["skeleton_hierarchy"]["status"],
            "third_person_skeleton_status": role_reports["third_person"]["skeleton_hierarchy"]["status"],
            "first_person_third_person_compatibility_verified": False,
            "native_bo7_verified": False}


def run_source_qa(kind: str, source_path: str, report_path: str, candidate_path: str | None = None) -> dict[str, Any]:
    if kind == "animation_batch":
        return run_animation_batch_qa(source_path, report_path)
    if kind == "animation_pair":
        if not candidate_path:
            raise ValueError("Animation pair QA requires a separate candidate GLB")
        return run_animation_pair_qa(source_path, candidate_path, report_path)
    if kind == "animation_provenance":
        import bw_anim_provenance
        return bw_anim_provenance.audit_source_manifest(source_path, report_path)
    source = Path(source_path).expanduser().resolve(strict=True)
    report = Path(report_path).expanduser().resolve()
    if os.path.normcase(str(source)) == os.path.normcase(str(report)):
        raise ValueError("Report output must not overwrite the selected source file.")

    if kind == "materials":
        import bw_material_converter
        result = bw_material_converter.convert_materials_file(str(source), str(report))
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "mode": "offline_source_mapping_only", "native_bo7_verified": False}
    if kind == "animation":
        import bw_animation_converter
        result = bw_animation_converter.inspect_glb_rig(str(source), str(report))
        payload = json.loads(report.read_text(encoding="utf-8"))
        if result.get("skins", 0):
            import bw_glb_skin_audit
            try:
                skin_data = bw_glb_skin_audit.audit_glb(source)
                skin_data["status"] = "passed" if skin_data["valid"] else "failed"
            except (OSError, ValueError) as exc:
                skin_data = {"status": "failed", "valid": False,
                             "issues": ["skin buffer audit failed: %s" % exc],
                             "scope": "offline JOINTS_0/WEIGHTS_0 data validation; no pose deformation or runtime playback"}
        else:
            skin_data = {"status": "not_applicable", "valid": None,
                         "issues": ["GLB contains no skinned meshes"]}
        payload["skin_data_validation"] = skin_data
        structural = payload.get("structural_validation", {})
        payload["attachment_point_readiness"] = {
            **payload.get("attachment_marker_inventory", {}),
            "status": ("candidate_names_found" if payload.get("attachment_marker_inventory", {}).get("nodes")
                       else "no_named_markers_found"),
        }
        payload["lod_readiness"] = {
            **payload.get("lod_inventory", {}),
            "structural_validation_passed": bool(structural.get("valid")),
        }
        payload["model_pair_readiness"] = payload.get("first_person_third_person_compatibility", {
            "status": "not_evaluated", "reason": "requires explicitly paired first-person and third-person files"
        })
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(report.parent), prefix=".%s." % report.name,
                                         suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, report)
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "skin_data_status": skin_data["status"],
                "skin_data_valid": skin_data.get("valid"),
                "mode": "offline_structure_and_skin_data_check_only", "native_bo7_verified": False}
    if kind == "lighting":
        import bw_lighting_converter
        result = bw_lighting_converter.convert_lighting_from_map_ents(str(source), str(report))
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "mode": "offline_source_extraction_only", "native_bo7_verified": False}
    raise ValueError("Unsupported source QA kind: %s" % kind)
