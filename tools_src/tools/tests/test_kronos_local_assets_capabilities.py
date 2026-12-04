import tempfile
import unittest
from pathlib import Path

from tools.bo7_native.kronos_local_assets import scan_local_kronos_assets


class KronosAssetCapabilityTests(unittest.TestCase):
    def test_folder_presence_is_not_promoted_to_runtime_support(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            assets = root / "Assets"
            for category in ("Audio", "Camos", "Images", "Lua", "MapEnts", "Rawfiles", "Scripts", "StringTable"):
                (assets / category).mkdir(parents=True)
            report = scan_local_kronos_assets(root)
        self.assertEqual(report["folder_presence_only_unconsumed"], ["MapEnts", "Rawfiles", "StringTable"])
        for category in report["folder_presence_only_unconsumed"]:
            row = report["categories"][category]
            self.assertTrue(row["exists"])
            self.assertFalse(row["runtime_consumed"])
            self.assertFalse(row["deployment_enabled"])
            self.assertFalse(row["live_verified"])
        self.assertFalse(report["world_texture_replacement_verified"])
        self.assertFalse(report["supports_custom_3d_models"])

    def test_mapents_export_is_labeled_offline_only(self):
        from tools.bo7_native.kronos_local_assets import stage_mapents_from_world
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "world").mkdir()
            (root / "world" / "test.world.json").write_text(
                '{"player_spawns":[{"origin":[1,2,3]}],"zombie_spawns":[]}', encoding="utf-8"
            )
            result = stage_mapents_from_world(root, root / "out")
            self.assertTrue(result["offline_reference_only"])
            self.assertFalse(result["deployment_enabled"])
            self.assertFalse(result["runtime_consumed"])
            self.assertTrue(Path(result["out_file"]).is_file())


if __name__ == "__main__":
    unittest.main()
