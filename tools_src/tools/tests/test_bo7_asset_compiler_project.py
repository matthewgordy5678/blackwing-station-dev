"""Tests for project-aware, source-preserving Asset Compiler packaging."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

TOOLS = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
DATA = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\data")
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import asset_index  # noqa: E402
import bo3_map_intermediate as map_intermediate  # noqa: E402
from bo7_native.asset_compiler import (  # noqa: E402
    compile_map_assets,
    resolve_gdt_material_channels,
)
from loader_contract import validate_asset_package  # noqa: E402


class ProjectAssetCompilerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "bo3_project"
        (self.root / "map_source").mkdir(parents=True)
        (self.root / "model_export").mkdir()
        (self.root / "texture_assets").mkdir()

        source = (DATA / "spawn_bay_radiant.map").read_text(encoding="utf-8-sig")
        self.material = "bw_asset_test_wall"
        source = source.replace("core_corrugated_metal_dark", self.material)
        self.map_path = self.root / "map_source" / "zm_bw_asset_test.map"
        self.map_path.write_text(source, encoding="utf-8")

        self.model_path = self.root / "model_export" / "bw_asset_test_wall.xmodel_export"
        self.model_bytes = b"NUMBONES 0\nNUMVERTS 3\nNUMFACES 1\n"
        self.model_path.write_bytes(self.model_bytes)

        self.texture_bytes = {
            "wall_c.png": b"source color texture",
            "wall_n.png": b"source normal texture",
            "wall_e.png": b"source emissive texture",
        }
        for name, data in self.texture_bytes.items():
            (self.root / "texture_assets" / name).write_bytes(data)
        (self.root / "texture_assets" / "materials.gdt").write_text(
            '''{
"bw_asset_test_wall" ( "material.gdf" )
{
 "colorMap" "i_bw_asset_test_wall_c"
 "normalMap" "i_bw_asset_test_wall_n"
 "emissiveMap" "i_bw_asset_test_wall_e"
}
"i_bw_asset_test_wall_c" ( "image.gdf" )
{
 "baseImage" "texture_assets/wall_c.png"
}
"i_bw_asset_test_wall_n" ( "image.gdf" )
{
 "baseImage" "texture_assets/wall_n.png"
}
"i_bw_asset_test_wall_e" ( "image.gdf" )
{
 "baseImage" "texture_assets/wall_e.png"
}
}
''', encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_source_index_finds_all_relevant_asset_roles(self):
        doc = asset_index.scan_source_assets([self.root])
        self.assertGreaterEqual(doc["counts"]["map"], 1)
        self.assertEqual(doc["counts"]["model"], 1)
        self.assertEqual(doc["counts"]["material_definition"], 1)
        self.assertEqual(doc["counts"]["texture"], 3)

    def test_gdt_resolves_all_explicit_channels_and_preserves_unknown_names(self):
        channels = resolve_gdt_material_channels([self.material], [self.root])[self.material]
        self.assertEqual(channels["status"], "resolved")
        by_field = {row["source_field"]: row for row in channels["channels"]}
        self.assertEqual(set(by_field), {"colorMap", "normalMap", "emissiveMap"})
        self.assertEqual(by_field["colorMap"]["slot_hint"], "base_color")
        self.assertEqual(by_field["normalMap"]["slot_hint"], "normal")
        self.assertIsNone(by_field["emissiveMap"]["slot_hint"])
        self.assertTrue(all(row["source_path"] for row in by_field.values()))
        self.assertTrue(all(row["native_mapping"] == "unverified" for row in by_field.values()))

    def test_map_package_preserves_model_and_multichannel_texture_bytes(self):
        output = Path(self.temp.name) / "asset_bundle"
        report = compile_map_assets(
            self.map_path, output, source_roots=[self.root], include_configured=False,
            asset_refs=[{"kind": "model", "reference": "bw_asset_test_wall"},
                        {"kind": "material", "reference": self.material}],
        )
        self.assertTrue(output.is_dir())
        self.assertEqual(report["package_path"], str(output.resolve()))
        self.assertEqual(report["status"], "source_package_ready_with_gaps")
        self.assertFalse(report["native_ready"])
        self.assertFalse(report["stock_substitution"])
        self.assertEqual(report["native_registration"], "blocked_missing_verified_bo7_writer_and_runtime_contract")
        self.assertEqual(report["materials"][self.material]["status"], "resolved")
        channels = {row["source_field"]: row for row in report["materials"][self.material]["channels"]}
        for filename, content in self.texture_bytes.items():
            source_path = str((self.root / "texture_assets" / filename).resolve())
            self.assertTrue(any(row["source_path"] == source_path for row in channels.values()))
            packaged = next(row for row in report["source_files"] if row["source_path"] == source_path)
            copied = output / packaged["package_path"]
            self.assertEqual(copied.read_bytes(), content)
            self.assertEqual(packaged["sha256"], hashlib.sha256(content).hexdigest())
        model_record = next(row for row in report["source_files"] if row["source_path"] == str(self.model_path.resolve()))
        self.assertEqual((output / model_record["package_path"]).read_bytes(), self.model_bytes)
        self.assertEqual(validate_asset_package(output)["status"], "validated_offline_only")
        disk_report = json.loads((output / "asset_compiler_report.json").read_text(encoding="utf-8"))
        self.assertEqual(disk_report["status"], report["status"])
        self.assertEqual(disk_report["package_path"], str(output.resolve()))
        self.assertFalse(disk_report["native_ready"])

        shared_source_index = asset_index.scan_source_assets([self.root])
        shared_dependency_index = map_intermediate.build_dependency_index(
            [self.map_path], [self.root, self.root / "map_source"])
        cached_output = Path(self.temp.name) / "asset_bundle_cached"
        cached = compile_map_assets(
            self.map_path, cached_output, source_roots=[self.root], include_configured=False,
            source_index=shared_source_index, dependency_index=shared_dependency_index)
        self.assertTrue(cached["source_index_reused"])
        self.assertTrue(cached["dependency_index_reused"])

    def test_existing_output_and_ambiguous_materials_fail_closed(self):
        output = Path(self.temp.name) / "existing"
        output.mkdir()
        with self.assertRaises(FileExistsError):
            compile_map_assets(self.map_path, output, source_roots=[self.root], include_configured=False)

        duplicate = self.root / "source_data"
        duplicate.mkdir()
        (duplicate / "conflict.gdt").write_text(
            '''"bw_asset_test_wall" ( "material.gdf" )
{
 "colorMap" "different_image"
}
''', encoding="utf-8")
        result = resolve_gdt_material_channels([self.material], [self.root])[self.material]
        self.assertEqual(result["status"], "ambiguous_definition")
        self.assertTrue(result["definition_conflict"])
        self.assertEqual(result["resolved_texture_paths"], [])


if __name__ == "__main__":
    unittest.main()
