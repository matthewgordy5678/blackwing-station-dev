"""Guard the Map Maker one-click BO3 project build and EXE helper bundle."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
MAP_MAKER = ROOT / "tools" / "map_maker.pyw"
sys.path.insert(0, str(ROOT / "tools"))
import map_maker_core as map_core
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
GAMEPLAY_AUDIT_HELPERS = {
    "tools\\bo7_native\\gameplay_function_audit.py",
    "tools\\bo7_native\\gameplay_modules\\__init__.py",
    "tools\\bo7_native\\gameplay_modules\\_base.py",
    "tools\\bo7_native\\gameplay_modules\\trap.py",
    "tools\\bo7_native\\gameplay_modules\\special_round.py",
    "tools\\bo7_native\\gameplay_modules\\boss.py",
    "tools\\bo7_native\\gameplay_modules\\song.py",
    "tools\\bo7_native\\gameplay_modules\\easter_egg_step.py",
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

    def test_map_maker_exposes_and_bundles_the_offline_gameplay_module_audit(self):
        text = MAP_MAKER.read_text(encoding="utf-8-sig")
        tree = ast.parse(text)
        app = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "App")
        method = next(node for node in app.body
                      if isinstance(node, ast.FunctionDef) and node.name == "audit_bo3_gameplay_modules")
        imports = [node for node in ast.walk(method) if isinstance(node, ast.ImportFrom)]
        self.assertTrue(any(node.module == "bo7_native.gameplay_function_audit"
                            and any(alias.name == "audit_single_source" for alias in node.names)
                            for node in imports))
        self.assertIn("Audit gameplay modules (offline)...", text)
        registry_path = ROOT / "tools" / "registry" / "map_maker.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
        helpers = set(registry.get("helpers", []))
        self.assertFalse(sorted(GAMEPLAY_AUDIT_HELPERS - helpers))
        data_files = set(registry.get("data_files", []))
        self.assertIn("data\\gsc_translation_catalog.json", data_files)
        self.assertIn("data\\gsc_port\\bo7_api.json", data_files)
        for relative in GAMEPLAY_AUDIT_HELPERS:
            self.assertTrue((ROOT / Path(relative)).is_file(), relative)

    def test_blank_standalone_map_is_a_real_no_host_project_not_a_bo7_map(self):
        project = map_core.new_standalone_project("Blank World Regression")
        self.assertTrue(map_core.is_standalone_project(project))
        self.assertEqual(project.get("bo7map"), "")
        self.assertIsNone(project["coordinate_system"]["host_map"])
        self.assertGreaterEqual(len(project["rooms"]), 1)
        self.assertGreaterEqual(len(project["walls"]), 4)
        self.assertEqual(len(project["player_spawns"]), 1)
        self.assertEqual(len(project["zombie_spawns"]), 1)
        self.assertFalse(any(row["level"] == "bad" for row in map_core.validate_standalone_project(project)))

    def test_map_maker_labels_native_blank_bo7_as_unverified(self):
        text = MAP_MAKER.read_text(encoding="utf-8-sig")
        self.assertIn("Standalone (new world, no BO7 host)", text)
        self.assertIn("does not export a native BO7 world", text)
        self.assertIn("Native BO7-from-zero export is still blocked", text)

    def test_portable_offline_and_private_lan_project_transfer_are_exposed(self):
        text = MAP_MAKER.read_text(encoding="utf-8-sig")
        self.assertIn("Export portable project package...", text)
        self.assertIn("Import portable project package...", text)
        self.assertIn("Share project on home network...", text)
        self.assertIn("Receive from home network...", text)
        self.assertIn("not encrypted", text)
        self.assertIn("External assets are not included", text)
        registry = json.loads((ROOT / "tools" / "registry" / "map_maker.json").read_text(encoding="utf-8-sig"))
        helpers = set(registry.get("helpers", []))
        for relative in ("tools\\map_project_sync.py", "tools\\own_map_share.py"):
            self.assertIn(relative, helpers)
            self.assertTrue((ROOT / Path(relative)).is_file())
        status = registry["online_offline_status"]
        self.assertIn("private_lan_project_send_receive_added", status["online"])
        self.assertEqual(status["cloud_project_sync"], "not_implemented")


if __name__ == "__main__":
    unittest.main()
