"""Tests for the WaW (T4) / BO1 (T5) targets of the core makers (12-01, claude-old-cod-waw-bo1).

    py -3.12 -m unittest tools/tests/test_oldcod_export.py -v      (from blackwing_bo7_prototype)

Writes only to a temp folder (BW_OLDCOD_EXPORT_OUT). Never runs a game / linker / Radiant; reads the owner's BO3
project read-only (map port test, skipped when it is not on this PC).
Checks: perk script (rows, every claimed trigger / effect handled, T4/T5 lint clean, untranslated list per game),
the lint catches T7 syntax, Map Maker export (old-format .map parses back, no guids, door wiring, spawners, perk
spots), the T7 -> T4/T5 converter on a small hand-made BO3 map, Mustafar start-area port (when the owner project is
here), box + rounds scripts, the model-limit check, map_maker_core --target waw/bo1 is wired.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
TMP = tempfile.mkdtemp(prefix="bw_oldcod_")
os.environ["BW_OLDCOD_EXPORT_OUT"] = TMP
import oldcod_target as OT  # noqa: E402
import perk_oldcod_gen as PG  # noqa: E402
import port_bo3_map_oldcod as PORT  # noqa: E402

T7_SAMPLE = """iwmap 4
"script_startingnumber" 0
"000_Global" flags expanded  active
"The Map" flags expanded
// entity 0
{
guid "{11111111-1111-1111-1111-111111111111}"
"classname" "worldspawn"
"lutmaterial" "luts_t7_default"
// brush 0
{
 guid "{22222222-2222-2222-2222-222222222222}"
 ( 64 64 0 ) ( -64 64 0 ) ( -64 -64 0 ) t7_metal_floor_square_pattern_01 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
 ( -64 -64 16 ) ( -64 64 16 ) ( 64 64 16 ) zm_outbreak_wall_01 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
 ( -64 -64 16 ) ( 64 -64 16 ) ( 64 -64 0 ) clip 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
 ( 64 -64 16 ) ( 64 64 16 ) ( 64 64 0 ) clip 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
 ( 64 64 16 ) ( -64 64 16 ) ( -64 64 0 ) clip 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
 ( -64 64 16 ) ( -64 -64 16 ) ( -64 -64 0 ) clip 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0
}
}
// entity 1
{
guid "{33333333-3333-3333-3333-333333333333}"
"classname" "script_struct"
"origin" "10 20 0"
"script_noteworthy" "riser_location"
"targetname" "start_spawners"
}
// entity 2
{
guid "{44444444-4444-4444-4444-444444444444}"
"classname" "misc_prefab"
"model" "_prefabs/zm/zm_core/vending_juggernaut_struct.map"
"origin" "0 0 0"
"angles" "0 90 0"
}
// entity 3
{
guid "{55555555-5555-5555-5555-555555555555}"
"classname" "misc_prefab"
"model" "_prefabs/zm/zm_core/vending_marathon_struct.map"
"origin" "32 0 0"
}
// entity 4
{
guid "{66666666-6666-6666-6666-666666666666}"
"classname" "volume_sun"
"grid_density" "32"
}
// entity 5
{
guid "{77777777-7777-7777-7777-777777777777}"
"classname" "misc_model"
"model" "p7_crate_plastic_tech_01"
"origin" "0 0 0"
}
// entity 6
{
guid "{88888888-8888-8888-8888-888888888888}"
"classname" "misc_prefab"
"model" "_prefabs/zm/zm_core/vending_weapon_upgrade_spawnable.map"
"origin" "5000 0 0"
}
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def setUpModule():
    """Reapply the module sandbox after other tests restore or clear this shared variable."""
    os.environ["BW_OLDCOD_EXPORT_OUT"] = TMP


