"""Ensure the shared asset-loading backend is available to every registered tool build."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "tools" / "registry"
REQUIRED_HELPERS = {r"tools\bw_target.py", r"tools\asset_loading_backends.py"}


class BackendRegistryCoverageTests(unittest.TestCase):
    def test_all_registered_tools_include_shared_backend_helpers(self):
        entries = [json.loads(path.read_text(encoding="utf-8-sig"))
                   for path in sorted(REGISTRY.glob("*.json"))]
        self.assertGreaterEqual(len(entries), 65)
        for entry in entries:
            with self.subTest(tool=entry.get("id")):
                helpers = set(entry.get("helpers") or [])
                self.assertTrue(REQUIRED_HELPERS.issubset(helpers),
                                f"{entry.get('id')} lacks shared helpers: {REQUIRED_HELPERS - helpers}")
        self.assertTrue((ROOT / "tools" / "bw_target.py").is_file())
        self.assertTrue((ROOT / "tools" / "asset_loading_backends.py").is_file())

    def test_runtime_sdk_is_bundled_with_existing_map_and_runtime_tools(self):
        common_pipeline = {r"tools\bo7_native\multi_backend_sdk.py",
                           r"tools\bo7_native\script_compat_layer.py",
                           r"tools\bw_material_converter.py",
                           r"tools\bw_lighting_converter.py",
                           r"tools\bw_build_cache.py", r"tools\map_build_cache.py"}
        expected = {
            "blackwing_client_builder": common_pipeline | {r"tools\bo7_native\runtime_sdk.py",
                                         r"tools\bo7_native\modular_room_adapter.py",
                                         r"tools\bo7_native\full_pipeline.py",
                                         r"tools\bo7_native\xmodel_payload_adapter.py"},
            "map_maker": common_pipeline | {r"tools\bo7_native\runtime_sdk.py",
                          r"tools\bo7_native\modular_room_adapter.py"},
            "cod_clipboard": common_pipeline | {r"tools\bo7_native\runtime_sdk.py",
                              r"tools\bo7_native\modular_room_adapter.py"},
            "bo7_runtime_loader": common_pipeline | {r"tools\bo7_native\runtime_sdk.py",
                                   r"tools\bo7_native\bw_loader_api_v1.h",
                                   r"tools\bo7_native\xmodel_payload_adapter.py"},
            "bo7_world_compiler": common_pipeline,
            "cross_porter": common_pipeline,
            "native_asset_bridge": common_pipeline,
        }
        entries = {json.loads(path.read_text(encoding="utf-8-sig")).get("id"):
                   json.loads(path.read_text(encoding="utf-8-sig")) for path in REGISTRY.glob("*.json")}
        for tool_id, required in expected.items():
            with self.subTest(tool=tool_id):
                self.assertIn(tool_id, entries)
                self.assertTrue(required.issubset(set(entries[tool_id].get("helpers") or [])),
                                f"{tool_id} lacks SDK files: {required - set(entries[tool_id].get('helpers') or [])}")
        for rel in common_pipeline:
            self.assertTrue((ROOT / Path(rel)).is_file(), rel)
        for rel in (r"tools\bo7_native\runtime_sdk.py", r"tools\bo7_native\modular_room_adapter.py",
                    r"tools\bo7_native\bw_loader_api_v1.h"):
            self.assertTrue((ROOT / Path(rel)).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
