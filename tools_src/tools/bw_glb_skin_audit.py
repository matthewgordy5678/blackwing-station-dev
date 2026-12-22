"""Offline validator for glTF/GLB JOINTS and WEIGHTS vertex attributes.

Validates index ranges, matched influence channels, finite/nonnegative weights,
and per-vertex normalized weight sums. It does not evaluate deformed poses.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct

import numpy as np

_JSON = 0x4E4F534A
_BIN = 0x004E4942


def _container(path: Path):
    raw = path.read_bytes()
    if len(raw) < 12:
        raise ValueError("GLB shorter than header")
    magic, version, length = struct.unpack_from("<4sII", raw)
    if magic != b"glTF" or version != 2 or length != len(raw):
        raise ValueError("invalid GLB 2 header or declared length")
    doc, binary, offset = None, None, 12
    while offset < len(raw):
        size, kind = struct.unpack_from("<II", raw, offset)
        offset += 8
        if size % 4 or size > len(raw) - offset:
            raise ValueError("invalid GLB chunk size")
        chunk = raw[offset:offset + size]
        if kind == _JSON:
            if doc is not None:
                raise ValueError("duplicate JSON chunk")
            doc = json.loads(chunk.decode("utf-8").rstrip(" \x00\t\r\n"))
        elif kind == _BIN:
            if binary is not None:
                raise ValueError("duplicate BIN chunk")
            binary = chunk
        offset += size
    if not isinstance(doc, dict) or binary is None:
        raise ValueError("GLB needs JSON and BIN chunks")
    return doc, binary


def _decode(doc: dict, binary: bytes, accessor_index: int, role: str) -> np.ndarray:
    accessors = doc.get("accessors") or []
    views = doc.get("bufferViews") or []
    if not isinstance(accessor_index, int) or not 0 <= accessor_index < len(accessors):
        raise ValueError(f"{role}: accessor index out of range")
    acc = accessors[accessor_index]
    if not isinstance(acc, dict) or acc.get("type") != "VEC4":
        raise ValueError(f"{role}: accessor must be VEC4")
    view_index = acc.get("bufferView")
    if not isinstance(view_index, int) or not 0 <= view_index < len(views):
        raise ValueError(f"{role}: bufferView index out of range")
    view = views[view_index]
    if view.get("buffer", 0) != 0:
        raise ValueError(f"{role}: only the embedded GLB buffer 0 is supported")
    types = {5121: np.dtype("u1"), 5123: np.dtype("<u2"), 5126: np.dtype("<f4")}
    component = acc.get("componentType")
    if component not in types:
        raise ValueError(f"{role}: unsupported componentType {component!r}")
    dtype = types[component]
    if role.startswith("JOINTS_") and component not in (5121, 5123):
        raise ValueError(f"{role} must use unsigned byte or unsigned short")
    if role.startswith("WEIGHTS_") and component != 5126 and not acc.get("normalized"):
        raise ValueError(f"integer {role} must be normalized")
    count = acc.get("count")
    if not isinstance(count, int) or count < 0:
        raise ValueError(f"{role}: invalid accessor count")
    stride = view.get("byteStride", dtype.itemsize * 4)
    if not isinstance(stride, int) or stride < dtype.itemsize * 4:
        raise ValueError(f"{role}: invalid byteStride")
    start = int(view.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    end = start + (count - 1) * stride + dtype.itemsize * 4 if count else start
    if start < 0 or end > len(binary) or end > int(view.get("byteOffset", 0)) + int(view.get("byteLength", 0)):
        raise ValueError(f"{role}: accessor exceeds bufferView or BIN payload")
    result = np.ndarray((count, 4), dtype=dtype, buffer=binary, offset=start,
                        strides=(stride, dtype.itemsize)).copy()
    if role.startswith("WEIGHTS_") and component in (5121, 5123):
        result = result.astype(np.float64) / np.iinfo(dtype).max
    return result


def audit_glb(path: str | Path, tolerance: float = 1e-4) -> dict:
    path = Path(path)
    doc, binary = _container(path)
    skins = doc.get("skins") or []
    if not any(isinstance(s, dict) and s.get("joints") for s in skins):
        raise ValueError("GLB contains no skin joints")
    mesh_skin_limits = {}
    for node in doc.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        mesh_index, skin_index = node.get("mesh"), node.get("skin")
        if (isinstance(mesh_index, int) and 0 <= mesh_index < len(doc.get("meshes") or [])
                and isinstance(skin_index, int) and 0 <= skin_index < len(skins)
                and isinstance(skins[skin_index], dict)):
            count = len(skins[skin_index].get("joints") or [])
            if count:
                mesh_skin_limits.setdefault(mesh_index, []).append(count)
    issues, primitives, vertices = [], 0, 0
    bad_sum = negative = joint_oob = missing_channels = vertex_count_mismatch = 0
    second_set_primitives = 0
    for mesh_index, mesh in enumerate(doc.get("meshes") or []):
        for primitive_index, primitive in enumerate(mesh.get("primitives") or []):
            primitives += 1
            attrs = primitive.get("attributes") or {}
            label = f"mesh {mesh_index} primitive {primitive_index}"
            limits = mesh_skin_limits.get(mesh_index) or []
            if not limits:
                issues.append(f"{label}: mesh node has no valid skin assignment")
                missing_channels += 1
                continue
            has_j, has_w = "JOINTS_0" in attrs, "WEIGHTS_0" in attrs
            if has_j != has_w:
                missing_channels += 1
                issues.append(f"{label}: JOINTS_0 and WEIGHTS_0 must occur together")
                continue
            if not has_j:
                missing_channels += 1
                issues.append(f"{label}: no skinning attributes")
                continue
            if ("JOINTS_1" in attrs) != ("WEIGHTS_1" in attrs):
                missing_channels += 1
                issues.append(f"{label}: JOINTS_1 and WEIGHTS_1 must occur together")
                continue
            try:
                joints = _decode(doc, binary, attrs["JOINTS_0"], "JOINTS_0")
                weights = _decode(doc, binary, attrs["WEIGHTS_0"], "WEIGHTS_0").astype(np.float64)
                position_index = attrs.get("POSITION")
                if not isinstance(position_index, int) or not 0 <= position_index < len(doc.get("accessors") or []):
                    raise ValueError("POSITION accessor is missing or invalid")
                position_count = doc["accessors"][position_index].get("count")
                if len(joints) != position_count or len(weights) != position_count:
                    vertex_count_mismatch += 1
                    issues.append(f"{label}: POSITION, JOINTS_0 and WEIGHTS_0 accessor counts differ")
                    continue
                if "JOINTS_1" in attrs:
                    joints_1 = _decode(doc, binary, attrs["JOINTS_1"], "JOINTS_1")
                    weights_1 = _decode(doc, binary, attrs["WEIGHTS_1"], "WEIGHTS_1").astype(np.float64)
                    if len(joints_1) != position_count or len(weights_1) != position_count:
                        vertex_count_mismatch += 1
                        issues.append(f"{label}: POSITION, JOINTS_1 and WEIGHTS_1 accessor counts differ")
                        continue
                    joints = np.concatenate((joints, joints_1), axis=1)
                    weights = np.concatenate((weights, weights_1), axis=1)
                    second_set_primitives += 1
            except (ValueError, TypeError, KeyError) as exc:
                issues.append(f"{label}: {exc}")
                continue
            if len(joints) != len(weights):
                issues.append(f"{label}: joint/weight vertex counts differ")
                continue
            vertices += len(weights)
            bad_sum += int(np.count_nonzero(np.abs(weights.sum(axis=1) - 1.0) > tolerance))
            negative += int(np.count_nonzero(np.any(~np.isfinite(weights) | (weights < 0), axis=1)))
            joint_limit = min(limits)
            joint_oob += int(np.count_nonzero(np.any(joints >= joint_limit, axis=1)))
    if not primitives:
        issues.append("GLB contains no mesh primitives")
    if bad_sum:
        issues.append(f"{bad_sum} vertex weight sums exceed tolerance {tolerance:g}")
    if negative:
        issues.append(f"{negative} vertices have nonfinite or negative weights")
    if joint_oob:
        issues.append(f"{joint_oob} vertices reference joint indices outside the skin")
    return {"schema": "blackwing.glb_skin_audit/2", "asset": path.name,
            "joint_count": sorted({count for counts in mesh_skin_limits.values() for count in counts}),
            "primitive_count": primitives, "vertex_count": vertices,
            "bad_weight_sum_vertices": bad_sum, "invalid_weight_vertices": negative,
            "joint_index_out_of_range_vertices": joint_oob, "primitives_missing_skin_attributes": missing_channels,
            "primitives_with_second_influence_set": second_set_primitives,
            "primitives_with_vertex_count_mismatch": vertex_count_mismatch,
            "valid": not issues, "issues": issues,
            "scope": "offline POSITION accessor count and JOINTS_0/WEIGHTS_0 plus optional JOINTS_1/WEIGHTS_1 integrity; no pose deformation, weight equivalence or runtime playback"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("glb", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--tolerance", type=float, default=1e-4)
    args = ap.parse_args(argv)
    try:
        report = audit_glb(args.glb, args.tolerance)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    serialized = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
