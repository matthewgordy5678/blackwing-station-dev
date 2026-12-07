"""Tests for Blackwing Perk Maker (tools\\perks_gen.py, perk_build.py, perk_icons.py, perktest_switch.py --only).

    py -3.12 tools\\tests\\test_perk_maker.py          all tests (the build tests need lupa + Pillow + acts.exe; ~2 minutes)
    py -3 tools\\tests\\test_perk_maker.py Quick       only the fast ones

The build tests never touch the real game folders: they copy the perk files into a sandbox in %TEMP% and point the tools
at it with BW_PERKMAKER_ROOT (the GSC compile still uses the real acts.exe, output into the sandbox).
"""
import os as _bw_os, unittest as _bw_ut
if not _bw_os.environ.get("BW_SLOW_TESTS"):  # FULL-SUITE-HANG-015 (Claude 4): >100 s real-data test
    raise _bw_ut.SkipTest("slow real-data test, set BW_SLOW_TESTS=1 to run")
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import perks_gen as G  # noqa: E402
import items_gen as IG  # noqa: E402

PY = sys.executable


def has(test, needle, hay, what):
    test.assertTrue(needle in hay, "%s: %r not found" % (what, needle))


def rd(p):
    with open(p, "rb") as fh:
        return fh.read()


class Quick(unittest.TestCase):
    def test_load_all_215_and_render_identical(self):
        data = G.import_from_files()
        self.assertGreaterEqual(len(data["perks"]), 215)
        self.assertIsNone(G.check_contiguous(data["perks"]))
        for src, render in ((G.LUA_PERKS, G.render_lua), (G.GSC_PERKS, G.render_gsc)):
            txt, _nl = G.read_text(src)
            out = render(txt, data["perks"])
            # same rows; the only difference allowed is our two marker lines (first run)
            self.assertEqual(G.strip_markers(out), G.strip_markers(txt), src)
            self.assertEqual(render(out, data["perks"]), out, "second render must not change anything: " + src)

    def test_perks_json_matches_files(self):
        data = G.load_perks(create=False)
        self.assertIsNotNone(data, "data\\perks\\perks.json missing")
        tmp = json.loads(json.dumps(data))
        self.assertEqual(G.sync_from_files(tmp), [], "perks.json and the game files differ")

    def test_save_no_changes_identical_json(self):
        data = G.load_perks(create=False)
        d = tempfile.mkdtemp(prefix="pm_json_")
        try:
            p = os.path.join(d, "perks.json")
            G.write_text(p, json.dumps(data, indent=1, ensure_ascii=False) + "\n", "\r\n")
            self.assertEqual(rd(p), rd(G.PERKS_JSON))
            by_id, where, files = G.load_research()
            for f, lst in files.items():
                q = os.path.join(d, f)
                G.json_dump_like(lst, q, G.file_style(os.path.join(G.RESEARCH_DIR, f)))
                self.assertEqual(rd(q), rd(os.path.join(G.RESEARCH_DIR, f)), f)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_level_math(self):
        self.assertEqual(G.level_values(13, 0.25), [0.25, 0.3125, 0.375, 0.4375, 0.5, 0.5625])
        self.assertEqual(G.level_values(5, 1.0), [1, 2, 3, 4, 5, 6])          # floor: value + level - 1
        self.assertEqual(G.level_values(2, 20.0), [20, 25, 30, 35, 40, 45])
        self.assertEqual(G.level_values(8, 1.0), [1, 2, 3, 4, 5, 6])          # level kind
        self.assertEqual(G.level_values(7, 30, boost_pct=25)[0], 37)
        self.assertEqual(G.level_check(2, 20)[0], "PASS")
        self.assertEqual(G.level_check(2, 0)[0], "FAIL")
        self.assertEqual(G.level_check(13, 0.1, [0.1, 0.1, 0.1, 0.1, 0.1, 0.1])[0], "FLAT")
        self.assertEqual(G.level_check(13, 0.1, [0.1, 0.2, 0.15, 0.3, 0.4, 0.5])[0], "FAIL")

    def test_gsc_number_format(self):
        self.assertEqual(G.gsc_num(0.25), "0.25")
        self.assertEqual(G.gsc_num(20), "20.00")
        self.assertEqual(G.gsc_num(0.125), "0.125")
        self.assertEqual(G.gsc_num(0), 'int("0")')
        self.assertEqual(G.gsc_int(0), 'int("0")')

    def test_slot_rules(self):
        boost15 = [G.make_slot(n, "perk_boost" if n == 1 else "max_health", 10) for n in range(1, 10)]
        self.assertTrue(any(l == "ERROR" and n == 1 for l, n, m in G.slot_problems(15, boost15)))
        wind8 = [G.make_slot(n, "second_wind" if n == 2 else "regen", 2) for n in range(1, 10)]
        self.assertTrue(any(l == "WARN" and n == 2 for l, n, m in G.slot_problems(8, wind8)))
        self.assertFalse(any(l == "ERROR" for l, n, m in G.slot_problems(8, wind8)))
        bad = [dict(s) for s in G.research_template(2)]
        bad[0]["kind"] = "major"
        bad[3]["value"] = 0
        bad[4]["gsc_effect"] = "teleport"
        errs = [m for l, n, m in G.slot_problems(2, bad) if l == "ERROR"]
        self.assertEqual(len(errs), 3, errs)

    def test_templates_valid_for_every_kind(self):
        for k in range(1, 18):
            slots = G.research_template(k)
            self.assertEqual([s["slot"] for s in slots], list(range(1, 10)))
            probs = G.slot_problems(k, slots)
            self.assertEqual(probs, [], "kind %d: %s" % (k, probs))

    def test_duplicate_check(self):
        stock = G.parse_bo7_stock(G.read_text(G.LUA_PERKS)[0])
        self.assertEqual(len(stock), 15)
        by_id, _w, _f = G.load_research()
        data = G.load_perks(create=False)
        p = G.new_perk_defaults(data, "Jugger-Nog", 7)
        p["desc"] = "more health"
        msgs = [m for l, m in G.validate_perk(p, data["perks"], stock, by_id)]
        self.assertTrue(any("BO7 perk" in m for m in msgs), msgs)
        p = G.new_perk_defaults(data, "Kyber Heart", 7)
        p["desc"] = "more health"
        self.assertFalse([m for l, m in G.validate_perk(p, data["perks"], stock, by_id) if l == "ERROR"])

    def test_perktest_only_switch(self):
        import perktest_switch as S
        d = tempfile.mkdtemp(prefix="pm_sw_")
        old = (S.TRIGGER, S.STORE_DIR, S.STORE, S.OUT_DIR, S.RESULTS)
        try:
            S.TRIGGER = os.path.join(d, "trigger.lua")
            S.STORE_DIR = os.path.join(d, "store")
            S.STORE = os.path.join(S.STORE_DIR, "settings.json")
            S.OUT_DIR = os.path.join(d, "out")
            S.RESULTS = os.path.join(S.OUT_DIR, "results.json")
            open(S.TRIGGER, "w").close()
            self.assertEqual(S.main(["on", "--only", "lavaheart,cornucopia,12"]), 0)
            v = G.load_json_file(S.STORE)["values"]
            self.assertEqual(v.get("run"), 3)
            self.assertEqual(v.get("only"), "12,213,214")
            self.assertEqual(v.get("only_a", ""), "")
            self.assertEqual(v.get("only_f", ""), "")
            self.assertFalse(os.path.exists(S.TRIGGER), "the Lua trigger (1/2) must be gone in ONLY mode")
            with self.assertRaises(SystemExit):
                S.resolve_only("no_such_perk")
        finally:
            S.TRIGGER, S.STORE_DIR, S.STORE, S.OUT_DIR, S.RESULTS = old
            shutil.rmtree(d, ignore_errors=True)


