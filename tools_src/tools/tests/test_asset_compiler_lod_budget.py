"""Offline source geometry and LOD budget reporting for the asset compiler."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.asset_compiler import _geometry_budget_report, compile_model_package  # noqa: E402


def _write_glb(path: Path) -> None:
    # Geometry buffers are deliberately only metadata fixtures: this test validates
    # the compiler's deterministic structural budget count, not GLB renderability.
    document = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": 4}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 4}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 0, "componentType": 5123, "count": 6, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}, {"mesh": 0}],
        "scenes": [{"nodes": [0, 1]}], "scene": 0,
    }
    json_chunk = json.dumps(document, separators=(",", ":")).encode("utf-8")
    json_chunk += b" " * ((-len(json_chunk)) % 4)
    binary_chunk = b"\0" * 4
    total = 12 + 8 + len(json_chunk) + 8 + len(binary_chunk)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, total)
                     + struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
                     + struct.pack("<I4s", len(binary_chunk), b"BIN\0") + binary_chunk)


class AssetCompilerLODBudgetTests(unittest.TestCase):
    def test_obj_ngons_are_counted_as_triangulated_and_with_existing_lod_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.obj"
            source.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv -1 1 0\nf 1 2 3 4 5\n", encoding="utf-8")
            result = _geometry_budget_report(source, "balanced", 4)
            self.assertEqual(result["source_geometry"]["vertex_count"], 5)
            self.assertEqual(result["source_geometry"]["triangle_count"], 3)
            self.assertEqual(result["lod0_budget_status"], "within_budget")
            self.assertEqual(result["lod0_triangles_remaining"], 1)
            self.assertEqual([row["configured_ratio"] for row in result["estimated_lod_targets"]], [1.0, 0.5, 0.25, 0.1])
            self.assertFalse(result["lod_geometry_generated"])
            self.assertFalse(result["native_bo7_verified"])

    def test_glb_reports_unique_mesh_and_node_referenced_triangle_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "two_instances.glb"
            _write_glb(source)
            result = _geometry_budget_report(source, "performance", 3)
            stats = result["source_geometry"]
            self.assertEqual(stats["vertex_count"], 4)
            self.assertEqual(stats["triangle_count"], 2)
            self.assertEqual(stats["node_mesh_reference_count"], 2)
            self.assertEqual(stats["node_referenced_triangle_count"], 4)
            self.assertEqual(result["lod0_budget_status"], "within_budget")
            self.assertEqual([row["configured_ratio"] for row in result["estimated_lod_targets"]], [1.0, 0.25, 0.1])

    def test_budget_validation_rejects_nonpositive_and_boolean_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "one.obj"
            source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
            for budget in (0, -1, True):
                with self.subTest(budget=budget), self.assertRaises(ValueError):
                    _geometry_budget_report(source, lod0_triangle_budget=budget)
            out = Path(tmp) / "invalid-package"
            with self.assertRaises(ValueError):
                compile_model_package("fixture", source, out, lod0_triangle_budget=0)
            self.assertFalse(out.exists(), "invalid budget options must fail before creating package files")

    def test_model_package_preserves_source_and_adds_explicit_offline_budget_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "original.obj"
            source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
            original = source.read_bytes()
            report = compile_model_package("fixture", source, root / "package", lod0_triangle_budget=1)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual((root / "package" / "models" / "original.obj").read_bytes(), original)
            self.assertEqual(report["geometry_budget"]["source_geometry"]["triangle_count"], 1)
            self.assertEqual(report["geometry_budget"]["lod0_budget_status"], "within_budget")
            self.assertFalse(report["runtime_ready"])
            self.assertFalse(report["verified_in_game"])


if __name__ == "__main__":
    unittest.main()
