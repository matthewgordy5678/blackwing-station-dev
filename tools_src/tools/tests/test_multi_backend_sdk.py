from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.bo7_native.multi_backend_sdk import (
    BackendSelectionError,
    PLUGIN_MANIFEST_SCHEMA,
    PLUGIN_API_VERSION,
    discover_plugin_backends,
    install_backend_plugin,
    recommend_route_profile,
    select_backend_for_capabilities,
    validate_adapter_instance,
)


class BackendPluginAndRouteTests(unittest.TestCase):
    def _make_plugin(self, root: Path, *, adapter_file="adapter.py") -> Path:
        package = root / "sample_plugin"
        package.mkdir(parents=True)
        marker = root / "must_not_exist_on_discovery.txt"
        adapter = package / "adapter.py"
        adapter.write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n", encoding="utf-8")
        manifest = {
            "schema": PLUGIN_MANIFEST_SCHEMA,
            "plugin_api_version": PLUGIN_API_VERSION,
            "backend_id": "sample_backend",
            "name": "Unverified sample",
            "target": "bo7",
            "capabilities": ["custom_models", "world_geometry"],
            "adapter_file": adapter_file,
            "adapter_sha256": hashlib.sha256(adapter.read_bytes()).hexdigest(),
            "source_url": "https://example.invalid/source",
        }
        (package / "sample.backend.json").write_text(json.dumps(manifest), encoding="utf-8")
        return package

    def test_route_profiles_choose_only_matching_scope(self):
        overlay, overlay_scope = recommend_route_profile("bo7_scripts_ui_package")
        self.assertEqual(overlay.id, "bo7_kronos_overlay")
        self.assertIn("Package preparation only", overlay_scope)
        with self.assertRaises(BackendSelectionError):
            recommend_route_profile("bo7_native_custom_map")
        offline, offline_scope = recommend_route_profile("bo3_offline_map_preparation")
        self.assertEqual(offline.id, "bo3_t7_modtools")
        self.assertIn("does not register or launch", offline_scope)
        preview, preview_scope = recommend_route_profile("standalone_world_preview")
        self.assertEqual(preview.id, "standalone_viewer_engine")
        self.assertIn("outside BO7", preview_scope)

    def test_plugin_discovery_and_install_never_execute_adapter_code(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = self._make_plugin(root)
            marker = root / "must_not_exist_on_discovery.txt"
            found = discover_plugin_backends(source)
            self.assertIn("sample_backend", found)
            self.assertEqual(found["sample_backend"].status, "candidate_unverified")
            self.assertFalse(found["sample_backend"].supports_custom_models)
            self.assertFalse(marker.exists())
            result = install_backend_plugin(source, root / "installed_plugins")
            self.assertTrue(result["installed"])
            self.assertFalse(result["enabled"])
            self.assertFalse(result["adapter_executed"])
            self.assertFalse(marker.exists())
            installed = discover_plugin_backends(root / "installed_plugins")
            self.assertEqual(installed["sample_backend"].status, "candidate_unverified")

    def test_plugin_install_rejects_bad_hash_and_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            package = self._make_plugin(root)
            manifest_path = package / "sample.backend.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["adapter_sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                install_backend_plugin(package, root / "plugins")
            manifest["adapter_file"] = "../outside.py"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unsafe adapter_file"):
                discover_plugin_backends(package)

    def test_disabled_ares_template_installs_as_unverified_candidate(self):
        template = Path(__file__).resolve().parents[1] / "bo7_native" / "templates" / "ares_adapter"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "ares_candidate"
            shutil.copytree(template, source)
            (source / "ares.backend.json.template").rename(source / "ares.backend.json")
            result = install_backend_plugin(source, root / "plugins")
            self.assertEqual(result["backend_id"], "ares_bo7_candidate")
            self.assertFalse(result["enabled"])
            candidate = discover_plugin_backends(root / "plugins")["ares_bo7_candidate"]
            self.assertEqual(candidate.status, "candidate_unverified")
            self.assertFalse(candidate.supports_custom_models)
            self.assertFalse(candidate.supports_custom_worlds)

    def test_adapter_shape_validation_does_not_grant_capabilities(self):
        class Adapter:
            api_version = PLUGIN_API_VERSION
            backend_id = "sample_backend"
            target = "bo7"

            def probe(self):
                return {"status": "available"}

            def register_package(self, package_dir, registration_order):
                return {"registered": False}

        report = validate_adapter_instance(Adapter(), expected_backend_id="sample_backend", expected_target="bo7")
        self.assertTrue(report["adapter_shape_valid"])
        self.assertFalse(report["capabilities_granted"])
        self.assertFalse(report["runtime_verified"])

    def test_selection_does_not_route_across_targets_or_trust_unverified_plugin(self):
        with self.assertRaises(BackendSelectionError):
            select_backend_for_capabilities("bo7", ["custom_models"], "native_runtime")


if __name__ == "__main__":
    unittest.main()
