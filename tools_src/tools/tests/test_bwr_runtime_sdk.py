"""Focused tests for the backend-neutral Blackwing Runtime SDK core."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import loader_contract as LC
from bo7_native import runtime_sdk as BWR


def make_package(root: Path, prefix: str = "bw.test", *, world: bool = False) -> dict:
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "tex.bin").write_bytes(b"original texture")
    (root / "data" / "mat.bin").write_bytes(b"original material")
    (root / "data" / "mesh.bin").write_bytes(b"original model")
    assets = [
        {"id": f"{prefix}.texture", "kind": "texture", "files": ["data/tex.bin"], "dependencies": []},
        {"id": f"{prefix}.material", "kind": "material", "files": ["data/mat.bin"], "dependencies": [f"{prefix}.texture"]},
        {"id": f"{prefix}.model", "kind": "model", "files": ["data/mesh.bin"], "dependencies": [f"{prefix}.material"]},
    ]
    if world:
        (root / "data" / "room.bin").write_bytes(b"world")
        (root / "data" / "collision.bin").write_bytes(b"collision")
        (root / "data" / "nav.bin").write_bytes(b"navigation")
        assets.extend([
            {"id": f"{prefix}.collision", "kind": "collision", "files": ["data/collision.bin"], "dependencies": []},
            {"id": f"{prefix}.navigation", "kind": "navigation", "files": ["data/nav.bin"], "dependencies": [f"{prefix}.collision"]},
            # The shared loader_contract schema represents world geometry as a map asset.
            {"id": f"{prefix}.room", "kind": "map", "files": ["data/room.bin"], "dependencies": [f"{prefix}.model", f"{prefix}.collision", f"{prefix}.navigation"]},
        ])
    return LC.build_asset_package(root, {"assets": assets})


class RuntimeSDKTests(unittest.TestCase):
    def package(self, root: Path, **kwargs):
        make_package(root, **kwargs)
        output = root.parent / (root.name + ".bwzone")
        receipt = BWR.write_bwzone(root, output)
        return output, receipt

    def test_archive_roundtrip_and_dependency_order_are_mock_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, receipt = self.package(root, world=True)
            self.assertFalse(receipt["runtime_verified"])
            self.assertEqual(receipt["target"], "portable_blackwing_archive_not_bo7_zone")
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost()
                sdk = BWR.RuntimeSDK(host)
                self.assertEqual(sdk.initialize()["backend_kind"], "mock")
                report = sdk.register_package(package)
                self.assertEqual(report["status"], "registered_mock_only")
                self.assertFalse(report["runtime_verified"])
                self.assertFalse(report["bo7_native"])
                self.assertEqual(report["registration_order"], package.validation["registration_order"])
                self.assertLess(report["registration_order"].index("bw.test.texture"), report["registration_order"].index("bw.test.material"))
                self.assertLess(report["registration_order"].index("bw.test.material"), report["registration_order"].index("bw.test.model"))
                self.assertEqual(len(host.assets), 6)
                released = sdk.release_package(package.fingerprint)
                self.assertEqual(len(released["released"]), 6)
                self.assertEqual(host.assets, {})
                sdk.shutdown()

    def test_registration_failure_rolls_back_host_registry_and_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, _ = self.package(root)
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost(fail_on="bw.test.model")
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                with self.assertRaises(BWR.RuntimeSDKError) as caught:
                    sdk.register_package(package)
                self.assertEqual(caught.exception.code, "mock_registration_failed")
                self.assertEqual(host.assets, {})
                self.assertEqual(sdk.registry.entries, {})
                self.assertEqual(sdk.registry.package_refs, {})
                self.assertEqual(sdk._bytes, 0)
                self.assertEqual(sdk.diagnostics[-1]["event"], "rollback")

    def test_memory_budget_failure_rolls_back_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, _ = self.package(root)
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost()
                sdk = BWR.RuntimeSDK(host, memory_budget=1)
                sdk.initialize()
                with self.assertRaises(BWR.RuntimeSDKError) as caught:
                    sdk.register_package(package)
                self.assertEqual(caught.exception.code, "memory_budget_exceeded")
                self.assertEqual(host.assets, {})
                self.assertEqual(sdk.registry.entries, {})
                self.assertEqual(sdk._bytes, 0)

    def test_shared_dependencies_are_reference_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            one, _ = self.package((base / "one"), prefix="bw.one")
            two_root = base / "two"
            two_root.mkdir()
            (two_root / "data").mkdir()
            (two_root / "data" / "tex.bin").write_bytes(b"original texture")
            (two_root / "data" / "mat.bin").write_bytes(b"different material")
            (two_root / "data" / "mesh.bin").write_bytes(b"different model")
            LC.build_asset_package(two_root, {"assets": [
                {"id": "bw.one.texture", "kind": "texture", "files": ["data/tex.bin"], "dependencies": []},
                {"id": "bw.two.material", "kind": "material", "files": ["data/mat.bin"], "dependencies": ["bw.one.texture"]},
                {"id": "bw.two.model", "kind": "model", "files": ["data/mesh.bin"], "dependencies": ["bw.two.material"]},
            ]})
            two = base / "two.bwzone"
            BWR.write_bwzone(two_root, two)
            with BWR.read_bwzone(one) as p1, BWR.read_bwzone(two) as p2:
                host = BWR.MockHost()
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                sdk.register_package(p1)
                sdk.register_package(p2)
                self.assertEqual(sdk.registry.entries["bw.one.texture"].refs, 2)
                sdk.release_package(p1.fingerprint)
                self.assertIn("bw.one.texture", sdk.registry.entries)
                sdk.release_package(p2.fingerprint)
                self.assertNotIn("bw.one.texture", sdk.registry.entries)

    def test_stream_manager_uses_caller_room_keys_and_unloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            room_a, _ = self.package(base / "room_a", prefix="bw.a")
            room_b, _ = self.package(base / "room_b", prefix="bw.b")
            with BWR.read_bwzone(room_a) as a, BWR.read_bwzone(room_b) as b:
                sdk = BWR.RuntimeSDK(BWR.MockHost())
                sdk.initialize()
                rooms = {"a": a, "b": b}
                mounted = sdk.stream_update(rooms, lambda key: key == "a")
                self.assertEqual(mounted["mounted"], ["a"])
                self.assertEqual(set(sdk._stream_keys), {"a"})
                moved = sdk.stream_update(rooms, lambda key: key == "b")
                self.assertEqual(moved["unmounted"], ["a"])
                self.assertEqual(moved["mounted"], ["b"])
                self.assertEqual(set(sdk._stream_keys), {"b"})
                self.assertFalse(moved["bo7_native"])

    def test_bo7_adapter_is_fail_closed_with_six_explicit_requirements(self):
        adapter = BWR.AuthorizedBO7HostAdapter()
        result = adapter.negotiate({"model", "material", "texture", "world", "collision", "navigation", "map"})
        self.assertEqual(result["status"], "blocked_missing_authorized_host_interface")
        self.assertEqual(set(result["missing_interfaces"]), {f"REQ-EXT-0{i}" for i in range(1, 7)})
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["bo7_launched"])
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            adapter.register("model", "bw.sample", {}, {})
        self.assertEqual(caught.exception.code, "authorized_host_interface_missing")

    def test_unnamespaced_ids_are_rejected_and_zip_traversal_is_rejected(self):
        registry = BWR.AssetRegistry()
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            registry.register(BWR.Registration("military_ammo_restock", "model", "x", 0, ()))
        self.assertEqual(caught.exception.code, "unnamespaced_asset_name")
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.bwzone"
            with zipfile.ZipFile(bad, "w") as archive:
                archive.writestr("../escape", b"not allowed")
            with self.assertRaises(BWR.RuntimeSDKError) as unsafe:
                BWR.read_bwzone(bad)
            self.assertEqual(unsafe.exception.code, "unsafe_package_path")

    def test_compatibility_negotiation_does_not_promote_mock_to_bo7(self):
        sdk = BWR.RuntimeSDK(BWR.MockHost())
        status = sdk.initialize()
        self.assertFalse(status["runtime_verified"])
        self.assertFalse(status["bo7_native"])
        self.assertEqual(sdk.negotiate({"model"})["status"], "mock_capability_match")
        self.assertEqual(BWR.report_bo7_capability()["native_loading_verified"], False)

    def test_host_version_range_is_checked_without_guessing_unknown_versions(self):
        host = BWR.MockHost()
        sdk = BWR.RuntimeSDK(host)
        sdk.initialize()
        self.assertIsNone(sdk.check_compatibility("1.0.0")["compatible"])
        host.profile = BWR.HostProfile("mock", "1.4.2", frozenset(BWR.SUPPORTED_KINDS), "mock", False)
        self.assertTrue(sdk.check_compatibility("1.2.0", "2.0.0")["compatible"])
        self.assertFalse(sdk.check_compatibility("1.2.0", "1.4.0")["compatible"])

    def test_duplicate_package_registration_and_release_keep_reference_counts_balanced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, _ = self.package(root)
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost()
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                sdk.register_package(package)
                sdk.register_package(package)
                self.assertTrue(all(entry.refs == 2 for entry in sdk.registry.entries.values()))
                sdk.release_package(package.fingerprint)
                # Re-registering the same fingerprint represents two mount references;
                # release_package consumes one package token per call.
                self.assertEqual(len(sdk.registry.entries), 3)
                self.assertTrue(all(entry.refs == 1 for entry in sdk.registry.entries.values()))
                # The second call drains the remaining mount token.
                sdk.release_package(package.fingerprint)
                self.assertEqual(sdk.registry.entries, {})

    def test_runtime_manifest_rejects_malformed_bounds_indices_lods_and_kinds(self):
        base = {
            "schema": "blackwing_asset_package/1",
            "assets": [{"id": "bw.test.mesh", "kind": "model", "files": [{
                "path": "data/mesh.bin", "bytes": 1, "sha256": "0" * 64}], "dependencies": []}],
        }
        cases = [
            ({"bounds": [0, 1]}, "invalid_asset_bounds"),
            ({"bounds": {"min": [0, 0, 0], "max": [1e300, 1, 1]}}, "invalid_asset_bounds"),
            ({"lod_count": -5}, "invalid_lod_count"),
            ({"lod_count": BWR.MAX_LODS + 1}, "invalid_lod_count"),
            ({"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "indices": [0, 1, 3]}, "invalid_mesh_indices"),
            ({"vertices": [[0, 0, 0], [float("nan"), 0, 0], [0, 1, 0]]}, "invalid_mesh_vertices"),
            ({"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "bounds": [0, 0, 0, 2, 1, 0]}, "asset_bounds_mismatch"),
            ({"kind": "not-a-runtime-kind"}, "invalid_asset_kind"),
        ]
        for extra, expected in cases:
            with self.subTest(expected=expected, extra=extra):
                manifest = json.loads(json.dumps(base))
                manifest["assets"][0].update(extra)
                with self.assertRaises(BWR.RuntimeSDKError) as caught:
                    BWR._validate_runtime_manifest(manifest)
                self.assertEqual(caught.exception.code, expected)

    def test_namespace_limits_empty_assets_and_case_duplicate_ids_are_rejected(self):
        manifest = {"schema": "blackwing_asset_package/1", "assets": [{
            "id": "bw_../../escape", "kind": "texture", "files": [{
                "path": "data/a", "bytes": 1, "sha256": "0" * 64}], "dependencies": []}]}
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            BWR._validate_runtime_manifest(manifest)
        self.assertEqual(caught.exception.code, "invalid_asset_namespace")

        manifest["assets"][0]["id"] = "bw.test.texture"
        manifest["assets"][0]["files"][0]["bytes"] = 0
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            BWR._validate_runtime_manifest(manifest)
        self.assertEqual(caught.exception.code, "invalid_asset_size")

        manifest["assets"][0]["files"][0]["bytes"] = 1
        manifest["assets"].append({"id": "BW.TEST.TEXTURE", "kind": "texture",
                                   "files": [{"path": "data/b", "bytes": 1, "sha256": "1" * 64}],
                                   "dependencies": []})
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            BWR._validate_runtime_manifest(manifest)
        self.assertEqual(caught.exception.code, "duplicate_asset_id")

        too_many = {"schema": "blackwing_asset_package/1", "assets": [{}] * (BWR.MAX_ASSETS + 1)}
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            BWR._validate_runtime_manifest(too_many)
        self.assertEqual(caught.exception.code, "package_asset_limit")

    def test_material_dependency_must_be_texture(self):
        manifest = {"schema": "blackwing_asset_package/1", "assets": [
            {"id": "bw.test.model", "kind": "model", "files": [{
                "path": "data/a", "bytes": 1, "sha256": "0" * 64}], "dependencies": []},
            {"id": "bw.test.material", "kind": "material", "files": [{
                "path": "data/b", "bytes": 1, "sha256": "1" * 64}], "dependencies": ["bw.test.model"]},
        ]}
        with self.assertRaises(BWR.RuntimeSDKError) as caught:
            BWR._validate_runtime_manifest(manifest)
        self.assertEqual(caught.exception.code, "dependency_kind_mismatch")

    def test_failed_multi_asset_unload_is_atomic_and_retryable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, _ = self.package(root, world=True)
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost(fail_unload_on="bw.test.model")
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                sdk.register_package(package)
                assets_before = dict(host.assets)
                registry_before = json.dumps({key: vars(value) for key, value in sdk.registry.entries.items()}, sort_keys=True, default=str)
                refs_before = json.loads(json.dumps(sdk.registry.package_refs))
                bytes_before = sdk._bytes
                handles_before = dict(sdk._handle_by_id)
                with self.assertRaises(BWR.RuntimeSDKError) as caught:
                    sdk.release_package(package.fingerprint)
                self.assertEqual(caught.exception.code, "mock_unregistration_failed")
                self.assertEqual(host.assets, assets_before)
                self.assertEqual(json.dumps({key: vars(value) for key, value in sdk.registry.entries.items()}, sort_keys=True, default=str), registry_before)
                self.assertEqual(sdk.registry.package_refs, refs_before)
                self.assertEqual(sdk._bytes, bytes_before)
                self.assertEqual(sdk._handle_by_id, handles_before)
                host.fail_unload_on = None
                result = sdk.release_package(package.fingerprint)
                self.assertEqual(len(result["released"]), 6)
                self.assertEqual(host.assets, {})

    def test_backend_without_atomic_batch_unload_fails_closed_before_mutation(self):
        class NonAtomicHost(BWR.MockHost):
            unregister_many = None

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            archive, _ = self.package(root)
            with BWR.read_bwzone(archive) as package:
                host = NonAtomicHost()
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                sdk.register_package(package)
                with self.assertRaises(BWR.RuntimeSDKError) as caught:
                    sdk.release_package(package.fingerprint)
                self.assertEqual(caught.exception.code, "atomic_unload_unsupported")
                self.assertEqual(len(host.assets), 3)
                self.assertEqual(len(sdk.registry.package_refs[package.fingerprint]), 1)
                self.assertEqual(len(sdk.registry.entries), 3)

    def test_failed_stream_unload_keeps_room_key_mounted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "room"
            archive, _ = self.package(root)
            with BWR.read_bwzone(archive) as package:
                host = BWR.MockHost(fail_unload_on="bw.test.model")
                sdk = BWR.RuntimeSDK(host)
                sdk.initialize()
                sdk.stream_update({"room": package}, lambda _key: True)
                with self.assertRaises(BWR.RuntimeSDKError):
                    sdk.stream_update({"room": package}, lambda _key: False)
                self.assertEqual(sdk._stream_keys, {"room": package.fingerprint})
                self.assertEqual(len(host.assets), 3)


if __name__ == "__main__":
    unittest.main()
