"""Tests for the Blackwing Mystery Box Maker (tools/box_maker_core.py, box_maker.pyw).

    py -3.12 -m unittest tools/tests/test_box_maker.py -v      (from blackwing_bo7_prototype)

Reads the real weapon data; everything written goes to temp folders (the stage, a sandbox workbench + mod for the
install test). The game, data\\box_lists.json and the mod are never touched. The pool check (gsc_bundle in a sandbox,
minutes) runs only with BW_BOXMAKER_TEST_POOL=1.
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import box_maker_core as C  # noqa: E402

CAT = C.catalog()


def lists_with(maps, mode=None):
    return C.normalize({"maps": maps, "kronos_stock_mode": mode})


class Data(unittest.TestCase):
    def test_catalog(self):
        self.assertGreater(len([g for g in CAT.values() if g["kind"] == "ours"]), 150)
        self.assertIn("box_e11", CAT)
        self.assertIn("bo7:sat_ar_hawk", CAT)
        self.assertNotIn("bo7:sat_ar_hawk_mp", CAT)
        self.assertEqual(CAT["box_e11"]["verified"], "verified")
        self.assertTrue(CAT["box_e11"]["star_wars"])
        self.assertFalse(CAT["bo6_jetgun"]["star_wars"])          # BO6 wonder weapons are allowed on Harvest
        self.assertEqual(CAT["bo6_ice_staff"]["verified"], "fallback")
        self.assertIn("sat_ww_raygunmark2", CAT["bo6_ice_staff"]["note"])

    def test_defaults_pass(self):
        d = C.default_lists(CAT)
        probs = C.check(d, CAT)
        self.assertEqual([p for p in probs if p[0] == "ERROR"], [])
        self.assertTrue(d["maps"]["all"]["guns"])
        self.assertFalse(any(CAT[C.entry_id(e)]["star_wars"] for e in d["maps"]["harvest"]["guns"]))
        self.assertIn("bo6_ice_staff", [C.entry_id(e) for e in d["maps"]["origins"]["guns"]])
        # the old BO6 wonder weapon roll was 4 % on Origins: the suggested list keeps about that share of our draws
        ch = C.chances(d, "origins")
        self.assertAlmostEqual(ch["_ww"] / (100 - ch["_bo7"]) * 100, 4 + 100 * sum(
            e["weight"] for e in d["maps"]["all"]["guns"] if e["ww"]) / max(1, sum(w for _g, w, _ww, _s in C.effective(d, "origins"))), delta=1.5)

    def test_normalize_and_ids(self):
        n = C.normalize({"maps": {"Mustafar": {"guns": [{"key": "box_e11", "weight": 5000}, {"bo7": "sat_ar_hawk", "weight": -3},
                                                         {"key": "box_e11", "weight": 7, "ww": 1}]}, "nope": {}}})
        self.assertEqual(list(n["maps"]), ["mustafar"])
        g = n["maps"]["mustafar"]["guns"]
        self.assertEqual(len(g), 2)
        self.assertEqual(g[0], {"key": "box_e11", "weight": 7, "ww": True})
        self.assertEqual(g[1], {"bo7": "sat_ar_hawk", "weight": 0, "ww": False})


class Odds(unittest.TestCase):
    def test_chances_and_keep(self):
        L = lists_with({"all": {"own": True, "keep_bo7_pct": 50, "guns": [{"key": "box_e11", "weight": 3},
                                                                         {"key": "ray_gun", "weight": 1, "ww": True}]}})
        ch = C.chances(L, "zm_sat_ruby")                  # no own list: the All maps list
        self.assertEqual(C.active_list_id(L, "zm_sat_ruby"), "all")
        self.assertAlmostEqual(ch["box_e11"], 37.5, places=2)
        self.assertAlmostEqual(ch["ray_gun"], 12.5, places=2)
        self.assertAlmostEqual(ch["_bo7"], 50)
        self.assertAlmostEqual(ch["_ww"], 12.5, places=2)
        L["maps"]["all"]["remove_bo7"] = True
        self.assertAlmostEqual(C.chances(L, "kino")["box_e11"], 75, places=2)

    def test_use_all_and_take_out(self):
        L = lists_with({"all": {"guns": [{"key": "box_e11", "weight": 4}, {"key": "box_dl44", "weight": 4}]},
                        "mustafar": {"use_all": True, "guns": [{"key": "box_dl44", "weight": 0}, {"key": "ray_gun", "weight": 2, "ww": True}]}})
        eff = {g: (w, src) for g, w, _ww, src in C.effective(L, "mustafar")}
        self.assertEqual(eff, {"ray_gun": (2, "mustafar"), "box_e11": (4, "all")})
        self.assertNotIn("box_dl44", eff)

    def test_no_lists_no_rows(self):
        self.assertEqual(C.gsc_rows({"maps": {}}), [])
        self.assertIsNone(C.active_list_id(lists_with({}), "mustafar"))


class Rows(unittest.TestCase):
    def test_rows(self):
        L = lists_with({"all": {"keep_bo7_pct": 25, "guns": [{"key": "box_e11", "weight": 4}]},
                        "tantive": {"use_all": True, "remove_bo7": True, "guns": [{"bo7": "sat_ar_hawk", "weight": 3, "ww": False}]},
                        "zm_sat_ruby": {"own": False, "guns": [{"key": "ray_gun", "weight": 9}]},
                        "zm_sat_mantis": {"guns": [{"key": "ray_gun", "weight": 2, "ww": True}]}})
        rows = C.gsc_rows(L)
        self.assertIn("L|all|all|all|250|0", rows)
        self.assertIn("L|tantive|tantive|our|0|1", rows)
        self.assertIn("L|tantive|swbf_tan1|our|0|1", rows)
        self.assertIn("L|zm_sat_mantis|zm_sat_mantis|stock|400|0", rows)
        self.assertIn("B|tantive|sat_ar_hawk|3|0", rows)
        self.assertIn("E|zm_sat_mantis|ray_gun|2|1", rows)
        self.assertFalse(any("zm_sat_ruby" in r for r in rows))      # own list off: not written
        for r in rows:
            self.assertEqual(len(r.split("|")), 6 if r.startswith("L|") else 5, r)
            self.assertNotIn('"', r)
        # L rows come first (the game reads them in order: first match wins)
        kinds = [r[0] for r in rows]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k != "L"))


class Checks(unittest.TestCase):
    def levels(self, L):
        return [(lv, t) for lv, _m, t in C.check(L, CAT)]

    def test_harvest_star_wars_error(self):
        L = lists_with({"harvest": {"guns": [{"key": "box_e11", "weight": 5}]}})
        self.assertTrue(any(lv == "ERROR" and "Star Wars" in t for lv, t in self.levels(L)))
        L = lists_with({"all": {"guns": [{"key": "box_e11", "weight": 5}]}, "harvest": {"use_all": True, "guns": [{"key": "food_pie", "weight": 5}]}})
        self.assertTrue(any(lv == "ERROR" and "All maps" in t for lv, t in self.levels(L)))

    def test_unknown_and_unverified(self):
        L = lists_with({"all": {"guns": [{"key": "no_such_gun", "weight": 5}, {"bo7": "sat_xx_madeup", "weight": 5},
                                         {"key": "bo6_dg2", "weight": 1, "ww": True}]}})
        lv = self.levels(L)
        self.assertTrue(any(l == "ERROR" and "no_such_gun" in t for l, t in lv))
        self.assertTrue(any(l == "WARN" and "sat_xx_madeup" in t for l, t in lv))
        self.assertTrue(any(l == "WARN" and "Wunderwaffe" in t for l, t in lv))

    def test_map_only_and_ww_share(self):
        mantis = next(k for k, g in CAT.items() if g.get("map_only") == "zm_sat_mantis")
        L = lists_with({"kino": {"guns": [{"key": mantis, "weight": 5}]}, "zm_sat_mantis": {"guns": [{"key": mantis, "weight": 5}]},
                        "giant": {"guns": [{"key": "ray_gun", "weight": 5, "ww": True}, {"key": "box_e11", "weight": 5}]}})
        lv = C.check(L, CAT)
        self.assertTrue(any(m == "kino" and "only" in t for _l, m, t in lv))
        self.assertFalse(any(m == "zm_sat_mantis" and "only BO7 gun" in t for _l, m, t in lv))
        self.assertTrue(any(m == "giant" and "wonder weapons come out" in t for _l, m, t in lv))

    def test_remove_bo7_without_guns(self):
        L = lists_with({"naboo": {"remove_bo7": True, "guns": [{"key": "box_e11", "weight": 0}]}})
        self.assertTrue(any(lv == "WARN" and "remove BO7" in t for lv, t in self.levels(L)))


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="boxmaker_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_has_rows_and_template_code(self):
        L = lists_with({"all": {"guns": [{"key": "box_e11", "weight": 4}, {"bo7": "sat_ar_hawk", "weight": 2}]}})
        p = C.generate(L, self.tmp)
        t = open(p, encoding="utf-8").read()
        got = re.findall(r'level\.bw_wp_bxl\[level\.bw_wp_bxl\.size\] = "([^"]*)";', t)
        self.assertEqual(got, C.gsc_rows(L))
        for fn in ("bw_wp_boxl_build()", "bw_wp_boxl_active()", "bw_wp_boxl_swap()", "bw_wp_boxl_rows()", "bw_wp_boxl_rows_1();"):
            self.assertIn(fn, t)
        self.assertIn('bw_sw_dv("bw_box_list", "1");', t)
        # the template's new block has no literal zero (Kronos rule)
        block = t[t.find("// ---------------------------------------------------------------- 12-01 BOX MAKER"):t.find("// self = player: the BO7 PaP level")]
        self.assertGreater(len(block), 2000)
        code = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("//"))
        self.assertNotRegex(code, r"[^\w.\"]0[^\w.]")

    def test_generate_without_lists_is_empty(self):
        p = C.generate({"maps": {}}, self.tmp)
        t = open(p, encoding="utf-8").read()
        self.assertIn("bw_wp_boxl_rows()\n{\n\n}", t)
        self.assertNotIn("bw_wp_boxl_rows_1", t)

    @unittest.skipUnless(os.path.isfile(C.ACTS), "acts.exe not found")
    def test_stage_build_compiles(self):
        os.environ["BW_BOXMAKER_NO_POOL"] = "1"
        try:
            r = C.stage_build(C.default_lists(CAT), st=os.path.join(self.tmp, "st"), log=lambda m: None)
        finally:
            os.environ.pop("BW_BOXMAKER_NO_POOL", None)
        self.assertTrue(r["ok"], r["errors"])
        self.assertTrue(any(s["step"].startswith("GSC compiles") and s["ok"] for s in r["steps"]), r["steps"])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "st", C.GSC_NAME)))

    @unittest.skipUnless(os.environ.get("BW_BOXMAKER_TEST_POOL") and os.path.isfile(C.ACTS), "set BW_BOXMAKER_TEST_POOL=1")
    def test_pool(self):
        r = C.stage_build(C.default_lists(CAT), st=os.path.join(self.tmp, "st"), log=lambda m: None)
        self.assertTrue(any(s["step"].startswith("gsc_pool_check") and s["ok"] for s in r["steps"]), r["steps"])

    def test_install_in_sandbox(self):
        """install() writes only into the sandbox workbench + mod (module paths pointed there) and backs up first"""
        wb, k, bk = os.path.join(self.tmp, "wb"), os.path.join(self.tmp, "kronos"), os.path.join(self.tmp, "bk")
        os.makedirs(os.path.join(k, "mods", "blackwing_menu", "gsc_src"))
        os.makedirs(os.path.join(k, "bo6boxcfg"))
        with open(os.path.join(k, "bo6boxcfg", "settings.json"), "w") as fh:
            json.dump({"dvars": {}, "values": {"mode": 0}, "version": 1}, fh)
        gsc = os.path.join(self.tmp, "x.gsc")
        open(gsc, "w").write("// staged\n")
        saved = {n: getattr(C, n) for n in ("LISTS_JSON", "MOD", "WORKBENCH", "STOCK_CFG", "bo7_running")}
        try:
            C.LISTS_JSON = os.path.join(wb, "data", "box_lists.json")
            C.MOD = os.path.join(k, "mods", "blackwing_menu")
            C.WORKBENCH = wb
            C.STOCK_CFG = os.path.join(k, "bo6boxcfg", "settings.json")
            C.bo7_running = lambda: []
            os.environ["BW_BOXMAKER_BACKUP"] = bk
            C._reset()
            C.RESULT.update({"ok": True, "gsc": gsc})
            L = lists_with({"all": {"guns": [{"key": "box_e11", "weight": 4}]}}, mode=1)
            r = C.install(L, log=lambda m: None, bundle=False)
            self.assertTrue(r["ok"], r["errors"])
            self.assertTrue(os.path.isfile(C.LISTS_JSON))
            self.assertEqual(json.load(open(C.LISTS_JSON))["maps"]["all"]["guns"], [{"key": "box_e11", "weight": 4, "ww": False}])
            self.assertEqual(open(os.path.join(C.MOD, "gsc_src", C.GSC_NAME)).read(), "// staged\n")
            self.assertEqual(json.load(open(C.STOCK_CFG))["values"]["mode"], 1)
            self.assertTrue(r["backup"] and os.path.isdir(os.path.join(bk, r["backup"])))
            # BO7 running: nothing is written
            C.bo7_running = lambda: ["cod25-cod.exe"]
            C._reset()
            C.RESULT.update({"ok": True, "gsc": gsc})
            os.remove(C.LISTS_JSON)
            r = C.install(L, log=lambda m: None, bundle=False)
            self.assertFalse(r["ok"])
            self.assertFalse(os.path.isfile(C.LISTS_JSON))
        finally:
            for n, v in saved.items():
                setattr(C, n, v)
            os.environ.pop("BW_BOXMAKER_BACKUP", None)


class Bo3(unittest.TestCase):
    def test_bo3_csv(self):
        tmp = tempfile.mkdtemp(prefix="boxmaker_bo3_")
        try:
            L = lists_with({"giant": {"guns": [{"key": "ar_standard", "weight": 5}, {"key": "ray_gun", "weight": 1, "ww": True},
                                               {"bo7": "sat_ar_hawk", "weight": 3}]}})
            r = C.bo3_export(L, out=os.path.join(tmp, "box"), log=lambda m: None)
            self.assertTrue(r["ok"])
            p = os.path.join(tmp, "box", "giant", "zm_giant_weapons.csv")
            lines = open(p, encoding="utf-8").read().splitlines()
            self.assertEqual(lines[0].split(","), C.BO3_HEADER)
            byname = {l.split(",")[0]: l.split(",") for l in lines[1:]}
            self.assertIn("ar_standard", byname)
            self.assertEqual(byname["ar_standard"][9], "TRUE")
            rg = [v for k, v in byname.items() if k != "ar_standard"]
            self.assertTrue(rg and rg[0][11] == "TRUE" and rg[0][12] == "1" and rg[0][18] == "TRUE")
            self.assertTrue(any("sat_ar_hawk" in w or "M15" in w for w in r["warnings"]), r["warnings"])
            w = json.load(open(os.path.join(tmp, "box", "giant", "box_weights.json")))
            self.assertEqual(w["weights"]["ar_standard"], 5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Gui(unittest.TestCase):
    def test_window_edits(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as e:  # noqa: BLE001
            self.skipTest("no Tk: %s" % e)
        root.withdraw()
        import gun_tool_tabs as bm
        from tkinter import ttk
        bm.messagebox.askyesno = lambda *a, **k: True
        warned = []
        bm.messagebox.showwarning = lambda *a, **k: warned.append(a)
        try:
            bm.apply_style(root)
            nb = ttk.Notebook(root)
            nb.pack()
            app = bm.GunToolTabs(nb, root)
            self.assertEqual(len(nb.tabs()), 5)
            app.lists = C.default_lists(CAT)
            app.show_map("zm_sat_hornet")
            app.gun_t.selection_set("bo7:sat_ar_hawk")
            app.add_gun()
            self.assertEqual(C.active_list_id(app.lists, "zm_sat_hornet"), "zm_sat_hornet")
            self.assertIn("bo7:sat_ar_hawk", [C.entry_id(e) for e in app.lists["maps"]["zm_sat_hornet"]["guns"]])
            app.show_map("harvest")
            app.gun_t.selection_set("box_e11")
            app.add_gun()
            self.assertTrue(warned)
            app.show_map("mustafar")
            app.box_t.selection_set("box_e11")
            app.on_box_sel()
            app.w_v.set("77")
            app.on_weight_spin()
            e = [x for x in app.lists["maps"]["mustafar"]["guns"] if C.entry_id(x) == "box_e11"][0]
            self.assertEqual(e["weight"], 77)
            app.remove_gun()
            self.assertEqual(e["weight"], 0)               # an All maps gun: taken out on Mustafar only
            self.assertTrue(app.dirty)
            # wall gun through the spot list
            sp = app.wall_spots
            sp.map.set([c for c in bm.MAP_CHOICES if "[zm_sat_ruby]" in c][0])
            sp.vars["gun"].set("E-11  {box_e11}")
            for k, v in zip(("x", "y", "z", "yaw"), ("10", "20", "30", "90")):
                sp.pv[k].set(v)
            sp.add()
            self.assertEqual(app.gt["wall"]["zm_sat_ruby"][0]["gun"], "box_e11")
        finally:
            root.destroy()


class GunToolEconomyWorkbench(unittest.TestCase):
    def setUp(self):
        import gun_tool_core as G
        import economy_core as E
        import workbench_core as WK
        self.G, self.E, self.WK = G, E, WK

    def sample(self):
        G, E, WK = self.G, self.E, self.WK
        gt = G.default_gt()
        gt["rarity"]["box_odds"]["all"] = [600, 250, 100, 40, 10]
        gt["pap"]["default"]["dmg_pct"] = [10, 20, 40]
        gt["wall"]["zm_sat_ruby"] = [{"gun": "box_e11", "price": 1200, "pos": [1, 2, 3], "yaw": 90, "glow": "yellow"}]
        gt["armory"]["mustafar"] = [{"pos": [4, 5, 6], "yaw": 0, "max_tier": 3, "glow": "green"}]
        gt["armor_wall"]["zm_sat_ruby"] = [{"pos": [7, 8, 9], "yaw": 0, "price": 2500, "plates": 3, "glow": "none"}]
        wb = WK.defaults()
        wb["maps"]["zm_sat_ruby"] = [{"pos": [0, 0, 0], "yaw": 0, "glow": "yellow"}]
        ec = E.defaults()
        ec["maps"]["harvest"] = {"salv_chance": 150}
        return gt, ec, wb

    def test_rows(self):
        gt, ec, wb = self.sample()
        rows = self.G.all_rows({"gun_tool": gt, "economy": ec, "workbench": wb})
        kinds = {r.split("|")[0] for r in rows}
        self.assertTrue({"RT", "RO", "PD", "WB", "AR", "AW", "EC", "WS", "WR"} <= kinds, kinds)
        self.assertIn("WB|zm_sat_ruby|stock|box_e11|1200|1|2|3|90|yellow", rows)
        self.assertIn("AR|mustafar/swbf_mus1|our|4|5|6|0|3|green", rows)
        self.assertIn("EC|harvest|our|salv_chance|150", rows)
        for r in rows:
            self.assertNotIn('"', r)
        # nothing saved and nothing given -> no rows (the game stays as it is)
        self.assertEqual(self.G.all_rows({"gun_tool": self.G.default_gt(), "workbench": self.WK.defaults()}), [])

    def test_checks(self):
        gt, ec, wb = self.sample()
        gt["rarity"]["box_odds"]["kino"] = [500, 100, 0, 0, 0]
        gt["wall"]["harvest"] = [{"gun": "box_e11", "price": 1, "pos": [0, 0, 0]}]
        lv = [(l, t) for l, _m, t in self.G.check(gt, CAT)]
        self.assertTrue(any(l == "ERROR" and "1000" in t for l, t in lv))
        self.assertTrue(any(l == "ERROR" and "Star Wars" in t for l, t in lv))
        ec["values"]["salv_min"], ec["values"]["salv_max"] = 50, 10
        self.assertTrue(any(l == "ERROR" for l, _m, _t in self.E.check(ec)))
        wb["recipes"].append({"id": "x", "name": "X", "kind": "gun", "give": "nope", "salvage": 1})
        self.assertTrue(any(l == "ERROR" and "nope" in t for l, _m, t in self.WK.check(wb, CAT)))

    def test_preview(self):
        _gt, ec, _wb = self.sample()
        pv = self.E.preview(ec)
        self.assertEqual(sorted(pv), [5, 10, 20])
        self.assertLess(pv[5]["salvage"], pv[20]["salvage"])
        self.assertIn("Pack-a-Punch level 1", self.E.preview_text(ec))

    def test_bo3_exports(self):
        gt, ec, wb = self.sample()
        tmp = tempfile.mkdtemp(prefix="gt_bo3_")
        try:
            files = self.G.bo3_export(gt, os.path.join(tmp, "g")) + self.E.bo3_export(ec, os.path.join(tmp, "e")) + \
                self.WK.bo3_export(wb, os.path.join(tmp, "w"))
            for f in files:
                self.assertTrue(os.path.getsize(f) > 200, f)
            self.assertIn("% level.bw_wb_r.size", open(files[-1], encoding="utf-8").read())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(os.path.isfile(C.ACTS), "acts.exe not found")
    def test_build_all_compiles(self):
        gt, ec, wb = self.sample()
        tmp = tempfile.mkdtemp(prefix="gt_build_")
        os.environ["BW_BOXMAKER_NO_POOL"] = "1"
        try:
            r = self.G.build(lists=C.default_lists(CAT), gun_tool=gt, economy=ec, workbench=wb, st=tmp, log=lambda m: None)
            self.assertTrue(r["ok"], r["errors"])
            self.assertTrue(any(s["step"].startswith("GSC Gun Tool") and s["ok"] for s in r["steps"]), r["steps"])
            self.assertTrue(any(s["step"].startswith("GSC compiles") and s["ok"] for s in r["steps"]), r["steps"])
        finally:
            os.environ.pop("BW_BOXMAKER_NO_POOL", None)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