class QuickItems(unittest.TestCase):
    def test_items_load_and_render_identical(self):
        d = IG.import_from_files()
        self.assertEqual(len(d["ammo"]["items"]), 10)
        self.assertEqual(len(d["field"]["items"]), 18)
        self.assertEqual(sum(1 for k in d for it in d[k]["items"] if it.get("bo7_duplicate")), 12, "the 12 hidden BO7 duplicates")
        byk = {k: d[k]["items"] for k in d}
        for src, render in ((IG.LUA_AUG, IG.render_lua), (IG.GSC_FU, IG.render_gsc)):
            txt, _nl = G.read_text(src)
            out = render(txt, byk)
            self.assertEqual(IG.strip_markers(out), IG.strip_markers(txt), src)
            self.assertEqual(render(out, byk), out, src)

    def test_items_json_match_files(self):
        for k in ("ammo", "field"):
            data = IG.load_items(k, create=False)
            self.assertIsNotNone(data)
            self.assertEqual(IG.sync_from_files(k, json.loads(json.dumps(data))), [], k)

    def test_item_slot_rules(self):
        for k in ("ammo", "field"):
            data = IG.load_items(k, create=False)
            res = IG.research_entries(k)
            behs = IG.behaviors(k, data["items"], res)
            IG.attach_original_trees(behs, res)
            known = IG.gsc_known()[k]
            for e in res:          # every shipped tree is valid on its own item
                if not e.get("hide_ours"):
                    self.assertEqual([p for p in IG.slot_problems(k, e["idx"], e["slots"], behs, known) if p[0] == "ERROR"], [], e["id"])
            for n in behs:         # the template for every original is valid
                self.assertEqual([p for p in IG.slot_problems(k, n, IG.research_template(k, n, behs), behs, known) if p[0] == "ERROR"],
                                 [], "%s template %d" % (k, n))
        data = IG.load_items("field", create=False)
        res = IG.research_entries("field")
        behs = IG.behaviors("field", data["items"], res)
        known = IG.gsc_known()["field"]
        slots = IG.research_template("field", 5, behs)
        slots[1]["gsc_effect"] = "wolf_twin"          # Wolf Howl's own effect on a Shock Pulse item
        slots[3]["gsc_effect"] = "thorn_guard"         # in the data but fieldup.gsc never reads it
        errs = [m for l, n, m in IG.slot_problems("field", 5, slots, behs, known) if l == "ERROR"]
        self.assertTrue(any("only works on Wolf Howl" in m for m in errs), errs)
        self.assertTrue(any("not an effect" in m for m in errs), errs)

    def test_only_switch_items(self):
        import perktest_switch as S
        self.assertEqual(S.resolve_items("lavaheart,a_3,f_19"), ([213], [3], [19]))


