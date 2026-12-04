import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parents[1] / "bo7_native" / "acceptance_suite_v2" / "native_loader_acceptance_suite"
VERIFIER_PATH = SUITE_ROOT / "verify_acceptance_suite.py"
spec = importlib.util.spec_from_file_location("bw_acceptance_suite_v2_verifier", VERIFIER_PATH)
verifier = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(verifier)


class AcceptanceSuiteV2HardeningTests(unittest.TestCase):
    def copy_suite(self, root: Path) -> Path:
        target = root / "native_loader_acceptance_suite"
        shutil.copytree(SUITE_ROOT, target)
        return target / "acceptance_manifest.json"

    def test_counts_are_derived_from_fixtures_and_mustafar_source_is_required(self):
        errors, counts = verifier.inspect_suite(SUITE_ROOT / "acceptance_manifest.json")
        self.assertEqual(errors, [])
        self.assertEqual(counts, {"meshes": 5, "textures": 3, "positive_gates": 9, "negative_gates": 4})

    def test_missing_mustafar_fixture_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = self.copy_suite(Path(td))
            (manifest.parent / "assets" / "bw_mustafar_room_slice.obj").unlink()
            errors, _ = verifier.inspect_suite(manifest)
            self.assertTrue(any("MISSING mesh bw_mustafar_room_slice" in e for e in errors))
            self.assertTrue(any("Mustafar source is missing" in e for e in errors))

    def test_missing_editable_mustafar_map_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = self.copy_suite(Path(td))
            (manifest.parent / "assets" / "zm_battlefront_mustafar.map").unlink()
            errors, _ = verifier.inspect_suite(manifest)
            self.assertTrue(any("MISSING editable Mustafar source map" in e for e in errors))

    def test_generic_cube_cannot_be_declared_as_mustafar_source(self):
        with tempfile.TemporaryDirectory() as td:
            manifest_path = self.copy_suite(Path(td))
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["meshes"]["bw_mustafar_room_slice"]["path"] = data["meshes"]["bw_accept_cube"]["path"]
            data["meshes"]["bw_mustafar_room_slice"]["sha256"] = data["meshes"]["bw_accept_cube"]["sha256"]
            data["meshes"]["bw_mustafar_room_slice"]["vertices"] = data["meshes"]["bw_accept_cube"]["vertices"]
            data["meshes"]["bw_mustafar_room_slice"]["triangles"] = data["meshes"]["bw_accept_cube"]["triangles"]
            data["mustafar_source"]["object_name"] = "bw_accept_cube"
            data["mustafar_source"]["minimum_vertices"] = 8
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            errors, _ = verifier.inspect_suite(manifest_path)
            self.assertTrue(any("aliases the generic cube placeholder" in e for e in errors))

    def test_manifest_counts_cannot_override_actual_mesh_counts(self):
        with tempfile.TemporaryDirectory() as td:
            manifest_path = self.copy_suite(Path(td))
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["meshes"]["bw_accept_cube"]["vertices"] = 999
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            errors, counts = verifier.inspect_suite(manifest_path)
            self.assertIn("OBJ vertices mismatch bw_accept_cube: actual=8 manifest=999", errors)
            self.assertEqual(counts["meshes"], 5)

    def test_unmanifested_mesh_or_texture_changes_actual_counts_and_fails(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = self.copy_suite(Path(td))
            assets = manifest.parent / "assets"
            shutil.copy2(assets / "bw_accept_cube.obj", assets / "extra.obj")
            errors, counts = verifier.inspect_suite(manifest)
            self.assertEqual(counts["meshes"], 6)
            self.assertTrue(any("OBJ fixture files on disk" in e for e in errors))

    def test_navigation_requires_computed_graph_connectivity(self):
        connected = {"nodes": ["a", "b", "c"], "edges": [["a", "b"], ["b", "c"]], "start": "a", "goal": "c",
                     "reported_connected": False}
        disconnected = {"nodes": ["a", "b", "c"], "edges": [["a", "b"]], "start": "a", "goal": "c",
                        "reported_connected": True}
        self.assertTrue(verifier._connected_path(connected))
        self.assertFalse(verifier._connected_path(disconnected))

    def test_run_challenge_uses_unique_nonce_bound_to_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first, second = root / "run1.json", root / "run2.json"
            self.assertEqual(verifier.prepare_run(first), 0)
            self.assertEqual(verifier.prepare_run(second), 0)
            a = json.loads(first.read_text(encoding="utf-8"))
            b = json.loads(second.read_text(encoding="utf-8"))
            self.assertNotEqual(a["nonce"], b["nonce"])
            self.assertEqual(a["manifest_sha256"], verifier.sha256(SUITE_ROOT / "acceptance_manifest.json"))

    def test_booleans_only_or_godot_report_cannot_pass_native_grade(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            challenge = {"run_id": "run", "nonce": "fresh", "manifest_sha256": verifier.sha256(SUITE_ROOT / "acceptance_manifest.json")}
            challenge_path = root / "challenge.json"
            challenge_path.write_text(json.dumps(challenge), encoding="utf-8")
            report = {"run_id": "run", "run_nonce": "fresh", "runtime_host": "BO7", "runtime_kind": "godot",
                      "mock_run": False,
                      "positive_results": {f"REQ-{i}": True for i in range(9)},
                      "negative_results": {f"NEG-{i}": {"result": "REJECTED"} for i in range(1, 5)}}
            report_path = root / "report.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(verifier.grade(str(report_path), str(challenge_path)), 1)

    def test_non_nonce_bound_raw_lines_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            challenge = {"run_id": "run", "nonce": "fresh", "manifest_sha256": verifier.sha256(SUITE_ROOT / "acceptance_manifest.json")}
            challenge_path = root / "challenge.json"
            challenge_path.write_text(json.dumps(challenge), encoding="utf-8")
            raw = root / "raw.jsonl"
            raw.write_text(json.dumps({"run_id": "other", "nonce": "stale", "test_id": "REQ-EXT-01", "observed": {}}) + "\n", encoding="utf-8")
            report = {"run_id": "run", "run_nonce": "fresh", "runtime_host": "BO7", "runtime_kind": "native",
                      "raw_evidence": {"path": raw.name, "sha256": verifier.sha256(raw)}}
            report_path = root / "report.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(verifier.grade(str(report_path), str(challenge_path)), 1)


if __name__ == "__main__":
    unittest.main()
