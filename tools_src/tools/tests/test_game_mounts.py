import json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import bw_game_mounts as M


def snapshot(folder):
    return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in Path(folder).rglob("*")}


class MountTest(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name)
        self.lib = self.d / "lib"; self.base = self.d / "base"; self.base.mkdir()
        bo3 = self.lib / "Call of Duty Black Ops III"; (bo3 / "zone").mkdir(parents=True); (bo3 / "BlackOps3.exe").write_bytes(b"MZ")
        fake = self.lib / "Call of Duty Black Ops"; (fake / "zone").mkdir(parents=True)          # no exe, no zone/Common: not BO1
        gh = self.lib / "Call of Duty Ghosts"; gh.mkdir(); (gh / "iw6mp64_ship.exe").write_bytes(b"MZ")

    def tearDown(self):
        self.t.cleanup()

    def test_merge_defaults_old_config(self):
        c = M.merge_defaults({"mounted_games": {"bo3": "X:/bo3"}, "game_mounts": {"bo1": {"enabled": True, "asset_toggles": {"hud": True}}}})
        self.assertEqual(c["game_mounts"]["bo1"]["asset_toggles"], {"maps": True, "weapons": True, "operators": True, "hud": True})
        self.assertEqual(c["game_mounts"]["bo3"]["path"], "X:/bo3")
        self.assertEqual(c["game_mounts"]["bo4"]["asset_toggles"], M.DEFAULT_TOGGLES)
        self.assertEqual(set(c["game_mounts"]), set(M.GAMES))

    def test_scan_is_read_only_and_strict(self):
        before = snapshot(self.lib)
        found = M.scan([self.lib], [])
        self.assertEqual(set(found), {"bo3", "ghosts"})
        self.assertEqual(before, snapshot(self.lib))

    def test_install_path_migration_and_folder_markers(self):
        older = {"bo3": {"path": str(self.lib / M.GAMES["bo3"][1][0])}}
        config = M.merge_defaults({"game_mounts": older})
        self.assertEqual(older["bo3"]["install_path"], older["bo3"]["path"])
        self.assertTrue(all(g["enabled"] is False for g in older.values()))
        for key, marker in [("bo1", "zone/Common"), ("bo2", "zone/all"), ("bo4", "Data")]:
            game = self.lib / M.GAMES[key][1][0]
            (game/marker).mkdir(parents=True)
            older[key] = {"install_path": str(game), "enabled": True}
            self.assertIn(key, M.active(config))
        self.assertEqual(set(M.scan([self.lib], [self.lib])), set(M.GAMES))
        self.assertFalse(M.is_mounted("bo3", older["bo1"]["install_path"]))
        self.assertEqual(M.games_for(config, "hud"), [])

    def test_invalid_or_duplicate_bindings_never_replaced(self):
        target = self.base / "mount_manifest.json"
        for text in ("{", '{"asset_bindings":"oops"}', json.dumps({"asset_bindings": [
                {"asset_type":"weapon", "target_slot":"Primary"},
                {"asset_type":"map", "target_slot":" primary "}]})):
            target.write_text(text)
            with self.assertRaises(ValueError):
                M.write_manifest(self.base, {})
            self.assertEqual(target.read_text(), text)

    def test_game_directory_output_refused(self):
        config = M.merge_defaults({})
        M.apply_scan(config, M.scan([self.lib], []))
        game = Path(config["game_mounts"]["bo3"]["install_path"])
        before = snapshot(game)
        with self.assertRaises(ValueError):
            M.write_manifest(game, config)
        with self.assertRaises(ValueError):
            M.save_preset(game, M.make_preset("Test", M.empty_loadout()), config)
        self.assertEqual(snapshot(game), before)

    def test_mixed_preset(self):
        cfg = M.merge_defaults({})
        M.apply_scan(cfg, M.scan([self.lib], []))
        for key in ("bo3", "ghosts"):
            cfg["game_mounts"][key]["enabled"] = True
        cfg["game_mounts"]["ghosts"]["asset_toggles"]["hud"] = True
        lo = M.empty_loadout()
        for slot, game in zip(M.SLOT_ASSET, ("bo3", "ghosts", "bo3", "ghosts")):
            lo[slot] = dict(source_game=game, id=slot+"_fixture")
        lo.update(tactical="t", lethal="l", perks=["a","b","c"])
        preset = M.make_preset("Mixed", lo)
        path = M.save_preset(self.base, preset, cfg)
        self.assertEqual(json.loads(path.read_bytes())["loadout"], lo)
        self.assertEqual(preset["source_mounts"], ["bo3", "ghosts"])
        cfg["game_mounts"]["ghosts"]["asset_toggles"]["hud"] = False
        with self.assertRaisesRegex(ValueError, "hud_theme"):
            M.save_preset(self.base, preset, cfg)

    def test_manifest_bak_and_toggles(self):
        c = M.merge_defaults({}); M.apply_scan(c, M.scan([self.lib], []))
        c["game_mounts"]["bo3"]["enabled"] = True; c["game_mounts"]["bo3"]["asset_toggles"]["maps"] = False
        c["game_mounts"]["bo1"]["enabled"] = True                     # switched on but not found
        p, m = M.write_manifest(self.base, c)
        self.assertFalse((self.base / "mount_manifest.json.bak").exists())
        self.assertEqual([x["game_id"] for x in m["mounts"]], ["bo3"])
        self.assertEqual(m["mounts"][0]["asset_toggles"], {"maps": False, "weapons": True, "operators": True, "hud": False})
        self.assertTrue(m["mounts"][0]["verified_read_only"]); self.assertIn("BlackOps3.exe", m["mounts"][0]["detected_markers"])
        self.assertEqual(m["skipped"][0]["game_id"], "bo1")
        M.write_manifest(self.base, c)
        self.assertTrue((self.base / "mount_manifest.json.bak").exists())
        self.assertEqual(M.mounts_line(c), "Game Mounts: bo3 (weapons, operators)")

    def test_binding_clash_keeps_old_file(self):
        c = M.merge_defaults({}); M.write_manifest(self.base, c)
        old = (self.base / "mount_manifest.json").read_text(encoding="utf-8")
        d = json.loads(old); d["asset_bindings"] = [{"kind": "map", "target_slot": "zm_a"}, {"kind": "weapon", "target_slot": "zm_a"}]
        (self.base / "mount_manifest.json").write_text(json.dumps(d), encoding="utf-8")
        with self.assertRaises(ValueError):
            M.write_manifest(self.base, c)

    def test_presets(self):
        c = M.merge_defaults({}); M.apply_scan(c, M.scan([self.lib], []))
        c["game_mounts"]["bo3"]["enabled"] = True; c["game_mounts"]["ghosts"]["enabled"] = True
        self.assertEqual(M.games_for(c, "weapons"), ["bo3", "ghosts"]); self.assertEqual(M.games_for(c, "hud"), [])
        lo = M.empty_loadout(); lo["primary_weapon"] = {"source_game": "bo3", "id": "ray_gun"}; lo["perks"] = ["a", "", "b"]
        p = M.make_preset("Test One", lo)
        M.save_preset(self.base, p, c); M.save_preset(self.base, p, c)
        d = M.presets_dir(self.base)
        self.assertTrue((d / "Test One.json").is_file() and (d / "Test One.json.bak").is_file())
        self.assertEqual(M.load_preset(self.base, "Test One")["loadout"]["perks"], ["a", "b"])
        self.assertEqual(p["source_mounts"], ["bo3"])
        lo["hud_theme"] = {"source_game": "bo3", "id": "x"}                     # hud is off for bo3
        self.assertTrue(M.check_preset(M.make_preset("t2", lo), c))
        c["game_mounts"]["bo3"]["enabled"] = False
        self.assertTrue(any("not mounted" in b for b in M.check_preset(p, c)))
        self.assertTrue(M.check_preset(M.make_preset("../bad", M.empty_loadout()), c))
        self.assertEqual(M.list_presets(self.base), ["Test One"])


if __name__ == "__main__":
    unittest.main()
