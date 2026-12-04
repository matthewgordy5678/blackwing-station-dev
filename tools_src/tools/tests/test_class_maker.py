"""Blackwing Class Maker tests (12-01, claude-class-maker):  py -3.12 -m unittest tools/tests/test_class_maker.py
Writes only into temp folders (BW_CLASS_OUT); the BO7 compile runs when acts.exe exists, the pool check never."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import class_core as C  # noqa: E402


class ClassMakerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="classmaker_test_")
        os.environ["BW_CLASS_OUT"] = os.path.join(cls.tmp, "out")
        os.environ["BW_CLASS_NO_POOL"] = "1"
        cls.data = C.normalize(C.default_data())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        os.environ.pop("BW_CLASS_OUT", None)
        os.environ.pop("BW_CLASS_NO_POOL", None)

    def test_normalize_clamps_and_dedupes(self):
        d = C.normalize({"options": {"mode": "x", "pick_seconds": 99},
                         "classes": [{"name": "A|b", "armor": 9, "perks": ["Iron_Skin", "iron_skin"], "lethal": "nuke",
                                      "stock_perks": ["juggernog", "bogus"], "primary": {"gun": "ar_standard", "rarity": 7}},
                                     {"name": "A|b"}]})
        c = d["classes"][0]
        self.assertEqual(d["options"]["mode"], "refill")
        self.assertEqual(d["options"]["pick_seconds"], 30)
        self.assertEqual(c["name"], "Ab")
        self.assertEqual(c["armor"], 3)
        self.assertEqual(c["perks"], ["iron_skin"])
        self.assertEqual(c["lethal"], "")
        self.assertEqual(c["stock_perks"], ["juggernog"])
        self.assertEqual(c["primary"]["rarity"], 4)
        self.assertNotEqual(d["classes"][0]["id"], d["classes"][1]["id"])

    def test_default_classes_check_clean(self):
        e, _w = C.check(self.data)
        self.assertEqual(e, [])

    def test_check_flags_unknown_gun_and_perk(self):
        d = json.loads(json.dumps(self.data))
        d["classes"][0]["primary"]["gun"] = "no_such_gun"
        d["classes"][0]["perks"] = ["no_such_perk"]
        e, _w = C.check(d)
        self.assertTrue(any("no_such_gun" in x for x in e))
        self.assertTrue(any("no_such_perk" in x for x in e))

    def test_save_load_roundtrip(self):
        p = os.path.join(self.tmp, "classes.json")
        C.save(self.data, p)
        self.assertEqual(C.load(p)["classes"], self.data["classes"])

    def test_bo7_block_rules(self):
        blk = C.bo7_block(self.data)
        self.assertEqual(C.literal_zero_lines(blk), [])
        self.assertEqual(C.brace_problems(blk), [])
        rows = C.bo7_rows(self.data)
        self.assertEqual(len(rows), len(self.data["classes"]))
        for r in rows:
            self.assertEqual(len(r.split("|")), 21, r)
        self.assertIn("Iron Skin", rows[0])            # perks go by name (resolved in game)
        self.assertIn("specialty_juggernog", rows[0])

    def test_inject_is_idempotent(self):
        base = "x()\n{\n    level thread bw_gt_loop();\n}\n"
        a = C.inject(base, C.bo7_block(self.data))
        b = C.inject(a, C.bo7_block(self.data))
        self.assertEqual(a.count(C.BLOCK_BEGIN), 1)
        self.assertEqual(b.count(C.BLOCK_BEGIN), 1)
        self.assertEqual(b.count("bw_cl_main();"), 1)
        with self.assertRaises(ValueError):
            C.inject("nothing here", "blk")

    def test_bo7_build_staged_only(self):
        if not os.path.isfile(os.path.join(C.kronos_dir(), "mods", "blackwing_menu", "gsc_src", "zm_blackwing_weapons.gsc")):
            base = os.path.join(self.tmp, "w.gsc")
            with open(base, "w", encoding="utf-8") as fh:
                fh.write("main()\n{\n    level thread bw_gt_loop();\n}\n")
            os.environ["BW_CLASS_WEAPONS_GSC"] = base
            os.environ["BW_CLASS_NO_COMPILE"] = "1"
        try:
            r = C.build("bo7", self.data, pool=False)
        finally:
            os.environ.pop("BW_CLASS_WEAPONS_GSC", None)
            os.environ.pop("BW_CLASS_NO_COMPILE", None)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["out"].startswith(os.environ["BW_CLASS_OUT"]))
        self.assertTrue(all("kronos" not in f.lower() or f.startswith(os.environ["BW_CLASS_OUT"]) for f in r["files"]))
        self.assertTrue(os.path.isfile(os.path.join(r["out"], "README.txt")))

    def test_every_other_target_builds_and_lints(self):
        for g in C.GAMES[1:]:
            r = C.build(g, self.data)
            self.assertTrue(r["ok"], (g, r["checks"]))
            self.assertTrue(r["files"])
            with open(os.path.join(r["out"], "README.txt"), encoding="utf-8") as fh:
                txt = fh.read()
            if not C.installed(g):
                self.assertIn("UNVERIFIED", txt, g)

    def test_mp_weapon_names(self):
        self.assertEqual(C.mp_weapon("bo2", "an94", ["reflex", "extclip"]), "an94_mp+reflex+extclip")
        self.assertEqual(C.mp_weapon("iw4x", "m4", ["silencer", "acog"]), "m4_acog_silencer_mp")
        self.assertEqual(C.mp_weapon("iw5", "iw5_m4", ["xmags", "reflex"]), "iw5_m4_mp_reflex_xmags")
        self.assertEqual(C.mp_weapon("iw5", "iw5_msr", []), "iw5_msr_mp_msrscope")
        self.assertEqual(C.mp_weapon("cod4", "m16", ["acog", "gl"]), "m16_acog_mp")

    def test_map_rule_harvest_excluded_for_star_wars(self):
        d = json.loads(json.dumps(self.data))
        tr = next(c for c in d["classes"] if c["name"] == "Trooper")
        tr["maps"] = {"mode": "all", "list": []}
        _e, w = C.check(d)
        self.assertTrue(any("Harvest" in x for x in w))

    def test_menu_rows_and_apply(self):
        rows = C.menu_rows(self.data)
        class_row = next(row for row in rows if row["key"] == "CLASSES/Class")
        wonder_row = next(row for row in rows if row["key"] == "CLASSES/Wonder Weapon")
        self.assertEqual(class_row["export"]["dvar"], "bw_cl_pick")
        self.assertEqual(len(class_row["export"]["values"]), len(self.data["classes"]) + 1)
        self.assertEqual(wonder_row["export"]["dvar"], "bw_cl_ww")
        self.assertEqual(wonder_row["export"]["values"][0], "0")
        self.assertEqual(wonder_row["export"]["labels"][0], "OFF")
        lay = os.path.join(self.tmp, "layout.json")
        with open(lay, "w", encoding="utf-8") as fh:
            json.dump({"tabs": [{"id": "setup", "title": "MATCH SETUP", "rows": [{"key": "PLAY/X"}]},
                                {"id": "more", "title": "MORE", "rows": []}]}, fh)
        ok, _m = C.apply_menu(self.data, path=lay)
        ok2, _m = C.apply_menu(self.data, path=lay)
        self.assertTrue(ok and ok2)
        with open(lay, encoding="utf-8") as fh:
            L = json.load(fh)
        keys = [r["key"] for t in L["tabs"] for r in t["rows"]]
        self.assertEqual(keys.count("CLASSES/Class"), 1)
        self.assertIn("CLASSES/Class Mode", [r["key"] for r in L["tabs"][0]["rows"]])

    def test_menu_rows_pass_menu_maker_check(self):
        try:
            import menu_maker_core as M
        except Exception:  # noqa: BLE001
            self.skipTest("menu_maker_core not importable")
        L = {"tabs": [{"id": "setup", "title": "MATCH SETUP", "rows": C.menu_rows(self.data)}]}
        errs, _w, _n = M.check_layout(L, src="", audit={})
        self.assertEqual([e for e in errs if "CLASSES" in e or "custom row" in e], [])


if __name__ == "__main__":
    unittest.main()