class Perks(unittest.TestCase):
    def test_both_games(self):
        for g in OT.GAMES:
            res = PG.run(g)
            self.assertTrue(res["ok"], res["errors"])
            self.assertGreater(res["translated"], 190)
            self.assertEqual(res["translated"] + len(res["untranslated"]), res["perks"])
            gsc = open(os.path.join(res["out"], "maps", "_zm_bw_perks.gsc"), encoding="utf-8").read()
            self.assertEqual(PG.check_engine(gsc), [])
            self.assertEqual(OT.lint_gsc(gsc, g, extra_known={"maps"}), [])
            self.assertIn("maps\\_zombiemode_score::add_to_player_score", gsc)
            self.assertTrue(os.path.isfile(os.path.join(res["out"], "README.txt")))
            self.assertIn("UNVERIFIED", res["verified"] if not OT.find_install(g)[0] else "UNVERIFIED")
        waw = {u["id"] for u in PG.run("waw")["untranslated"]}
        bo1 = {u["id"] for u in PG.run("bo1")["untranslated"]}
        self.assertTrue(bo1 <= waw, "BO1 can do everything WaW can")

    def test_jump_only_bo1(self):
        self.assertNotIn("JumpButtonPressed", PG.make_gsc([], "waw")[0])
        self.assertIn("JumpButtonPressed", PG.make_gsc([], "bo1")[0])


class Lint(unittest.TestCase):
    def test_catches_t7(self):
        bad = "function foo()\n{\n    foreach(x in y) { }\n}\n"
        probs = OT.lint_gsc(bad, "waw")
        self.assertTrue(any("function" in p for p in probs))
        self.assertTrue(any("foreach" in p for p in probs))

    def test_catches_unknown_and_braces(self):
        probs = OT.lint_gsc("bar()\n{\n    nothere(1);\n", "bo1")
        self.assertTrue(any("unbalanced" in p for p in probs))
        self.assertTrue(any("nothere" in p for p in probs))


class Converter(unittest.TestCase):
    def test_sample(self):
        for g in OT.GAMES:
            text, conv = PORT.convert_text(T7_SAMPLE, g, owner_models={})
            probs, ents = PORT.validate_old(text)
            self.assertEqual(probs, [], g)
            self.assertNotIn("guid", text)
            self.assertNotIn("lutmaterial", text)
            cls = [dict(e["keys"]).get("classname") for e in ents]
            mm = OT.model_map(g)
            self.assertIn(mm["entities"]["zombie_spawner_class"], cls)
            self.assertNotIn("volume_sun", cls)
            self.assertIn("p7_crate_plastic_tech_01", conv.rep["dropped_models"])
            self.assertIn("zm_outbreak_wall_01", text)                  # owner material kept
            self.assertNotIn("t7_metal_floor", text)                     # stock T7 material -> caulk
            vend = [dict(e["keys"]) for e in ents if dict(e["keys"]).get("targetname") == "zombie_vending"]
            specs = {v.get("script_noteworthy") for v in vend}
            self.assertIn("specialty_armorvest", specs)
            if g == "waw":    # no Stamin-Up / PaP in WaW: Blackwing spot / marker
                self.assertNotIn("specialty_longersprint", specs)
                self.assertIn("bw_perk_machine", text)
                self.assertIn("bw_pap_spot", text)
            else:
                self.assertIn("specialty_longersprint", specs)
                self.assertIn("zombie_vending_upgrade", text)

    def test_crop(self):
        text, conv = PORT.convert_text(T7_SAMPLE, "bo1", owner_models={}, rects=[(-100, -100, 100, 100)], margin=0)
        self.assertNotIn("zombie_vending_upgrade", text)             # the PaP at x 5000 is outside
        self.assertEqual(conv.rep["counts"]["world_brushes"], 1)


