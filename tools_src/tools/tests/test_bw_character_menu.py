"""Synthetic operator configuration and log tests. Never starts BO7."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bw_character_menu as menu


class OperatorChecks(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.mods = Path(td.name) / "mods"
        self.pack = self.mods / "sample"
        self.pack.mkdir(parents=True)
        self.row = (9, "Test", "sample", "bw_ch_test", "sample", "zone")
        self.cfg = self.mods.parent / "mods.json"
        self.cfg.write_text(json.dumps({"enabled": {"sample": True, "base": True}}))
        (self.pack / "mod.ff").write_bytes(b"test")
        self.meta = self.pack / "mod.json"
        self.meta.write_text('{"zone_load":"per_map","requires":["base"]}')

    def audit(self, host=None):
        return menu.audit(self.mods, [self.row], menu.block([self.row]), host)

    def test_unfiltered(self):
        self.assertEqual(self.audit()["eligible"], [self.row])
        self.assertEqual(self.audit()["stale"], [])

    def test_disabled_and_dependency(self):
        self.cfg.write_text('{"enabled":{"sample":false}}')
        self.assertEqual(self.audit()["stale"], [9])
        self.assertEqual(len(self.audit()["packs"]["sample"]["reasons"]), 2)

    def test_map(self):
        self.meta.write_text('{"zone_load":"per_map","zone_maps":["zm_test"]}')
        self.assertEqual(self.audit()["eligible"], [])
        self.assertEqual(self.audit("zm_other")["eligible"], [])
        self.assertEqual(self.audit("zm_test")["eligible"], [self.row])

    def test_four_maps_are_not_every_map(self):
        self.meta.write_text('{"zone_load":"per_map","zone_maps":["zm_a","zm_b","zm_c","zm_d"]}')
        self.assertEqual(self.audit()["eligible"], [self.row])
        self.assertEqual(self.audit("zm_d")["eligible"], [self.row])
        self.assertEqual(self.audit("zm_other")["packs"]["sample"]["reasons"], ["map restricted"])

    def test_switched_off_pack_is_shown(self):
        models = '{"zone":"%s","models":[{"name":"bw_ch_test"}]}'
        (self.pack / "bw_models.json").write_text(models % "one")
        self.cfg.write_text('{"enabled":{"sample":false}}')
        self.assertEqual(menu.installed_models(self.mods), {})
        self.assertEqual(menu.installed_models(self.mods, enabled_only=False), {"bw_ch_test": ("sample", "one")})
        self.assertIn("disabled", self.audit()["packs"]["sample"]["reasons"])

    def test_switched_on_pack_wins(self):
        models = '{"zone":"%s","models":[{"name":"bw_ch_test"}]}'
        (self.pack / "bw_models.json").write_text(models % "one")
        old = self.mods / "z_old"
        old.mkdir()
        (old / "bw_models.json").write_text(models % "old")
        self.cfg.write_text('{"enabled":{"sample":true,"z_old":false}}')
        self.assertEqual(menu.installed_models(self.mods, enabled_only=False), {"bw_ch_test": ("sample", "one")})

    def test_invalid_config(self):
        self.cfg.write_text("invalid")
        self.assertEqual(self.audit()["eligible"], [])

    def test_missing_file(self):
        (self.pack / "mod.ff").unlink()
        self.assertEqual(self.audit()["stale"], [9])

    def test_game_open(self):
        with patch.object(menu, "game_closed", return_value=False):
            with self.assertRaises(SystemExit):
                menu.write_checked(self.meta, self.meta.read_text(), "changed")
        self.assertNotEqual(self.meta.read_text(), "changed")

    def test_menu_drift(self):
        with patch.object(menu, "game_closed", return_value=True):
            with self.assertRaises(SystemExit):
                menu.write_checked(self.meta, "old", "changed")

    def evidence(self, *lines):
        return menu.appearance_evidence("k1 mod: blackwing operators: " + x for x in lines)

    pick = "picked hero 9 look=9 skin= hero= Test body=bw_ch_test f7sync=true"
    result = "hero gsc: BODY bw_ch_test [model now bw_ch_test] | hero 9 why spawn"

    def test_match_and_late_echo(self):
        r = self.evidence(self.pick, self.result, "in match: bw_hero=9 skin=- body=bw_ch_test playas=0")
        self.assertEqual(r["observed"], "bw_ch_test")

    def test_wrong_actual_body(self):
        r = self.evidence(self.pick, self.result.replace("now bw_ch_test", "now stock"))
        self.assertEqual(r["status"], "Model mismatch")

    def test_no_stale_results(self):
        self.assertIsNone(self.evidence(self.pick, self.result, self.pick)["observed"])
        self.assertIsNone(self.evidence(self.pick, self.result.replace("hero 9", "hero 8"))["observed"])
        self.assertIsNone(self.evidence(self.pick, self.result, "loaded (new)")["hero"])

    def test_stock(self):
        r = self.evidence(self.pick, self.result, "hero gsc: NONE hero 9 stock operator")
        self.assertIsNone(r["observed"])


if __name__ == "__main__":
    unittest.main()
