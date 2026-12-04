"""Tests for the Call of Duty coverage work (12-01, claude-cod-coverage):
data\\game_targets.json + tools\\game_targets.py, oldcod_content_gen.py (WaW / BO1), iw_classic_gen.py (CoD4 / CoD2),
the Menu Maker's new targets and coverage_matrix.py. Offline: every export goes to a temp folder.

    py -3.12 -m unittest tools/tests/test_cod_coverage.py
"""
import glob
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import game_targets as GT  # noqa: E402
import oldcod_target as OT  # noqa: E402
import oldcod_content_gen as OC  # noqa: E402
import iw_classic_gen as IC  # noqa: E402

def rd(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


SMALL_PROJECT = "imp_gen_classic_medium_11"


class TempOut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_cov_")
        self.env = {k: os.environ.get(k) for k in ("BW_OLDCOD_EXPORT_OUT", "BW_IWCLASSIC_EXPORT_OUT", "BW_TARGET")}
        os.environ["BW_OLDCOD_EXPORT_OUT"] = self.tmp
        os.environ["BW_IWCLASSIC_EXPORT_OUT"] = self.tmp
        os.environ.pop("BW_TARGET", None)

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestTargets(unittest.TestCase):
    def test_data_path_uses_pyinstaller_bundle_root(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as root:
            data_dir = os.path.join(root, "data")
            os.makedirs(data_dir)
            catalog = os.path.join(data_dir, "game_targets.json")
            with open(catalog, "w", encoding="utf-8") as fh:
                fh.write("{}")
            with mock.patch.object(GT.sys, "_MEIPASS", root, create=True):
                self.assertEqual(os.path.normcase(GT.default_data_path()), os.path.normcase(catalog))

    def test_map_maker_registry_includes_dynamic_tab_modules(self):
        registry = os.path.join(TOOLS, "registry", "map_maker.json")
        with open(registry, encoding="utf-8-sig") as fh:
            entry = __import__("json").load(fh)
        source = rd(os.path.join(TOOLS, "map_maker.pyw"))
        dynamic = {m.group(1) for m in re.finditer(r'self\.tmod\("([^"]+)"\)', source)}
        packaged = {os.path.splitext(os.path.basename(x))[0] for x in entry.get("helpers", [])}
        self.assertTrue(dynamic, "expected to find dynamic map maker imports")
        self.assertEqual(dynamic - packaged, set(), "Map Maker registry must bundle every dynamically loaded tab module")

    def test_list_and_blocked(self):
        self.assertEqual(list(GT.ORDER), list(GT.targets().keys()))
        for bad in ("BO4", "Cold War", "vanguard", "mw2019", "MW2022", "bo6", "warzone"):
            with self.assertRaises(ValueError):
                GT.key_of(bad)
        self.assertEqual(GT.key_of("WaW"), "waw")
        self.assertEqual(GT.key_of("T5"), "bo1")
        self.assertEqual(GT.key_of("MW2"), "iw4x")
        self.assertEqual(GT.key_of("CoD4"), "cod4")

    def test_every_usable_backend_exists(self):
        for tool, row in GT.load()["tools"].items():
            for g in GT.ORDER:
                self.assertIn(row.get(g), ("done", "partial", "na", "gap"), "%s/%s" % (tool, g))
                be = (row.get("_backends") or {}).get(g)
                if row.get(g) in GT.USABLE and be:
                    self.assertTrue(os.path.isfile(os.path.join(TOOLS, be)), "%s/%s backend %s" % (tool, g, be))

    def test_capabilities_honest(self):
        T = GT.targets()
        for g in ("iw4x", "iw5", "cod4", "cod2"):
            self.assertFalse(T[g]["zombies"], g)
        for g in ("waw", "bo1", "bo2", "cod4", "cod2", "iw4x", "iw5"):
            self.assertFalse(T[g]["caps"]["gums"], g)
        for tool in ("gum_maker",):
            for g in ("waw", "bo1", "bo2", "cod4", "cod2"):
                self.assertEqual(GT.support(tool, g), "na")
        for tool, row in GT.load()["tools"].items():      # no zombie tool claims an MP-only game
            if tool in ("ee_maker", "hud_maker", "round_maker", "box_maker", "perk_machine_maker", "gum_maker"):
                for g in ("cod4", "cod2"):
                    self.assertEqual(row[g], "na", "%s/%s" % (tool, g))

    def test_initial_target(self):
        self.assertEqual(GT.initial_target("text_maker", argv=["x"]), "BO7")
        self.assertEqual(GT.initial_target("text_maker", argv=["x", "--target", "waw"]), "WaW")
        self.assertEqual(GT.initial_target("text_maker", argv=["x", "--target=CoD2"]), "CoD2")
        self.assertEqual(GT.initial_target("gum_maker", argv=["x", "--target", "WaW"]), "BO7")   # gums: no WaW
        self.assertEqual(GT.initial_target("text_maker", argv=["x", "--target", "BO4"]), "BO7")  # blocked -> default
        old = os.environ.get("BW_TARGET")
        try:
            os.environ["BW_TARGET"] = "BO1"
            self.assertEqual(GT.initial_target("enemy_maker", argv=["x"]), "BO1")
        finally:
            if old is None:
                os.environ.pop("BW_TARGET", None)
            else:
                os.environ["BW_TARGET"] = old

    def test_labels_for(self):
        self.assertEqual(GT.labels_for("text_maker", only=("bo7", "bo3", "waw", "bo1", "cod4", "cod2")),
                         ("BO7", "BO3", "WaW", "BO1", "CoD4", "CoD2"))
        self.assertNotIn("CoD4", GT.labels_for("hud_maker"))
        self.assertEqual(GT.labels_for("gum_maker"), ("BO7", "BO3"))
        self.assertTrue(GT.is_other("WaW") and not GT.is_other("BO3") and not GT.is_other("BO7"))

    def test_status_read_only(self):
        for g in GT.ORDER:
            s = GT.status(g)
            self.assertIn("label", s)
            if g != "bo7" and not s["verified"]:
                self.assertIn("UNVERIFIED", s["label"])


class TestOldCod(TempOut):
    def test_all_kinds_both_games(self):
        for g in ("waw", "bo1"):
            for k in OC.KINDS:
                kw = {"copy_audio": False} if k in ("sound", "voice") else {}
                r = OC.export(k, g, say=lambda *_a: None, **kw)
                self.assertTrue(os.path.isfile(os.path.join(r["out"], "README.txt")), (g, k))
                self.assertIn("UNVERIFIED", r["verified"] if not OT.find_install(g)[0] else "UNVERIFIED")
                for f in glob.glob(os.path.join(r["out"], "maps", "*.gsc")):
                    text = rd(f)
                    self.assertEqual(OT.lint_gsc(text, g, extra_known=OC.EXTRA_KNOWN | {"GetEntityNumber"}), [], f)
                    self.assertNotIn("foreach", OT.strip_gsc(text))

    def test_text_str_format(self):
        r = OC.export("text", "waw", say=lambda *_a: None)
        s = rd(os.path.join(r["out"], "english", "localizedstrings", "blackwing.str"))
        self.assertTrue(s.startswith("VERSION") and s.rstrip().endswith("ENDMARKER"))
        self.assertEqual(s.count("REFERENCE"), r["strings"])
        self.assertFalse(any(ord(c) > 0xFF for c in s))

    def test_guns_pap_names(self):
        self.assertEqual(OC.pap_name("bo1", "m16_zm"), "m16_upgraded_zm")
        self.assertEqual(OC.pap_name("waw", "thompson"), "thompson_upgraded")
        r = OC.export("guns", "bo1", say=lambda *_a: None)
        z = rd(os.path.join(r["out"], "zone_lines.txt"))
        self.assertIn("_upgraded_zm", z)

    def test_prefab_map(self):
        t = OC.prefab_map([{"classname": "script_struct", "origin": [1, 2, 3], "targetname": "bw_x"}])
        self.assertTrue(t.startswith("iwmap 4"))
        self.assertIn('"origin" "1 2 3"', t)
        self.assertEqual(t.count("{"), t.count("}"))

    def test_alias_csv_headers(self):
        t4 = OC.alias_csv("t4", [{"name": "a", "file": "x/a.wav"}]).splitlines()
        iw2 = OC.alias_csv("iw2", [{"name": "a", "file": "x/a.wav"}]).splitlines()
        self.assertTrue(t4[0].startswith("#") and t4[1].startswith("name,sequence,file"))
        self.assertEqual(len(t4[2].split(",")), len(OC.ALIAS_HEADERS["t4"]))
        self.assertEqual(len(iw2[2].split(",")), len(OC.ALIAS_HEADERS["iw2"]))


class TestIwClassic(TempOut):
    def test_map_mp_conversion(self):
        for g in ("cod4", "cod2"):
            r = IC.export("map", g, project=SMALL_PROJECT, say=lambda *_a: None)
            m = glob.glob(os.path.join(r["out"], "map_source", "*.map"))[0]
            text = rd(m)
            self.assertTrue(text.startswith("iwmap 4"))
            self.assertNotIn("actor_zombie", text)
            self.assertNotIn("zombie_door", text)
            self.assertIn('"classname" "mp_dm_spawn"', text)
            self.assertIn('"classname" "mp_tdm_spawn"', text)
            self.assertEqual(text.count('"classname" "mp_global_intermission"'), 1)
            self.assertEqual(text.count("{"), text.count("}"))
            self.assertGreater(r["spawns"], 0)
            if g == "cod2":
                self.assertNotIn("reflection_probe", text)

    def test_menu_guns_text_sound(self):
        for g in ("cod4", "cod2"):
            for k in ("menu", "guns", "text"):
                r = IC.export(k, g, say=lambda *_a: None)
                self.assertTrue(os.path.isfile(os.path.join(r["out"], "README.txt")))
            r = IC.export("sound", g, say=lambda *_a: None, copy_audio=False)
            csvp = os.path.join(r["out"], "soundaliases", "blackwing_sounds.csv")
            self.assertTrue(os.path.isfile(csvp))
        gsc = rd(os.path.join(self.tmp, "cod4_export", "menu", "maps", "mp", "_bw_menu_maker.gsc"))
        self.assertNotIn("_zombiemode", gsc)
        self.assertNotIn("get_players(", gsc)
        self.assertTrue(glob.glob(os.path.join(self.tmp, "cod2_export", "menu", "ui_mp", "scriptmenus", "*.menu")))
        guns = rd(os.path.join(self.tmp, "cod4_export", "guns", "maps", "mp", "_bw_guns.gsc"))
        self.assertTrue(re.search(r'"\w+_mp"', guns))


class TestMenuMakerTargets(TempOut):
    def test_new_targets_build(self):
        import menu_maker_core as M
        for t in ("CoD4", "CoD2", "BO2", "MW2", "MW3"):
            self.assertIn(t, M.TARGETS)
            out = None if t.startswith("CoD") else os.path.join(self.tmp, t)
            r = M.build(M.load_layout(), t, out=out)
            self.assertTrue(r["ok"], (t, r["problems"]))
            self.assertTrue(r["files"])

    def test_t6iw_pages_has_rows(self):
        import menu_maker_core as M
        p = M.t6iw_pages(M.load_layout())
        self.assertGreater(len(p["pages"]), 1)
        self.assertTrue(all(it["action"] for pg in p["pages"] for it in pg["items"]))


class TestDispatchAndMatrix(TempOut):
    def test_gt_export_dispatch(self):
        for tool in ("text_maker", "enemy_maker", "economy_maker", "hud_maker", "workbench_maker", "perk_machine_maker",
                     "character_maker", "weapon_maker", "ee_maker"):
            r = GT.export(tool, "WaW", log=lambda *_a: None)
            self.assertTrue(os.path.isdir(r["out"]), tool)
        r = GT.export("weapon_maker", "CoD2", log=lambda *_a: None)
        self.assertIn("cod2_export", r["out"])
        with self.assertRaises(ValueError):
            GT.export("gum_maker", "WaW")
        with self.assertRaises(ValueError):
            GT.export("text_maker", "BO4")

    def test_matrix(self):
        import coverage_matrix as CM
        r = CM.write(self.tmp)
        md = rd(os.path.join(self.tmp, "COVERAGE.md"))
        self.assertIn("| map_maker |", md)
        self.assertNotIn("| gap!", md)
        for g in GT.ORDER:
            self.assertIn(GT.label_of(g), md)
        self.assertGreaterEqual(r["summary"]["waw"]["done"], 15)


if __name__ == "__main__":
    unittest.main()
