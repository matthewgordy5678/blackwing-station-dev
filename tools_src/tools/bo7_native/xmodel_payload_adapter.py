"""Strict REQ-EXT-02-MIN static XModel payload preparation.

This adapter turns a namespaced OBJ into flat buffers for a future authorized
host contract. It does not register an asset in BO7; the BO7 host interface is
still unavailable. Coordinates are retained in source units and handedness.
"""
from __future__ import annotations

from array import array
import base64
from dataclasses import dataclass
import json
import hashlib
import math
import mmap
import os
from pathlib import Path
import re
import struct
from urllib.parse import unquote


@dataclass(frozen=True)
class StaticXModelPayload:
    name: str
    material_name: str
    positions_xyz: array
    normals_xyz: array
    uvs_st: array
    indices: array
    bounds_min: tuple[float, float, float]
    bounds_max: tuple[float, float, float]
    source_sha256: str
    source_provenance: dict | None = None
    texture_sources: tuple[dict, ...] = ()

    @property
    def vertex_count(self) -> int:
        return len(self.positions_xyz) // 3

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

    def receipt(self) -> dict:
        return {
            "schema": "blackwing_static_xmodel_payload/1",
            "name": self.name, "material_name": self.material_name,
            "vertex_count": self.vertex_count, "triangle_count": self.triangle_count,
            "bounds_min_xyz": list(self.bounds_min), "bounds_max_xyz": list(self.bounds_max),
            "source_sha256": self.source_sha256,
            "source_provenance": self.source_provenance or {},
            "texture_sources": list(self.texture_sources),
            "payload_prepared": True, "native_bo7_registered": False,
            "runtime_verified": False,
            "status": "prepared_for_authorized_REQ_EXT_02_MIN_host_only",
        }


