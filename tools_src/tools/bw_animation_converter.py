"""Offline glTF/GLB skeleton and animation inspection for Blackwing.

This tool inventories CoD bone-name matches and validates the glTF container,
skin references, node hierarchy, and animation channel references. It does not
retarget transforms or prove playback in Godot or BO7.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import struct
import tempfile

COD_RIG_MAP = {
    "j_mainroot": "root",
    "pelvis": "hips",
    "j_spine4": "chest",
    "j_neck": "neck",
    "j_head": "head",
    "j_shoulder_le": "left_upper_arm",
    "j_elbow_le": "left_lower_arm",
    "j_wrist_le": "left_hand",
    "j_shoulder_ri": "right_upper_arm",
    "j_elbow_ri": "right_lower_arm",
    "j_wrist_ri": "right_hand",
    "j_hip_le": "left_upper_leg",
    "j_knee_le": "left_lower_leg",
    "j_ankle_le": "left_foot",
    "j_hip_ri": "right_upper_leg",
    "j_knee_ri": "right_lower_leg",
    "j_ankle_ri": "right_foot",
    "tag_weapon_right": "weapon_attach_r",
    "tag_flash": "muzzle_flash",
}

_GLB_MAGIC = b"glTF"
_GLB_VERSION = 2
_JSON_CHUNK = 0x4E4F534A
_ANIM_PATHS = {"translation", "rotation", "scale", "weights"}
_INTERPOLATIONS = {"LINEAR", "STEP", "CUBICSPLINE"}


def _read_glb_json(glb_path: str | os.PathLike) -> dict:
    """Read and validate the GLB 2 container header and first JSON chunk."""
    path = Path(glb_path)
    with path.open("rb") as stream:
        actual_size = path.stat().st_size
        header = stream.read(12)
        if len(header) != 12:
            raise ValueError("GLB is shorter than its 12-byte header")
        magic, version, declared_length = struct.unpack("<4sII", header)
        if magic != _GLB_MAGIC:
            raise ValueError("Input is not a binary glTF (GLB) file")
        if version != _GLB_VERSION:
            raise ValueError(f"Unsupported GLB version {version}; expected 2")
        if declared_length != actual_size:
            raise ValueError(f"GLB declared length {declared_length} does not match file size {actual_size}")

        offset = 12
        chunk_number = 0
        document = None
        while offset < declared_length:
            chunk_header = stream.read(8)
            if len(chunk_header) != 8:
                raise ValueError("GLB ends inside a chunk header")
            chunk_length, chunk_type = struct.unpack("<II", chunk_header)
            offset += 8
            if chunk_length % 4:
                raise ValueError(f"GLB chunk {chunk_number} length is not 4-byte aligned")
            if chunk_length > declared_length - offset:
                raise ValueError(f"GLB chunk {chunk_number} extends past the declared file length")
            if chunk_number == 0 and chunk_type != _JSON_CHUNK:
                raise ValueError("The first GLB chunk must contain JSON")
            if chunk_type == _JSON_CHUNK:
                if document is not None:
                    raise ValueError("GLB contains more than one JSON chunk")
                raw = stream.read(chunk_length)
                try:
                    document = json.loads(raw.decode("utf-8").rstrip(" \x00\t\r\n"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"GLB JSON chunk is invalid: {exc}") from exc
            else:
                stream.seek(chunk_length, os.SEEK_CUR)
            offset += chunk_length
            chunk_number += 1
        if offset != declared_length:
            raise ValueError("GLB chunk boundaries do not match its declared length")

    if not isinstance(document, dict):
        raise ValueError("GLB JSON root must be an object")
    asset = document.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != "2.0":
        raise ValueError("GLB JSON must declare glTF asset version 2.0")
    return document


def _array(document: dict, key: str, errors: list[str]) -> list:
    value = document.get(key, [])
    if not isinstance(value, list):
        errors.append(f"{key} must be an array")
        return []
    return value


def _valid_index(value, size: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < size


def _validate_document(document: dict) -> dict:
    """Validate node/skin/animation references without decoding or retargeting tracks."""
    errors: list[str] = []
    warnings: list[str] = []
    nodes = _array(document, "nodes", errors)
    skins = _array(document, "skins", errors)
    animations = _array(document, "animations", errors)
    accessors = _array(document, "accessors", errors)

    parents: dict[int, int] = {}
    children_by_node: dict[int, list[int]] = {}
    for node_index, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"nodes[{node_index}] must be an object")
            continue
        children = node.get("children", [])
        if not isinstance(children, list):
            errors.append(f"nodes[{node_index}].children must be an array")
            continue
        children_by_node[node_index] = []
        for child in children:
            if not _valid_index(child, len(nodes)):
                errors.append(f"nodes[{node_index}] has out-of-range child index {child!r}")
                continue
            children_by_node[node_index].append(child)
            if child == node_index:
                errors.append(f"nodes[{node_index}] is its own child")
            if child in parents and parents[child] != node_index:
                errors.append(f"nodes[{child}] has multiple parents ({parents[child]} and {node_index})")
            else:
                parents[child] = node_index

        skin_index = node.get("skin")
        if skin_index is not None and not _valid_index(skin_index, len(skins)):
            errors.append(f"nodes[{node_index}].skin references invalid skin {skin_index!r}")

    colors: dict[int, int] = {}

    def visit(node_index: int):
        state = colors.get(node_index, 0)
        if state == 1:
            errors.append(f"node hierarchy contains a cycle at node {node_index}")
            return
        if state == 2:
            return
        colors[node_index] = 1
        for child in children_by_node.get(node_index, ()):
            visit(child)
        colors[node_index] = 2

    for node_index in range(len(nodes)):
        if colors.get(node_index, 0) == 0:
            visit(node_index)

    skin_summaries = []
    joint_node_indices: set[int] = set()
    for skin_index, skin in enumerate(skins):
        if not isinstance(skin, dict):
            errors.append(f"skins[{skin_index}] must be an object")
            continue
        joints = skin.get("joints", [])
        if not isinstance(joints, list) or not joints:
            errors.append(f"skins[{skin_index}].joints must be a non-empty array")
            joints = []
        valid_joints = []
        for joint in joints:
            if not _valid_index(joint, len(nodes)):
                errors.append(f"skins[{skin_index}] has invalid joint node index {joint!r}")
                continue
            if joint in valid_joints:
                errors.append(f"skins[{skin_index}] repeats joint node {joint}")
            valid_joints.append(joint)
            joint_node_indices.add(joint)
        skeleton = skin.get("skeleton")
        if skeleton is not None and not _valid_index(skeleton, len(nodes)):
            errors.append(f"skins[{skin_index}].skeleton references invalid node {skeleton!r}")
        inverse_bind = skin.get("inverseBindMatrices")
        if inverse_bind is not None:
            if not _valid_index(inverse_bind, len(accessors)):
                errors.append(f"skins[{skin_index}].inverseBindMatrices references invalid accessor {inverse_bind!r}")
            else:
                accessor = accessors[inverse_bind]
                if not isinstance(accessor, dict):
                    errors.append(f"accessors[{inverse_bind}] must be an object")
                else:
                    if accessor.get("type") != "MAT4" or accessor.get("componentType") != 5126:
                        errors.append(f"skins[{skin_index}] inverse bind accessor must be FLOAT MAT4")
                    count = accessor.get("count")
                    if not isinstance(count, int) or count < len(valid_joints):
                        errors.append(f"skins[{skin_index}] inverse bind accessor has fewer matrices than joints")
        skin_summaries.append({
            "skin_index": skin_index,
            "name": skin.get("name"),
            "joint_count": len(valid_joints),
            "joint_nodes": valid_joints,
            "skeleton_root": skeleton,
            "inverse_bind_accessor": inverse_bind,
        })

    animation_summaries = []
    for animation_index, animation in enumerate(animations):
        if not isinstance(animation, dict):
            errors.append(f"animations[{animation_index}] must be an object")
            continue
        samplers = animation.get("samplers", [])
        channels = animation.get("channels", [])
        if not isinstance(samplers, list):
            errors.append(f"animations[{animation_index}].samplers must be an array")
            samplers = []
        if not isinstance(channels, list):
            errors.append(f"animations[{animation_index}].channels must be an array")
            channels = []
        channel_summaries = []
        for channel_index, channel in enumerate(channels):
            if not isinstance(channel, dict):
                errors.append(f"animations[{animation_index}].channels[{channel_index}] must be an object")
                continue
            sampler_index = channel.get("sampler")
            if not _valid_index(sampler_index, len(samplers)):
                errors.append(f"animations[{animation_index}].channels[{channel_index}] references invalid sampler {sampler_index!r}")
                continue
            sampler = samplers[sampler_index]
            if not isinstance(sampler, dict):
                errors.append(f"animations[{animation_index}].samplers[{sampler_index}] must be an object")
                continue
            input_accessor = sampler.get("input")
            output_accessor = sampler.get("output")
            if not _valid_index(input_accessor, len(accessors)):
                errors.append(f"animations[{animation_index}].samplers[{sampler_index}] references invalid input accessor")
            if not _valid_index(output_accessor, len(accessors)):
                errors.append(f"animations[{animation_index}].samplers[{sampler_index}] references invalid output accessor")
            interpolation = sampler.get("interpolation", "LINEAR")
            if interpolation not in _INTERPOLATIONS:
                errors.append(f"animations[{animation_index}].samplers[{sampler_index}] uses unsupported interpolation {interpolation!r}")
            target = channel.get("target")
            if not isinstance(target, dict):
                errors.append(f"animations[{animation_index}].channels[{channel_index}].target must be an object")
                target = {}
            target_node = target.get("node")
            if target_node is not None and not _valid_index(target_node, len(nodes)):
                errors.append(f"animations[{animation_index}].channels[{channel_index}] targets invalid node {target_node!r}")
            path = target.get("path")
            if path not in _ANIM_PATHS:
                errors.append(f"animations[{animation_index}].channels[{channel_index}] has invalid target path {path!r}")
            node_name = None
            if _valid_index(target_node, len(nodes)) and isinstance(nodes[target_node], dict):
                node_name = nodes[target_node].get("name")
            channel_summaries.append({
                "sampler": sampler_index,
                "target_node": target_node,
                "target_name": node_name,
                "path": path,
                "interpolation": interpolation,
                "input_accessor": input_accessor,
                "output_accessor": output_accessor,
            })
        animation_summaries.append({
            "animation_index": animation_index,
            "name": animation.get("name"),
            "sampler_count": len(samplers),
            "channel_count": len(channels),
            "channels": channel_summaries,
        })

    named_joint_rows = []
    attachment_markers = []
    lod_named_nodes = []
    lod_extension_groups = []
    mapping_matches: dict[str, list[dict]] = {}
    for node_index, node in enumerate(nodes):
        if not isinstance(node, dict):
            continue
        name = node.get("name")
        if isinstance(name, str) and name.strip():
            if name.strip().lower().startswith("tag_"):
                attachment_markers.append({"node_index": node_index, "name": name})
            if re.search(r"(?i)(?:^|[_\-.])lod[_-]?\d+(?:$|[_\-.])", name):
                lod_named_nodes.append({"node_index": node_index, "name": name})
            if node_index in joint_node_indices:
                normalized = name.strip().lower()
                mapping = COD_RIG_MAP.get(normalized)
                row = {"node_index": node_index, "name": name, "universal_slot": mapping}
                named_joint_rows.append(row)
                if mapping:
                    mapping_matches.setdefault(normalized, []).append(row)
        extensions = node.get("extensions")
        if isinstance(extensions, dict) and "MSFT_lod" in extensions:
            detail = extensions.get("MSFT_lod")
            ids = detail.get("ids") if isinstance(detail, dict) else None
            if not isinstance(ids, list):
                errors.append(f"nodes[{node_index}] MSFT_lod.ids must be an array")
                ids = []
            valid_ids = []
            for lod_node in ids:
                if not _valid_index(lod_node, len(nodes)):
                    errors.append(f"nodes[{node_index}] MSFT_lod has out-of-range node index {lod_node!r}")
                else:
                    valid_ids.append(lod_node)
            lod_extension_groups.append({"node_index": node_index, "node_name": name,
                                         "lod_node_indices": valid_ids})
    for bone_name, matches in mapping_matches.items():
        if len(matches) > 1:
            warnings.append(f"bone name {bone_name!r} is duplicated across skin joint nodes")

    if not skins:
        warnings.append("GLB contains no skin; skeletal animation cannot be validated")
    if not animations:
        warnings.append("GLB contains no animation clips")
    unmapped = [row for row in named_joint_rows if not row["universal_slot"]]
    if unmapped:
        warnings.append(f"{len(unmapped)} named skin joint(s) have no entry in the current CoD rig map")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "skin_summaries": skin_summaries,
        "animation_summaries": animation_summaries,
        "skin_joint_count": len(joint_node_indices),
        "named_joint_count": len(named_joint_rows),
        "unmapped_joint_count": len(unmapped),
        "mapped_bones": mapping_matches,
        "attachment_marker_nodes": attachment_markers,
        "lod_named_nodes": lod_named_nodes,
        "lod_extension_groups": lod_extension_groups,
    }


def _write_json_atomic(out_path: str | os.PathLike, report: dict) -> None:
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(output.parent), prefix=f".{output.name}.", suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _pose_validation(glb_path, structurally_valid: bool, animations: int, skins: int) -> dict:
    """Toolchain modernization (Claude 2, 2026-12-06): the verified pose checks of tools/bw_asset_readers.py, reused here
    instead of re-implemented. Only for a structurally valid, skinned, animated GLB; any failure is reported, never raised.
      faces          share of triangles facing outward (SEModel/XMODEL_BIN order is clockwise; inside-out models are culled)
      jumps          intentional part hides vs invalid stretch/spike (sampled with the GLB's LINEAR interpolation)
      bone_length    bones whose length leaves the bind pose (wrong units are caught here)
      wrist_gap_cm   wrist-to-gun-bone distance (wrong anim space is caught here)
      anim_conventions  space / rotation / unit scale recorded by the builder, with its evidence"""
    if not structurally_valid or not animations or not skins:
        return {"status": "not_evaluated", "reason": "needs a structurally valid GLB with a skin and an animation"}
    try:
        import bw_asset_readers as readers
        v = readers.validate_glb(str(glb_path))
        conventions = readers.glb_frames(str(glb_path))["extras"].get("anim_conventions")
    except Exception as exc:  # noqa: BLE001 - reported in the evidence, never raised
        return {"status": "not_evaluable", "reason": "%s: %s" % (type(exc).__name__, str(exc)[:200])}
    problems = []
    if v["faces"]["share"] is not None and v["faces"]["share"] < 0.95:
        problems.append("inside_out_faces")
    if v["invalid_jump_count"]:
        problems.append("invalid_bone_jumps")
    if v["bone_length"]["bones_off_bind"]:
        problems.append("bones_off_bind_length")
    return {"status": "checked" if not problems else "problems_found", "problems": problems,
            "faces": v["faces"], "invalid_jump_count": v["invalid_jump_count"], "invalid_jumps": v["invalid_jumps"][:5],
            "intentional_jump_bones": v["intentional_jump_bones"], "bones_off_bind": v["bone_length"],
            "wrist_gap_cm": v["wrist_gap_cm"], "anim_conventions": conventions,
            "level": "offline sampled pose check; not Godot or BO7 playback"}


def inspect_glb_rig(glb_path: str, out_path: str) -> dict:
    document = _read_glb_json(glb_path)
    validation = _validate_document(document)
    nodes = document.get("nodes", []) if isinstance(document.get("nodes"), list) else []
    skins = document.get("skins", []) if isinstance(document.get("skins"), list) else []
    animations = document.get("animations", []) if isinstance(document.get("animations"), list) else []
    mapped_bones = {}
    for idx in sorted({joint for skin in skins if isinstance(skin, dict)
                       for joint in skin.get("joints", []) if _valid_index(joint, len(nodes))}):
        name = nodes[idx].get("name") if isinstance(nodes[idx], dict) else None
        normalized = name.lower() if isinstance(name, str) else ""
        if normalized in COD_RIG_MAP:
            mapped_bones[normalized] = {"node_index": idx, "universal_slot": COD_RIG_MAP[normalized]}

    report = {
        "schema": "blackwing.universal-animation-converter/2",
        "mode": "offline_glb_structure_inspection",
        "source": str(glb_path),
        "node_count": len(nodes),
        "skin_count": len(skins),
        "animation_count": len(animations),
        "mapped_cod_bones": mapped_bones,
        "unmapped_joint_count": validation["unmapped_joint_count"],
        "attachment_marker_inventory": {
            "status": "candidate_names_found" if validation["attachment_marker_nodes"] else "no_named_markers_found",
            "nodes": validation["attachment_marker_nodes"],
            "runtime_attachment_verified": False,
        },
        "lod_inventory": {
            "status": "metadata_found" if (validation["lod_named_nodes"] or validation["lod_extension_groups"])
                     else "no_lod_metadata_found",
            "named_nodes": validation["lod_named_nodes"],
            "extension_groups": validation["lod_extension_groups"],
            "skinned_lod_parity": "not_evaluated",
            "visual_quality_verified": False,
        },
        "first_person_third_person_compatibility": {
            "status": "not_evaluated",
            "reason": "requires an explicitly paired first-person and third-person source/candidate set",
        },
        "skin_summaries": validation["skin_summaries"],
        "animation_summaries": validation["animation_summaries"],
        "structural_validation": {"valid": validation["valid"], "errors": validation["errors"],
                                   "warnings": validation["warnings"]},
        "mapping_mode": "name_based_inventory_only_no_animation_retargeting",
        "bo7_runtime_anim_status": "NOT_TESTED_REQUIRES_AUTHORIZED_LIVE_XANIM_TEST",
        "godot_runtime_anim_status": "GLTF_STRUCTURE_INSPECTED_NOT_RUN_IN_GODOT",
        "pose_validation": _pose_validation(glb_path, validation["valid"], len(animations), len(skins)),
    }
    _write_json_atomic(out_path, report)
    return {
        "nodes": len(nodes),
        "skins": len(skins),
        "animations": len(animations),
        "mapped_bones": len(mapped_bones),
        "structurally_valid": validation["valid"],
        "validation_errors": len(validation["errors"]),
        "validation_warnings": len(validation["warnings"]),
        "pose_status": report["pose_validation"]["status"],
        "out": str(out_path),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline glTF/GLB skeleton and animation structure check")
    parser.add_argument("glb", help="input GLB file")
    parser.add_argument("report", help="output JSON report")
    args = parser.parse_args(argv)
    try:
        result = inspect_glb_rig(args.glb, args.report)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["structurally_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