class MapMaker(unittest.TestCase):
    def test_export_both(self):
        import export_to_oldcod as X
        proj = "imp_harvest_lf_v2"
        if not os.path.isfile(os.path.join(TOOLS, "..", "data", "maps", proj + ".json")):
            self.skipTest("no project " + proj)
        for g in OT.GAMES:
            r = X.export(proj, g, log=lambda *_: None)
            self.assertTrue(r["ok"], r["problems"])
            self.assertTrue(r["map"].startswith(TMP))
            text = open(r["map"], encoding="utf-8").read()
            probs, ents = PORT.validate_old(text)
            self.assertEqual(probs, [])
            self.assertGreater(r["counts"].get("zombie_spawners_from_structs", 0), 0)
            self.assertIn("add_adjacent_zone", open(os.path.join(r["out_dir"], "zone_links.gsc"), encoding="utf-8").read())

    def test_hub_props(self):
        import export_to_oldcod as X
        src = os.path.join(TOOLS, "..", "data", "maps", "imp_harvest_lf_v2.json")
        if not os.path.isfile(src):
            self.skipTest("no project")
        proj = json.load(open(src, encoding="utf-8"))
        proj["props"] = list(proj.get("props", [])) + [
            {"id": "hub1", "pos": [1, 2, 3], "yaw": 90, "waw_model": "bw_test_waw_model"},
            {"id": "hub2", "pos": [4, 5, 6], "yaw": 0, "bo1_model": "bw_test_bo1_model"}]
        p = os.path.join(TMP, "hubtest.json")
        json.dump(proj, open(p, "w", encoding="utf-8"))
        for g, want, other in (("waw", "bw_test_waw_model", "bw_test_bo1_model"), ("bo1", "bw_test_bo1_model", "bw_test_waw_model")):
            r = X.export(p, g, log=lambda *_: None)
            text = open(r["map"], encoding="utf-8").read()
            self.assertIn('"model" "%s"' % want, text)
            self.assertNotIn(other, text)

    def test_core_targets(self):
        import map_maker_core as M
        self.assertIn("waw", M.TARGETS)
        self.assertIn("bo1", M.TARGETS)
        self.assertTrue(callable(M.build_oldcod))


class MapPort(unittest.TestCase):
    def test_mustafar_start(self):
        src = os.path.join(PORT.OWNER_BO3, PORT.PRESETS["mustafar_start"]["map"])
        if not os.path.isfile(src):
            self.skipTest("owner BO3 project not on this PC")
        pr = PORT.PRESETS["mustafar_start"]
        for g in OT.GAMES:
            r = PORT.port(g, src, pr["name"], pr["title"], pr["rects"], pr["keep_zones"])
            self.assertTrue(r["ok"], r["problems"])
            self.assertGreater(r["counts"]["world_brushes"], 50)
            self.assertIn("info_volume", r["counts"])
            rep = json.load(open(os.path.join(r["out"], "models_check.json"), encoding="utf-8"))
            self.assertTrue(rep["models"])
            # nothing but our own text output in the folder (no copied models / textures)
            for base, _d, files in os.walk(r["out"]):
                for f in files:
                    self.assertTrue(f.endswith((".map", ".gsc", ".txt", ".json", ".md")), f)

    def test_limits(self):
        lim = OT.model_map("waw")["limits"]
        d = tempfile.mkdtemp(dir=TMP)
        p = os.path.join(d, "big.xmodel_export")
        with open(p, "w") as fh:
            fh.write("MODEL\nVERSION 6\nNUMBONES 200\nNUMVERTS 70000\nNUMFACES 90000\nNUMMATERIALS 1\n")
        r = PORT.check_model("big", p, lim)
        self.assertEqual(r["verdict"], "must be simplified")
        self.assertEqual(len(r["why"]), 3)


class BoxRounds(unittest.TestCase):
    def test_both(self):
        import zm_oldcod_gen as Z
        for g in OT.GAMES:
            r = Z.run(g, "mustafar")
            self.assertTrue(r["ok"], r["errors"])
            self.assertLessEqual(r["rounds"]["max_alive"], 24)
            box = open(os.path.join(r["out"], "maps", "_zm_bw_box.gsc"), encoding="utf-8").read()
            self.assertIn("include_weapon(", box)
            self.assertEqual("weapon_weighting_funcs" in box, g == "bo1" and bool(r["guns"]))


if __name__ == "__main__":
    unittest.main()
