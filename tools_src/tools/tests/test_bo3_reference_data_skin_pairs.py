import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

import camo_maker as CM  # noqa: E402


class BO3ReferenceDataTests(unittest.TestCase):
    def test_gun_catalog_has_87_entries_and_separates_estimates(self):
        path = ROOT / "data" / "bo3_gun_facts.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["catalog_count"], 87)
        self.assertEqual(len(data["records"]), 87)
        ids = [item["id"] for item in data["records"]]
        self.assertEqual(len(ids), len(set(ids)))
        for item in data["records"]:
            for field in ("clip_ammo", "reserve_ammo", "reload_time_seconds"):
                estimate = item["blackwing_pack_estimates"][field]
                self.assertEqual(estimate["status"], "unverified_manual_estimate")
                self.assertEqual(estimate["source"]["path"], "tools/bo3_weapon_pack.py")
                self.assertGreater(estimate["source"]["line"], 0)
                self.assertIsNone(item["verified_bo3_facts"][field]["value"])
        self.assertEqual(data["records"][0]["id"], CM.bo3_weapon_catalog()[0]["id"])

    def test_kino_positions_have_traceable_mapents_provenance(self):
        data = json.loads((ROOT / "data" / "kino_bo3_details.json").read_text(encoding="utf-8"))
        source = next(item for item in data["sources"] if item["role"].startswith("Original extracted"))
        source_path = Path(source["path"])
        self.assertTrue(source_path.is_file())
        self.assertEqual(hashlib.sha256(source_path.read_bytes()).hexdigest(), source["sha256"])
        self.assertEqual(len(data["song_115"]["song_structs"]), 3)
        self.assertGreaterEqual(data["teleporter_rooms_and_destinations"]["extracted_count"], 20)
        self.assertEqual(len(data["portraits"]["entities"]), 5)
        self.assertEqual(len(data["film_reels"]["entities"]), 12)
        self.assertTrue(data["map_ents_markers"]["doors"])
        for collection in (data["song_115"]["song_structs"], data["radios"]["entities"],
                           data["film_reels"]["entities"], data["portraits"]["entities"]):
            for entity in collection:
                self.assertEqual(len(entity["origin"]), 3)
                self.assertTrue(all(math.isfinite(float(value)) for value in entity["origin"]))
        self.assertIsNone(data["hellhound_rounds"]["value"])
        self.assertIsNone(data["nova_crawler_rounds"]["value"])
        self.assertIsNone(data["prices"]["perk_prices"]["value"])
        self.assertIsNone(data["prices"]["trap_prices"]["value"])

    def test_registered_asset_port_exposes_both_modes_without_false_cloud_claim(self):
        registry = json.loads((ROOT / "tools" / "registry" / "bo3_asset_port.json").read_text(encoding="utf-8"))
        self.assertIn("data\\bo3_gun_facts.json", registry["data_files"])
        self.assertIn("data\\kino_bo3_details.json", registry["data_files"])
        self.assertEqual(registry["online_offline_status"]["offline"], "implemented_desktop_gui_and_local_packages")
        self.assertFalse(registry["online_offline_status"]["cloud_replication_verified"])
        gui = (ROOT / "tools" / "bo3_asset_port.pyw").read_text(encoding="utf-8")
        self.assertIn("BO3 Gun Skin Library (offline)", gui)
        self.assertIn("def ws_create", gui)


class BO3WeaponSkinPairTests(unittest.TestCase):
    def test_pair_creation_is_offline_and_keeps_original_source_hashes(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            normal, pap = base / "normal_source.png", base / "pap_source.png"
            Image.new("RGB", (64, 48), (40, 120, 220)).save(normal)
            Image.new("RGB", (48, 64), (220, 70, 30)).save(pap)
            with patch.object(CM, "WEAPON_SKINS", str(base / "packages")):
                result = CM.make_bo3_weapon_skin("raygun", "Field Test", str(normal), str(pap), size=64)
                folder = Path(result["path"])
                self.assertTrue((folder / "normal.png").is_file())
                self.assertTrue((folder / "pack_a_punch.png").is_file())
                self.assertTrue((folder / "preview.png").is_file())
                manifest = json.loads((folder / "skin.json").read_text(encoding="utf-8"))
                self.assertFalse(manifest["installed"])
                self.assertEqual(manifest["runtime_status"], "offline_asset_authoring_only_unverified")
                self.assertEqual(manifest["sources"]["normal"]["sha256"], hashlib.sha256(normal.read_bytes()).hexdigest())
                self.assertEqual(manifest["sources"]["pack_a_punch"]["sha256"], hashlib.sha256(pap.read_bytes()).hexdigest())
                self.assertNotIn(str(base), (folder / "skin.json").read_text(encoding="utf-8"))

    def test_existing_pair_is_never_silently_overwritten(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            normal, pap = base / "normal.png", base / "pap.png"
            Image.new("RGB", (32, 32), (20, 50, 80)).save(normal)
            Image.new("RGB", (32, 32), (80, 50, 20)).save(pap)
            with patch.object(CM, "WEAPON_SKINS", str(base / "packages")):
                result = CM.make_bo3_weapon_skin("raygun", "Keep", str(normal), str(pap), size=32)
                digest = hashlib.sha256(Path(result["path"], "normal.png").read_bytes()).hexdigest()
                with self.assertRaises(FileExistsError):
                    CM.make_bo3_weapon_skin("raygun", "Keep", str(pap), str(normal), size=32)
                self.assertEqual(hashlib.sha256(Path(result["path"], "normal.png").read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
