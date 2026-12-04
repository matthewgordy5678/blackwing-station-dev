"""Guard the Map Maker one-click BO3 project build and EXE helper bundle."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MAP_MAKER = ROOT / "tools" / "map_maker.pyw"
REQUIRED_PIPELINE_HELPERS = {
    "tools\\bo7_native\\full_pipeline.py",
    "tools\\bo7_native\\runtime_backend.py",
    "tools\\bo7_native\\asset_compiler.py",
    "tools\\bo7_native\\world_compiler.py",
    "tools\\bo7_native\\dependency_resolver.py",
    "tools\\bo7_native\\gameplay_integration.py",
    "tools\\bo7_native\\zone_package_builder.py",
    "tools\\bo7_native\\script_compat_layer.py",
    "tools\\bo7_native\\runtime_sdk.py",
    "tools\\bo7_native\\modular_room_adapter.py",
    "tools\\bw_map_copy_paste.py",
    "tools\\bw_batch_convert.py",
    "tools\\bo3_map_intermediate.py",
    "tools\\bw_compat.py",
    "tools\\native_asset_bridge.py",
    "tools\\asset_loading_backends.py",
    "tools\\cod_targets.py",
    "tools\\game_targets.py",
    "tools\\cod_clipboard.py",
    "tools\\loader_contract.py",
}


class MapMakerPipelineEntryTests(unittest.TestCase):
    def test_existing_copy_action_starts_shared_full_pipeline(self):
        tree = ast.parse(MAP_MAKER.read_text(encoding="utf-8-sig"))
        app = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "App")
        method = next(node for node in app.body
                      if isinstance(node, ast.FunctionDef) and node.name == "copy_bo3_project_to_client")
        calls = [node for node in ast.walk(method) if isinstance(node, ast.Call)]
        attributes = {node.func.attr for node in calls if isinstance(node.func, ast.Attribute)}
        names = {node.func.id for node in calls if isinstance(node.func, ast.Name)}
        imports = [node for node in ast.walk(method) if isinstance(node, ast.ImportFrom)]
        self.assertIn("run_fn", attributes, "the menu callback must actually start its worker")
        self.assertIn("run_project_pipeline", names, "the worker must invoke the shared compiler pipeline")
        self.assertTrue(any(node.module == "bo7_native.full_pipeline"
                            and any(alias.name == "run_project_pipeline" for alias in node.names)
                            for node in imports))
        self.assertIn("Copy → Build → Register BO3 project...", MAP_MAKER.read_text(encoding="utf-8-sig"))

    def test_map_maker_and_client_builder_bundle_every_pipeline_dependency(self):
        for registry_name in ("map_maker", "blackwing_client_builder"):
            with self.subTest(registry=registry_name):
                registry_path = ROOT / "tools" / "registry" / (registry_name + ".json")
                registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
                helpers = set(registry.get("helpers", []))
                missing = sorted(REQUIRED_PIPELINE_HELPERS - helpers)
                self.assertFalse(missing, f"{registry_name} EXE omits pipeline helpers: {missing}")
                missing_files = sorted(path for path in REQUIRED_PIPELINE_HELPERS
                                       if not (ROOT / Path(path)).is_file())
                self.assertFalse(missing_files, f"pipeline helper files are missing: {missing_files}")


if __name__ == "__main__":
    unittest.main()
