"""Tests for the Blackwing Weapon Maker (tools/weapon_build.py, weapontest_switch.py, weapon_maker.pyw logic).

    py -3.12 -m unittest tools/tests/test_weapon_maker.py -v      (from blackwing_bo7_prototype)

Quick tests read the real files only (nothing is written outside a temp folder). The sandbox test copies the workbench
weapon files + the two installed game files into a temp folder and runs real Save & Builds there (acts gscc + lupa),
with env BW_WEAPONMAKER_WORKBENCH / _KRONOS / _BACKUP / _NO_ZIP pointing at the sandbox. The game is never touched.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import weapon_build as WB  # noqa: E402

PY = sys.executable


def read(p):
    with open(p, "rb") as fh:
        return fh.read()


class Quick(unittest.TestCase):
    def setUp(self):
        self.data = WB.load_data()

    def test_json_style_round_trip(self):
        self.assertEqual(WB.json_bytes(WB.load_data(), WB.DATA_JSON), read(WB.DATA_JSON))

    def test_recompute_changes_nothing(self):
        d = copy.deepcopy(self.data)
        WB.recompute(d)
        self.assertEqual(json.dumps(d), json.dumps(self.data))

    def test_current_data_has_no_errors(self):
        errs = [p for p in WB.validate(self.data) if p[0] == "ERROR"]
        self.assertEqual(errs, [])

    def test_fx_parse_join_round_trip(self):
        for g in self.data["guns"]:
            self.assertEqual(WB.fx_join(WB.fx_parts(g.get("fx"))), g.get("fx") or "-", g["key"])

    def test_every_effect_kind_in_template(self):
        t = read(os.path.join(TOOLS, "bo3_weapons_to_bo7_template.gsc")).decode("utf-8")
        for k in WB.FX_KINDS:
            self.assertIn('self.kind == "%s"' % k, t)

    def test_no_change_stage_is_identical(self):
        """round trip: no changes -> every generated / installed file byte-identical"""
        st = tempfile.mkdtemp(prefix="wm_rt_")
        try:
            data, removed = WB.merge({})
            WB.stage(data, st)
            for dst, rel in WB.targets():
                self.assertEqual(read(os.path.join(st, rel)), read(dst), dst)
        finally:
            shutil.rmtree(st, ignore_errors=True)

    def probs_of(self, d, key, changed=()):
        return [p for p in WB.validate(d, set(changed)) if p[1] == key and p[0] == "ERROR"]

    def test_harvest_rule(self):
        d = copy.deepcopy(self.data)
        g = [x for x in d["guns"] if x["key"] == "sw_e11"][0]
        g["box_hv"] = 3
        self.assertTrue(any("Harvest" in p[2] for p in self.probs_of(d, "sw_e11")))
        h = [x for x in d["guns"] if x["key"] == "food_pie"][0]
        h["our_name"] = "Sith Pie"
        self.assertTrue(any("Star Wars word" in p[2] for p in self.probs_of(d, "food_pie")))

    def test_unknown_stem(self):
        d = copy.deepcopy(self.data)
        WB.set_stems([x for x in d["guns"] if x["key"] == "sw_e11"][0], ["sat_ar_nope_mp"])
        self.assertTrue(any("does not exist" in p[2] for p in self.probs_of(d, "sw_e11")))

    def test_effect_ranges(self):
        d = copy.deepcopy(self.data)
        g = [x for x in d["guns"] if x["key"] == "raygun_mark3"][0]
        g["fx"] = "blast.9999.25"
        self.assertTrue(self.probs_of(d, "raygun_mark3"))
        g["fx"] = "push.100"
        self.assertTrue(self.probs_of(d, "raygun_mark3"))
        g["fx"] = "blast.120.25+saber.1.50"
        self.assertTrue(self.probs_of(d, "raygun_mark3"))
        g["fx"] = "saber.1.50.30"
        self.assertFalse(self.probs_of(d, "raygun_mark3"))

    def test_empty_gauntlet_rung(self):
        d = copy.deepcopy(self.data)
        gg = WB.gauntlet_of(d)
        gg[3] = ""
        WB.set_gauntlet_where(d, gg)
        self.assertTrue(any("rung 4 is empty" in p[2] for p in self.probs_of(d, "gauntlet")))

    def test_duplicate_name(self):
        d = copy.deepcopy(self.data)
        [x for x in d["guns"] if x["key"] == "sw_a280"][0]["our_name"] = "E-11 Blaster"
        self.assertTrue(any("used by 2 guns" in p[2] for p in self.probs_of(d, "sw_a280", ["sw_a280"])))
        # an old duplicate (not renamed now) is only a note
        self.assertFalse(self.probs_of(self.data, "food_pie"))

    def test_gauntlet_where_follows(self):
        d = copy.deepcopy(self.data)
        gg = WB.gauntlet_of(d)
        gg[0], gg[1] = gg[1], gg[0]
        WB.set_gauntlet_where(d, gg)
        by = {g["key"]: g for g in d["guns"]}
        self.assertIn("gauntlet #2", by["sw_se14"]["where"])
        self.assertIn("gauntlet #1", by["sw_dc17"]["where"])
        WB.set_gauntlet_where(d, WB.gauntlet_of(self.data))
        self.assertEqual(json.dumps(d), json.dumps(self.data))

    def test_export(self):
        out = tempfile.mkdtemp(prefix="wm_ex_")
        try:
            cp, mp = WB.export(self.data, out)
            self.assertTrue(os.path.getsize(cp) > 1000 and os.path.getsize(mp) > 1000)
        finally:
            shutil.rmtree(out, ignore_errors=True)


class Sandbox(unittest.TestCase):
    """add a test weapon end to end in a sandbox, then remove it -> identical"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wm_sb_")
        self.wb = os.path.join(self.root, "workbench")
        self.kr = os.path.join(self.root, "kronos")
        self.bk = os.path.join(self.root, "backups")
        for dst, _rel in WB.targets():
            if dst.startswith(WB.WORKBENCH):
                to = os.path.join(self.wb, os.path.relpath(dst, WB.WORKBENCH))
            else:
                to = os.path.join(self.kr, os.path.relpath(dst, WB.KRONOS))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(dst, to)
        self.env = dict(os.environ, BW_WEAPONMAKER_WORKBENCH=self.wb, BW_WEAPONMAKER_KRONOS=self.kr,
                        BW_WEAPONMAKER_BACKUP=self.bk, BW_WEAPONMAKER_NO_ZIP="1")
        self.orig = {p: read(p) for p in self.files()}

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def files(self):
        out = []
        for root, _d, fs in os.walk(self.root):
            if root.startswith(self.bk) or os.sep + "stage" in root or "blackwing_weapontest" in root:
                continue
            out += [os.path.join(root, f) for f in fs if f not in ("weapon_maker_log.json", "pending.json")]
        return sorted(out)

    def build(self, pending, apply=True):
        pp = os.path.join(self.root, "pending.json")
        with open(pp, "w", encoding="utf-8") as fh:
            json.dump(pending, fh)
        cmd = [PY, os.path.join(TOOLS, "weapon_build.py"), "build", "--pending", pp, "--stage", os.path.join(self.root, "stage")]
        r = subprocess.run(cmd + (["--apply"] if apply else []), capture_output=True, text=True, env=self.env, timeout=600)
        res = json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1][7:])
        return res, r.stdout

    def test_add_then_remove(self):
        res, out = self.build({})
        self.assertTrue(res["ok"], out)
        self.assertEqual(res["changed"], [], "a no-change build must copy nothing")
        data = WB.load_data(os.path.join(self.wb, "data", "weapons_map.json"))
        g = WB.new_gun(data, "Test Blaster", ["sat_ar_kite"], "sw", 3, "chain.4.260.50.20+slow.45.20", 2, 0, 1500)
        gg0 = WB.gauntlet_of(data)
        gg = list(gg0)
        gg[1] = g["key"]
        res, out = self.build({"guns": {g["key"]: g}, "order": [g["key"]], "gauntlet": gg})
        self.assertTrue(res["ok"], out)
        self.assertTrue(res["backup"] and os.path.isdir(res["backup"]))
        gsc = read(os.path.join(self.kr, "mods", "blackwing_menu", "gsc_src", WB.GSC_NAME)).decode("utf-8")  # GSC 64 LIMIT
        lua = read(os.path.join(self.kr, "mods", "blackwing_menu", "lua", WB.LUA_NAME)).decode("utf-8")
        self.assertIn('"wm_test_blaster|Test Blaster|Test Blaster (Upgraded)|sat_ar_kite|sw|2|0|3|chain.4.260.50.20+slow.45.20"', gsc)
        self.assertIn("Test Blaster  [AK-27]", lua)
        self.assertIn("sw_se14 wm_test_blaster sw_rg4d", gsc)
        self.assertIn("GSC compiles", out)
        self.assertTrue(os.path.isfile(os.path.join(self.wb, "data", "weapon_maker_log.json")))
        # the in-game switch sees it in the sandbox game files
        sw = subprocess.run([PY, os.path.join(TOOLS, "weapontest_switch.py"), "on", "--only-weapon", g["key"]], capture_output=True,
                            text=True, env=self.env)
        self.assertEqual(sw.returncode, 0, sw.stdout + sw.stderr)
        store = json.loads(read(os.path.join(self.kr, "blackwing_weapontest", "settings.json")).decode("utf-8"))
        self.assertEqual(store["values"]["give"], g["key"])
        sw = subprocess.run([PY, os.path.join(TOOLS, "weapontest_switch.py"), "off"], capture_output=True, text=True, env=self.env)
        self.assertFalse(os.path.isfile(os.path.join(self.kr, "blackwing_weapontest", "settings.json")))
        # a broken edit is refused and nothing is touched
        before = {p: read(p) for p in self.files()}
        bad = copy.deepcopy(g)
        bad["box_hv"] = 5
        res, out = self.build({"guns": {g["key"]: bad}})
        self.assertFalse(res["ok"])
        self.assertEqual(before, {p: read(p) for p in self.files()})
        # remove it again + the old ladder -> every file byte-identical to the start
        res, out = self.build({"guns": {g["key"]: None}, "gauntlet": gg0})
        self.assertTrue(res["ok"], out)
        after = {p: read(p) for p in self.files()}
        self.assertEqual(sorted(after), sorted(self.orig))
        for p in self.orig:
            self.assertEqual(after[p], self.orig[p], p)

    def test_only_maker_guns_can_be_removed(self):
        res, out = self.build({"guns": {"sw_e11": None}}, apply=False)
        self.assertFalse(res["ok"])
        self.assertIn("only guns made with the Weapon Maker", " ".join(res["errors"]))

    def test_generator_refuses_after_maker_edits(self):
        tools = os.path.join(self.wb, "tools")
        os.makedirs(tools)
        # bw_paths.py: the generator imports it since the portable-tools change (11-30)
        for f in ("bo3_weapons_to_bo7.py", "bo3_weapons_to_bo7_template.gsc", "bo3_weapons_to_bo7_template.lua", "bw_paths.py"):
            shutil.copy2(os.path.join(TOOLS, f), tools)
        with open(os.path.join(self.wb, "data", "weapon_maker_log.json"), "w", encoding="utf-8") as fh:
            json.dump({"saves": [{"time": "test"}]}, fh)
        r = subprocess.run([PY, os.path.join(tools, "bo3_weapons_to_bo7.py")], capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused", r.stderr + r.stdout)
        self.assertEqual(read(os.path.join(self.wb, "data", "weapons_map.json")), self.orig[os.path.join(self.wb, "data", "weapons_map.json")])


if __name__ == "__main__":
    unittest.main()
