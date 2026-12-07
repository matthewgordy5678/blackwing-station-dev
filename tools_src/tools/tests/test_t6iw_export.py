"""Tests for the private-server / offline script-mod targets: BO2 zombies on Plutonium T6, MW2 on IW4x, MW3 on
Plutonium IW5 (12-01, claude-plutonium-iw4x).

    py -3.12 -m unittest tools/tests/test_t6iw_export.py -v      (from blackwing_bo7_prototype)

Writes only to a temp folder (BW_T6IW_EXPORT_OUT). Never runs a game, never touches Plutonium / IW4x folders.
No T6 / IW4 / IW5 compiler exists on this PC: these are structure checks (t6iw_target.lint_gsc) + content checks.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
TMP = tempfile.mkdtemp(prefix="bw_t6iw_")
os.environ["BW_T6IW_EXPORT_OUT"] = TMP
import t6iw_target as TT  # noqa: E402
import perk_t6_gen as PT  # noqa: E402
import zm_t6_gen as ZT  # noqa: E402
import menu_t6iw_backend as MB  # noqa: E402
import iw_mods_gen as IW  # noqa: E402


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def setUpModule():
    """Reapply the module sandbox after other tests restore or clear this shared variable."""
    os.environ["BW_T6IW_EXPORT_OUT"] = TMP


class TargetGuard(unittest.TestCase):
    def test_games_closed_list(self):
        self.assertEqual(TT.GAMES, ("bo2", "iw4x", "iw5"))
        for g in ("bo4", "coldwar", "vanguard", "mw2019", "bo6", "bo7", "warzone"):
            with self.assertRaises(ValueError):
                TT.norm_game(g)
        self.assertEqual(TT.norm_game("T6"), "bo2")
        self.assertEqual(TT.norm_game("MW2"), "iw4x")
        self.assertEqual(TT.norm_game("mw3"), "iw5")

    def test_out_dirs_in_temp(self):
        for g in TT.GAMES:
            self.assertTrue(os.path.abspath(TT.out_dir(g, "probe")).startswith(os.path.abspath(TMP)))
        with self.assertRaises(RuntimeError):
            TT.out_dir("bo2", "..\\..\\escape")

    def test_find_install_read_only_label(self):
        for g in TT.GAMES:
            root, _ = TT.find_install(g)
            lab = TT.verified_label(g)
            self.assertIn("UNVERIFIED" if root is None else "CLIENT FOUND", lab)


class Lint(unittest.TestCase):
    OK = "#include maps\\mp\\_utility;\n\ninit()\n{\n    x = 1;\n    IPrintLn(\"a\");\n}\n"

    def test_clean(self):
        for g in TT.GAMES:
            self.assertEqual(TT.lint_gsc(self.OK, g), [], g)

    def test_catches(self):
        self.assertTrue(TT.lint_gsc(self.OK.replace("}", ""), "bo2"))
        self.assertTrue(TT.lint_gsc(self.OK.replace("x = 1;", "foreach(a in b) x = 1;"), "iw4x"))
        self.assertEqual(TT.lint_gsc(self.OK.replace("x = 1;", "foreach(a in b) x = 1;"), "bo2"), [])
        self.assertTrue(TT.lint_gsc(self.OK.replace("x = 1;", "maps\\_zombiemode_score::add(1);"), "bo2"))
        self.assertTrue(TT.lint_gsc(self.OK.replace("x = 1;", "nosuchfunc();"), "iw5"))
        self.assertTrue(TT.lint_gsc(self.OK.replace("init()", "function init()"), "bo2"))
        self.assertTrue(TT.lint_gsc(self.OK.replace("init()", "other()"), "bo2"))
        self.assertTrue(TT.lint_gsc(self.OK.replace("maps\\mp\\_utility", "maps\\_utility"), "bo2"))


class PerksBO2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = PT.run()
        cls.gsc = read(os.path.join(cls.res["out"], PT.GSC_REL))

    def test_ok(self):
        self.assertTrue(self.res["ok"], self.res["errors"])
        self.assertGreaterEqual(self.res["translated"], 200)
        self.assertEqual(self.res["translated"] + len(self.res["untranslated"]), self.res["perks"])
        self.assertEqual(self.gsc.count("    bw_reg("), self.res["translated"])

    def test_t6_paths_only(self):
        for bad in ("maps\\_zombiemode", "maps\\_laststand", "#include maps\\_utility", "electricity_on", "all_players_connected"):
            self.assertNotIn(bad, self.gsc)
        self.assertIn("maps\\mp\\zombies\\_zm_score::minus_to_player_score", self.gsc)
        self.assertIn('Spawn("trigger_radius"', self.gsc)
        self.assertIn("UNVERIFIED", read(os.path.join(self.res["out"], "README.txt")))

    def test_slide_not_translated(self):
        ids = {u["id"]: u["why"] for u in self.res["untranslated"]}
        self.assertTrue(any("slide" in w for w in ids.values()))


class BoxRoundsAddons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = ZT.run()
        cls.mm = TT.model_map("bo2")

    def test_ok_and_files(self):
        self.assertTrue(self.res["ok"], self.res["errors"])
        for nm in ("bw_box", "bw_rounds", "bw_addons"):
            p = os.path.join(self.res["out"], "scripts", "zm", nm + ".gsc")
            self.assertTrue(os.path.isfile(p), p)
            self.assertEqual(TT.lint_gsc(read(p), "bo2"), [], nm)

    def test_box_guns_exist_on_map(self):
        for m, rows in self.res["box"].items():
            have = set(self.mm["maps"][m]["guns"])
            for r in rows:
                if r["gun"]:
                    self.assertIn(r["gun"], have, (m, r))
        gsc = read(os.path.join(self.res["out"], "scripts", "zm", "bw_box.gsc"))
        for m in ZT.STOCK_MAPS:
            self.assertIn('case "%s":' % m, gsc)
        self.assertIn("level.customrandomweaponweights", gsc)

    def test_rounds_baked(self):
        gsc = read(os.path.join(self.res["out"], "scripts", "zm", "bw_rounds.gsc"))
        self.assertEqual(len(re.findall(r"level\.bw_r_c1\[\d+\] = \d+; level", gsc)), self.res["rounds"]["rounds"])
        self.assertLessEqual(self.res["rounds"]["max_alive"], 24)
        self.assertEqual(ZT.speed_value((100, 0, 0, 0)), 0)
        self.assertGreater(ZT.speed_value((0, 0, 100, 0)), 70)

    def test_addons(self):
        gsc = read(os.path.join(self.res["out"], "scripts", "zm", "bw_addons.gsc"))
        self.assertIn("bw_wallbuy(", gsc)
        self.assertIn("bw_perkspot(", gsc)
        self.assertTrue(all(a["known_on_map"] for a in self.res["addons"]))

    def test_one_map_only(self):
        r = ZT.run(maps=["zm_tomb"], out=os.path.join(TMP, "one_map"))
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(list(r["box"]), ["zm_tomb"])
        with self.assertRaises(ValueError):
            ZT.run(maps=["mp_rust"], out=os.path.join(TMP, "bad_map"))


class Menu(unittest.TestCase):
    def test_demo_all_games(self):
        for g in TT.GAMES:
            r = MB.build(None, g)
            self.assertTrue(r["ok"], (g, r["errors"]))
            gsc = read(r["files"][0])
            if g == "bo2":
                self.assertNotIn("notifyOnPlayerCommand", gsc)
                self.assertIn("AdsButtonPressed", gsc)
                self.assertTrue(r["files"][0].endswith(os.path.join("scripts", "zm", "bw_menu.gsc")))
            else:
                self.assertIn("notifyOnPlayerCommand", gsc)
                self.assertNotIn("foreach", gsc)
                self.assertNotIn("_zm_", gsc)
            self.assertIn("ClearAllTextAfterHudElem", gsc)
            self.assertGreater(r["items"], 10)

    def test_tolerant_layout_and_skips(self):
        lay = {"title": "T", "menus": {"main": {"title": "Main", "options": [
            {"text": "Sub", "type": "submenu", "target": "sub"}, {"text": "Bad", "type": "nuke"},
            {"text": "Waves", "type": "waves"}, {"text": "Missing", "type": "page", "value": "nowhere"}]},
            "sub": {"title": "Sub", "options": ["Hello"]}}}
        r = MB.build(lay, "bo2", out=os.path.join(TMP, "menu_tol"))
        self.assertTrue(r["ok"], r["errors"])
        whys = " ".join(s["why"] for s in r["skipped"])
        self.assertIn("unknown action", whys)
        self.assertIn("does not exist", whys)
        self.assertIn("wave", whys)
        self.assertEqual(r["items"], 2)
        r2 = MB.build(lay, "iw4x", out=os.path.join(TMP, "menu_tol_iw"))
        self.assertEqual(r2["items"], 3)

    def test_plugin_hook(self):
        self.assertEqual([t["key"] for t in MB.TARGETS], list(TT.GAMES))
        self.assertTrue(callable(MB.build) and callable(MB.normalize_layout))


class IWMods(unittest.TestCase):
    def test_both(self):
        for g in IW.IW_GAMES:
            r = IW.run(g)
            self.assertTrue(r["ok"], (g, r["errors"]))
            self.assertGreaterEqual(r["translated"], 20)
            buffs = read(os.path.join(r["out"], "scripts", "bw_buffs.gsc"))
            waves = read(os.path.join(r["out"], "scripts", "bw_waves.gsc"))
            self.assertIn(IW.SPRINT[g], buffs)
            for t in (buffs, waves):
                self.assertNotIn("foreach", t)
                self.assertNotIn("zombies", t.split("\n", 2)[2])
            self.assertEqual(buffs.count("    bw_reg("), r["translated"])
        with self.assertRaises(ValueError):
            IW.run("bo2")


class MakerHooks(unittest.TestCase):
    def test_perk_maker_has_bo2(self):
        """BO2 must appear in the runtime combobox values and have a working generator path."""
        import importlib
        import tkinter as tk
        import tkinter.ttk as ttk
        # 1. game_targets must list BO2 as a perk_maker target
        gt = importlib.import_module("game_targets")
        labels = gt.labels_for("perk_maker")
        self.assertIn("BO2", labels, "game_targets.labels_for('perk_maker') must include BO2")
        # 2. A Combobox built the same way the app does must expose BO2
        root = tk.Tk()
        root.withdraw()
        try:
            var = tk.StringVar(root, "BO7")
            cb = ttk.Combobox(root, textvariable=var, values=labels)
            self.assertIn("BO2", cb.cget("values"), "BO2 must be in combobox values tuple")
        finally:
            root.destroy()
        # 3. The generator module must import and expose the run() entry point
        t6gen = importlib.import_module("perk_t6_gen")
        self.assertTrue(callable(getattr(t6gen, "run", None)), "perk_t6_gen.run must be callable")
        # 4. Source must still have run_t6 method and wire it up twice (check + save_build)
        s = read(os.path.join(TOOLS, "perk_maker.pyw"))
        self.assertIn("def run_t6(self)", s)
        self.assertEqual(s.count("self.run_t6()"), 2)

    def test_round_maker_has_bo2(self):
        s = read(os.path.join(TOOLS, "round_maker.pyw"))
        self.assertIn("def export_bo2(self)", s)
        self.assertIn('("Export BO2", self.export_bo2', s)


if __name__ == "__main__":
    unittest.main()
