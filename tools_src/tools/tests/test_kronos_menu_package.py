import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import kronos_menu_package as package


class MenuPackageTests(unittest.TestCase):
    def make_mod(self, root, mod_id, name, host):
        mod = root / "mods" / mod_id
        (mod / "lua").mkdir(parents=True)
        (mod / "images").mkdir()
        (mod / "scripts").mkdir()
        (mod / "mod.json").write_text(json.dumps({"name": name, "description": f"{name} Zombies playlist entry"}), encoding="utf-8")
        (mod / "lua" / "menu.lua").write_text(f'local MAP = "{host}"\n', encoding="utf-8")
        (mod / "scripts" / "entry.gsc").write_text("main() {}\n", encoding="utf-8")
        (mod / "images" / f"{mod_id}_card.png").write_bytes(b"PNG fixture")
        return mod

    def test_packages_mod_sources_art_hashes_and_mode_status(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            station = self.make_mod(root, "blackwing_station", "Blackwing Station", "zm_sat_firefly")
            mustafar = self.make_mod(root, "mustafar_survival", "Mustafar", "zm_sat_ruby")
            before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (*station.rglob("*"), *mustafar.rglob("*")) if p.is_file()}
            output = root / "staging" / "menu.zip"
            result = package.build_package(root / "mods", output)
            self.assertTrue(result["source_mods_unchanged"])
            self.assertFalse(result["official_game_files_modified"])
            self.assertFalse(result["menu_visibility_verified"])
            self.assertFalse(result["original_map_playable"])
            self.assertTrue(result["restart_required"])
            self.assertEqual(result["mods"], 2)
            self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before})
            with zipfile.ZipFile(output) as zf:
                self.assertIsNone(zf.testzip())
                manifest = json.loads(zf.read("blackwing_menu_test_manifest.json"))
                self.assertIn("mods/blackwing_station/images/blackwing_station_card.png", zf.namelist())
                self.assertIn("mods/mustafar_survival/images/mustafar_survival_card.png", zf.namelist())
            rows = {r["mod_id"]: r for r in manifest["mods"]}
            self.assertEqual(rows["blackwing_station"]["host_map_mode"]["host_maps"], ["zm_sat_firefly"])
            self.assertEqual(rows["mustafar_survival"]["host_map_mode"]["host_maps"], ["zm_sat_ruby"])
            self.assertFalse(rows["blackwing_station"]["original_map_mode"]["playable"])
            self.assertEqual(rows["blackwing_station"]["session_options"]["private_coop"], "not_verified")
            self.assertTrue(all("sha256" in f for r in rows.values() for f in r["files"]))

    def test_refuses_live_mods_output_folder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_mod(root, "blackwing_station", "Station", "zm_sat_firefly")
            self.make_mod(root, "mustafar_survival", "Mustafar", "zm_sat_ruby")
            with self.assertRaises(package.PackageError):
                package.build_package(root / "mods", root / "mods" / "test.zip")

    def test_rejects_missing_original_artwork(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            station = self.make_mod(root, "blackwing_station", "Station", "zm_sat_firefly")
            self.make_mod(root, "mustafar_survival", "Mustafar", "zm_sat_ruby")
            (station / "images" / "blackwing_station_card.png").unlink()
            with self.assertRaises(package.PackageError):
                package.build_package(root / "mods", root / "out.zip")


if __name__ == "__main__":
    unittest.main()
