import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import bw_map_copy_paste as copy_paste


MAP_SOURCE = '''iwmap 4
// entity 0
{
"classname" "worldspawn"
// brush 0
{
( 0 0 0 ) ( 0 1 0 ) ( 1 1 0 ) test 0 0 0 1 1
( 0 0 1 ) ( 1 0 1 ) ( 1 1 1 ) test 0 0 0 1 1
( 0 0 0 ) ( 1 0 0 ) ( 1 0 1 ) test 0 0 0 1 1
( 0 1 0 ) ( 0 1 1 ) ( 1 1 1 ) test 0 0 0 1 1
( 0 0 0 ) ( 0 0 1 ) ( 0 1 1 ) test 0 0 0 1 1
( 1 0 0 ) ( 1 1 0 ) ( 1 1 1 ) test 0 0 0 1 1
}
}
'''


class MapCopyPasteTests(unittest.TestCase):
    def make_mod(self, mods, mod_id, host):
        mod = mods / mod_id
        (mod / "lua").mkdir(parents=True)
        (mod / "images").mkdir()
        (mod / "mod.json").write_text(json.dumps({"name": mod_id, "description": "Adds custom map rows"}), encoding="utf-8")
        (mod / "lua" / "menu.lua").write_text(f'local MAP = "{host}"\nlocal DESC = "Original map description"\n', encoding="utf-8")
        (mod / "images" / f"{mod_id}_card.png").write_bytes(b"ORIGINAL CARD ART")
        return mod

    def test_copies_whole_project_once_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source = base / "source" / "blackwing_station"
            source.mkdir(parents=True)
            for name in ("east.map", "west.map"):
                (source / name).write_text(MAP_SOURCE, encoding="utf-8")
            before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
            mods = base / "mods"
            station = self.make_mod(mods, "blackwing_station", "zm_sat_firefly")
            workspace = base / "client"
            report = copy_paste.copy_project(source, workspace, dependency_roots=[], mods_root=mods)
            registration = report["selector_registration"]
            self.assertEqual(report["original_source_modified"], False)
            self.assertEqual(report["native_loading_verified"], False)
            self.assertEqual(registration["name"], "Blackwing Station")
            self.assertEqual(registration["package_count"], 2)
            self.assertEqual(registration["package_path"], registration["package_manifest"])
            self.assertTrue(registration["session_options"]["solo"])
            self.assertTrue(registration["session_options"]["private_coop"])
            self.assertEqual(registration["menu_styles"], ["BO1 Classic", "Blackwing Galaxy"])
            self.assertEqual(registration["host_map_mode"]["host_maps"], ["zm_sat_firefly"])
            self.assertEqual(registration["artwork_source"], "existing Kronos mod original")
            self.assertEqual(Path(registration["artwork_path"]).read_bytes(), b"ORIGINAL CARD ART")
            with zipfile.ZipFile(workspace / "maps" / "converted" / "blackwing_station" / "east.bwmap.zip") as package:
                converted = json.loads(package.read("map_intermediate.json"))
            self.assertEqual(converted["geometry_reconciliation"]["source_brush_count"], 1)
            state = json.loads((workspace / "data" / "client_state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["maps"]), 1)
            self.assertFalse(state["maps"][0]["in_game_menu_visible"])
            self.assertFalse(state["maps"][0]["playable"])
            self.assertFalse(state["maps"][0]["original_map_mode"]["playable"])
            self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()})
            self.assertTrue(station.exists())

    def test_does_not_register_partial_failed_batch(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source = base / "source" / "mustafar"
            source.mkdir(parents=True)
            (source / "room.map").write_text(MAP_SOURCE, encoding="utf-8")
            fake = {"maps": [{"map": "room.map", "status": "failed"}], "selector_registration": {"name": "Mustafar"}}
            with patch.object(copy_paste.bw_batch_convert, "convert_project", return_value=fake):
                with self.assertRaises(copy_paste.CopyPasteError):
                    copy_paste.copy_project(source, base / "client", dependency_roots=[], mods_root=base / "mods")
            self.assertFalse((base / "client" / "data" / "client_state.json").exists())

    def test_refuses_overlapping_source_and_client_workspace(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            root.mkdir()
            (root / "x.map").write_text(MAP_SOURCE, encoding="utf-8")
            with self.assertRaises(copy_paste.CopyPasteError):
                copy_paste.copy_project(root, root / "client", dependency_roots=[], mods_root=Path(td) / "mods")


if __name__ == "__main__":
    unittest.main()