def pack_obj_for_xmodel(name: str, obj_path: str | Path, material_name: str, *,
                        max_file_bytes: int = 256 * 1024 * 1024,
                        max_vertices: int = 2_000_000,
                        max_triangles: int = 2_000_000) -> StaticXModelPayload:
    """Parse finite OBJ position/normal/UV data and triangulate faces safely."""
    if not isinstance(name, str) or not name.startswith("bw_"):
        raise ValueError("REQ-EXT-02-MIN asset names must use the bw_ namespace")
    if not isinstance(material_name, str) or not material_name.strip() or any(c in material_name for c in "\r\n\0"):
        raise ValueError("A single valid base material name is required")
    source = Path(obj_path).resolve(strict=True)
    if not source.is_file() or source.stat().st_size > max_file_bytes:
        raise ValueError("OBJ source is missing or exceeds the configured size limit")
    digest = _sha256_file(source)
    positions: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    out_pos, out_nrm, out_uv, out_idx = array("f"), array("f"), array("f"), array("I")

    def finite(parts: list[str], count: int, label: str) -> tuple[float, ...]:
        if len(parts) < count + 1:
            raise ValueError(f"Malformed OBJ {label} record")
        values = tuple(float(v) for v in parts[1:count + 1])
        if not all(math.isfinite(v) for v in values):
            raise ValueError(f"Non-finite OBJ {label} value")
        return values

    def index(raw: str, count: int, label: str) -> int:
        if not raw:
            raise ValueError(f"OBJ face lacks required {label}")
        value = int(raw)
        if value == 0:
            raise ValueError("OBJ indices are one-based and cannot be zero")
        resolved = value - 1 if value > 0 else count + value
        if resolved < 0 or resolved >= count:
            raise ValueError(f"OBJ {label} index is out of range")
        return resolved

    for line_no, line in enumerate(source.read_text(encoding="utf-8", errors="strict").splitlines(), 1):
        row = line.strip()
        if not row or row.startswith("#"):
            continue
        parts = row.split()
        try:
            if parts[0] == "v":
                positions.append(finite(parts, 3, "vertex"))
                if len(positions) > max_vertices:
                    raise ValueError("OBJ exceeds vertex limit")
            elif parts[0] == "vn":
                normals.append(finite(parts, 3, "normal"))
            elif parts[0] == "vt":
                uvs.append(finite(parts, 2, "UV"))
            elif parts[0] == "f":
                if len(parts) < 4:
                    raise ValueError("OBJ face needs at least three vertices")
                face = []
                for token in parts[1:]:
                    fields = token.split("/")
                    if len(fields) < 3:
                        raise ValueError("OBJ faces must include position/UV/normal indices")
                    face.append((index(fields[0], len(positions), "position"),
                                 index(fields[1], len(uvs), "UV"),
                                 index(fields[2], len(normals), "normal")))
                for tri in ((face[0], face[i], face[i + 1]) for i in range(1, len(face) - 1)):
                    for vi, ti, ni in tri:
                        out_pos.extend(positions[vi])
                        out_uv.extend(uvs[ti])
                        normal = normals[ni]
                        length = math.sqrt(sum(x * x for x in normal))
                        if length <= 1e-12:
                            raise ValueError("OBJ contains a zero-length normal")
                        out_nrm.extend(x / length for x in normal)
                        out_idx.append(len(out_idx))
                    if len(out_idx) // 3 > max_triangles:
                        raise ValueError("OBJ exceeds triangle limit")
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"Invalid OBJ at line {line_no}: {exc}") from exc

    if not positions or not out_idx:
        raise ValueError("OBJ has no renderable face geometry")
    mins = tuple(min(p[i] for p in positions) for i in range(3))
    maxs = tuple(max(p[i] for p in positions) for i in range(3))
    extents = tuple(maxs[i] - mins[i] for i in range(3))
    # A valid wall/plane mesh may be flat on one axis; a point or line is not a renderable surface.
    if not all(math.isfinite(v) for v in (*mins, *maxs)) or sum(v > 1e-9 for v in extents) < 2:
        raise ValueError("OBJ bounds are invalid or contain no two-dimensional surface")
    provenance = {"source_kind": "obj_mesh", "source_file": str(source), "source_sha256": digest,
                  "coordinate_space": "OBJ source coordinates; units and up axis are not encoded by OBJ"}
    return StaticXModelPayload(name, material_name, out_pos, out_nrm, out_uv, out_idx, mins, maxs,
                               digest, provenance, ())


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _finite_vec(values, size: int, label: str) -> tuple[float, ...]:
    if not isinstance(values, (list, tuple)) or len(values) != size:
        raise ValueError(f"GLB {label} must contain {size} values")
    result = tuple(float(x) for x in values)
    if not all(math.isfinite(x) for x in result):
        raise ValueError(f"GLB {label} contains non-finite values")
    return result


