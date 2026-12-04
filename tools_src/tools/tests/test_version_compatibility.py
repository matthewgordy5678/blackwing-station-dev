import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.bo7_native.version_compatibility import (
    _configured_paths, _tool_compatibility_reviews, check_versions, run_relevant_tests,
)


class VersionCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "tools" / "tests").mkdir(parents=True)
        (self.root / "tools" / "registry").mkdir(parents=True)
        (self.root / "data" / "research").mkdir(parents=True)
        self.kronos = self.root / "kronos"
        (self.kronos / "mods").mkdir(parents=True)
        (self.kronos / "Assets" / "Images").mkdir(parents=True)
        (self.kronos / "launcher_manifest.txt").write_text("Version 1.42\n", encoding="utf-8")
        self.exe = self.root / "BlackOps7.exe"
        self.exe.write_bytes(b"fake executable v1")
        self.catalog = self.root / "data" / "research" / "bo7_builtin_functions.json"
        self.catalog.write_text(json.dumps({"builtins": {"old_api": {"evidence": "fixture"}}}), encoding="utf-8")
        self.evidence = self.root / "data" / "research" / "runtime_evidence.md"
        self.evidence.write_text("Known interfaces are still blocked.\n", encoding="utf-8")
        for name in ("test_asset_loading_backends.py", "test_native_asset_bridge.py",
                     "test_runtime_registration_contract.py", "test_bo7_native_pipeline.py",
                     "test_gsc_translate.py", "test_gsc_link_check.py", "test_bw_universal_sdk.py"):
            (self.root / "tools" / "tests" / name).write_text("# isolated fixture\n", encoding="utf-8")
        (self.root / "tools" / "tests" / "test_asset_hub.py").write_text("# mapped tool test\n", encoding="utf-8")
        (self.root / "tools" / "registry" / "asset_hub.json").write_text(json.dumps({
            "id": "asset_hub", "name": "Asset Hub", "script": "tools\\asset_hub.pyw",
            "cod_targets": ["bo3", "bo7"]}), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def check(self):
        return check_versions(self.root, kronos_root=self.kronos, game_executables=[self.exe],
                              evidence_files=[self.evidence], function_catalogs=[self.catalog],
                              run_tests_on_change=False)

    def test_first_check_baselines_then_reports_unchanged(self):
        initial = self.check()
        self.assertEqual(initial["status"], "baseline_initialized")
        self.assertEqual(initial["tests_to_rerun"], [])
        self.assertFalse(initial["game_launched"])
        self.assertTrue((self.root / "data" / "compatibility" / "version_profiles.json").is_file())
        unchanged = self.check()
        self.assertEqual(unchanged["status"], "unchanged")

    def test_game_target_install_path_discovers_only_known_bo7_exe(self):
        install = self.root / "bo7_install"
        install.mkdir()
        expected = install / "cod25-cod.exe"
        expected.write_bytes(b"fixture BO7 executable")
        (self.root / "data" / "game_targets.json").write_text(json.dumps({
            "targets": {"bo7": {"install": {"paths": [str(install)]}}}
        }), encoding="utf-8")
        _kronos, exes = _configured_paths(self.root)
        self.assertIn(expected, exes)

    def test_game_or_kronos_change_schedules_native_regressions(self):
        self.check()
        self.exe.write_bytes(b"fake executable v2")
        changed = self.check()
        self.assertEqual(changed["status"], "changed_review_required")
        self.assertIn("game_or_kronos", changed["change_kinds"])
        self.assertEqual(len(changed["tests_to_rerun"]), 5)
        self.assertTrue(any(path.endswith("test_asset_hub.py") for path in changed["tests_to_rerun"]))
        self.assertEqual(changed["tests"]["status"], "not_run")

    def test_catalog_diff_and_evidence_change_never_unlock_runtime(self):
        self.check()
        self.catalog.write_text(json.dumps({"builtins": {"old_api": {}, "new_candidate": {}}}), encoding="utf-8")
        self.evidence.write_text("Candidate docs mention register_xmodel; review required.\n", encoding="utf-8")
        changed = self.check()
        self.assertIn("script_catalog", changed["change_kinds"])
        self.assertIn("runtime_evidence", changed["change_kinds"])
        self.assertTrue(changed["runtime_evidence_review_required"])
        self.assertTrue(any("new_candidate" in row["added"] for row in changed["script_function_diffs"]))
        self.assertEqual(changed["native_requirement_promotions"], [])
        self.assertTrue(all(row["status"] == "blocked_no_verified_interface" for row in changed["native_requirements"]))

    def test_new_local_format_and_runtime_interface_mentions_are_review_candidates(self):
        self.check()
        docs = self.root / "docs"
        docs.mkdir()
        (docs / "candidate_backend.md").write_text(
            "Candidate format .gltf; possible register_xmodel and register_material APIs.\n",
            encoding="utf-8",
        )
        changed = self.check()
        self.assertIn("format_catalog", changed["change_kinds"])
        self.assertIn("runtime_evidence", changed["change_kinds"])
        self.assertTrue(any(".gltf" in row.get("added_candidates", []) for row in changed["asset_format_diffs"]))
        interface_rows = changed["runtime_interface_candidate_diffs"]
        self.assertTrue(any("register_xmodel" in row.get("added_candidates", []) for row in interface_rows))
        self.assertTrue(all(row["status"] == "blocked_no_verified_interface" for row in changed["native_requirements"]))
        self.assertEqual(changed["native_requirement_promotions"], [])
        by_gate = {row["id"]: row for row in changed["native_blocker_candidate_reviews"]}
        self.assertEqual(by_gate["REQ-01"]["status"], "candidate_review_required")
        self.assertEqual(by_gate["REQ-02"]["status"], "candidate_review_required")
        self.assertEqual(by_gate["REQ-01"]["runtime_gate_status"], "blocked_no_verified_interface")

    def test_explicitly_configured_kronos_docs_are_scanned_as_candidates(self):
        self.check()
        docs = self.kronos / "docs"
        docs.mkdir()
        doc = docs / "stock_mod_zones.md"
        doc.write_text("Possible .zone writing and register_world API; documentation proposal only.\n", encoding="utf-8")
        changed = self.check()
        self.assertIn("runtime_evidence", changed["change_kinds"])
        self.assertTrue(any(str(doc) == row["path"] and row["status"] == "candidate_unverified"
                            for row in changed["local_capability_candidates"]))
        req03 = next(row for row in changed["native_blocker_candidate_reviews"] if row["id"] == "REQ-03")
        self.assertEqual(req03["status"], "candidate_review_required")
        self.assertEqual(req03["runtime_gate_status"], "blocked_no_verified_interface")
        self.assertEqual(changed["native_requirement_promotions"], [])

    def test_negative_mentions_do_not_look_like_new_supported_capabilities(self):
        self.check()
        docs = self.root / "docs"
        docs.mkdir()
        doc = docs / "known_limits.md"
        doc.write_text(
            "BO7 does not support .gltf custom models yet.\n"
            "The register_xmodel interface is unavailable.\n",
            encoding="utf-8",
        )
        changed = self.check()
        self.assertNotIn("format_catalog", changed["change_kinds"])
        self.assertNotIn("runtime_evidence", changed["change_kinds"])
        self.assertFalse(any(row.get("path") == str(doc.resolve())
                             for row in changed["local_capability_candidates"]))
        self.assertEqual(changed["native_requirement_promotions"], [])

    def test_regression_failure_maps_to_only_its_named_tool(self):
        tools = [{"id": "asset_hub", "name": "Asset Hub", "script": "tools/asset_hub.pyw",
                  "targets": ["bo7"]}, {"id": "unrelated", "name": "Unrelated", "script": "tools/x.pyw"}]
        result = _tool_compatibility_reviews(self.root, tools,
            [self.root / "tools" / "tests" / "test_asset_hub.py"],
            {"status": "failed", "output_tail": "ERROR: test_audio (tests.test_asset_hub.AssetHubTests.test_audio)"}, True)
        self.assertEqual(result[0]["regression_status"], "regression_failed")
        self.assertEqual(result[1]["regression_status"], "not_run")

    def test_profiles_are_version_keyed_and_updates_review_registered_tools(self):
        first = self.check()
        self.assertTrue(first["version_profile_id"])
        self.assertIn("BO7", first["version_profile_label"])
        self.assertIn("Kronos", first["version_profile_label"])
        self.exe.write_bytes(b"fake executable v2")
        changed = self.check()
        review = next(row for row in changed["tool_compatibility_reviews"] if row["id"] == "asset_hub")
        self.assertEqual(review["status"], "review_required")
        self.assertEqual(review["targets"], ["bo3", "bo7"])
        self.assertIn("test_asset_hub.py", review["matched_regression_tests"])
        self.assertFalse(changed["auto_update_installed"])
        self.assertFalse(changed["game_launched"])

    def test_removed_function_reference_is_reported_without_claiming_runtime_failure(self):
        mods = self.kronos / "mods" / "function_user"
        (mods / "scripts").mkdir(parents=True)
        (mods / "mod.json").write_text(json.dumps({"id": "function_user", "name": "Function User"}), encoding="utf-8")
        (mods / "scripts" / "main.gsc").write_text("main()\n{\n    old_api();\n}\n", encoding="utf-8")
        self.check()
        self.catalog.write_text(json.dumps({"builtins": {}}), encoding="utf-8")
        changed = self.check()
        impact = next(row for row in changed["mod_function_reference_impacts"] if row["id"] == "function_user")
        self.assertEqual(impact["files"][0]["removed_function_references"], ["old_api"])
        review = next(row for row in changed["mod_compatibility_reviews"] if row["id"] == "function_user")
        self.assertEqual(review["compatibility"], "review_required_removed_function_reference")
        self.assertIn("only an in-game test", impact["evidence_limit"])

    def test_removed_script_catalog_is_reported(self):
        self.check()
        self.catalog.unlink()
        changed = self.check()
        self.assertIn("script_catalog", changed["change_kinds"])
        self.assertTrue(any(row.get("catalog_removed") for row in changed["script_function_diffs"]))

    def test_game_update_marks_local_mods_for_review_and_inventories_scripts(self):
        mods = self.kronos / "mods" / "sample_mod"
        (mods / "lua").mkdir(parents=True)
        (mods / "mod.json").write_text(json.dumps({"id": "sample_mod", "name": "Sample Mod", "version": "1.0"}), encoding="utf-8")
        (mods / "lua" / "main.lua").write_text("function init() end", encoding="utf-8")
        self.check()
        self.exe.write_bytes(b"fake executable v2")
        changed = self.check()
        review = next(row for row in changed["mod_compatibility_reviews"] if row["id"] == "sample_mod")
        self.assertEqual(review["compatibility"], "review_required")
        self.assertEqual(review["script_count"], 1)
        self.assertEqual(review["regression_status"], "not_run")
        self.assertFalse(changed["auto_update_installed"])
        self.assertFalse(changed["game_launched"])

    def test_test_runner_refuses_paths_outside_project_test_root(self):
        outside = self.root / "unsafe.py"
        outside.write_text("pass", encoding="utf-8")
        result = run_relevant_tests(self.root, [outside])
        self.assertEqual(result["status"], "refused_unsafe_test_path")
        self.assertFalse(result["game_launched"])

    def test_test_runner_executes_local_unittest_fallback(self):
        fixture = self.root / "tools" / "tests" / "test_version_fixture.py"
        fixture.write_text(
            "import unittest\n"
            "class Fixture(unittest.TestCase):\n"
            " def test_ok(self): self.assertEqual(2 + 2, 4)\n",
            encoding="utf-8",
        )
        # Match Test Everything's project-wide PYTHONPATH. The fallback must
        # still import this temporary fixture, not a same-named file from the
        # checkout that launched the test.
        real_root = Path(__file__).resolve().parents[2]
        inherited_paths = os.pathsep.join((str(real_root / "tools"), str(real_root),
                                           str(real_root / "tools" / "tests")))
        with patch.dict(os.environ, {"PYTHONPATH": inherited_paths}):
            result = run_relevant_tests(self.root, [fixture])
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["passed_count"], 1)
        self.assertFalse(result["game_launched"])


if __name__ == "__main__":
    unittest.main()
