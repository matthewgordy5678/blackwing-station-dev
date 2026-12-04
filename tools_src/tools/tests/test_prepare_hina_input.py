import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import prepare_hina_input  # noqa: E402


class PrepareHinaInputTests(unittest.TestCase):
    def test_inventory_keeps_hina_poc_separate_from_public_writer_and_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            zone = root / "kino_probe" / "zone"
            zone.mkdir(parents=True)
            (zone / "kino_probe.ff").write_bytes(b"fixture fastfile bytes")
            (zone / "kino_probe.xpak").write_bytes(b"fixture xpak bytes")
            manifest = root / "candidate.json"

            result = prepare_hina_input.build(zone.parent, manifest, project_key="kino")
            saved = json.loads(manifest.read_text(encoding="utf-8"))

            self.assertEqual(result["version"], 3)
            self.assertEqual(saved["status"], "candidate_input_inventory_only_not_converted")
            self.assertTrue(saved["zone_tool_evidence"]["claim_status"].startswith("author_reported_demo"))
            self.assertFalse(saved["zone_tool_evidence"]["public_artifact_check"]["separate_bo7_ff_editor_source_or_release_found"])
            self.assertFalse(saved["zone_tool_evidence"]["public_artifact_check"]["public_x64_zt_2_matrix_lists_bo7_target"])
            self.assertEqual(saved["conversion_route"]["p1000_001_state"],
                             "blocked_public_artifact_and_registration_contract")
            self.assertEqual(saved["conversion_route"]["p1000_002_state"],
                             "blocked_no_compatible_public_writer_for_current_payload")
            self.assertFalse(saved["readiness"]["conversion_performed"])
            self.assertFalse(saved["readiness"]["bo7_loadable_package_created"])
            self.assertEqual((zone / "kino_probe.ff").read_bytes(), b"fixture fastfile bytes")
            self.assertEqual((zone / "kino_probe.xpak").read_bytes(), b"fixture xpak bytes")

    def test_existing_manifest_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            zone = root / "map" / "zone"
            zone.mkdir(parents=True)
            (zone / "map.ff").write_bytes(b"ff")
            (zone / "map.xpak").write_bytes(b"xpak")
            manifest = root / "candidate.json"
            manifest.write_text("preserve", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                prepare_hina_input.build(zone.parent, manifest)
            self.assertEqual(manifest.read_text(encoding="utf-8"), "preserve")


if __name__ == "__main__":
    unittest.main()