def _identity4():
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def _mul4(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _node_matrix(node: dict) -> list[list[float]]:
    if "matrix" in node:
        values = _finite_vec(node["matrix"], 16, "matrix")
        return [[values[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = _finite_vec(node.get("translation", (0, 0, 0)), 3, "translation")
    x, y, z, w = _finite_vec(node.get("rotation", (0, 0, 0, 1)), 4, "rotation")
    sx, sy, sz = _finite_vec(node.get("scale", (1, 1, 1)), 3, "scale")
    qlen = math.sqrt(x*x + y*y + z*z + w*w)
    if qlen <= 1e-12:
        raise ValueError("GLB node quaternion has zero length")
    x, y, z, w = x / qlen, y / qlen, z / qlen, w / qlen
    rot = [[1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
           [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
           [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)]]
    out = _identity4()
    for row in range(3):
        for col, scale in enumerate((sx, sy, sz)):
            out[row][col] = rot[row][col] * scale
    out[0][3], out[1][3], out[2][3] = tx, ty, tz
    return out


def _det3(m):
    return (m[0][0] * (m[1][1]*m[2][2] - m[1][2]*m[2][1])
            - m[0][1] * (m[1][0]*m[2][2] - m[1][2]*m[2][0])
            + m[0][2] * (m[1][0]*m[2][1] - m[1][1]*m[2][0]))


def _normal_matrix(m):
    det = _det3(m)
    if abs(det) <= 1e-12:
        raise ValueError("GLB node transform is singular; normals cannot be preserved")
    a, b, c = m[0][:3]
    d, e, f = m[1][:3]
    g, h, i = m[2][:3]
    inv = [[(e*i-f*h)/det, (c*h-b*i)/det, (b*f-c*e)/det],
           [(f*g-d*i)/det, (a*i-c*g)/det, (c*d-a*f)/det],
           [(d*h-e*g)/det, (b*g-a*h)/det, (a*e-b*d)/det]]
    return [[inv[col][row] for col in range(3)] for row in range(3)], det


def _transform_point(m, point):
    p = [*point, 1.0]
    out = [sum(m[r][c] * p[c] for c in range(4)) for r in range(4)]
    if abs(out[3]) <= 1e-12:
        raise ValueError("GLB transform maps a vertex to an invalid homogeneous point")
    return tuple(out[k] / out[3] for k in range(3))


def _read_glb_json_and_bin(mapped):
    if len(mapped) < 20:
        raise ValueError("GLB is truncated")
    magic, version, total = struct.unpack_from("<4sII", mapped, 0)
    if magic != b"glTF" or version != 2 or total != len(mapped):
        raise ValueError("Expected a structurally valid glTF 2.0 GLB with an exact declared length")
    offset, document, binary = 12, None, None
    while offset < len(mapped):
        if offset + 8 > len(mapped):
            raise ValueError("GLB ends inside a chunk header")
        length, kind = struct.unpack_from("<I4s", mapped, offset)
        start, end = offset + 8, offset + 8 + length
        if end > len(mapped):
            raise ValueError("GLB chunk exceeds file bounds")
        if kind == b"JSON":
            if document is not None:
                raise ValueError("GLB contains more than one JSON chunk")
            document = json.loads(mapped[start:end].decode("utf-8"))
        elif kind == b"BIN\x00":
            if binary is not None:
                raise ValueError("GLB contains more than one BIN chunk")
            binary = memoryview(mapped)[start:end]
        offset = end
    if not isinstance(document, dict) or binary is None:
        raise ValueError("GLB must contain one JSON chunk and one BIN chunk")
    buffers = document.get("buffers") or []
    if len(buffers) != 1 or buffers[0].get("uri"):
        binary.release()
        raise ValueError("Selected mesh preparation requires one embedded GLB buffer")
    declared = buffers[0].get("byteLength")
    if not isinstance(declared, int) or declared < 0 or declared > len(binary):
        binary.release()
        raise ValueError("GLB buffer length is invalid")
    return document, binary[:declared]


def _gltf_accessor(document: dict, binary: memoryview, accessor_index: int, *, max_count: int):
    component = {5120: ("b", 1, 127.0), 5121: ("B", 1, 255.0),
                 5122: ("h", 2, 32767.0), 5123: ("H", 2, 65535.0),
                 5125: ("I", 4, None), 5126: ("f", 4, None)}
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    accessors = document.get("accessors") or []
    views = document.get("bufferViews") or []
    if not isinstance(accessor_index, int) or accessor_index < 0 or accessor_index >= len(accessors):
        raise ValueError("GLB primitive references a missing accessor")
    accessor = accessors[accessor_index]
    if "sparse" in accessor or "bufferView" not in accessor:
        raise ValueError("Sparse or implicit-zero GLB accessors are not supported by this minimal adapter")
    code = component.get(accessor.get("componentType"))
    columns = width.get(accessor.get("type"))
    count = accessor.get("count")
    view_index = accessor.get("bufferView")
    if code is None or columns is None or not isinstance(count, int) or count <= 0 or count > max_count:
        raise ValueError("GLB accessor component type, shape or count is invalid")
    if not isinstance(view_index, int) or view_index < 0 or view_index >= len(views):
        raise ValueError("GLB accessor references a missing buffer view")
    view = views[view_index]
    if view.get("buffer", 0) != 0:
        raise ValueError("GLB accessor references a non-embedded buffer")
    fmt, component_size, norm_max = code
    packed_size = component_size * columns
    stride = view.get("byteStride", packed_size)
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    byte_len = view.get("byteLength")
    if (not isinstance(stride, int) or stride < packed_size or not isinstance(start, int)
            or start < 0 or not isinstance(byte_len, int) or byte_len < 0
            or start + (count - 1) * stride + packed_size > len(binary)
            or accessor.get("byteOffset", 0) + (count - 1) * stride + packed_size > byte_len):
        raise ValueError("GLB accessor range or byte stride is invalid")
    rows = []
    normalized = bool(accessor.get("normalized"))
    for row_index in range(count):
        values = struct.unpack_from("<" + fmt * columns, binary, start + row_index * stride)
        if normalized and norm_max is not None:
            divisor = norm_max + 1 if fmt == "b" else norm_max
            values = tuple(max(-1.0, value / divisor) for value in values)
        converted = tuple(float(x) for x in values)
        if not all(math.isfinite(x) for x in converted):
            raise ValueError("GLB accessor contains non-finite values")
        rows.append(converted)
    return rows


def _texture_dependency(document: dict, binary: memoryview, glb_path: Path, texture_index: int,
                        role: str) -> dict:
    textures = document.get("textures") or []
    images = document.get("images") or []
    if not isinstance(texture_index, int) or texture_index < 0 or texture_index >= len(textures):
        return {"role": role, "status": "unresolved", "reason": "texture index is out of range"}
    source_index = textures[texture_index].get("source")
    if not isinstance(source_index, int) or source_index < 0 or source_index >= len(images):
        return {"role": role, "status": "unresolved", "reason": "image source is missing"}
    image = images[source_index]
    row = {"role": role, "image_name": image.get("name"), "mime_type": image.get("mimeType")}
    if isinstance(image.get("uri"), str):
        uri = image["uri"]
        if uri.startswith("data:"):
            try:
                raw = base64.b64decode(uri.split(",", 1)[1], validate=True)
            except Exception as exc:
                return {**row, "status": "unresolved", "reason": f"invalid embedded data URI: {exc}"}
            row.update(status="embedded", bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            return row
        path = (glb_path.parent / unquote(uri)).resolve()
        row["source_file"] = str(path)
        if path.is_file():
            row.update(status="resolved", bytes=path.stat().st_size, sha256=_sha256_file(path))
        else:
            row.update(status="unresolved", reason="referenced image file is missing")
        return row
    if "bufferView" in image:
        views = document.get("bufferViews") or []
        vi = image["bufferView"]
        if not isinstance(vi, int) or vi < 0 or vi >= len(views):
            return {**row, "status": "unresolved", "reason": "image bufferView is invalid"}
        view = views[vi]
        start, length = view.get("byteOffset", 0), view.get("byteLength", 0)
        if view.get("buffer", 0) != 0 or not isinstance(start, int) or not isinstance(length, int) or start < 0 or length < 0 or start + length > len(binary):
            return {**row, "status": "unresolved", "reason": "embedded image range is invalid"}
        raw = binary[start:start + length]
        row.update(status="embedded", bytes=length, sha256=hashlib.sha256(raw).hexdigest())
        return row
    return {**row, "status": "unresolved", "reason": "image has neither URI nor bufferView"}


def _sidecar_material(glb_path: Path, material_name: str):
    sidecar = glb_path.with_name(glb_path.stem + ".materials.json")
    if not sidecar.is_file():
        return None, None
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    rows = data.get("materials", []) if isinstance(data, dict) else []
    match = next((row for row in rows if isinstance(row, dict) and row.get("name") == material_name), None)
    if match is None:
        return sidecar, None
    channels = []
    for role in ("albedo", "normal", "specular", "roughness", "emissive", "metalness", "occlusion"):
        item = match.get(role)
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            path = (sidecar.parent / item["path"]).resolve()
            row = {"role": role, "source_file": str(path), "encoding": item.get("encoding")}
            if path.is_file():
                row.update(status="resolved", bytes=path.stat().st_size, sha256=_sha256_file(path))
            else:
                row.update(status="unresolved", reason="material sidecar references a missing texture")
            channels.append(row)
    for item in match.get("sources", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        path = (sidecar.parent / item["path"]).resolve()
        row = {"role": "source_channel", "semantic": item.get("semantic"), "source_file": str(path)}
        if path.is_file():
            row.update(status="resolved", bytes=path.stat().st_size, sha256=_sha256_file(path))
        else:
            row.update(status="unresolved", reason="material sidecar source texture is missing")
        channels.append(row)
    return sidecar, channels


def pack_gltf_primitive_for_xmodel(name: str, glb_path: str | Path, node_name: str, *,
                                   primitive_index: int = 0, material_name: str | None = None,
                                   source_manifest_path: str | Path | None = None,
                                   max_file_bytes: int = 512 * 1024 * 1024,
                                   max_vertices: int = 2_000_000,
                                   max_triangles: int = 2_000_000) -> StaticXModelPayload:
    """Prepare one named GLB triangle primitive, retaining node transforms and source evidence.

    This supports extracting a small original surface from an offline BO3 map export for
    acceptance preparation. It does not serialize a BO7 zone or register anything in BO7.
    """
    if not isinstance(name, str) or not name.startswith("bw_"):
        raise ValueError("REQ-EXT-02-MIN asset names must use the bw_ namespace")
    if not isinstance(node_name, str) or not node_name.strip() or any(c in node_name for c in "\r\n\0"):
        raise ValueError("An exact GLB node name is required")
    if not isinstance(primitive_index, int) or isinstance(primitive_index, bool) or primitive_index < 0:
        raise ValueError("GLB primitive index must be a non-negative integer")
    source = Path(glb_path).resolve(strict=True)
    if source.suffix.casefold() != ".glb" or not source.is_file() or source.stat().st_size > max_file_bytes:
        raise ValueError("A GLB source is required and must be within the configured size limit")
    digest = _sha256_file(source)
    mapped = None
    binary = None
    try:
        with source.open("rb") as stream:
            mapped = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
            document, binary = _read_glb_json_and_bin(mapped)
            nodes = document.get("nodes") or []
            matches = [index for index, node in enumerate(nodes)
                       if isinstance(node, dict) and node.get("name") == node_name]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one node named {node_name!r}; found {len(matches)}")
            target = matches[0]
            parents = {}
            for parent_index, node in enumerate(nodes):
                for child in node.get("children", []):
                    if not isinstance(child, int) or child < 0 or child >= len(nodes) or child in parents:
                        raise ValueError("GLB node graph has an invalid child or multiple parents")
                    parents[child] = parent_index
            chain, current, seen = [], target, set()
            while current in parents:
                if current in seen:
                    raise ValueError("GLB node hierarchy contains a cycle")
                seen.add(current)
                chain.append(current)
                current = parents[current]
            if current in seen:
                raise ValueError("GLB node hierarchy contains a cycle")
            chain.append(current)
            matrix = _identity4()
            for index in reversed(chain):
                matrix = _mul4(matrix, _node_matrix(nodes[index]))
            node = nodes[target]
            mesh_index = node.get("mesh")
            meshes = document.get("meshes") or []
            if not isinstance(mesh_index, int) or mesh_index < 0 or mesh_index >= len(meshes):
                raise ValueError("Selected GLB node does not reference a valid mesh")
            primitives = meshes[mesh_index].get("primitives") or []
            if primitive_index >= len(primitives):
                raise ValueError("Selected GLB primitive index is out of range")
            primitive = primitives[primitive_index]
            if primitive.get("mode", 4) != 4:
                raise ValueError("Only triangle-list GLB primitives are supported")
            attributes = primitive.get("attributes") or {}
            if not all(key in attributes for key in ("POSITION", "NORMAL", "TEXCOORD_0")):
                raise ValueError("Original-fidelity GLB primitive requires POSITION, NORMAL and TEXCOORD_0")
            positions = _gltf_accessor(document, binary, attributes["POSITION"], max_count=max_vertices)
            normals = _gltf_accessor(document, binary, attributes["NORMAL"], max_count=max_vertices)
            uvs = _gltf_accessor(document, binary, attributes["TEXCOORD_0"], max_count=max_vertices)
            if len(positions) != len(normals) or len(positions) != len(uvs):
                raise ValueError("GLB position, normal and UV accessor counts differ")
            if primitive.get("indices") is not None:
                raw_indices = _gltf_accessor(document, binary, primitive["indices"],
                                             max_count=max_triangles * 3)
                if any(len(row) != 1 or row[0] < 0 or int(row[0]) != row[0] for row in raw_indices):
                    raise ValueError("GLB triangle indices must be non-negative integers")
                indices = [int(row[0]) for row in raw_indices]
            else:
                indices = list(range(len(positions)))
            if not indices or len(indices) % 3 or len(indices) // 3 > max_triangles:
                raise ValueError("GLB primitive index count must form complete triangles within the limit")
            if any(index >= len(positions) for index in indices):
                raise ValueError("GLB primitive index is outside its vertex accessor")
            normal_matrix, determinant = _normal_matrix(matrix)
            transformed_positions = [_transform_point(matrix, point[:3]) for point in positions]
            transformed_normals = []
            for normal in normals:
                result = [sum(normal_matrix[r][c] * normal[c] for c in range(3)) for r in range(3)]
                length = math.sqrt(sum(value * value for value in result))
                if length <= 1e-12:
                    raise ValueError("GLB contains a zero-length transformed normal")
                transformed_normals.append(tuple(value / length for value in result))
            if determinant < 0:
                indices = [indices[i] for tri in range(len(indices) // 3)
                           for i in (tri * 3, tri * 3 + 2, tri * 3 + 1)]
            material_index = primitive.get("material")
            materials = document.get("materials") or []
            if not isinstance(material_index, int) or material_index < 0 or material_index >= len(materials):
                raise ValueError("Original-fidelity GLB primitive must reference a named material")
            material = materials[material_index]
            selected_material = material.get("name")
            if not isinstance(selected_material, str) or not selected_material.strip():
                raise ValueError("Selected GLB material has no source name")
            if material_name is not None and material_name != selected_material:
                raise ValueError(f"Requested material {material_name!r} differs from original {selected_material!r}")
            material_name = selected_material
            texture_sources = []
            pbr = material.get("pbrMetallicRoughness") or {}
            for role, item in (("albedo", pbr.get("baseColorTexture")),
                               ("metallic_roughness", pbr.get("metallicRoughnessTexture")),
                               ("normal", material.get("normalTexture")),
                               ("occlusion", material.get("occlusionTexture")),
                               ("emissive", material.get("emissiveTexture"))):
                if isinstance(item, dict) and "index" in item:
                    texture_sources.append(_texture_dependency(document, binary, source, item["index"], role))
            sidecar, sidecar_channels = _sidecar_material(source, material_name)
            if sidecar_channels:
                seen_hashes = {(row.get("role"), row.get("sha256")) for row in texture_sources}
                texture_sources.extend(row for row in sidecar_channels
                                       if (row.get("role"), row.get("sha256")) not in seen_hashes)
            out_pos, out_nrm, out_uv = array("f"), array("f"), array("f")
            for point, normal, uv in zip(transformed_positions, transformed_normals, uvs):
                out_pos.extend(point)
                out_nrm.extend(normal)
                out_uv.extend(uv[:2])  # preserve glTF UV values exactly; no V flip
            out_idx = array("I", indices)
            mins = tuple(min(point[axis] for point in transformed_positions) for axis in range(3))
            maxs = tuple(max(point[axis] for point in transformed_positions) for axis in range(3))
            extents = tuple(maxs[k] - mins[k] for k in range(3))
            if sum(value > 1e-9 for value in extents) < 2:
                raise ValueError("Selected GLB primitive has no two-dimensional renderable bounds")
            provenance = {"source_kind": "glb_scene_primitive",
                          "source_file": str(source), "source_sha256": digest,
                          "source_map": source.stem, "node_name": node_name,
                          "mesh_name": meshes[mesh_index].get("name"),
                          "mesh_index": mesh_index, "primitive_index": primitive_index,
                          "material_name": material_name,
                          "coordinate_space": "GLB scene coordinates; meters; Y-up; node transforms applied",
                          "uv_convention": "source TEXCOORD_0 values preserved without V flip",
                          "material_sidecar": None}
            if sidecar is not None:
                provenance["material_sidecar"] = {"path": str(sidecar), "sha256": _sha256_file(sidecar),
                                                  "material_found": sidecar_channels is not None}
            if source_manifest_path is not None:
                manifest_path = Path(source_manifest_path).resolve(strict=True)
                manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
                provenance["source_manifest"] = {"path": str(manifest_path), "sha256": _sha256_file(manifest_path),
                                                  "map": manifest_data.get("map"),
                                                  "export_source": manifest_data.get("source"),
                                                  "detected_main": (manifest_data.get("detect") or {}).get("main")}
            return StaticXModelPayload(name, material_name, out_pos, out_nrm, out_uv, out_idx,
                                       mins, maxs, digest, provenance, tuple(texture_sources))
    finally:
        if binary is not None:
            binary.release()
        if mapped is not None:
            mapped.close()


def split_static_xmodel_payload(payload: StaticXModelPayload, *, max_vertices: int = 6000,
                                max_triangles: int = 8000) -> list[StaticXModelPayload]:
    """Split a triangle payload in source order while preserving its vertex attributes.

    The default chunk sizes are borrowed as an experimental packaging profile from the
    supplied Custom FF Maker documentation. They are generic offline chunk limits only;
    they are not verified BO7 linker or runtime limits.
    """
    for name, value, minimum in (("max_vertices", max_vertices, 3),
                                 ("max_triangles", max_triangles, 1)):
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
    vertex_count = payload.vertex_count
    if (len(payload.positions_xyz) % 3 or len(payload.normals_xyz) != vertex_count * 3
            or len(payload.uvs_st) != vertex_count * 2 or len(payload.indices) % 3):
        raise ValueError("Mesh payload position, normal, UV or index arrays are inconsistent")
    if any(int(index) < 0 or int(index) >= vertex_count for index in payload.indices):
        raise ValueError("Mesh payload contains an index outside its vertex arrays")
    triangle_count = payload.triangle_count
    chunks = []
    remap: dict[int, int] = {}
    old_vertices: list[int] = []
    chunk_indices: list[int] = []
    first_triangle = 0

    def finish(end_triangle: int):
        if not chunk_indices:
            return
        out_positions, out_normals, out_uvs = array("f"), array("f"), array("f")
        for old in old_vertices:
            out_positions.extend(payload.positions_xyz[old * 3:old * 3 + 3])
            out_normals.extend(payload.normals_xyz[old * 3:old * 3 + 3])
            out_uvs.extend(payload.uvs_st[old * 2:old * 2 + 2])
        mins = tuple(min(out_positions[i] for i in range(axis, len(out_positions), 3)) for axis in range(3))
        maxs = tuple(max(out_positions[i] for i in range(axis, len(out_positions), 3)) for axis in range(3))
        provenance = dict(payload.source_provenance or {})
        provenance["offline_mesh_segment"] = {
            "index": len(chunks), "source_triangle_start": first_triangle,
            "source_triangle_end_exclusive": end_triangle,
            "max_vertices": max_vertices, "max_triangles": max_triangles,
            "limits_are_bo7_verified": False,
        }
        chunks.append(StaticXModelPayload(
            f"{payload.name}_seg{len(chunks):04d}", payload.material_name,
            out_positions, out_normals, out_uvs, array("I", chunk_indices),
            mins, maxs, payload.source_sha256, provenance, tuple(payload.texture_sources)))

    for triangle in range(triangle_count):
        face = [int(value) for value in payload.indices[triangle * 3:triangle * 3 + 3]]
        new_vertices = sum(1 for old in set(face) if old not in remap)
        if chunk_indices and (len(remap) + new_vertices > max_vertices
                              or len(chunk_indices) // 3 + 1 > max_triangles):
            finish(triangle)
            remap, old_vertices, chunk_indices = {}, [], []
            first_triangle = triangle
        for old in face:
            if old not in remap:
                remap[old] = len(old_vertices)
                old_vertices.append(old)
            chunk_indices.append(remap[old])
    finish(triangle_count)
    return chunks


def blocked_registration_result(payload: StaticXModelPayload) -> dict:
    """Return the current honest state until a supported host function is provided."""
    return {**payload.receipt(), "status": "BW_ERR_UNSUPPORTED_BY_HOST",
            "payload_prepared": True, "native_bo7_registered": False,
            "runtime_verified": False,
            "missing_interface": "authorized bw_register_static_xmodel_v1 host function (REQ-EXT-02-MIN)"}
