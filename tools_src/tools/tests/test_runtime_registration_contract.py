from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from tools.loader_contract import build_asset_package
from tools.native_asset_bridge import (
    build_runtime_registration_request,
    register_native_package,
    validate_runtime_backend_candidate,
)
from tools.asset_loading_backends import BackendUnavailableError
from tools.bo7_native.runtime_backend import validate_and_probe_runtime


class RuntimeRegistrationContractTests(unittest.TestCase):
    def _package(self, root: Path) -> Path:
        package = root / "package"
        package.mkdir()
        (package / "model.glb").write_bytes(b"original model bytes")
        (package / "albedo.png").write_bytes(b"original texture bytes")
        build_asset_package(package, {"assets": [
            {"id": "mustafar.model", "kind": "model", "files": ["model.glb"], "dependencies": ["mustafar.texture"]},
            {"id": "mustafar.texture", "kind": "texture", "files": ["albedo.png"], "dependencies": []},
        ]})
        return package

    def test_bridge_builds_blocked_request_without_claiming_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = self._package(root)
            output = root / "handoff" / "registration-request.json"
            result = build_runtime_registration_request(package, output_path=output)
            self.assertEqual(result["status"], "blocked_no_verified_native_backend")
            self.assertEqual(result["required_capabilities"], ["custom_models", "world_textures"])
            self.assertEqual(result["unsupported_capabilities"], ["custom_models", "world_textures"])
            self.assertFalse(result["runtime_tested"])
            self.assertFalse(result["native_loading_verified"])
            self.assertFalse(result["registered"])
            self.assertFalse(result["native_load_attempted"])
            self.assertFalse(result["game_files_modified"])
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), {k: v for k, v in result.items() if k != "request_file"})
            self.assertTrue((package / "model.glb").is_file())
            self.assertTrue((package / "albedo.png").is_file())

    def test_native_registration_fails_closed_for_kronos_and_native_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(Path(tmp))
            for backend in ("bo7_native_assets", "kronos_overlay"):
                with self.subTest(backend=backend):
                    with self.assertRaises(BackendUnavailableError):
                        register_native_package(package, backend_id=backend)
            self.assertTrue((package / "asset-package.json").is_file())

    def test_reported_unsigned_loader_cannot_register_or_claim_online_support(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(Path(tmp))
            result = build_runtime_registration_request(
                package, backend_id="nebula_reported_offline", target="bo7"
            )
            self.assertEqual(result["status"], "blocked_security_policy")
            self.assertFalse(result["backend_selectable"])
            self.assertFalse(result["native_loading_verified"])
            self.assertFalse(result["registered"])
            self.assertFalse(result["native_load_attempted"])
            self.assertEqual(result["online_compatibility"], "blocked_not_authorized_or_tested")
            with self.assertRaisesRegex(BackendUnavailableError, "publisher-signature"):
                register_native_package(package, backend_id="nebula_reported_offline")

    def test_existing_runtime_loader_consumes_shared_bridge_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(Path(tmp))
            result = validate_and_probe_runtime(package, kronos_root=None)
            request = result["runtime_registration_request"]
            self.assertEqual(request["status"], "blocked_no_verified_native_backend")
            self.assertFalse(result["runtime_ready"])
            self.assertFalse(result["verified_in_game"])
            self.assertEqual(
                result["offline_validation"]["registration_order"],
                request["package"]["registration_order"],
            )
            self.assertGreaterEqual(len(result["missing_native_interface_contract"]), 4)

    def test_candidate_manifest_does_not_enable_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.json"
            path.write_text(json.dumps({
                "schema": "blackwing_runtime_backend/1",
                "backend_id": "third_party_candidate",
                "provider": "Example",
                "version": "1.0",
                "target": "bo7",
                "documentation": "https://example.invalid/api",
                "accepted_formats": ["model+texture"],
                "capabilities": ["custom_models", "world_textures"],
                "registration_api": "register_assets",
                "claimed_status": "supported",
            }), encoding="utf-8")
            result = validate_runtime_backend_candidate(path)
            self.assertEqual(result["status"], "candidate_requires_independent_review")
            self.assertFalse(result["registration_enabled"])
            self.assertFalse(result["runtime_verified"])
            self.assertFalse(result["native_load_attempted"])

    def test_bad_candidate_schema_and_target_are_rejected(self):
        base = {
            "schema": "blackwing_runtime_backend/1",
            "backend_id": "candidate",
            "provider": "Example",
            "version": "1.0",
            "target": "bo7",
            "documentation": "docs",
            "accepted_formats": ["mesh"],
            "capabilities": ["custom_models"],
            "registration_api": "register",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.json"
            path.write_text(json.dumps({**base, "target": "bo3"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "target bo7"):
                validate_runtime_backend_candidate(path)
            path.write_text(json.dumps({**base, "schema": "unknown/1"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema"):
                validate_runtime_backend_candidate(path)


if __name__ == "__main__":
    unittest.main()