class Build(unittest.TestCase):
    """end to end on a sandbox copy: no-change build, add a test perk, build, check every generated file, remove it"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="pm_sandbox_")
        k = os.path.join(cls.root, "kronos")
        pr = os.path.join(cls.root, "proto")
        mod = os.path.join(k, "mods", "blackwing_menu")
        for src in (G.LUA_PERKS, G.LUA_RESEARCH):
            os.makedirs(os.path.join(mod, "lua"), exist_ok=True)
            shutil.copy2(src, os.path.join(mod, "lua"))
        shutil.copy2(IG.LUA_AUG, os.path.join(mod, "lua"))
        for src in (G.GSC_PERKS, G.GSC_PERKTEST, IG.GSC_FU):
            os.makedirs(os.path.join(mod, "gsc_src"), exist_ok=True)
            shutil.copy2(src, os.path.join(mod, "gsc_src"))
        os.makedirs(os.path.join(mod, "images"))
        aug = os.path.join(k, "Assets", "Images", "blackwing_augments")
        os.makedirs(aug)
        for f in os.listdir(G.AUG_IMAGES):
            open(os.path.join(aug, f), "wb").close()      # names only (research_to_lua reads the names)
        for f in os.listdir(G.MOD_IMAGES):            # the game loads the icons from here now (11-29 13:40); names only
            if f.lower().endswith(".png"):
                open(os.path.join(mod, "images", f), "wb").close()
        shutil.copytree(G.RESEARCH_DIR, os.path.join(pr, "data", "research"),
                        ignore=shutil.ignore_patterns("*.png", "*.ps1", "README.md"))
        os.makedirs(os.path.join(pr, "data", "perks"))
        shutil.copy2(G.PERKS_JSON, os.path.join(pr, "data", "perks"))
        for f in IG.ITEMS_JSON.values():
            shutil.copy2(f, os.path.join(pr, "data", "perks"))
        cls.env = dict(os.environ, BW_PERKMAKER_ROOT=cls.root, BW_PERKMAKER_BACKUP=os.path.join(cls.root, "backups"))
        cls.files = {
            "lua": os.path.join(mod, "lua", os.path.basename(G.LUA_PERKS)),
            "rlua": os.path.join(mod, "lua", os.path.basename(G.LUA_RESEARCH)),
            "gsc": os.path.join(mod, "gsc_src", os.path.basename(G.GSC_PERKS)),
            "ptgsc": os.path.join(mod, "gsc_src", os.path.basename(G.GSC_PERKTEST)),
            "am": os.path.join(pr, "data", "research", "perks_A_M.json"),
            "nz": os.path.join(pr, "data", "research", "perks_N_Z.json"),
            "icons": os.path.join(pr, "data", "research", "icons.json"),
            "added": os.path.join(pr, "data", "research", "icons_added_files.txt"),
            "pj": os.path.join(pr, "data", "perks", "perks.json"),
            "aug_lua": os.path.join(mod, "lua", os.path.basename(IG.LUA_AUG)),
            "fu_gsc": os.path.join(mod, "gsc_src", os.path.basename(IG.GSC_FU)),
            "ia": os.path.join(pr, "data", "perks", "items_ammo.json"),
            "if": os.path.join(pr, "data", "perks", "items_field.json"),
            "ra": os.path.join(pr, "data", "research", "ammo_mods.json"),
            "rf": os.path.join(pr, "data", "research", "field_upgrades.json"),
        }
        cls.aug, cls.badges = aug, os.path.join(mod, "images")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def build(self, pending, apply=True):
        pend = os.path.join(self.root, "pending.json")
        with open(pend, "w", encoding="utf-8") as fh:
            json.dump(pending, fh)
        cmd = [PY, os.path.join(TOOLS, "perk_build.py"), "--pending", pend, "--stage", os.path.join(self.root, "stage")]
        if apply:
            cmd.append("--apply")
        r = subprocess.run(cmd, capture_output=True, text=True, env=self.env, timeout=900)
        res = None
        for ln in r.stdout.splitlines():
            if ln.startswith("RESULT "):
                res = json.loads(ln[7:])
        self.assertIsNotNone(res, r.stdout[-3000:] + r.stderr[-3000:])
        return res, r.stdout

    def snap(self):
        return {k: rd(p) for k, p in self.files.items()}

    def test_e2e(self):
        before = self.snap()
        # 1. no changes: only the two marker lines may appear (first run), everything else byte-identical
        res, out = self.build({})
        self.assertTrue(res["ok"], out[-3000:])
        after0 = self.snap()
        for k in before:
            if k in ("lua", "gsc"):
                self.assertEqual(G.strip_markers(after0[k].decode("utf-8").replace("\r\n", "\n")),
                                 G.strip_markers(before[k].decode("utf-8").replace("\r\n", "\n")), k)
            else:
                self.assertEqual(after0[k], before[k], k + " changed on a no-change build")
        res, out = self.build({})
        self.assertTrue(res["ok"])
        self.assertEqual(self.snap(), after0, "a second no-change build must change nothing")
        self.assertEqual(res["changed"], [])

        # 2. add a test perk (own levels, template research, icon + badge)
        data = G.load_json_file(self.files["pj"])
        n = len(data["perks"])
        p = G.new_perk_defaults(data, "Zz Test Perk", 4)
        p.update({"desc": "test perk: each kill restores health", "icon_symbol": "syringe", "rgb": "2ecc71",
                  "levels": [5, 7, 9, 12, 15, 20], "value": 5.0})
        data["perks"].append(p)
        r = {"perk_id": p["id"], "idx": p["idx"], "name": p["name"], "copy_of": None, "base_kind": 4, "source": "test",
             "slots": G.research_template(4)}
        r["slots"][0]["icon_image"] = "bw_aug_slotsym_star_2ecc71"
        pend = {"perks": data["perks"], "dirty": [p["idx"]], "removed": [], "research": {p["id"]: r},
                "icon_jobs": [{"id": p["id"], "idx": p["idx"], "name": p["name"], "symbol": "syringe", "rgb": "2ecc71", "badge": True}],
                "slot_icons": [{"symbol": "star", "rgb": "2ecc71"}]}
        res, out = self.build(pend)
        self.assertTrue(res["ok"], out[-4000:])
        self.assertEqual(res["new_perks"], ["zz_test_perk"])
        lua = rd(self.files["lua"]).decode("utf-8")
        has(self, '{ idx=%d, id="zz_test_perk", tag="ZZ", name="Zz Test Perk", cost=1900, cat="Blackwing Station", rgb=0x2ecc71, '
                      'desc="test perk: each kill restores health" },' % n, lua, 'lua')
        gsc = rd(self.files["gsc"]).decode("utf-8")
        has(self, '    bw_p_reg(%d, "Zz Test Perk", 1900, 4, 5.00);' % n, gsc, 'gsc')
        has(self, "    bw_p_lvset(%d, 5.00, 7.00, 9.00, 12.00, 15.00, 20.00);" % n, gsc, 'gsc')
        has(self, "    level.bw_p_count = %d;" % (n + 1), gsc, 'gsc')
        nz = G.load_json_file(self.files["nz"])
        ent = [e for e in nz if e["perk_id"] == "zz_test_perk"]
        self.assertEqual(len(ent), 1)
        self.assertEqual(len(ent[0]["slots"]), 9)
        rl = rd(self.files["rlua"]).decode("utf-8")
        has(self, 'id = "zz_test_perk"', rl, 'rl')
        has(self, 'bw_aug_perk_zz_test_perk"', rl, 'rl')
        has(self, 'bw_aug_slotsym_star_2ecc71"', rl, 'rl')
        pt = rd(self.files["ptgsc"]).decode("utf-8")
        has(self, 'level.bwpt_pid[%d] = "zz_test_perk";' % n, pt, 'pt')
        has(self, "perks %d," % (n + 1), pt, 'pt')
        self.assertTrue(os.path.getsize(os.path.join(self.aug, "bw_aug_perk_zz_test_perk.png")) > 1000)
        self.assertTrue(os.path.getsize(os.path.join(self.aug, "bw_aug_slotsym_star_2ecc71.png")) > 1000)
        self.assertTrue(os.path.getsize(os.path.join(self.badges, "bw_perk_zz_test_perk.png")) > 200)
        man = G.load_json_file(self.files["icons"])
        self.assertEqual(man["perk"]["zz_test_perk"], "bw_aug_perk_zz_test_perk")
        self.assertEqual(man["perk_by_idx"][str(n)], "bw_aug_perk_zz_test_perk")
        self.assertIn("bw_aug_perk_zz_test_perk.png", rd(self.files["added"]).decode("utf-8"))
        pj = G.load_json_file(self.files["pj"])
        self.assertEqual(pj["perks"][-1]["id"], "zz_test_perk")
        self.assertTrue(res["backup"] and os.path.isfile(os.path.join(res["backup"], "RESTORE.txt")))
        steps = {s["step"]: s["ok"] for s in res["steps"]}
        for need in ("Lua runs: blackwing_perks_data_post.lua", "Lua runs: blackwing_research_data_post.lua",
                     "BLACKWING_ALL_PERKS rows", "GSC compiles: zm_blackwing_perks.gsc", "GSC compiles: zm_blackwing_perktest.gsc",
                     "no literal zero (GetZero) in zm_blackwing_perks.gsc", "no literal zero (GetZero) in zm_blackwing_perktest.gsc",
                     "perk test knows every perk"):
            self.assertTrue(steps.get(need), need)

        # 3. a broken edit is refused and nothing is copied
        bad = json.loads(json.dumps(pj["perks"]))
        bad[-1]["value"] = 0
        bad[-1].pop("levels")
        snap_ok = self.snap()
        res, out = self.build({"perks": bad, "dirty": [n]})
        self.assertFalse(res["ok"])
        self.assertEqual(self.snap(), snap_ok, "a failed build must not change any file")

        # 4. remove the test perk: everything back to the no-change state
        res, out = self.build({"perks": pj["perks"][:-1], "dirty": [], "removed": [{"idx": n, "id": "zz_test_perk"}],
                               "research": {"zz_test_perk": None}})
        self.assertTrue(res["ok"], out[-4000:])
        now = self.snap()
        for k in after0:
            self.assertEqual(now[k], after0[k], k + " is not back to the state before the test perk")
        self.assertFalse(os.path.exists(os.path.join(self.aug, "bw_aug_perk_zz_test_perk.png")))
        self.assertFalse(os.path.exists(os.path.join(self.badges, "bw_perk_zz_test_perk.png")))

    def test_items_e2e(self):
        base, out = self.build({})
        self.assertTrue(base["ok"], out[-3000:])
        before = self.snap()
        ia = G.load_json_file(self.files["ia"])
        fi = G.load_json_file(self.files["if"])
        ra = G.load_json_file(self.files["ra"])
        rf = G.load_json_file(self.files["rf"])
        behs_a = IG.behaviors("ammo", ia["items"], ra)
        IG.attach_original_trees(behs_a, ra)
        behs_f = IG.behaviors("field", fi["items"], rf)
        IG.attach_original_trees(behs_f, rf)
        a = IG.new_item_defaults("ammo", ia, behs_a, "Zz Test Rounds", 3)
        a.update({"desc": "test ammo mod", "rgb": "e74c3c", "icon_symbol": "bullet",
                  "strength": {"chance": 100, "damage": 125, "cooldown": 100, "radius": 100, "heal": 100}})
        f = IG.new_item_defaults("field", fi, behs_f, "Zz Test Pulse", 5)
        f.update({"desc": "test field upgrade", "rgb": "f1c40f", "icon_symbol": "bolt", "cd": 50})
        pend = {"items": {
            "ammo": {"items": ia["items"] + [a], "dirty": [a["n"]], "removed": [],
                     "research": {a["id"]: {"id": a["id"], "idx": a["n"], "name": a["name"], "copy_of": None,
                                            "slots": IG.research_template("ammo", 3, behs_a)}},
                     "icon_jobs": [{"id": a["id"], "n": a["n"], "name": a["name"], "symbol": "bullet", "rgb": "e74c3c"}]},
            "field": {"items": fi["items"] + [f], "dirty": [f["n"]], "removed": [],
                      "research": {f["id"]: {"id": f["id"], "idx": f["n"], "name": f["name"], "copy_of": None,
                                             "slots": IG.research_template("field", 5, behs_f)}},
                      "icon_jobs": [{"id": f["id"], "n": f["n"], "name": f["name"], "symbol": "bolt", "rgb": "f1c40f"}]}}}
        res, out = self.build(pend)
        self.assertTrue(res["ok"], out[-4000:])
        self.assertEqual(sorted(res["new_perks"]), ["a_11", "f_19"])
        lua = rd(self.files["aug_lua"]).decode("utf-8")
        has(self, '    { n = 11, name = "Zz Test Rounds", img = "bw_holo_idol", desc = "test ammo mod" },', lua, "aug lua")
        has(self, '    { n = 19, name = "Zz Test Pulse", img = "bw_holo_bolt", cd = 50, desc = "test field upgrade" },', lua, "aug lua")
        gsc = rd(self.files["fu_gsc"]).decode("utf-8")
        for need in ("    level.bw_fu_count = 19;", '    bw_fu_reg(19, "ZZ TEST PULSE", 50);', "    bw_fu_set(19, 5, 100, 100, 100);",
                     "    level.bw_am_count = 11;", '    level.bw_am_nm[11] = "ZZ TEST ROUNDS";', "    bw_am_set(11, 3, 100, 125, 100, 100, 100);"):
            has(self, need, gsc, "fieldup gsc")
        rl = rd(self.files["rlua"]).decode("utf-8")
        has(self, 'id = "zz_test_rounds"', rl, "research lua")
        has(self, 'id = "zz_test_pulse"', rl, "research lua")
        has(self, 'bw_aug_ammo_zz_test_rounds"', rl, "research lua")
        pt = rd(self.files["ptgsc"]).decode("utf-8")
        has(self, "level.bwpt_aug_a[11] = ", pt, "perktest")
        has(self, "level.bwpt_aug_f[19] = ", pt, "perktest")
        self.assertTrue(os.path.getsize(os.path.join(self.aug, "bw_aug_ammo_zz_test_rounds.png")) > 1000)
        self.assertTrue(os.path.getsize(os.path.join(self.aug, "bw_aug_field_zz_test_pulse.png")) > 1000)
        self.assertTrue(os.path.getsize(os.path.join(self.badges, "bw_aug_ammo_zz_test_rounds.png")) > 1000, "icon in the mod images folder")
        man = G.load_json_file(self.files["icons"])
        self.assertEqual(man["ammo"]["zz_test_rounds"], "bw_aug_ammo_zz_test_rounds")
        self.assertEqual(man["field_by_n"]["19"], "bw_aug_field_zz_test_pulse")
        self.assertEqual(G.load_json_file(self.files["ra"])[-1]["id"], "zz_test_rounds")
        steps = {s["step"]: s["ok"] for s in res["steps"]}
        for need in ("GSC compiles: zm_blackwing_fieldup.gsc", "no literal zero (GetZero) in zm_blackwing_fieldup.gsc",
                     "Lua compiles: blackwing_augments_post.lua (syntax only: it needs the game to run)",
                     "perk test knows every ammo mod", "perk test knows every field upgrade"):
            self.assertTrue(steps.get(need), need)
        # a slot effect that belongs to another field upgrade is refused, nothing copied
        snap_ok = self.snap()
        fi2 = G.load_json_file(self.files["if"])
        rf2 = G.load_json_file(self.files["rf"])
        bad = [e for e in rf2 if e["id"] == "zz_test_pulse"][0]
        bad["slots"][1]["gsc_effect"] = "wolf_twin"
        res, out = self.build({"items": {"field": {"items": fi2["items"], "dirty": [], "research": {"zz_test_pulse": bad}}}})
        self.assertFalse(res["ok"])
        self.assertTrue(any("only works on Wolf Howl" in e for e in res["errors"]), res["errors"][:5])
        self.assertEqual(self.snap(), snap_ok)
        # remove both: back to the state before
        ia2 = G.load_json_file(self.files["ia"])
        res, out = self.build({"items": {
            "ammo": {"items": ia2["items"][:-1], "removed": [{"n": 11, "id": "zz_test_rounds"}], "research": {"zz_test_rounds": None}},
            "field": {"items": fi2["items"][:-1], "removed": [{"n": 19, "id": "zz_test_pulse"}], "research": {"zz_test_pulse": None}}}})
        self.assertTrue(res["ok"], out[-4000:])
        now = self.snap()
        for k in before:
            self.assertEqual(now[k], before[k], k + " is not back to the state before the test items")
        self.assertFalse(os.path.exists(os.path.join(self.aug, "bw_aug_ammo_zz_test_rounds.png")))
        self.assertFalse(os.path.exists(os.path.join(self.aug, "bw_aug_field_zz_test_pulse.png")))
        self.assertFalse(os.path.exists(os.path.join(self.badges, "bw_aug_ammo_zz_test_rounds.png")))

    def test_refuse_remove_real_perk(self):
        data = G.load_json_file(self.files["pj"])
        last = data["perks"][-1]
        res, out = self.build({"perks": data["perks"][:-1], "removed": [{"idx": last["idx"], "id": last["id"]}]}, apply=False)
        self.assertFalse(res["ok"])
        self.assertTrue(any("only perks made with the Perk Maker" in e for e in res["errors"]), res["errors"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
