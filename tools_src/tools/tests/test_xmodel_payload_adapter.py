"""REQ-EXT-02-MIN payload preparation tests; native BO7 registration stays blocked."""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import struct
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.runtime_sdk import AuthorizedBO7HostAdapter  # noqa: E402
from bo7_native.xmodel_payload_adapter import pack_obj_for_xmodel  # noqa: E402
from bo7_native.xmodel_payload_adapter import pack_gltf_primitive_for_xmodel  # noqa: E402
from bo7_native.xmodel_payload_adapter import split_static_xmodel_payload  # noqa: E402
from native_asset_bridge import prepare_single_asset  # noqa: E402


SUITE = TOOLS / "bo7_native" / "acceptance_suite_v2" / "native_loader_acceptance_suite" / "assets"


def _write_test_glb(path: Path, image_path: Path):
    """Small self-contained GLB fixture with a 12-triangle named source primitive."""
    positions = [(0, 0, 0), (2, 0, 0), (2, 0, 1), (0, 0, 1)]
    normals = [(0, 1, 0)] * 4
    uvs = [(0.25, 0.75), (1.25, 0.75), (1.25, 1.75), (0.25, 1.75)]
    indices = [0, 1, 2, 0, 2, 3] * 6
    binary = bytearray()
    views = []

    def append(data: bytes, *, stride=None):
        while len(binary) % 4:
            binary.append(0)
        start = len(binary)
        binary.extend(data)
        row = {"buffer": 0, "byteOffset": start, "byteLength": len(data)}
        if stride:
            row["byteStride"] = stride
        views.append(row)
        return len(views) - 1

    pos_view = append(b"".join(struct.pack("<3f", *v) for v in positions))
    nrm_view = append(b"".join(struct.pack("<3f", *v) for v in normals))
    uv_view = append(b"".join(struct.pack("<2f", *v) for v in uvs))
    idx_view = append(struct.pack("<" + "H" * len(indices), *indices))
    document = {
        "asset": {"version": "2.0"}, "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"translation": [10, 0, 0], "children": [1]},
                  {"name": "world/t7_wood_burned", "mesh": 0}],
        "meshes": [{"name": "t7_wood_burned", "primitives": [{
            "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
            "indices": 3, "material": 0, "mode": 4}]}],
        "materials": [{"name": "t7_wood_burned", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"name": "i_test_c", "uri": image_path.name, "mimeType": "image/png"}],
        "buffers": [{"byteLength": len(binary)}], "bufferViews": views,
        "accessors": [
            {"bufferView": pos_view, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": nrm_view, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": uv_view, "componentType": 5126, "count": 4, "type": "VEC2"},
            {"bufferView": idx_view, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
    }
    js = json.dumps(document, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    binary.extend(b"\0" * (-len(binary) % 4))
    total = 12 + 8 + len(js) + 8 + len(binary)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, total)
                     + struct.pack("<I4s", len(js), b"JSON") + js
                     + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


class XModelPayloadAdapterTests(unittest.TestCase):
    def test_cube_payload_preserves_obj_uv_normal_bounds_and_is_not_registered(self):
        host = AuthorizedBO7HostAdapter()
        payload, result = host.prepare_static_xmodel_min(
            "bw_accept_cube", SUITE / "bw_accept_cube.obj", "m/military_crate_slim_stackable")
        self.assertGreater(payload.vertex_count, 0)
        self.assertGreater(payload.triangle_count, 0)
        self.assertEqual(len(payload.positions_xyz), payload.vertex_count * 3)
        self.assertEqual(len(payload.normals_xyz), payload.vertex_count * 3)
        self.assertEqual(len(payload.uvs_st), payload.vertex_count * 2)
        self.assertEqual(len(payload.indices), payload.triangle_count * 3)
        self.assertEqual(payload.bounds_min, (-32.0, -32.0, 0.0))
        self.assertEqual(payload.bounds_max, (32.0, 32.0, 64.0))
        self.assertEqual(result["status"], "BW_ERR_UNSUPPORTED_BY_HOST")
        self.assertTrue(result["payload_prepared"])
        self.assertFalse(result["native_bo7_registered"])
        self.assertFalse(result["runtime_verified"])
        self.assertIn("REQ-EXT-02-MIN", result["missing_interface"])

    def test_rejects_unnamespaced_model_and_unindexed_uv_or_normals(self):
        with self.assertRaisesRegex(ValueError, "namespace"):
            pack_obj_for_xmodel("custom_cube", SUITE / "bw_accept_cube.obj", "stock")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "no_uv.obj"
            path.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nf 1 2 3\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "UV"):
                pack_obj_for_xmodel("bw_bad", path, "stock")

    def test_rejects_nonfinite_coordinates_and_degenerate_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nan.obj"
            path.write_text("v NaN 0 0\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Non-finite"):
                pack_obj_for_xmodel("bw_nan", path, "stock")

    def test_named_gltf_primitive_preserves_uv_node_transform_material_and_texture_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            texture = root / "albedo.png"
            texture.write_bytes(b"source texture bytes")
            source = root / "source.glb"
            _write_test_glb(source, texture)
            payload = pack_gltf_primitive_for_xmodel("bw_source_wall", source, "world/t7_wood_burned")
            self.assertEqual(payload.triangle_count, 12)
            self.assertEqual(payload.vertex_count, 4)
            self.assertEqual(payload.material_name, "t7_wood_burned")
            self.assertEqual(tuple(payload.uvs_st[:4]), (0.25, 0.75, 1.25, 0.75))
            self.assertEqual(payload.bounds_min, (10.0, 0.0, 0.0))
            self.assertEqual(payload.bounds_max, (12.0, 0.0, 1.0))
            self.assertEqual(payload.source_provenance["node_name"], "world/t7_wood_burned")
            self.assertEqual(payload.source_provenance["coordinate_space"],
                             "GLB scene coordinates; meters; Y-up; node transforms applied")
            self.assertEqual(payload.texture_sources[0]["status"], "resolved")
            self.assertEqual(payload.texture_sources[0]["sha256"], hashlib.sha256(texture.read_bytes()).hexdigest())
            host = AuthorizedBO7HostAdapter()
            sdk_payload, result = host.prepare_static_xmodel_min(
                "bw_source_wall", source, "t7_wood_burned", node_name="world/t7_wood_burned")
            self.assertEqual(sdk_payload.triangle_count, 12)
            self.assertEqual(result["status"], "BW_ERR_UNSUPPORTED_BY_HOST")
            self.assertFalse(result["native_bo7_registered"])
            self.assertFalse(host.profile.runtime_verified)

    def test_named_gltf_primitive_rejects_material_reassignment_and_writes_traceable_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            albedo = root / "albedo.png"
            normal = root / "normal.png"
            albedo.write_bytes(b"original base color")
            normal.write_bytes(b"original normal")
            source = root / "kino.glb"
            _write_test_glb(source, albedo)
            sidecar = root / "kino.materials.json"
            sidecar.write_text(json.dumps({"materials": [{"name": "t7_wood_burned",
                "albedo": {"path": "albedo.png"}, "normal": {"path": "normal.png", "encoding": "xy"}}]}))
            provenance = root / "kino_source.json"
            provenance.write_text(json.dumps({"map": "kino", "source": "graywolf_map",
                "detect": {"main": str(source)}}))
            with self.assertRaisesRegex(ValueError, "differs from original"):
                pack_gltf_primitive_for_xmodel("bw_source_wall", source, "world/t7_wood_burned",
                                               material_name="lookalike")
            result = prepare_single_asset(source, [], root / "prepared", mesh_name="world/t7_wood_burned",
                                          source_manifest_path=provenance)
            output = Path(result["output_dir"])
            self.assertEqual(result["mesh_payload"]["triangle_count"], 12)
            self.assertEqual(result["source_classification"], "original BO3 map-export surface excerpt; not a complete original XModel")
            self.assertFalse(result["native_bo7_registered"])
            self.assertTrue((output / "model.obj").is_file())
            self.assertTrue((output / "material.mtl").is_file())
            saved = json.loads((output / "native_asset_sample.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["source_model"]["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            copied = [row["package_path"] for row in saved["textures"] if row.get("package_path")]
            self.assertGreaterEqual(len(set(copied)), 2)
            saved_provenance = json.loads((output / "source_provenance.json").read_text(encoding="utf-8"))
            self.assertIn("source_manifest", saved_provenance)
            self.assertTrue(source.exists())

    def test_mesh_segmentation_preserves_material_uv_normals_and_triangle_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            texture = root / "albedo.png"
            texture.write_bytes(b"source texture")
            source = root / "room.glb"
            _write_test_glb(source, texture)
            payload = pack_gltf_primitive_for_xmodel("bw_room_surface", source,
                                                    "world/t7_wood_burned")
            chunks = split_static_xmodel_payload(payload, max_vertices=4, max_triangles=2)
            self.assertEqual(len(chunks), 6)
            self.assertEqual(sum(chunk.triangle_count for chunk in chunks), payload.triangle_count)
            self.assertTrue(all(chunk.vertex_count <= 4 and chunk.triangle_count <= 2 for chunk in chunks))
            self.assertTrue(all(chunk.material_name == payload.material_name for chunk in chunks))
            self.assertTrue(all(tuple(chunk.uvs_st[:4]) == tuple(payload.uvs_st[:4]) for chunk in chunks))
            self.assertTrue(all(tuple(chunk.normals_xyz[:3]) == tuple(payload.normals_xyz[:3]) for chunk in chunks))
            self.assertEqual([chunk.source_provenance["offline_mesh_segment"]["index"] for chunk in chunks],
                             list(range(6)))

    def test_mesh_segmentation_rejects_invalid_limits_and_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            texture = root / "albedo.png"
            texture.write_bytes(b"source texture")
            source = root / "room.glb"
            _write_test_glb(source, texture)
            payload = pack_gltf_primitive_for_xmodel("bw_room_surface", source,
                                                    "world/t7_wood_burned")
            with self.assertRaisesRegex(ValueError, "max_vertices"):
                split_static_xmodel_payload(payload, max_vertices=2)


if __name__ == "__main__":
    unittest.main()
